"""Run on the subscription host from its app directory, without production accounts or listeners."""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import ssl
import subprocess
import sys
import tempfile
import time
from contextlib import AsyncExitStack

import httpx
import yaml


async def echo(reader, writer, label):
    try:
        if await reader.readexactly(3) != b"\x05\x01\x00":
            return
        writer.write(b"\x05\x00")
        request = await reader.readexactly(10)
        if request[:4] != bytes([5, 1, 0, 1]):
            return
        writer.write(bytes([5, 0, 0]) + request[3:])
        while data := await reader.read(4096):
            writer.write(label + data)
            await writer.drain()
    except (OSError, asyncio.IncompleteReadError):
        pass
    finally:
        writer.close()


async def smoke(work):
    # Set the isolated database before importing main, which initializes SQLite at import time.
    os.environ.update(SUBHUB_NO_LOOP="1", SUBHUB_DB=str(work / "test.db"),
                      SUBHUB_GATEWAY_KEY=secrets.token_hex(32), SUBHUB_CONTROL_SOCKET=str(work / "control.sock"))
    import db
    import gateway
    import main
    import node_access

    assert Path(db.DB_PATH) == work / "test.db"
    secret = secrets.token_urlsafe(32)
    async with AsyncExitStack() as stack:
        stack.callback(db.conn().close)
        nodes = []
        for name in ("A", "B"):
            server = await asyncio.start_server(
                lambda r, w, n=name: asyncio.create_task(echo(r, w, n.encode())), "127.0.0.1", 0)
            await stack.enter_async_context(server)
            nodes.append({"type": "socks5", "name": name, "server": "127.0.0.1",
                          "port": server.sockets[0].getsockname()[1]})
        db.x("insert into sources(id,name,kind,proxies,created_at) values(1,'test','links',?,0)", (json.dumps(nodes),))
        for uid in (1, 2, 3):
            db.x("insert into users(id,username,pw_hash,token,is_admin,created_at) values(?,?,?,?,?,0)",
                 (uid, "test" + str(uid), main.hash_pw(secret), db.new_token(), uid == 1))
        db.set_setting("node_gateway", json.dumps(node_access.endpoint("gateway.example.com", 8443, 2)))
        web = await stack.enter_async_context(httpx.AsyncClient(
            transport=httpx.ASGITransport(app=main.app), base_url="https://example.com"))
        (await web.post("/api/login", json={"username": "test1", "password": secret})).raise_for_status()

        async def grant(uid, names):
            response = await web.put(f"/api/users/{uid}/grants", json={"nodes": ["1:" + n for n in names]})
            response.raise_for_status()

        async def profile(uid):
            token = db.one("select token from users where id=?", (uid,))["token"]
            response = await web.get("/s/" + token)
            return yaml.safe_load(response.raise_for_status().text)["proxies"]

        await grant(2, "AB")
        await grant(3, "A")
        a, b = await profile(2)
        assert a["type"] == b["type"] == "trojan" and (await profile(3))[0]["type"] == "socks5"
        process = await asyncio.create_subprocess_exec(
            sys.executable, "-m", "uvicorn", "gateway_control:app", "--uds", os.environ["SUBHUB_CONTROL_SOCKET"],
            "--no-access-log", "--no-proxy-headers", stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        async def cleanup():
            if process.returncode is None:
                process.kill()
            await process.wait()

        stack.push_async_callback(cleanup)
        control = await stack.enter_async_context(gateway.control_client())
        async with asyncio.timeout(10):
            while not (work / "control.sock").exists():
                if process.returncode is not None:
                    raise RuntimeError("control startup")
                await asyncio.sleep(.1)
        denied = await control.post("/policy", headers={"Authorization": ""})
        assert denied.status_code == 403
        gate = gateway.Gateway(control)
        stack.push_async_callback(gate.close)
        await gate.sync()
        cert, private = work / "cert.pem", work / "key.pem"
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-days", "1", "-nodes",
                        "-keyout", private, "-out", cert, "-subj", "/CN=localhost",
                        "-addext", "subjectAltName=DNS:localhost"], check=True, capture_output=True, timeout=10)
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(cert, private)
        trust = ssl.create_default_context(cafile=str(cert))
        public = await stack.enter_async_context(await asyncio.start_server(gate.connect, "127.0.0.1", 0, ssl=tls))
        monitor = asyncio.create_task(gate.monitor())

        async def stop_monitor():
            monitor.cancel()
            await asyncio.gather(monitor, return_exceptions=True)

        stack.push_async_callback(stop_monitor)

        async def connect(node):
            r, w = await asyncio.open_connection("127.0.0.1", public.sockets[0].getsockname()[1],
                                                 ssl=trust, server_hostname="localhost")
            stack.callback(w.close)
            auth = hashlib.sha224(node["password"].encode()).hexdigest().encode()
            w.write(auth + b"\r\n" + bytes([1, 1, 203, 0, 113, 1, 0, 80]) + b"\r\n")
            return r, w

        async def ping(pair, name):
            pair[1].write(b"ok")
            assert await asyncio.wait_for(pair[0].readexactly(3), 3) == name + b"ok"

        async def closed(pair):
            try:
                assert await asyncio.wait_for(pair[0].read(1), 5) == b""
            except (ConnectionError, ssl.SSLError):
                pass

        first, keep = await connect(a), await connect(b)
        await ping(first, b"A")
        await ping(keep, b"B")
        await grant(2, "B")
        start = time.monotonic()
        await closed(await connect(a))
        await closed(first)
        elapsed = time.monotonic() - start
        await ping(keep, b"B")
        await grant(2, "AB")
        new_a, new_b = await profile(2)
        assert new_b == b and new_a != a
        async with asyncio.timeout(5):
            while node_access.fingerprint(new_a["password"]) not in gate.allow:
                await asyncio.sleep(.1)
        await closed(await connect(a))
        await ping(await connect(new_a), b"A")
        assert (await profile(3))[0]["type"] == "socks5"
        print(f"Gateway smoke passed: local TLS, pilot isolation, revoke in {elapsed:.2f}s, regrant, retained node")


if __name__ == "__main__":
    if not __debug__ or "db" in sys.modules or not Path("gateway.py").is_file():
        sys.exit("Run with an unoptimized Python interpreter from the app directory")
    sys.path.insert(0, str(Path.cwd()))
    core = os.getenv("SUBHUB_GATEWAY_CORE") or shutil.which("mihomo")
    if not core or not shutil.which("openssl"):
        sys.exit("Gateway smoke requires mihomo and openssl")
    os.environ["SUBHUB_GATEWAY_CORE"] = core
    with tempfile.TemporaryDirectory(prefix="bh-check-", dir="/tmp") as folder:
        os.environ["TMPDIR"] = folder
        tempfile.tempdir = folder
        try:
            asyncio.run(smoke(Path(folder)))
        except Exception as exc:
            sys.exit("Gateway smoke failed: " + type(exc).__name__)
