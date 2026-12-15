"""Optional real-kernel test, with temporary TLS and two isolated loopback echoes."""
import asyncio
import hashlib
import json
import os
import shutil
import socket
import ssl
import subprocess
from contextlib import AsyncExitStack

import httpx
import pytest

import db
import gateway
import gateway_control
import subgen
from test_node_access import pool, pull  # noqa: F401

pytestmark = pytest.mark.skipif(not os.getenv("SUBHUB_GATEWAY_CORE") or not shutil.which("openssl"),
                                reason="requires SUBHUB_GATEWAY_CORE and openssl")

LOCAL = "127.0.0.1"
TARGET = bytes((1, 203, 0, 113, 1, 0, 80))


class Echo(asyncio.DatagramProtocol):
    def connection_made(self, transport):
        self.transport = transport

    def datagram_received(self, data, addr):
        self.transport.sendto(data, addr)


async def upstream(reader, writer, prefix):
    try:
        assert await reader.readexactly(3) == b"\x05\x01\x00"
        writer.write(b"\x05\x00")
        request = await reader.readexactly(10)
        assert request[1] in (1, 3)
        if request[1] == 1:
            writer.write(b"\x05\x00\x00" + TARGET)
            while data := await reader.read(1024):
                writer.write(prefix + data)
        else:
            udp, _ = await asyncio.get_running_loop().create_datagram_endpoint(Echo, local_addr=(LOCAL, 0))
            try:
                port = udp.get_extra_info("sockname")[1]
                writer.write(bytes((5, 0, 0, 1, 127, 0, 0, 1)) + port.to_bytes(2, "big"))
                await reader.read()
            finally:
                udp.close()
    finally:
        writer.close()


async def exercise(c, key, cert, private):
    async with AsyncExitStack() as stack:
        nodes = []
        for name in ("A", "B"):
            server = await asyncio.start_server(
                lambda r, w, n=name: asyncio.create_task(upstream(r, w, n.encode())), LOCAL, 0)
            await stack.enter_async_context(server)
            nodes.append({"type": "socks5", "name": name, "server": LOCAL, "port": server.sockets[0].getsockname()[1]})
        db.x("update sources set proxies=? where id=1", (json.dumps(nodes),))
        first, other = pull(c, 2), pull(c, 3)
        generated = subgen.base_config([(1, p) for p in first.values()], {1: {"name": "shared"}})
        profile = cert.parent / "client.yaml"
        profile.write_text(subgen.dump(generated), encoding="utf-8")
        subprocess.run([os.environ["SUBHUB_GATEWAY_CORE"], "-d", cert.parent, "-t", "-f", profile],
                       capture_output=True, check=True, timeout=15)
        control = await stack.enter_async_context(httpx.AsyncClient(
            transport=httpx.ASGITransport(app=gateway_control.app), base_url="http://localhost",
            headers={"Authorization": "Bearer " + key}))
        gate = gateway.Gateway(control)
        stack.push_async_callback(gate.close)
        await gate.sync()
        subprocess.run([os.environ["SUBHUB_GATEWAY_CORE"], "-d", gate.core.work.name, "-t"],
                       capture_output=True, check=True, timeout=15)
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(cert, private)
        client_tls = ssl.create_default_context(cafile=str(cert))
        public = await stack.enter_async_context(await asyncio.start_server(gate.connect, LOCAL, 0, ssl=tls))

        async def dial(proxy, udp=False):
            r, w = await asyncio.open_connection(LOCAL, public.sockets[0].getsockname()[1],
                                                 ssl=client_tls, server_hostname="localhost")
            stack.callback(w.close)
            auth = hashlib.sha224(proxy["password"].encode()).hexdigest().encode()
            w.write(auth + b"\r\n" + bytes([3 if udp else 1]) + TARGET + b"\r\n")
            return r, w

        async def closed(pair):
            try:
                assert await asyncio.wait_for(pair[0].read(1), 2) == b""
            except (ConnectionError, ssl.SSLError):
                pass

        async def ping(pair, name):
            pair[1].write(b"test")
            assert await asyncio.wait_for(pair[0].readexactly(5), 3) == name + b"test"

        a = await dial(first["A"])
        b = await dial(first["B"])
        keep = await dial(other["A"])
        await ping(a, b"A")
        await ping(b, b"B")
        await ping(keep, b"A")
        udp = await dial(first["A"], udp=True)
        frame = TARGET + b"\x00\x04\r\ntest"
        udp[1].write(frame)
        assert await asyncio.wait_for(udp[0].readexactly(len(frame)), 3) == frame
        await closed(await dial({"password": "unassigned"}))
        assert c.put("/api/users/2/grants", json={"nodes": ["1:B"]}).is_success
        await closed(await dial(first["A"]))  # stale local snapshot must not admit a new connection
        await gate.sync()
        await closed(a)
        await closed(udp)
        await ping(b, b"B")
        await ping(keep, b"A")
        assert c.put("/api/users/2/grants", json={"sources": [1]}).is_success
        replacement = pull(c, 2)["A"]
        await gate.sync()
        await closed(await dial(first["A"]))
        await ping(await dial(replacement), b"A")
        gate.deadline = 0
        watchdog = asyncio.create_task(gate.watchdog())
        try:
            await closed(b)
            await closed(keep)
            await closed(await dial(replacement))
        finally:
            watchdog.cancel()
            await asyncio.gather(watchdog, return_exceptions=True)


@pytest.fixture
def certificate(tmp_path):
    cert, private = tmp_path / "cert.pem", tmp_path / "key.pem"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-days", "1", "-nodes",
                    "-keyout", private, "-out", cert, "-subj", "/CN=localhost",
                    "-addext", "subjectAltName=DNS:localhost"], check=True, capture_output=True)
    return cert, private


def test_tls_revocation(pool, certificate):
    asyncio.run(exercise(*pool, *certificate))


def test_bind_failure_stops_private_core(certificate, monkeypatch):
    cores = []

    async def snapshot(self, headers):
        return {"allow": {}, "revision": "v1",
                "routes": {"a": {"type": "socks5", "server": LOCAL, "port": 12001}}}

    start = gateway.Core.start

    async def track(core, routes):
        await start(core, routes)
        cores.append(core)

    monkeypatch.setattr(gateway.Gateway, "query", snapshot)
    monkeypatch.setattr(gateway.Core, "start", track)
    monkeypatch.setenv("SUBHUB_GATEWAY_CERT", str(certificate[0]))
    monkeypatch.setenv("SUBHUB_GATEWAY_PRIVATE_KEY", str(certificate[1]))
    monkeypatch.setenv("SUBHUB_GATEWAY_KEY", os.urandom(32).hex())
    monkeypatch.setenv("SUBHUB_GATEWAY_BIND", LOCAL)
    with socket.socket() as busy:
        busy.bind((LOCAL, 0))
        busy.listen()
        monkeypatch.setenv("SUBHUB_GATEWAY_PORT", str(busy.getsockname()[1]))
        with pytest.raises(OSError):
            asyncio.run(gateway.serve())
    assert len(cores) == 1 and not cores[0].alive() and not os.path.exists(cores[0].work.name)
