"""Turn subscription content (Clash YAML, base64 or plain share links) into mihomo proxy dicts."""
import base64
import json
import re
import urllib.parse as up

import yaml

import yamlguard

TRUE = {"1", "true", "yes", "on"}


def b64d(s: str) -> str:
    s = re.sub(r"\s+", "", s).replace("-", "+").replace("_", "/")
    s += "=" * (-len(s) % 4)
    return base64.b64decode(s).decode("utf-8", "replace")


def valid(p) -> bool:
    return (isinstance(p, dict) and p.get("name") and p.get("type")
            and p.get("server") and p.get("port") not in (None, ""))


def parse_content(text) -> list:
    if isinstance(text, bytes):
        text = text.decode("utf-8", "replace")
    text = (text or "").strip().lstrip("﻿")
    if not text:
        return []
    too_large = None
    try:
        # bounded load: a tiny subscription with nested aliases must not expand into gigabytes
        # when the nodes are later serialised
        data = yamlguard.safe_load(text)
        if isinstance(data, dict) and isinstance(data.get("proxies"), list):
            return [dict(p) for p in data["proxies"] if valid(p)]
        if isinstance(data, list) and data and all(isinstance(p, dict) for p in data):
            return [dict(p) for p in data if valid(p)]
    except yaml.YAMLError:
        pass
    except yamlguard.YAMLTooLarge as e:  # a long share-link list can read as a big YAML document
        too_large = e
    out = _parse_links(text)
    if not out and too_large:
        raise too_large
    return out


def _parse_links(text):
    if "://" not in text:
        try:
            text = b64d(text)
        except (ValueError, UnicodeError):
            return []
    out = []
    for line in text.splitlines():
        line = line.strip()
        if "://" not in line:
            continue
        try:
            p = parse_uri(line)
        except Exception:  # one malformed link must not break the whole source
            p = None
        if p and valid(p):
            out.append(p)
    return out


def _params(query):
    return {k: v[-1] for k, v in up.parse_qs(query, keep_blank_values=True).items()}


def _split_hostport(hp):
    hp = hp.strip().rstrip("/")
    if hp.startswith("["):
        host, _, rest = hp[1:].partition("]")
        return host, int(rest.lstrip(":").split("/")[0])
    host, _, port = hp.rpartition(":")
    return host, int(port.split("/")[0])


def _name(frag, typ, server, port):
    n = up.unquote(frag or "").strip()
    return n or f"{typ}-{server}:{port}"


def _insecure(params):
    return any(params.get(k, "").lower() in TRUE for k in ("allowInsecure", "insecure", "allow_insecure", "skip-cert-verify"))


def _alpn(v):
    return [a for a in (v or "").split(",") if a]


def _transport(p, net, host="", path="", service="", header_type=""):
    net = (net or "tcp").lower()
    if net == "ws":
        p["network"] = "ws"
        opts = {"path": path or "/"}
        if host:
            opts["headers"] = {"Host": host}
        p["ws-opts"] = opts
    elif net == "httpupgrade":
        p["network"] = "ws"
        opts = {"path": path or "/", "v2ray-http-upgrade": True}
        if host:
            opts["headers"] = {"Host": host}
        p["ws-opts"] = opts
    elif net == "grpc":
        p["network"] = "grpc"
        p["grpc-opts"] = {"grpc-service-name": service or path or ""}
    elif net in ("h2", "http") and header_type != "http":
        p["network"] = "h2"
        p["h2-opts"] = {"path": path or "/", **({"host": [host]} if host else {})}
    elif net == "xhttp":
        p["network"] = "xhttp"
        p["xhttp-opts"] = {"path": path or "/", **({"host": host} if host else {})}
    elif header_type == "http":
        p["network"] = "http"
        p["http-opts"] = {"path": [path or "/"], **({"headers": {"Host": [host]}} if host else {})}


def p_ss(uri):
    body = uri.split("://", 1)[1]
    body, _, frag = body.partition("#")
    body, _, query = body.partition("?")
    body = body.rstrip("/")
    if "@" in body:
        userinfo, _, hostport = body.rpartition("@")
        userinfo = up.unquote(userinfo)
        if ":" in userinfo:
            method, pw = userinfo.split(":", 1)
        else:
            method, pw = b64d(userinfo).split(":", 1)
    else:
        dec = b64d(body)
        userinfo, _, hostport = dec.rpartition("@")
        method, pw = userinfo.split(":", 1)
    server, port = _split_hostport(hostport)
    p = {"name": _name(frag, "ss", server, port), "type": "ss", "server": server, "port": port,
         "cipher": method, "password": pw, "udp": True}
    plugin = _params(query).get("plugin")
    if plugin:
        parts = up.unquote(plugin).split(";")
        opts = dict(kv.split("=", 1) if "=" in kv else (kv, "true") for kv in parts[1:] if kv)
        if parts[0] in ("obfs-local", "simple-obfs"):
            p["plugin"] = "obfs"
            p["plugin-opts"] = {"mode": opts.get("obfs", "http"), "host": opts.get("obfs-host", "")}
        elif parts[0] == "v2ray-plugin":
            p["plugin"] = "v2ray-plugin"
            p["plugin-opts"] = {"mode": opts.get("mode", "websocket"), "tls": "tls" in opts,
                                "host": opts.get("host", ""), "path": opts.get("path", "/")}
        elif parts[0] == "shadow-tls":
            p["plugin"] = "shadow-tls"
            p["plugin-opts"] = {"host": opts.get("host", ""), "password": opts.get("password", ""),
                                "version": int(opts.get("version", "3"))}
    return p


def p_vmess(uri):
    j = json.loads(b64d(uri.split("://", 1)[1]))
    server, port = j["add"], int(j["port"])
    p = {"name": (j.get("ps") or "").strip() or f"vmess-{server}:{port}", "type": "vmess",
         "server": server, "port": port, "uuid": j["id"], "alterId": int(j.get("aid") or 0),
         "cipher": j.get("scy") or "auto", "udp": True}
    if str(j.get("tls", "")).lower() in ("tls", "true"):
        p["tls"] = True
        sni = j.get("sni") or j.get("host")
        if sni:
            p["servername"] = sni
        if j.get("alpn"):
            p["alpn"] = _alpn(j["alpn"])
        if j.get("fp"):
            p["client-fingerprint"] = j["fp"]
        if str(j.get("allowInsecure", "")).lower() in TRUE:
            p["skip-cert-verify"] = True
    _transport(p, j.get("net"), j.get("host", ""), j.get("path", ""), j.get("path", ""), j.get("type", ""))
    return p


def _url(uri):
    u = up.urlsplit(uri)
    return u, _params(u.query)


def p_vless(uri):
    u, a = _url(uri)
    p = {"name": _name(u.fragment, "vless", u.hostname, u.port), "type": "vless", "server": u.hostname,
         "port": u.port, "uuid": up.unquote(u.username or ""), "udp": True}
    if a.get("flow"):
        p["flow"] = a["flow"]
    if a.get("encryption") not in (None, "", "none"):
        p["encryption"] = a["encryption"]
    sec = a.get("security", "none")
    if sec in ("tls", "reality", "xtls"):
        p["tls"] = True
        if a.get("sni") or a.get("peer"):
            p["servername"] = a.get("sni") or a.get("peer")
        if a.get("fp"):
            p["client-fingerprint"] = a["fp"]
        if a.get("alpn"):
            p["alpn"] = _alpn(a["alpn"])
        if _insecure(a):
            p["skip-cert-verify"] = True
    if sec == "reality":
        p["reality-opts"] = {"public-key": a.get("pbk", ""), "short-id": a.get("sid", "")}
        p.setdefault("client-fingerprint", "chrome")
    _transport(p, a.get("type"), a.get("host", ""), a.get("path", ""), a.get("serviceName", ""), a.get("headerType", ""))
    return p


def p_trojan(uri):
    u, a = _url(uri)
    p = {"name": _name(u.fragment, "trojan", u.hostname, u.port), "type": "trojan", "server": u.hostname,
         "port": u.port, "password": up.unquote(u.username or ""), "udp": True}
    if a.get("sni") or a.get("peer"):
        p["sni"] = a.get("sni") or a.get("peer")
    if a.get("fp"):
        p["client-fingerprint"] = a["fp"]
    if a.get("alpn"):
        p["alpn"] = _alpn(a["alpn"])
    if _insecure(a):
        p["skip-cert-verify"] = True
    if a.get("security") == "reality":
        p["reality-opts"] = {"public-key": a.get("pbk", ""), "short-id": a.get("sid", "")}
    _transport(p, a.get("type"), a.get("host", ""), a.get("path", ""), a.get("serviceName", ""), a.get("headerType", ""))
    return p


def _userpass(u):
    user = up.unquote(u.username or "")
    return user + (":" + up.unquote(u.password) if u.password else "")


def p_hy2(uri):
    # port may be a range like 443,5000-6000 which urlsplit cannot parse
    body = uri.split("://", 1)[1]
    body, _, frag = body.partition("#")
    body, _, query = body.partition("?")
    auth, _, hostport = body.rpartition("@")
    hostport = hostport.rstrip("/")
    a = _params(query)
    if hostport.startswith("["):
        server, _, rest = hostport[1:].partition("]")
        portspec = rest.lstrip(":")
    else:
        server, _, portspec = hostport.rpartition(":")
    first = re.split(r"[,-]", portspec)[0]
    port = int(first)
    p = {"name": _name(frag, "hysteria2", server, port), "type": "hysteria2", "server": server, "port": port,
         "password": up.unquote(auth), "udp": True}
    if portspec != first:
        p["ports"] = portspec
    if a.get("mport"):
        p["ports"] = a["mport"]
    if a.get("sni"):
        p["sni"] = a["sni"]
    if a.get("obfs"):
        p["obfs"] = a["obfs"]
        p["obfs-password"] = a.get("obfs-password", "")
    if a.get("alpn"):
        p["alpn"] = _alpn(a["alpn"])
    if _insecure(a):
        p["skip-cert-verify"] = True
    return p


def p_hysteria(uri):
    u, a = _url(uri)
    p = {"name": _name(u.fragment, "hysteria", u.hostname, u.port), "type": "hysteria", "server": u.hostname,
         "port": u.port, "auth-str": a.get("auth", ""), "up": a.get("upmbps", "50"),
         "down": a.get("downmbps", "100"), "udp": True}
    if a.get("protocol"):
        p["protocol"] = a["protocol"]
    if a.get("peer") or a.get("sni"):
        p["sni"] = a.get("peer") or a.get("sni")
    if a.get("alpn"):
        p["alpn"] = _alpn(a["alpn"])
    if a.get("obfsParam") or a.get("obfs"):
        p["obfs"] = a.get("obfsParam") or a.get("obfs")
    if _insecure(a):
        p["skip-cert-verify"] = True
    return p


def p_tuic(uri):
    u, a = _url(uri)
    p = {"name": _name(u.fragment, "tuic", u.hostname, u.port), "type": "tuic", "server": u.hostname,
         "port": u.port, "uuid": up.unquote(u.username or ""), "password": up.unquote(u.password or ""),
         "udp": True}
    if a.get("congestion_control"):
        p["congestion-controller"] = a["congestion_control"]
    if a.get("udp_relay_mode"):
        p["udp-relay-mode"] = a["udp_relay_mode"]
    if a.get("alpn"):
        p["alpn"] = _alpn(a["alpn"])
    if a.get("sni"):
        p["sni"] = a["sni"]
    if _insecure(a):
        p["skip-cert-verify"] = True
    return p


def p_anytls(uri):
    u, a = _url(uri)
    p = {"name": _name(u.fragment, "anytls", u.hostname, u.port), "type": "anytls", "server": u.hostname,
         "port": u.port, "password": _userpass(u), "udp": True}
    if a.get("sni"):
        p["sni"] = a["sni"]
    if a.get("fp"):
        p["client-fingerprint"] = a["fp"]
    if a.get("alpn"):
        p["alpn"] = _alpn(a["alpn"])
    if _insecure(a):
        p["skip-cert-verify"] = True
    return p


def p_socks(uri):
    u, a = _url(uri)
    p = {"name": _name(u.fragment, "socks5", u.hostname, u.port), "type": "socks5", "server": u.hostname,
         "port": u.port, "udp": True}
    user, pw = up.unquote(u.username or ""), up.unquote(u.password or "")
    if user and not pw and ":" not in user:
        try:
            user, pw = b64d(user).split(":", 1)
        except (ValueError, UnicodeError):
            pass
    if user:
        p["username"], p["password"] = user, pw
    return p


PARSERS = {
    "ss": p_ss, "vmess": p_vmess, "vless": p_vless, "trojan": p_trojan,
    "hysteria2": p_hy2, "hy2": p_hy2, "hysteria": p_hysteria, "tuic": p_tuic,
    "anytls": p_anytls, "socks": p_socks, "socks5": p_socks,
}


def parse_uri(uri):
    scheme = uri.split("://", 1)[0].lower()
    fn = PARSERS.get(scheme)
    return fn(uri) if fn else None
