"""Private control service. Bind to a restricted Unix socket or a tunneled loopback port."""
import hashlib
import hmac
import json
import os

from fastapi import FastAPI, HTTPException, Request

import db
import engine
import node_access
import subgen


app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


def policy():
    cfg = node_access.settings()
    allow, routes = {}, {}
    if not cfg:
        return allow, routes
    tickets = db.q("""
        select a.user_id,a.source_id,a.node_key,a.fingerprint from node_access a
        join users u on u.id=a.user_id and u.enabled=1 and u.is_admin=0
        join sources s on s.id=a.source_id and s.owner_id=0 and s.enabled=1 and s.admin_only=0 and s.chain=0
        where exists (select 1 from node_grants g where g.user_id=a.user_id and g.source_id=a.source_id
            and (g.node_key='' or g.node_key=a.node_key))
    """)
    by_node = {}
    for t in tickets:
        if cfg["pilot"] in (None, t["user_id"]):
            by_node.setdefault((t["node_key"], t["source_id"]), []).append(t["fingerprint"])
    for key, sid, p in engine.current_nodes():
        tags = by_node.get((key, sid))
        if not tags or not node_access.supported(p):
            continue
        upstream = {k: v for k, v in p.items() if k not in ("name", "dialer-proxy")}
        if p["type"] in subgen.UDP_CAPABLE:
            upstream.setdefault("udp", True)
        route = hashlib.sha256(json.dumps([key, upstream], sort_keys=True).encode()).hexdigest()
        routes[route] = upstream
        allow.update(dict.fromkeys(tags, route))
    return allow, routes


def current():
    # Other processes commit through SQLite. Do not keep a permission cache across a commit.
    conn = db.conn()
    stamp = (conn, conn.total_changes, conn.execute("pragma data_version").fetchone()[0])
    if getattr(app.state, "stamp", None) != stamp:
        with db.transaction() as c:
            c.execute("begin")
            allow, routes = policy()
        revision = hashlib.sha256(json.dumps([allow, sorted(routes)], sort_keys=True).encode()).hexdigest()
        app.state.snapshot = {"revision": revision, "allow": allow, "routes": routes}
        app.state.stamp = stamp
    return app.state.snapshot


@app.post("/policy")
async def lookup(request: Request):
    secret = os.environ.get("SUBHUB_GATEWAY_KEY", "")
    if len(secret) < 32 or not hmac.compare_digest(request.headers.get("authorization", "").encode(),
                                                   ("Bearer " + secret).encode()):
        raise HTTPException(403)
    snapshot = current()
    tag = request.headers.get("x-access-fingerprint")
    if tag is not None:
        return {"route": snapshot["allow"].get(tag)}
    if request.headers.get("if-none-match") == snapshot["revision"]:
        return {"revision": snapshot["revision"]}
    return snapshot
