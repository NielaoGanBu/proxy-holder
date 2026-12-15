"""Revocable credentials for shared nodes. Never include upstream options in a gateway profile."""
import hashlib
import json
import re
import secrets

import db
import engine
import subgen


def endpoint(host, port, pilot=None):
    parts = host.split(".")
    if len(parts) < 2 or len(host) > 253 or not all(
            re.fullmatch(r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?", p) for p in parts):
        raise ValueError("网关需要独立的 TLS 域名")
    if not 1 <= port <= 65535 or (pilot is not None and not isinstance(pilot, int)):
        raise ValueError("网关配置无效")
    return {"host": host, "port": port, "pilot": pilot}


def settings():
    raw = db.get_setting("node_gateway")
    if raw is None:
        return None
    cfg = json.loads(raw)
    return endpoint(cfg["host"], cfg["port"], cfg["pilot"])


def enabled(user):
    if user["is_admin"]:
        return None
    cfg = settings()
    if cfg and cfg["pilot"] in (None, user["id"]):
        return cfg
    return None


def fingerprint(password):
    wire = hashlib.sha224(password.encode()).hexdigest().encode()
    return hashlib.sha256(wire).hexdigest()


def supported(proxy):
    return proxy.get("type") in subgen.UDP_CAPABLE | {"http"}


def issue(user):
    # Linearize profile issuance with grant changes and CLI rollout, even across processes.
    with db.transaction() as c:
        c.execute("begin immediate")
        fresh = db.one("select * from users where id=? and enabled=1", (user["id"],))
        if not fresh or any(fresh[k] != user[k] for k in ("token", "is_admin", "pw_hash")):
            raise subgen.OverrideError("账号权限已变化，请重新获取配置")
        return _profile(c, fresh, engine.nodes_for(fresh))


def _profile(c, user, nodes):
    cfg = enabled(user)
    if not cfg or not nodes:
        return nodes
    uid = user["id"]
    own = {r["id"] for r in db.q("select id from sources where owner_id=?", (uid,))}
    shared = [(k, sid, p) for k, sid, p in nodes if sid not in own]
    if not shared:
        return nodes
    chained = {r["id"] for r in db.q("select id from sources where chain=1")}
    if any(sid in chained for _, sid, _ in shared):
        raise subgen.OverrideError("网关不支持共享来源的手动前置中转，请联系管理员调整授权")
    if any(not supported(p) for _, _, p in shared):
        raise subgen.OverrideError("存在网关不支持的节点协议，请联系管理员调整授权")
    current = {r["node_key"]: r["password"] for r in c.execute(
        "select node_key,password from node_access where user_id=?", (uid,))}
    missing = []
    for key, sid, _ in shared:
        if key not in current:
            password = secrets.token_urlsafe(32)
            current[key] = password
            missing.append((uid, sid, key, password, fingerprint(password)))
    c.executemany("insert into node_access(user_id,source_id,node_key,password,fingerprint) values(?,?,?,?,?)", missing)
    return [(key, sid, p if sid in own else {
        "name": p["name"], "type": "trojan", "server": cfg["host"], "port": cfg["port"],
        "sni": cfg["host"], "password": current[key], "udp": True,
    }) for key, sid, p in nodes]


# Run in the same transaction as grant replacement. Preserve B's credential if only A was removed.
PRUNE = """delete from node_access where user_id=? and not exists (
    select 1 from node_grants g where g.user_id=node_access.user_id and g.source_id=node_access.source_id
    and (g.node_key='' or g.node_key=node_access.node_key))"""
