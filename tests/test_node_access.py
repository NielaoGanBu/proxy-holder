"""Gateway profiles, live authorization, and irreversible credential retirement."""
import asyncio
import os
import json
import secrets
import sqlite3
import tempfile

import httpx
import pytest
import yaml
from fastapi.testclient import TestClient

import db
import engine
import gateway
import gateway_control
import main
import manage
import node_access


@pytest.fixture
def pool(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "node.db"))
    monkeypatch.setattr(db, "_conn", None)
    db.init()
    main._fails.clear()
    key = secrets.token_hex(32)
    monkeypatch.setenv("SUBHUB_GATEWAY_KEY", key)
    async def no_sync():
        pass
    monkeypatch.setattr(engine, "sync_mihomo", no_sync)
    for i in range(1, 4):
        db.x("insert into users(id,username,pw_hash,token,is_admin,created_at) values(?,?,?,?,?,0)",
             (i, "user" + str(i), main.hash_pw("example-password"), db.new_token(), i == 1))
    nodes = [{"type": "socks5", "name": n, "server": "203.0.113.2", "port": i + 1000,
              "password": secrets.token_urlsafe(), "username": "example"} for i, n in enumerate(("A", "B"))]
    db.x("insert into sources(id,name,kind,proxies,created_at) values(1,'shared','links',?,0)", (json.dumps(nodes),))
    db.set_setting("node_gateway", json.dumps(node_access.endpoint("gateway.example.com", 443)))
    with TestClient(main.app, base_url="https://example.com") as client:
        login(client, 1)
        for uid in (2, 3):
            assert client.put(f"/api/users/{uid}/grants", json={"sources": [1]}).is_success
        yield client, key
    db.conn().close()


def login(client, uid):
    assert client.post("/api/login", json={"username": "user" + str(uid), "password": "example-password"}).is_success


def pull(client, uid):
    token = db.one("select token from users where id=?", (uid,))["token"]
    response = client.get("/s/" + token)
    assert response.status_code == 200
    return {p["name"]: p for p in yaml.safe_load(response.text)["proxies"]}


def tag(p):
    return node_access.fingerprint(p["password"])


def test_gateway_grants(pool):
    c, _ = pool
    a, b = pull(c, 2).values()
    other = pull(c, 3)["A"]
    assert a["server"] == "gateway.example.com" and a["type"] == "trojan"
    assert len({tag(a), tag(b), tag(other)}) == 3
    assert pull(c, 1)["A"]["server"] == "203.0.113.2"
    assert c.put("/api/users/2/grants", json={"nodes": ["1:B"]}).is_success
    assert pull(c, 2) == {"B": b}
    assert set(gateway_control.policy()[0]) == {tag(b), tag(other), tag(pull(c, 3)["B"])}
    assert c.put("/api/users/2/grants", json={"sources": [1]}).is_success
    assert tag(pull(c, 2)["A"]) != tag(a)
    assert tag(a) not in gateway_control.policy()[0]


def test_preview_fallback_and_private_sources(pool):
    c, _ = pool
    db.x("insert into sources(name,kind,owner_id,proxies,created_at) values('mine','links',2,?,0)",
         (json.dumps([{"name": "C", "server": "203.0.113.3", "type": "socks5", "port": 443}]),))
    db.x("update users set override='bad: [' where id=2")
    login(c, 2)
    before = pull(c, 2)
    response = c.post("/api/me/override/check", json={"override": ""}).json()
    assert "203.0.113.2" not in response["preview"]
    assert before["C"]["server"] == "203.0.113.3"
    assert before["A"]["server"] == "gateway.example.com"
    assert {p["name"]: p for p in yaml.safe_load(response["preview"])["proxies"]} == before
    assert len(gateway_control.policy()[1]) == 2
    assert c.post("/policy").status_code == 404


@pytest.mark.parametrize("action", ["disabled", "admin", "reset", "removed", "source", "admin_only", "deleted"])
def test_old_access_stays_retired(pool, action):
    c, _ = pool
    old = tag(pull(c, 2)["A"])
    if action in ("disabled", "admin", "reset"):
        field, value = {"disabled": ("enabled", False), "admin": ("is_admin", True),
                        "reset": ("reset_token", True)}[action]
        assert c.put("/api/users/2", json={field: value}).is_success
        assert c.put("/api/users/2", json={field: not value}).is_success
        assert tag(pull(c, 2)["A"]) != old
    elif action == "removed":
        assert c.delete("/api/users/2").is_success
    elif action == "deleted":
        assert c.delete("/api/sources/1").is_success
    else:
        assert c.put("/api/sources/1", json={"enabled": False, "admin_only": action == "admin_only"}).is_success
    assert old not in gateway_control.policy()[0]
    assert not db.one("select 1 from node_access where fingerprint=?", (old,))


def test_control_is_separate_authenticated_and_tracks_other_processes(pool):
    client, key = pool
    access = tag(pull(client, 2)["A"])
    with TestClient(gateway_control.app) as control:
        assert control.post("/policy").status_code == 403
        control.headers["Authorization"] = "Bearer " + key
        data = control.post("/policy").json()
        assert data["allow"][access] in data["routes"]
        assert control.post("/policy", headers={"If-None-Match": data["revision"]}).json() == {"revision": data["revision"]}
        with sqlite3.connect(db.DB_PATH) as external:
            external.execute("delete from node_grants where user_id=2")
        assert control.post("/policy", headers={"X-Access-Fingerprint": access}).json() == {"route": None}


def test_pilot_does_not_change_other_accounts_or_silently_bypass_chain(pool):
    client, _ = pool
    db.set_setting("node_gateway", json.dumps(node_access.endpoint("gateway.example.com", 443, 2)))
    assert pull(client, 2)["A"]["type"] == "trojan"
    assert pull(client, 3)["A"]["type"] == "socks5"
    db.x("update sources set chain=1")
    assert not gateway_control.policy()[0]
    assert client.put("/api/users/2/grants", json={"sources": [1]}).status_code == 400
    token = db.one("select token from users where id=2")["token"]
    assert client.get("/s/" + token).status_code == 409
    login(client, 2)
    assert not client.post("/api/me/override/check", json={}).json()["ok"]


def test_control_failure_cancels_live_sessions():
    async def run():
        async def fail(request):
            raise httpx.ConnectError("offline")

        async with httpx.AsyncClient(transport=httpx.MockTransport(fail), base_url="http://localhost") as control:
            gate = gateway.Gateway(control)
            task = asyncio.create_task(asyncio.sleep(30))
            gate.sessions[task] = ("tag", "route", None)
            monitor = asyncio.create_task(gate.monitor())
            try:
                await asyncio.wait_for(asyncio.wait({task}), 1)
                assert task.cancelled() and not gate.deadline
            finally:
                monitor.cancel()
                await asyncio.gather(monitor, return_exceptions=True)

    asyncio.run(run())


@pytest.mark.skipif(os.name != "posix", reason="Unix sockets require a Unix host")
def test_lookups_recover_after_control_stalls(monkeypatch):
    """Timed-out lookups must not use up the connection pool once the control service is back."""
    monkeypatch.setattr(gateway, "QUERY_TIMEOUT", .3, raising=False)
    monkeypatch.setenv("SUBHUB_GATEWAY_KEY", secrets.token_hex(32))

    async def run(path):
        ready = asyncio.Event()

        async def serve(reader, writer):
            try:
                while True:
                    await reader.readuntil(b"\r\n\r\n")
                    await ready.wait()
                    writer.write(b"HTTP/1.1 200 OK\r\ncontent-length: 2\r\n\r\n{}")
                    await writer.drain()
            except (asyncio.IncompleteReadError, ConnectionError):
                pass
            finally:
                writer.close()

        monkeypatch.setenv("SUBHUB_CONTROL_SOCKET", path)
        server = await asyncio.start_unix_server(serve, path)
        gate = gateway.Gateway(gateway.control_client())

        async def give_up():
            async with asyncio.timeout(.2):  # a client leaving early cancels its lookup as well
                await gate.query({})

        try:
            for _ in range(4):
                ready.clear()
                results = await asyncio.gather(*(give_up() for _ in range(160)), return_exceptions=True)
                assert all(isinstance(r, TimeoutError) for r in results)
                ready.set()
                await asyncio.sleep(.5)
                assert await gate.query({}) == {}
            assert not gate.lookups
        finally:
            await gate.close()
            server.close()

    # not tmp_path: Unix socket paths are limited to about 100 characters
    with tempfile.TemporaryDirectory() as work:
        asyncio.run(run(os.path.join(work, "s")))


def test_repeated_failures_replace_the_control_client(monkeypatch):
    monkeypatch.setattr(gateway, "POLL", 0)

    async def run():
        async def fail(request):
            raise httpx.PoolTimeout("stuck")

        async def answer(request):
            return httpx.Response(200, json={"allow": {}, "routes": {}, "revision": "v1"})

        def client(handler):
            return httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://localhost")

        stuck = client(fail)
        gate = gateway.Gateway(stuck, lambda: client(answer))
        monitor = asyncio.create_task(gate.monitor())
        try:
            async with asyncio.timeout(2):
                while not gate.deadline:
                    await asyncio.sleep(.01)
            assert stuck.is_closed and gate.control is not stuck and gate.revision == "v1"
        finally:
            monitor.cancel()
            await asyncio.gather(monitor, return_exceptions=True)
            await gate.close()

    asyncio.run(run())


@pytest.mark.skipif(os.name != "posix", reason="Unix sockets require a Unix host")
def test_same_host_transport_only_uses_private_socket(pool, monkeypatch, tmp_path):
    from contextlib import closing
    import socket
    import uvicorn

    async def run():
        path = str(tmp_path / "policy.sock")
        monkeypatch.setenv("SUBHUB_CONTROL_SOCKET", path)
        with closing(socket.socket(socket.AF_UNIX)) as listener:
            listener.bind(path)
            config = uvicorn.Config(gateway_control.app, lifespan="off", log_config=None, access_log=False)
            server = uvicorn.Server(config)
            task = asyncio.create_task(server.serve(sockets=[listener]))
            try:
                async with asyncio.timeout(3):
                    while not server.started:
                        await asyncio.sleep(.02)
                async with gateway.control_client() as client:
                    assert (await client.post("/policy", headers={"Authorization": ""})).status_code == 403
                    data = (await client.post("/policy")).raise_for_status().json()
                    assert data["revision"] and not data["allow"]
            finally:
                server.should_exit = True
                await task
        async with gateway.control_client() as client:
            with pytest.raises(httpx.ConnectError):
                await client.post("/policy")

    asyncio.run(run())


def test_same_host_empty_socket_fails_closed(pool, monkeypatch):
    monkeypatch.setenv("SUBHUB_CONTROL_SOCKET", "")
    with pytest.raises(ValueError, match="absolute"):
        gateway.control_client()


def test_issuance_serializes_with_external_revocation(pool, monkeypatch):
    c, _ = pool
    old = db.one("select * from users where id=2")
    snapshot = engine.nodes_for
    with sqlite3.connect(db.DB_PATH, timeout=0, check_same_thread=False) as other:
        def during_issue(user):
            nodes = snapshot(user)
            with pytest.raises(sqlite3.OperationalError, match="locked"):
                other.execute("begin immediate")
            return nodes

        monkeypatch.setattr(engine, "nodes_for", during_issue)
        before = pull(c, 2)
        other.execute("delete from node_grants where user_id=2")
        other.execute(node_access.PRUNE, (2,))
        other.commit()
        assert node_access.issue(old) == []
        other.execute("insert into node_grants(user_id,source_id) values(2,1)")
        other.commit()
        assert tag(pull(c, 2)["A"]) != tag(before["A"])
        other.execute("update users set token=? where id=2", (db.new_token(),))
        other.commit()
        with pytest.raises(main.subgen.OverrideError):
            node_access.issue(old)
        assert not db.one("select 1 from node_access where user_id=2")


def test_pilot_command_preserves_scope(pool, monkeypatch):
    import sys
    c, _ = pool
    db.x("delete from settings where key='node_gateway'")
    args = ["manage.py", "gateway", "gateway.example.com", "443", "--pilot"]
    for user in ("user1", "missing"):
        monkeypatch.setattr(sys, "argv", args + [user])
        with pytest.raises(SystemExit):
            manage.gateway()
    monkeypatch.setattr(sys, "argv", args + ["user2"])
    manage.gateway()
    assert pull(c, 2)["A"]["type"] == "trojan"
    assert pull(c, 3)["A"]["type"] == "socks5"
    assert c.put("/api/sources/1", json={"chain": True}).status_code == 400
    monkeypatch.setattr(sys, "argv", args + ["user3"])
    with pytest.raises(SystemExit):
        manage.gateway()
    assert node_access.settings()["pilot"] == 2
    monkeypatch.setattr(sys, "argv", args[:-1] + ["--all"])
    manage.gateway()
    assert pull(c, 3)["A"]["type"] == "trojan"
    assert pull(c, 1)["A"]["type"] == "socks5"
