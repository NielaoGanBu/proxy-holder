"""Standalone TCP dial probe with endpoint-only input."""

from concurrent.futures import ThreadPoolExecutor
import ipaddress
import json
import socket
import sys
import time

TCP_TYPES = ("anytls", "http", "https", "shadowsocks", "socks5", "ss", "ssr", "trojan", "vless", "vmess")
TCP_TRANSPORTS = ("", "tcp", "ws", "http", "h2", "grpc", "xhttp")
MAX_TARGETS = 128


def _valid_endpoint(host, port):
    return (isinstance(host, str) and 1 <= len(host) <= 253 and not any(c.isspace() for c in host)
            and type(port) is int and 1 <= port <= 65535)


def endpoint(proxy):
    if proxy.get("type") not in TCP_TYPES or proxy.get("network", "") not in TCP_TRANSPORTS:
        return None
    try:
        host = str(proxy.get("server") or "").strip().strip("[]").encode("idna").decode("ascii")
        port = int(proxy.get("port"))
    except (TypeError, ValueError):
        return None
    return (host, port) if _valid_endpoint(host, port) else None


def _public_address(host, port):
    for family, _, _, _, address in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM):
        ip = ipaddress.ip_address(address[0])
        if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
            ip = ip.ipv4_mapped
        if ip.is_global and not ip.is_multicast:
            return family, address
    return None


def measure(target, timeout):
    host, port = target
    try:
        address = _public_address(host, port)
    except socket.gaierror:
        return "dns"
    if address is None:
        return "no_public_ip"

    family, sockaddr = address
    with socket.socket(family, socket.SOCK_STREAM) as conn:
        conn.settimeout(timeout)
        start = time.perf_counter()
        try:
            conn.connect(sockaddr)
        except TimeoutError:
            return "timeout"
        except ConnectionRefusedError:
            return "refused"
        except OSError:
            return "failed"
        return max(1, round((time.perf_counter() - start) * 1000))


def main():
    request = json.loads(sys.stdin.buffer.read(65537))
    targets = request["targets"]
    timeout_ms = request["timeout_ms"]
    if (not isinstance(targets, list) or len(targets) > MAX_TARGETS
            or type(timeout_ms) is not int or not 100 <= timeout_ms <= 10000):
        raise ValueError("Invalid probe batch")
    for host, port in targets:
        if not _valid_endpoint(host, port):
            raise ValueError("Invalid endpoint")
    with ThreadPoolExecutor(max_workers=8) as pool:
        samples = list(pool.map(lambda target: measure(target, timeout_ms / 1000), targets))
    print(json.dumps(samples))


if __name__ == "__main__":
    main()
