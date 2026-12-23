"""TLS admission and revocation. Only a private mihomo handles proxy traffic."""
import asyncio
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import secrets
import socket
import ssl
import tempfile
import time

import httpx

POLL = 1
LEASE = 5
QUERY_TIMEOUT = 2
MAX_LOOKUPS = 50  # below httpx's 100-connection pool, so a lookup never has to queue inside the pool
RENEW_AFTER = 3  # consecutive failed syncs before the control client is replaced
MAX_SESSIONS = 4096
LOOPBACK = "127.0.0.1"


def core_config(routes, port, passwords):
    return {
        "mode": "rule", "log-level": "silent", "geo-auto-update": False, "allow-lan": False,
        "listeners": [{"type": "trojan", "name": "gateway", "listen": LOOPBACK, "port": port,
                       "allow-insecure": True,
                       "users": [{"username": k, "password": passwords[k]} for k in routes]}],
        "proxies": [dict(p, name="out-" + k) for k, p in routes.items()],
        "rules": ["IN-USER," + k + ",out-" + k for k in routes] + ["MATCH,REJECT"],
    }


class Core:
    """A private generation. Existing sessions can finish on their original generation."""

    def __init__(self, routes):
        self.passwords = {k: secrets.token_urlsafe(32) for k in routes}
        self.work = tempfile.TemporaryDirectory(prefix="node-core-")
        self.proc = None
        self.users = 0

    async def start(self, routes):
        with socket.socket() as sock:
            sock.bind((LOOPBACK, 0))
            self.port = sock.getsockname()[1]
        path = Path(self.work.name) / "config.yaml"
        path.write_text(json.dumps(core_config(routes, self.port, self.passwords)), encoding="utf-8")
        self.proc = await asyncio.create_subprocess_exec(
            os.environ["SUBHUB_GATEWAY_CORE"], "-d", self.work.name,
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
            env={k: os.environ[k] for k in ("PATH", "SystemRoot", "WINDIR", "TEMP", "TMP") if k in os.environ})
        async with asyncio.timeout(8):
            while self.alive():
                try:
                    _, writer = await asyncio.open_connection(LOOPBACK, self.port)
                except OSError:
                    await asyncio.sleep(.08)
                    continue
                writer.close()
                return
            raise RuntimeError("core startup failed")

    def alive(self):
        return self.proc is not None and self.proc.returncode is None

    async def stop(self):
        if self.alive():
            self.proc.kill()
        if self.proc:
            await self.proc.wait()
        self.work.cleanup()


async def relay(reader, writer):
    while block := await reader.read(65536):
        writer.write(block)
        await writer.drain()


class Gateway:
    def __init__(self, control, renew=None):
        self.control = control
        self.renew = renew
        self.failures = 0
        self.slots = asyncio.Semaphore(MAX_LOOKUPS)
        self.lookups = set()
        self.revision = ""
        self.allow = {}
        self.deadline = 0
        self.core = None
        self.sessions = {}
        self.clients = set()

    async def lookup(self, headers):
        response = await self.control.post("/policy", headers=headers)
        response.raise_for_status()
        return response.json()

    async def query(self, headers):
        # Cancelling an httpx request while it connects leaks its pool slot for good, and enough leaks
        # block every later lookup. So the caller stops waiting here, but the request itself is left to
        # finish under the client's own timeout.
        async with asyncio.timeout(QUERY_TIMEOUT):
            await self.slots.acquire()
            task = asyncio.create_task(self.lookup(headers))
            self.lookups.add(task)
            task.add_done_callback(self.finished)
            return await asyncio.shield(task)

    def finished(self, task):
        self.lookups.discard(task)
        self.slots.release()
        if not task.cancelled():
            task.exception()  # mark as retrieved: the caller may have given up already

    async def renew_control(self):
        """Last resort against a wedged connection pool: start over with a new client."""
        self.failures = 0
        old, self.control = self.control, self.renew()
        logging.warning("Control client replaced")
        await old.aclose()

    def revoke(self, allowed):
        for task, (tag, route, core) in list(self.sessions.items()):
            if allowed.get(tag) != route or not core.alive():
                task.cancel()

    async def sync(self):
        started = time.monotonic()
        data = await self.query({"If-None-Match": self.revision})
        if data["revision"] != self.revision:
            self.revoke(data["allow"])
            routes = data["routes"]
            if routes and not (self.core and self.core.alive() and routes.keys() <= self.core.passwords.keys()):
                new = Core(routes)
                try:
                    await new.start(routes)
                except BaseException:
                    await new.stop()
                    raise
                old, self.core = self.core, new
                if old and not old.users:
                    await old.stop()
            self.allow = data["allow"]
            self.revision = data["revision"]
        if self.core and not self.core.alive():
            raise RuntimeError("core exited")
        self.deadline = started + LEASE

    async def monitor(self):
        while True:
            try:
                await self.sync()
                self.failures = 0
            except Exception as exc:
                logging.error("Policy unavailable (%s)", type(exc).__name__)
                self.revision = ""
                self.deadline = 0
                self.revoke({})
                if self.core and not self.core.alive():
                    if not self.core.users:
                        await self.core.stop()
                    self.core = None
                self.failures += 1
                if self.renew and self.failures >= RENEW_AFTER:
                    await self.renew_control()
            await asyncio.sleep(POLL)

    async def watchdog(self):
        while True:
            if time.monotonic() >= self.deadline:
                self.revoke({})
            await asyncio.sleep(.2)

    async def connect(self, reader, client):
        task = asyncio.current_task()
        backend = None
        core = None
        if len(self.clients) >= MAX_SESSIONS:
            client.close()
            return
        self.clients.add(task)
        try:
            async with asyncio.timeout(6):
                header = await reader.readexactly(58)
                if not re.fullmatch(rb"[0-9a-f]{56}\r\n", header):
                    return
                tag = hashlib.sha256(header[:56]).hexdigest()
                route = self.allow.get(tag)
                if not route or time.monotonic() >= self.deadline:
                    return
                result = await self.query({"X-Access-Fingerprint": tag})
                if result.get("route") != route or self.allow.get(tag) != route or time.monotonic() >= self.deadline:
                    return
                if not self.core or not self.core.alive():
                    return
                core = self.core
                core.users += 1
                self.sessions[task] = tag, route, core
                upstream, backend = await asyncio.open_connection(LOOPBACK, core.port)
                if self.allow.get(tag) != route or time.monotonic() >= self.deadline or not core.alive():
                    return
                password = core.passwords[route]
                backend.write(hashlib.sha224(password.encode()).hexdigest().encode() + b"\r\n")
                await backend.drain()
            pipes = [asyncio.create_task(relay(reader, backend)), asyncio.create_task(relay(upstream, client))]
            try:
                await asyncio.wait(pipes, return_when=asyncio.FIRST_COMPLETED)
            finally:
                for pipe in pipes:
                    pipe.cancel()
                await asyncio.gather(*pipes, return_exceptions=True)
        except (OSError, TimeoutError, asyncio.IncompleteReadError, httpx.HTTPError, ValueError):
            pass
        finally:
            self.clients.discard(task)
            self.sessions.pop(task, None)
            client.transport.abort()
            if backend:
                backend.transport.abort()
            if core:
                core.users -= 1
                if core is not self.core and not core.users:
                    await core.stop()

    async def close(self):
        tasks = [*self.clients, *self.lookups]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if self.core:
            await self.core.stop()
        await self.control.aclose()


def control_client():
    key = os.environ["SUBHUB_GATEWAY_KEY"]
    if len(key) < 32:
        raise ValueError("Invalid control key")
    uds = os.environ.get("SUBHUB_CONTROL_SOCKET")
    if uds is not None and not os.path.isabs(uds):
        raise ValueError("Expected an absolute control socket path")
    port = int(os.environ.get("SUBHUB_CONTROL_PORT", "8111"))
    return httpx.AsyncClient(base_url=f"http://{LOOPBACK}:{port}", trust_env=False, timeout=QUERY_TIMEOUT,
                             transport=httpx.AsyncHTTPTransport(uds=uds, trust_env=False),
                             headers={"Authorization": "Bearer " + key})


async def serve():
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.minimum_version = ssl.TLSVersion.TLSv1_2
    tls.load_cert_chain(os.environ["SUBHUB_GATEWAY_CERT"], os.environ["SUBHUB_GATEWAY_PRIVATE_KEY"])
    gateway = Gateway(control_client(), control_client)
    try:
        await gateway.sync()
        server = await asyncio.start_server(gateway.connect, os.environ["SUBHUB_GATEWAY_BIND"],
                                            int(os.environ["SUBHUB_GATEWAY_PORT"]), ssl=tls,
                                            ssl_handshake_timeout=6, limit=65536)
        async with server, asyncio.TaskGroup() as group:
            group.create_task(gateway.monitor())
            group.create_task(gateway.watchdog())
            await server.serve_forever()
    finally:
        await gateway.close()


if __name__ == "__main__":
    asyncio.run(serve())
