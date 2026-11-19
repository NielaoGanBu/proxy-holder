import asyncio
import json
import socket
import sqlite3

from fastapi.testclient import TestClient

import db
import engine
import main
import tcp_probe


def test_probe_measures_tcp_without_using_proxy_credentials(monkeypatch):
    assert tcp_probe._public_address("127.0.0.1", 443) is None
    assert tcp_probe._public_address("::1", 443) is None
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        address = listener.getsockname()
        monkeypatch.setattr(tcp_probe, "_public_address", lambda *_: (socket.AF_INET, address))
        listener.listen()
        assert isinstance(tcp_probe.measure(address, 1), int)
        accepted, _ = listener.accept()
        accepted.close()
    assert tcp_probe.measure(address, 4) == "refused"


def test_tcp_history_is_opt_in_and_separate_from_proxy_health(tmp_path, monkeypatch):
    path = tmp_path / "subhub.db"
    legacy_schema = db.SCHEMA.replace(",\n  tcp_checks text not null default '{}'", "")
    with sqlite3.connect(path) as conn:
        conn.executescript(legacy_schema)
        conn.execute("insert into node_status(key,name,status,history) values(?,?,?,?)", ("1:n1", "n1", "up", "[34]"))
    monkeypatch.setattr(db, "DB_PATH", str(path))
    monkeypatch.setattr(db, "_conn", None)
    monkeypatch.setitem(engine.state, "tcp_probe_available", None)
    db.init()
    try:
        proxy = {"name": "n1", "type": "vless", "server": "example.com", "port": 443, "uuid": "test-only"}
        quic = {"name": "n2", "type": "hysteria2", "server": "example.com", "port": 443}
        db.x("insert into sources(id,name,kind,proxies,created_at) values(1,'test','links',?,0)",
             (json.dumps([proxy, quic]),))
        db.x("insert into node_status(key,name) values('1:n2','n2')")
        monkeypatch.setattr(engine, "TCP_PROBE_CONFIG", "")
        monkeypatch.setitem(main.app.dependency_overrides, main.current_user, lambda: {"is_admin": True})
        responses = iter([[95], ["timeout"], ["refused"], ["dns"], None])

        class Process:
            returncode = 0

            async def communicate(self, payload):
                assert json.loads(payload) == {"targets": [["example.com", 443]], "timeout_ms": 5000}
                response = next(responses)
                if response is None:
                    self.returncode = 255
                return json.dumps(response).encode(), b""

        async def ssh(*args, **kwargs):
            assert args[-1] == "babel-tcp-probe"
            return Process()

        monkeypatch.setattr(engine.asyncio, "create_subprocess_exec", ssh)
        asyncio.run(engine._check_tcp_targets())
        assert db.one("select tcp_checks from node_status where key='1:n1'")["tcp_checks"] == "{}"
        monkeypatch.setattr(engine, "TCP_PROBE_CONFIG", "/fixture/ssh_config")
        for _ in range(5):
            asyncio.run(engine._check_tcp_targets())
        with TestClient(main.app) as client:
            payload = client.get("/api/nodes").json()
            assert payload["tcp_enabled"] is True and payload["tcp_available"] is False
            node, udp = payload["nodes"]
            assert (node["status"], node["history"]) == ("up", [34])
            assert {k: node["tcp"][k] for k in ("latency", "failed", "total", "last")} == {
                "latency": 95, "failed": 2, "total": 3, "last": "dns",
            }
            assert udp["tcp"] is None

            proxy["port"] = 8443
            db.x("update sources set proxies=? where id=1", (json.dumps([proxy, quic]),))
            assert client.get("/api/nodes").json()["nodes"][0]["tcp"] == {"total": 0}
    finally:
        db.conn().close()
