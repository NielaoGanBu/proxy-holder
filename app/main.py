"""SubHub: aggregate proxy subscriptions, monitor nodes, serve per-user rule overrides."""
import asyncio
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import time
from contextlib import asynccontextmanager
from urllib.parse import quote

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

import db
import engine
import mailer
import node_access
import subgen

HERE = os.path.dirname(os.path.abspath(__file__))
db.init()


# ---------- passwords ----------

def hash_pw(pw: str) -> str:
    salt = secrets.token_bytes(16)
    h = hashlib.scrypt(pw.encode(), salt=salt, n=2 ** 14, r=8, p=1)
    return f"scrypt${salt.hex()}${h.hex()}"


def check_pw(pw: str, stored: str) -> bool:
    try:
        _, salt, h = stored.split("$")
        got = hashlib.scrypt(pw.encode(), salt=bytes.fromhex(salt), n=2 ** 14, r=8, p=1)
        return hmac.compare_digest(got.hex(), h)
    except (ValueError, TypeError):
        return False


def validate_new_password(pw):
    if not isinstance(pw, str) or len(pw) < 8:
        raise HTTPException(400, "密码至少 8 位")


USERNAME_RE = re.compile(r"^[A-Za-z0-9_.\-一-龥]{2,32}$")


# ---------- app ----------

@asynccontextmanager
async def lifespan(app):
    task = None if os.environ.get("SUBHUB_NO_LOOP") else asyncio.create_task(engine.loop())
    yield
    if task:
        task.cancel()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(SessionMiddleware, secret_key=db.get_setting("secret_key"), session_cookie="subhub",
                   max_age=14 * 24 * 3600, same_site="strict", https_only=True)
app.mount("/static", StaticFiles(directory=os.path.join(HERE, "static")), name="static")


@app.middleware("http")
async def security_headers(request: Request, call_next):
    resp = await call_next(request)
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "no-referrer"
    return resp


def current_user(request: Request):
    uid = request.session.get("uid")
    u = db.one("select * from users where id=?", (uid,)) if uid else None
    if not u or not u["enabled"] or request.session.get("pwv") != u["pw_hash"][-16:]:
        raise HTTPException(401, "请先登录")
    return u


def admin_user(u=Depends(current_user)):
    if not u["is_admin"]:
        raise HTTPException(403, "需要管理员权限")
    return u


def public_user(u):
    return {k: u[k] for k in ("id", "username", "email", "is_admin", "enabled", "created_at", "last_sub_at")}


def base_url(request: Request):
    return f"https://{request.headers.get('host', 'localhost')}"


@app.get("/")
async def home():
    return FileResponse(os.path.join(HERE, "static", "home.html"), headers={"Cache-Control": "no-cache"})


@app.get("/app")
async def index():
    return FileResponse(os.path.join(HERE, "static", "index.html"), headers={"Cache-Control": "no-cache"})


# ---------- auth ----------

_fails: dict = {}
MAX_FAILS, FAIL_WINDOW = 10, 600


def client_ip(request: Request):
    return request.headers.get("x-real-ip") or request.client.host


def check_fail_limit(ip):
    """Per-IP limit on failed guesses, shared by logins and invite codes."""
    recent = [t for t in _fails.get(ip, []) if time.time() - t < FAIL_WINDOW]
    if len(recent) >= MAX_FAILS:
        raise HTTPException(429, "失败次数过多，请 10 分钟后再试")
    return recent


async def record_fail(ip, recent):
    _fails[ip] = recent + [time.time()]
    await asyncio.sleep(0.5)


async def authenticate(request: Request, body: dict):
    """Check username/password with the per-IP failure limit shared by the web and client logins."""
    ip = client_ip(request)
    recent = check_fail_limit(ip)
    u = db.one("select * from users where username=?", (str(body.get("username", "")).strip(),))
    if not u or not u["enabled"] or not check_pw(str(body.get("password", "")), u["pw_hash"]):
        await record_fail(ip, recent)
        raise HTTPException(401, "用户名或密码错误")
    _fails.pop(ip, None)
    return u


@app.post("/api/login")
async def login(request: Request, body: dict):
    u = await authenticate(request, body)
    request.session.clear()
    request.session.update({"uid": u["id"], "pwv": u["pw_hash"][-16:]})
    return public_user(u)


@app.post("/api/logout")
async def logout(request: Request):
    request.session.clear()
    return {"ok": True}


@app.get("/api/me")
async def me(request: Request, u=Depends(current_user)):
    return {**public_user(u), "sub_url": f"{base_url(request)}/s/{u['token']}"}


@app.post("/api/me/password")
async def change_password(request: Request, body: dict, u=Depends(current_user)):
    if not check_pw(str(body.get("old", "")), u["pw_hash"]):
        raise HTTPException(400, "原密码不正确")
    validate_new_password(body.get("new"))
    h = hash_pw(body["new"])
    db.x("update users set pw_hash=? where id=?", (h, u["id"]))
    db.x("delete from client_devices where user_id=?", (u["id"],))  # every client signs in again
    request.session["pwv"] = h[-16:]
    return {"ok": True}


@app.post("/api/me/token")
async def reset_my_token(request: Request, u=Depends(current_user)):
    db.x("update users set token=? where id=?", (db.new_token(), u["id"]))
    return await me(request, db.one("select * from users where id=?", (u["id"],)))


# ---------- invite-only registration ----------
# An admin hands out an invite code; the visitor checks the code, then asks for an email code, then picks a
# username and password. Registered accounts are always ordinary users.

INVITE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no 0/O, 1/I/L
INVITE_LEN = 12
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9](?:[A-Za-z0-9\-]*[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9\-]*[A-Za-z0-9])?)+$")
CODE_TTL = 600           # an email code is valid for 10 minutes
CODE_COOLDOWN = 60       # seconds between two codes to the same address
CODE_MAX_ATTEMPTS = 5    # wrong guesses before a code is burnt
HOURLY_PER_EMAIL, HOURLY_PER_IP, HOURLY_PER_INVITE = 5, 10, 20
ADMIN_MAIL_FOOTER = "你收到这封邮件，是因为这个地址填在 Babel Host「系统设置 → 邮件发信」的管理员收件邮箱里。"
_bg_tasks: set = set()


def norm_invite(v):
    return re.sub(r"[\s\-]", "", str(v or "")).upper()[:32]


def fmt_invite(code):
    return "-".join(code[i:i + 4] for i in range(0, len(code), 4))


def norm_email(v):
    email = str(v or "").strip().lower()
    if len(email) > 254 or not EMAIL_RE.match(email):
        raise HTTPException(400, "邮箱格式不正确")
    return email


def invite_state(inv, now=None):
    creator = db.one("select is_admin, enabled from users where id=?", (inv["created_by"],))
    if not creator or not creator["is_admin"] or not creator["enabled"]:
        return "revoked"  # the admin who made it was removed or demoted
    if inv["uses"] >= inv["max_uses"]:
        return "used"
    if inv["expires_at"] and inv["expires_at"] <= (now or time.time()):
        return "expired"
    return "active"


async def usable_invite(request: Request, value):
    ip = client_ip(request)
    recent = check_fail_limit(ip)
    code = norm_invite(value)
    inv = db.one("select * from invites where code=?", (code,)) if code else None
    if not inv:
        await record_fail(ip, recent)
        raise HTTPException(400, "邀请码不存在，请检查后重新输入")
    state = invite_state(inv)
    if state != "active":
        raise HTTPException(400, {"used": "这个邀请码已经用完了", "expired": "这个邀请码已过期"}.get(state, "这个邀请码已失效"))
    return inv


def _code_hash(email, code):
    return hmac.new(db.get_setting("secret_key").encode(), f"{email}:{code}".encode(), hashlib.sha256).hexdigest()


def _spawn(coro):
    t = asyncio.create_task(coro)
    _bg_tasks.add(t)
    t.add_done_callback(_bg_tasks.discard)


@app.post("/api/register/invite")
async def register_check_invite(request: Request, body: dict):
    await usable_invite(request, body.get("invite"))
    return {"ok": True}


@app.post("/api/register/send-code")
async def register_send_code(request: Request, body: dict):
    inv = await usable_invite(request, body.get("invite"))
    email = norm_email(body.get("email"))
    if db.one("select id from users where email=?", (email,)):
        raise HTTPException(400, "这个邮箱已经注册过账号，直接登录即可")
    if not mailer.smtp_ready():
        raise HTTPException(503, "站点还没有配置发信邮箱，暂时无法注册，请联系管理员")
    now, ip = int(time.time()), client_ip(request)
    db.x("delete from email_codes where created_at < ?", (now - 86400,))
    last = db.one("select created_at from email_codes where email=? order by id desc limit 1", (email,))
    if last and now - last["created_at"] < CODE_COOLDOWN:
        raise HTTPException(429, f"验证码刚发过，请 {CODE_COOLDOWN - (now - last['created_at'])} 秒后再试")
    hour = now - 3600
    for col, val, limit in (("email", email, HOURLY_PER_EMAIL), ("ip", ip, HOURLY_PER_IP),
                            ("invite_id", inv["id"], HOURLY_PER_INVITE)):
        if db.one(f"select count(*) n from email_codes where {col}=? and created_at>?", (val, hour))["n"] >= limit:
            raise HTTPException(429, "获取验证码太频繁，请 1 小时后再试")
    code = f"{secrets.randbelow(10 ** 6):06d}"
    cid = db.x("insert into email_codes(email,invite_id,code_hash,ip,expires_at,created_at) values(?,?,?,?,?,?)",
               (email, inv["id"], _code_hash(email, code), ip, now + CODE_TTL, now))
    text, html = mailer.render(
        "验证你的邮箱",
        "你正在用邀请码注册 Babel Host 账号。在注册页面输入下面的验证码，完成邮箱验证。",
        preheader=f"验证码 {code}，10 分钟内有效",
        code=code, code_hint="10 分钟内有效，只能使用一次",
        note="如果这不是你本人的操作，忽略这封邮件即可；没有验证码，别人无法用这个邮箱完成注册。",
        footer="你收到这封邮件，是因为有人在 Babel Host 用这个地址申请注册。")
    try:
        await mailer.send(f"[Babel Host] 注册验证码：{code}", text, html, to=[email])
    except Exception as e:
        db.x("delete from email_codes where id=?", (cid,))
        db.log_event("error", f"注册验证码发送失败（{email}）：{type(e).__name__}: {e}")
        raise HTTPException(502, "验证码发送失败，请稍后再试或联系管理员")
    return {"ok": True, "cooldown": CODE_COOLDOWN, "ttl": CODE_TTL}


async def _notify_new_user(u, inv, inviter, base):
    if not mailer.smtp_ready() or not mailer.admin_recipients():
        return
    invite = fmt_invite(inv["code"]) + (f"（{inv['note']}）" if inv["note"] else "")
    text, html = mailer.render(
        "有新用户注册",
        f"{u['username']} 用邀请码注册了 Babel Host 账号，身份是普通用户，使用默认分流规则。",
        facts=[("用户名", u["username"]), ("邮箱", u["email"]), ("邀请码", invite), ("生成人", inviter),
               ("注册时间", time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(u["created_at"])))],
        button=("打开用户管理", f"{base}/app#users"), footer=ADMIN_MAIL_FOOTER)
    try:
        await mailer.send(f"[Babel Host] 新用户注册：{u['username']}", text, html)
    except Exception as e:
        db.log_event("error", f"新用户注册通知发送失败：{type(e).__name__}: {e}")


@app.post("/api/register")
async def register(request: Request, body: dict):
    inv = await usable_invite(request, body.get("invite"))
    email = norm_email(body.get("email"))
    name = str(body.get("username", "")).strip()
    if not USERNAME_RE.match(name):
        raise HTTPException(400, "用户名 2-32 位，只能包含字母、数字、中文、_ . -")
    if db.one("select id from users where username=?", (name,)):
        raise HTTPException(400, "这个用户名已被占用，换一个吧")
    validate_new_password(body.get("password"))
    if db.one("select id from users where email=?", (email,)):
        raise HTTPException(400, "这个邮箱已经注册过账号，直接登录即可")
    now = int(time.time())
    row = db.one("select * from email_codes where email=? and used=0 order by id desc limit 1", (email,))
    if not row or row["invite_id"] != inv["id"] or row["expires_at"] <= now:
        raise HTTPException(400, "验证码已失效，请重新获取")
    if row["attempts"] >= CODE_MAX_ATTEMPTS:
        raise HTTPException(400, "验证码输错次数过多，请重新获取")
    code = re.sub(r"\s", "", str(body.get("code", "")))
    if not hmac.compare_digest(_code_hash(email, code), row["code_hash"]):
        db.x("update email_codes set attempts=attempts+1 where id=?", (row["id"],))
        left = CODE_MAX_ATTEMPTS - row["attempts"] - 1
        raise HTTPException(400, f"验证码不正确，还可以再试 {left} 次" if left > 0 else "验证码不正确，请重新获取")
    pw_hash = hash_pw(body["password"])
    if not db.xc("update email_codes set used=1 where id=? and used=0", (row["id"],)):
        raise HTTPException(400, "验证码已失效，请重新获取")
    if not db.xc("update invites set uses=uses+1 where id=? and uses<max_uses and (expires_at=0 or expires_at>?)",
                 (inv["id"], now)):
        raise HTTPException(400, "这个邀请码刚刚被用完了")
    try:
        uid = db.x("insert into users(username,pw_hash,is_admin,enabled,token,created_at,email,invited_by,invite_id) "
                   "values(?,?,0,1,?,?,?,?,?)", (name, pw_hash, db.new_token(), now, email, inv["created_by"], inv["id"]))
    except sqlite3.IntegrityError:
        db.x("update invites set uses=uses-1 where id=?", (inv["id"],))
        raise HTTPException(400, "用户名或邮箱刚刚被占用，换一个再试")
    u = db.one("select * from users where id=?", (uid,))
    creator = db.one("select username from users where id=?", (inv["created_by"],))
    inviter = creator["username"] if creator else "?"
    db.log_event("info", f"新用户注册：{name}（{email}），邀请码 {fmt_invite(inv['code'])}，由 {inviter} 生成")
    _spawn(_notify_new_user(u, inv, inviter, base_url(request)))
    request.session.clear()
    request.session.update({"uid": u["id"], "pwv": u["pw_hash"][-16:]})
    return public_user(u)


# ---------- native client (Babel Host app) ----------

MAX_DEVICES = 20  # per user; the least recently seen ones are dropped beyond this


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _clip(v, n):
    return "".join(c for c in str(v or "") if ord(c) >= 32).strip()[:n]


def client_device(request: Request):
    """Bearer-token auth for the client; returns (user, device). Password changes log out every device."""
    auth = request.headers.get("authorization", "")
    scheme, _, token = auth.partition(" ")
    d = None
    if scheme.lower() == "bearer" and token.strip():
        d = db.one("select * from client_devices where token_hash=?", (_token_hash(token.strip()),))
    u = db.one("select * from users where id=?", (d["user_id"],)) if d else None
    if not u or not u["enabled"] or not hmac.compare_digest(d["pwv"], u["pw_hash"][-16:]):
        raise HTTPException(401, "登录已失效")
    return u, d


def client_user(ud=Depends(client_device)):
    return ud[0]


@app.post("/api/client/login")
async def client_login(request: Request, body: dict):
    u = await authenticate(request, body)
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    db.x("insert into client_devices(user_id,token_hash,pwv,name,platform,created_at,last_seen_at) values(?,?,?,?,?,?,?)",
         (u["id"], _token_hash(token), u["pw_hash"][-16:], _clip(body.get("device"), 64) or "未命名设备",
          _clip(body.get("platform"), 32), now, now))
    db.x("delete from client_devices where user_id=? and id not in "
         "(select id from client_devices where user_id=? order by last_seen_at desc, id desc limit ?)",
         (u["id"], u["id"], MAX_DEVICES))
    return {"token": token, "username": u["username"], "is_admin": bool(u["is_admin"])}


@app.get("/api/client/profile")
async def client_profile(request: Request, ud=Depends(client_device)):
    u, d = ud
    db.x("update client_devices set last_seen_at=? where id=?", (int(time.time()), d["id"]))
    return {"username": u["username"], "sub_url": f"{base_url(request)}/s/{u['token']}",
            "update_interval_hours": 12, "node_count": len(engine.nodes_for(u)),
            "notice": db.get_setting("client_notice", "") or ""}


CLIENT_DELAY_MAX_NAMES = 500
CLIENT_DELAY_FRESH = 15
_client_delay = {"revision": None, "results": {}}
_client_delay_lock = asyncio.Lock()


def _granted_names(u, names):
    if u["is_admin"]:
        return names
    # Only granted shared nodes: a private node can have the same name as a forbidden one.
    ok = engine.granted_filter(u["id"])
    mine = {p["name"] for k, sid, p in engine.current_nodes() if ok(k, sid)}
    return [n for n in names if n in mine]


@app.post("/api/client/delay")
async def client_delay(body: dict, ud=Depends(client_device)):
    """Serialize checker work and reuse each node's (possibly failed) measurement independently."""
    names = body.get("names")
    if not isinstance(names, list) or len(names) > CLIENT_DELAY_MAX_NAMES:
        raise HTTPException(400, f"names 必须是不超过 {CLIENT_DELAY_MAX_NAMES} 项的列表")
    names = list(dict.fromkeys(_clip(n, 200) for n in names if isinstance(n, str) and n.strip()))
    async with _client_delay_lock:
        names = _granted_names(ud[0], names)
        revision = engine.checker_revision()
        if not names or revision is None:
            return {"delays": {}}
        timeout = db.get_int("test_timeout", 5000)
        if _client_delay["revision"] != (revision, timeout):
            _client_delay.update(revision=(revision, timeout), results={})
        cache = _client_delay["results"]
        cutoff = time.monotonic() - CLIENT_DELAY_FRESH
        # Ordered by completion time, so pruning need not scan the whole cache.
        while cache and next(iter(cache.values()))[0] < cutoff:
            del cache[next(iter(cache))]
        missing = [n for n in names if n not in cache]
        if missing:
            results = await engine.delay_for_client(missing, timeout)
            if revision != engine.checker_revision():
                return {"delays": {}}
            now = time.monotonic()
            cache.update({n: (now, results.get(n)) for n in missing})
            names = _granted_names(ud[0], names)  # permissions may have changed while awaiting results
        delays = {n: cache[n][1] for n in names if cache[n][1] is not None}
        while len(cache) > CLIENT_DELAY_MAX_NAMES * 4:
            del cache[next(iter(cache))]
        return {"delays": delays}


@app.post("/api/client/logout")
async def client_logout(ud=Depends(client_device)):
    db.x("delete from client_devices where id=?", (ud[1]["id"],))
    return {"ok": True}


def download_dir():
    return os.environ.get("SUBHUB_DOWNLOAD_DIR", "/opt/subhub/downloads")


SAFE_FILE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._\-]{0,127}$")


@app.get("/api/client/version")
async def client_version(request: Request):
    headers = {"Cache-Control": "no-cache"}
    try:
        with open(os.path.join(download_dir(), "manifest.json"), encoding="utf-8") as f:
            m = json.load(f)
        if not isinstance(m, dict):
            raise ValueError("manifest is not an object")
    except (OSError, ValueError):
        return JSONResponse({"version": None, "files": {}}, headers=headers)
    files = m.get("files") if isinstance(m.get("files"), dict) else {}
    m["files"] = {k: f"{base_url(request)}/download/{quote(v)}" for k, v in files.items()
                  if isinstance(k, str) and isinstance(v, str) and SAFE_FILE_RE.match(v)}
    m.setdefault("version", None)
    return JSONResponse(m, headers=headers)


@app.get("/download/{file}")
async def download(file: str):
    root = os.path.realpath(download_dir())
    path = os.path.realpath(os.path.join(root, file))
    if not SAFE_FILE_RE.match(file) or os.path.dirname(path) != root or not os.path.isfile(path):
        raise HTTPException(404, "Not Found")
    return FileResponse(path, filename=file, headers={"Cache-Control": "public, max-age=300"})


@app.get("/api/me/devices")
async def my_devices(u=Depends(current_user)):
    return db.q("select id,name,platform,created_at,last_seen_at from client_devices where user_id=? "
                "order by last_seen_at desc, id desc", (u["id"],))


@app.delete("/api/me/devices/{did}")
async def delete_my_device(did: int, u=Depends(current_user)):
    if not db.one("select id from client_devices where id=? and user_id=?", (did, u["id"])):
        raise HTTPException(404, "设备不存在")
    db.x("delete from client_devices where id=? and user_id=?", (did, u["id"]))
    return {"ok": True}


# ---------- nodes ----------

@app.get("/api/nodes")
async def nodes(u=Depends(current_user)):
    srcs = {s["id"]: s["name"] for s in db.q("select id,name from sources")}
    order = {k: i for i, (k, _, _) in enumerate(engine.current_nodes())}
    rows = sorted(db.q("select * from node_status order by source_id, rowid"),
                  key=lambda r: order.get(r["key"], len(order)))
    if not u["is_admin"]:  # ordinary accounts only see the shared nodes granted to them
        ok = engine.granted_filter(u["id"])
        rows = [r for r in rows if ok(r["key"], r["source_id"])]
    renamed = {r["key"] for r in db.q("select key from node_names")}
    labels = [ck["label"] for ck in engine.CHECKERS]
    out = []
    for r in rows:
        # rows not yet checked since per-checker delays were added: show the old value under the main checker
        per_checker = db.loads(r["latencies"], {}) or {labels[0]: r["latency"]}
        orig = re.sub(r"#\d+$", "", r["key"].split(":", 1)[1]) if ":" in r["key"] else r["name"]
        out.append({"key": r["key"], "name": r["name"], "orig": orig, "renamed": r["key"] in renamed,
                    "type": r["type"],
                    "source": srcs.get(r["source_id"], ""), "source_id": r["source_id"], "status": r["status"], "latency": r["latency"],
                    "latencies": [per_checker.get(lb) for lb in labels],
                    "last_check": r["last_check"], "last_change": r["last_change"],
                    "history": db.loads(r["history"], [])[-30:],
                    **({"server": r["server"]} if u["is_admin"] else {})})
    own = db.one("select count(*) n from sources where owner_id=? and enabled=1", (u["id"],))["n"]
    return {"nodes": out, "own_sources": own,
            "last_round": engine.state["last_round"], "running": engine.state["running"],
            "interval": db.get_int("check_interval", 300), "mihomo_error": engine.state["mihomo_error"],
            "checker": engine.state["checker"], "checkers": labels}


@app.post("/api/check")
async def check_now(u=Depends(admin_user)):
    engine.wake()
    return {"ok": True}


@app.post("/api/nodes/order")
async def order_nodes(body: dict, u=Depends(admin_user)):
    keys = body.get("keys")
    if not isinstance(keys, list) or len(keys) > 5000 or not all(isinstance(k, str) for k in keys):
        raise HTTPException(400, "顺序数据无效")
    rows = [(k, i) for i, k in enumerate(dict.fromkeys(keys))]
    db.batch(("delete from node_order", [()]),  # an empty list restores the default order
             ("insert into node_order(key,pos) values(?,?)", rows))
    await engine.sync_mihomo()
    return {"ok": True}


@app.post("/api/nodes/rename")
async def rename_node(body: dict, u=Depends(admin_user)):
    key = str(body.get("key", ""))
    if not db.one("select key from node_status where key=?", (key,)):
        raise HTTPException(404, "节点不存在")
    name = str(body.get("name") or "").strip()
    if not name:
        db.x("delete from node_names where key=?", (key,))  # back to the original name
    else:
        if len(name) > 64 or any(ord(c) < 32 for c in name):
            raise HTTPException(400, "名称不超过 64 个字，且不能包含控制字符")
        if name in {subgen.MAIN_GROUP, subgen.AUTO_GROUP, subgen.FALLBACK_GROUP, subgen.TRANSIT_GROUP,
                    subgen.EXIT_GROUP} | subgen.BUILTIN_TARGETS:
            raise HTTPException(400, "不能和代理组或 DIRECT / REJECT 同名")
        taken = db.one("select key from node_status where name=? and key<>?", (name, key))
        if taken:
            raise HTTPException(400, "已有同名节点")
        db.x("insert into node_names(key,name) values(?,?) on conflict(key) do update set name=excluded.name",
             (key, name))
    await engine.sync_mihomo()
    row = db.one("select name from node_status where key=?", (key,))
    return {"ok": True, "name": row["name"] if row else name}


# ---------- overrides & subscription ----------

def _groups_for_help(u):
    nodes = engine.nodes_for(u)
    used = {sid for _, sid, _ in nodes}
    rows = [r for r in db.q("select id, name, chain from sources where enabled=1 order by id") if r["id"] in used]
    transit = [subgen.EXIT_GROUP, subgen.TRANSIT_GROUP] if any(r["chain"] for r in rows) else []
    return [subgen.MAIN_GROUP, subgen.AUTO_GROUP, subgen.FALLBACK_GROUP] + transit + [r["name"] for r in rows]


def default_override_for(u):
    """Rules used by an account that has not saved its own.

    Admins get the admin default (if one is set), everyone else the ordinary default."""
    if u["is_admin"]:
        text = db.get_setting("admin_default_override")
        if text:
            return text
    return db.get_setting("default_override") or subgen.DEFAULT_OVERRIDE


def effective_override(u):
    return u["override"] or default_override_for(u)


def build_for(override_text, u=None, hide_offline=None):
    """The subscription config for account `u`; without `u`, for the whole shared pool (admin tooling)."""
    nodes = node_access.issue(u) if u is not None else engine.current_nodes()
    return _build_from_nodes(override_text, nodes, hide_offline)


def _build_from_nodes(override_text, nodes, hide_offline=None):
    ov = subgen.parse_override(override_text)
    if hide_offline is None:
        hide_offline = db.get_setting("hide_offline") == "1"
    if hide_offline:
        down = {r["key"] for r in db.q("select key from node_status where status='down'")}
        kept = [n for n in nodes if n[0] not in down]
        nodes = kept or nodes
    used = {sid for _, sid, _ in nodes}
    names = {key: p["name"] for key, _, p in nodes}
    sources = {}
    for s in db.q("select id,name,chain,exclusive,via from sources where enabled=1 order by id"):
        if s["id"] not in used:
            continue
        # first hops are stored by node key (survives renames); nodes that are gone, hidden or not this user's are skipped
        via = [names[k] for k in db.loads(s["via"], []) if isinstance(k, str) and k in names]
        sources[s["id"]] = {"name": s["name"], "chain": s["chain"], "exclusive": s["exclusive"], "via": via}
    cfg = subgen.base_config([(sid, p) for _, sid, p in nodes], sources)
    cfg = subgen.apply_override(cfg, ov)
    return cfg


@app.get("/api/me/override")
async def get_override(u=Depends(current_user)):
    return {"override": effective_override(u), "groups": _groups_for_help(u), "is_default": not u["override"],
            "admin_default": bool(u["is_admin"] and db.get_setting("admin_default_override"))}


@app.get("/api/override/default")
async def default_override(u=Depends(current_user)):
    return {"override": default_override_for(u)}


@app.post("/api/me/override/check")
async def check_override(body: dict, u=Depends(current_user)):
    text = str(body.get("override", ""))
    if len(text) > 200_000:
        return {"ok": False, "error": "内容过长", "warnings": []}
    try:
        cfg = build_for(text, u)
    except subgen.OverrideError as e:
        return {"ok": False, "error": str(e), "warnings": []}
    return {"ok": True, "warnings": subgen.validate(cfg), "preview": subgen.dump(cfg)}


@app.put("/api/me/override")
async def save_override(body: dict, u=Depends(current_user)):
    text = str(body.get("override", ""))
    if len(text) > 200_000:
        raise HTTPException(400, "内容过长")
    try:
        cfg = build_for(text, u)
    except subgen.OverrideError as e:
        raise HTTPException(400, str(e))
    db.x("update users set override=? where id=?", (text, u["id"]))
    return {"ok": True, "warnings": subgen.validate(cfg)}


@app.get("/s/{token}")
async def subscription(token: str):
    u = db.one("select * from users where token=?", (token,))
    if not u or not u["enabled"]:
        raise HTTPException(404, "Not Found")
    # Count the account's full snapshot, before offline filtering or overrides alter the output.
    try:
        nodes = node_access.issue(u)
    except subgen.OverrideError as e:
        raise HTTPException(409, str(e))
    try:
        cfg = _build_from_nodes(effective_override(u), nodes)
    except subgen.OverrideError:
        cfg = _build_from_nodes(subgen.DEFAULT_OVERRIDE, nodes)
    db.x("update users set last_sub_at=? where id=?", (int(time.time()), u["id"]))
    return PlainTextResponse(subgen.dump(cfg), media_type="text/yaml; charset=utf-8", headers={
        "Content-Disposition": "attachment; filename*=UTF-8''Babel%20Host",
        "Profile-Title": "Babel Host",
        "Profile-Update-Interval": "12",
        "Cache-Control": "no-store",
        "X-Node-Count": str(len(nodes)),
    })


# ---------- sources ----------

USER_MAX_SOURCES = 10


MAX_VIA = 10

def _source_out(s):
    if s is None:  # deleted while a refresh was awaiting I/O
        raise HTTPException(404, "不存在")
    return {"id": s["id"], "name": s["name"], "kind": s["kind"], "url": s["url"], "content": s["content"],
            "exclude": s["exclude"], "enabled": s["enabled"], "chain": s["chain"], "exclusive": s["exclusive"],
            "admin_only": s["admin_only"], "via": db.loads(s["via"], []), "count": len(db.loads(s["proxies"], [])),
            "last_fetch": s["last_fetch"], "last_error": s["last_error"]}


def _source_fields(body, partial=False, flags=("enabled", "chain", "exclusive", "admin_only")):
    f = {}
    if "name" in body or not partial:
        name = str(body.get("name", "")).strip()
        if not name or len(name) > 40 or any(ord(c) < 32 for c in name):
            raise HTTPException(400, "名称不能为空，不超过 40 个字，且不能包含控制字符")
        f["name"] = name
    if "kind" in body or not partial:
        if body.get("kind") not in ("sub", "links"):
            raise HTTPException(400, "类型无效")
        f["kind"] = body["kind"]
    for k in ("url", "content", "exclude"):
        if k in body:
            f[k] = str(body[k] or "").strip()
    if len(f.get("url", "")) > 2000 or len(f.get("content", "")) > 200_000:
        raise HTTPException(400, "内容过长")
    if "exclude" in f and f["exclude"]:
        try:
            re.compile(f["exclude"])
        except re.error as e:
            raise HTTPException(400, f"排除规则不是合法的正则表达式：{e}")
    for k in flags:
        if k in body:
            f[k] = 1 if body[k] else 0
    if "via" in body and "chain" in flags:
        via = body["via"] or []
        if not isinstance(via, list) or len(via) > MAX_VIA or not all(isinstance(k, str) and 0 < len(k) <= 300 for k in via):
            raise HTTPException(400, f"第一跳最多选 {MAX_VIA} 个节点")
        f["via"] = json.dumps(list(dict.fromkeys(via)), ensure_ascii=False)
    if f.get("kind") == "sub" and not re.match(r"^https?://", f.get("url", "")):
        raise HTTPException(400, "订阅链接必须以 http:// 或 https:// 开头")
    return f


def _shared_source(sid):
    src = db.one("select * from sources where id=? and owner_id=0", (sid,))
    if not src:
        raise HTTPException(404, "不存在")
    return src


@app.get("/api/sources")
async def list_sources(u=Depends(admin_user)):
    return [_source_out(s) for s in db.q("select * from sources where owner_id=0 order by id")]


@app.post("/api/sources")
async def add_source(body: dict, u=Depends(admin_user)):
    f = _source_fields(body)
    sid = db.x("insert into sources(name,kind,url,content,exclude,enabled,chain,exclusive,admin_only,created_at) "
               "values(?,?,?,?,?,?,?,?,?,?)",
               (f["name"], f["kind"], f.get("url", ""), f.get("content", ""), f.get("exclude", ""),
                f.get("enabled", 1), f.get("chain", 0), f.get("exclusive", 0), f.get("admin_only", 0),
                int(time.time())))
    src = db.one("select * from sources where id=?", (sid,))
    count, err = await engine.fetch_source(src)
    await engine.sync_mihomo()
    engine.wake()
    return {**_source_out(db.one("select * from sources where id=?", (sid,))), "fetch_error": err}


@app.put("/api/sources/{sid}")
async def edit_source(sid: int, body: dict, u=Depends(admin_user)):
    source = _shared_source(sid)
    f = _source_fields(body, partial=True)
    if f.get("chain", source["chain"]) and not f.get("admin_only", source["admin_only"]):
        cfg = node_access.settings()
        if cfg and db.one("""select 1 from node_grants g join users u on u.id=g.user_id
                             where g.source_id=? and u.is_admin=0 and (? is null or u.id=?) limit 1""",
                          (sid, cfg["pilot"], cfg["pilot"])):
            raise HTTPException(400, "请先移除网关账号对此来源的分配，再启用手动前置中转")
    if f:
        db.x(f"update sources set {', '.join(k + '=?' for k in f)} where id=?", (*f.values(), sid))
    if f.get("admin_only"):  # grants of an admin-only source are ignored anyway; drop them so none come back
        db.x("delete from node_grants where source_id=?", (sid,))
    src = db.one("select * from sources where id=?", (sid,))
    if src["enabled"] and any(k in f for k in ("url", "content", "kind", "enabled")):
        await engine.fetch_source(src)
    await engine.sync_mihomo()
    engine.wake()
    return _source_out(db.one("select * from sources where id=?", (sid,)))


@app.post("/api/sources/{sid}/refresh")
async def refresh_source(sid: int, u=Depends(admin_user)):
    src = _shared_source(sid)
    count, err = await engine.fetch_source(src)
    await engine.sync_mihomo()
    engine.wake()
    return {**_source_out(db.one("select * from sources where id=?", (sid,))), "fetch_error": err}


@app.delete("/api/sources/{sid}")
async def delete_source(sid: int, u=Depends(admin_user)):
    _shared_source(sid)
    db.x("delete from sources where id=?", (sid,))
    db.x("delete from node_grants where source_id=?", (sid,))
    await engine.sync_mihomo()
    return {"ok": True}


# ---------- a user's own sources ----------
# Only in that user's subscription. The checkers never test them, so nothing a user adds is dialled
# from the servers; subscription URLs are fetched with engine.fetch_user_url (public addresses only).

USER_FLAGS = ("enabled", "exclusive")


def _own_source_out(s):
    return {k: v for k, v in _source_out(s).items() if k not in ("chain", "admin_only")}


def _own_source(sid, u):
    src = db.one("select * from sources where id=? and owner_id=?", (sid, u["id"]))
    if not src:
        raise HTTPException(404, "不存在")
    return src


@app.get("/api/me/sources")
async def my_sources(u=Depends(current_user)):
    return [_own_source_out(s) for s in db.q("select * from sources where owner_id=? order by id", (u["id"],))]


@app.post("/api/me/sources")
async def add_my_source(body: dict, u=Depends(current_user)):
    if u["is_admin"]:
        raise HTTPException(400, "管理员请在「节点来源」里添加")
    if db.one("select count(*) n from sources where owner_id=?", (u["id"],))["n"] >= USER_MAX_SOURCES:
        raise HTTPException(400, f"最多添加 {USER_MAX_SOURCES} 个来源")
    f = _source_fields(body, flags=USER_FLAGS)
    sid = db.x("insert into sources(name,kind,url,content,exclude,enabled,exclusive,owner_id,created_at) "
               "values(?,?,?,?,?,?,?,?,?)",
               (f["name"], f["kind"], f.get("url", ""), f.get("content", ""), f.get("exclude", ""),
                f.get("enabled", 1), f.get("exclusive", 0), u["id"], int(time.time())))
    count, err = await engine.fetch_source(db.one("select * from sources where id=?", (sid,)))
    return {**_own_source_out(db.one("select * from sources where id=?", (sid,))), "fetch_error": err}


@app.put("/api/me/sources/{sid}")
async def edit_my_source(sid: int, body: dict, u=Depends(current_user)):
    _own_source(sid, u)
    f = _source_fields(body, partial=True, flags=USER_FLAGS)
    if f:
        db.x(f"update sources set {', '.join(k + '=?' for k in f)} where id=?", (*f.values(), sid))
    src = db.one("select * from sources where id=?", (sid,))
    err = ""
    if src["enabled"] and any(k in f for k in ("url", "content", "kind", "enabled")):
        _, err = await engine.fetch_source(src)
    return {**_own_source_out(db.one("select * from sources where id=?", (sid,))), "fetch_error": err}


@app.post("/api/me/sources/{sid}/refresh")
async def refresh_my_source(sid: int, u=Depends(current_user)):
    count, err = await engine.fetch_source(_own_source(sid, u))
    return {**_own_source_out(db.one("select * from sources where id=?", (sid,))), "fetch_error": err}


@app.delete("/api/me/sources/{sid}")
async def delete_my_source(sid: int, u=Depends(current_user)):
    _own_source(sid, u)
    db.x("delete from sources where id=?", (sid,))
    return {"ok": True}


# ---------- admin: node grants ----------

def _grant_target(uid):
    t = db.one("select * from users where id=?", (uid,))
    if not t:
        raise HTTPException(404, "用户不存在")
    return t


@app.get("/api/users/{uid}/grants")
async def get_grants(uid: int, u=Depends(admin_user)):
    t = _grant_target(uid)
    grants = db.q("select source_id, node_key from node_grants where user_id=?", (uid,))
    whole = {g["source_id"] for g in grants if not g["node_key"]}
    single = {g["node_key"] for g in grants if g["node_key"]}
    by_src = {}
    for k, sid, p in engine.current_nodes():
        by_src.setdefault(sid, []).append({"key": k, "name": p["name"], "granted": k in single})
    out = [{"id": s["id"], "name": s["name"], "enabled": s["enabled"], "admin_only": bool(s["admin_only"]),
            "chain": bool(s["chain"]),
            "whole": s["id"] in whole and not s["admin_only"],
            "nodes": [] if s["admin_only"] else by_src.get(s["id"], [])}
           for s in db.q("select * from sources where owner_id=0 order by id")]
    return {"user": t["username"], "is_admin": bool(t["is_admin"]), "sources": out,
            "gateway": bool(node_access.enabled(t))}


@app.put("/api/users/{uid}/grants")
async def set_grants(uid: int, body: dict, u=Depends(admin_user)):
    target = _grant_target(uid)
    sids, keys = body.get("sources", []), body.get("nodes", [])
    if not (isinstance(sids, list) and isinstance(keys, list) and len(sids) <= 1000 and len(keys) <= 5000
            and all(isinstance(x, int) for x in sids) and all(isinstance(x, str) for x in keys)):
        raise HTTPException(400, "数据无效")
    shared = {s["id"]: s for s in db.q("select id, name, admin_only, chain from sources where owner_id=0")}
    node_src = {k: sid for k, sid, _ in engine.current_nodes()}
    rows = []
    for sid in dict.fromkeys(sids):
        if sid not in shared:
            raise HTTPException(400, "来源不存在")
        rows.append((sid, ""))
    for k in dict.fromkeys(keys):
        if k not in node_src:
            raise HTTPException(400, "节点不存在")
        if node_src[k] not in sids:  # a node of a source granted whole is already covered
            rows.append((node_src[k], k))
    gateway = node_access.enabled(target)
    for sid, _ in rows:
        if shared[sid]["admin_only"]:
            raise HTTPException(400, f"「{shared[sid]['name']}」仅限管理员使用，不能分配给其他用户")
        if gateway and shared[sid]["chain"]:
            raise HTTPException(400, "网关账号不能分配需要手动前置中转的来源")
    db.batch(("delete from node_grants where user_id=?", [(uid,)]),
             ("insert or ignore into node_grants(user_id,source_id,node_key) values(?,?,?)",
              [(uid, sid, k) for sid, k in rows]),
             (node_access.PRUNE, [(uid,)]))
    return {"ok": True, "sources": sum(1 for _, k in rows if not k), "nodes": sum(1 for _, k in rows if k)}


# ---------- admin: users ----------

@app.get("/api/users")
async def list_users(request: Request, u=Depends(admin_user)):
    devices = {r["user_id"]: r["n"] for r in db.q("select user_id, count(*) n from client_devices group by user_id")}
    users = db.q("select * from users order by id")
    names = {x["id"]: x["username"] for x in users}
    own = {r["owner_id"]: r["n"] for r in db.q("select owner_id, count(*) n from sources where owner_id<>0 group by owner_id")}
    blocked = engine.admin_only_sources()
    grants = {}
    for g in db.q("select user_id, source_id, node_key from node_grants"):
        if g["source_id"] not in blocked:
            c = grants.setdefault(g["user_id"], {"sources": 0, "nodes": 0})
            c["nodes" if g["node_key"] else "sources"] += 1
    return [{**public_user(x), "sub_url": f"{base_url(request)}/s/{x['token']}",
             "custom_rules": bool(x["override"]), "devices": devices.get(x["id"], 0),
             "invited_by": names.get(x["invited_by"], "") if x["invited_by"] else "",
             "granted": grants.get(x["id"], {"sources": 0, "nodes": 0}), "own_sources": own.get(x["id"], 0)}
            for x in users]


@app.post("/api/users")
async def add_user(body: dict, u=Depends(admin_user)):
    name = str(body.get("username", "")).strip()
    if not USERNAME_RE.match(name):
        raise HTTPException(400, "用户名 2-32 位，只能包含字母、数字、中文、_ . -")
    if db.one("select id from users where username=?", (name,)):
        raise HTTPException(400, "用户名已存在")
    validate_new_password(body.get("password"))
    db.x("insert into users(username,pw_hash,is_admin,enabled,token,created_at) values(?,?,?,?,?,?)",
         (name, hash_pw(body["password"]), 1 if body.get("is_admin") else 0, 1, db.new_token(), int(time.time())))
    return {"ok": True}


@app.put("/api/users/{uid}")
async def edit_user(uid: int, body: dict, u=Depends(admin_user)):
    t = db.one("select * from users where id=?", (uid,))
    if not t:
        raise HTTPException(404, "不存在")
    if uid == u["id"] and (body.get("enabled") is False or body.get("is_admin") is False):
        raise HTTPException(400, "不能停用自己或取消自己的管理员权限")
    if "enabled" in body:
        db.x("update users set enabled=? where id=?", (1 if body["enabled"] else 0, uid))
    if "is_admin" in body:
        db.x("update users set is_admin=? where id=?", (1 if body["is_admin"] else 0, uid))
    if body.get("password"):
        validate_new_password(body["password"])
        db.x("update users set pw_hash=? where id=?", (hash_pw(body["password"]), uid))
        db.x("delete from client_devices where user_id=?", (uid,))
    if body.get("reset_token"):
        db.x("update users set token=? where id=?", (db.new_token(), uid))
    if body.get("reset_rules"):
        db.x("update users set override='' where id=?", (uid,))
    return {"ok": True}


@app.delete("/api/users/{uid}")
async def delete_user(uid: int, u=Depends(admin_user)):
    if uid == u["id"]:
        raise HTTPException(400, "不能删除自己")
    db.x("delete from users where id=?", (uid,))
    db.x("delete from client_devices where user_id=?", (uid,))
    db.x("delete from node_grants where user_id=?", (uid,))
    db.x("delete from sources where owner_id=?", (uid,))
    return {"ok": True}


# ---------- admin: invites ----------

def _invite_out(inv, now):
    return {"id": inv["id"], "code": fmt_invite(inv["code"]), "note": inv["note"], "max_uses": inv["max_uses"],
            "uses": inv["uses"], "expires_at": inv["expires_at"], "created_at": inv["created_at"],
            "creator": inv.get("creator") or "", "state": invite_state(inv, now),
            "used_by": [r["username"] for r in db.q("select username from users where invite_id=? order by id", (inv["id"],))]}


@app.get("/api/invites")
async def list_invites(u=Depends(admin_user)):
    now = time.time()
    rows = db.q("select i.*, u.username creator from invites i left join users u on u.id=i.created_by "
                "order by i.id desc limit 200")
    return {"invites": [_invite_out(r, now) for r in rows], "smtp_ready": mailer.smtp_ready()}


@app.post("/api/invites")
async def create_invite(body: dict, u=Depends(admin_user)):
    try:
        max_uses, days = int(body.get("max_uses", 1)), int(body.get("days", 7))
    except (TypeError, ValueError):
        raise HTTPException(400, "可注册人数和有效期必须是数字")
    if not 1 <= max_uses <= 100:
        raise HTTPException(400, "可注册人数在 1 到 100 之间")
    if not 0 <= days <= 365:
        raise HTTPException(400, "有效期在 0 到 365 天之间（0 表示不过期）")
    note = _clip(body.get("note"), 40)
    now = int(time.time())
    for _ in range(5):
        code = "".join(secrets.choice(INVITE_ALPHABET) for _ in range(INVITE_LEN))
        try:
            iid = db.x("insert into invites(code,created_by,note,max_uses,expires_at,created_at) values(?,?,?,?,?,?)",
                       (code, u["id"], note, max_uses, now + days * 86400 if days else 0, now))
            break
        except sqlite3.IntegrityError:
            continue
    else:
        raise HTTPException(500, "生成邀请码失败，请重试")
    db.log_event("info", f"{u['username']} 生成了邀请码 {fmt_invite(code)}（{max_uses} 人）")
    return _invite_out({**db.one("select * from invites where id=?", (iid,)), "creator": u["username"]}, now)


@app.delete("/api/invites/{iid}")
async def delete_invite(iid: int, u=Depends(admin_user)):
    if not db.one("select id from invites where id=?", (iid,)):
        raise HTTPException(404, "邀请码不存在")
    db.x("delete from invites where id=?", (iid,))
    return {"ok": True}


# ---------- admin: settings ----------

SETTING_KEYS = {
    "check_interval": int, "fail_threshold": int, "test_timeout": int,
    "source_refresh": int, "notify_recovery": int, "hide_offline": int,
    "smtp_host": str, "smtp_port": int, "smtp_security": str, "smtp_user": str, "smtp_pass": str,
    "smtp_from": str, "alert_to": str, "default_override": str, "admin_default_override": str,
    "client_notice": str,
}


@app.get("/api/settings")
async def get_settings(u=Depends(admin_user)):
    out = {k: db.get_setting(k, "") for k in SETTING_KEYS if k != "smtp_pass"}
    out["has_smtp_pass"] = bool(db.get_setting("smtp_pass"))
    out["default_override"] = out["default_override"] or subgen.DEFAULT_OVERRIDE
    return out


@app.put("/api/settings")
async def put_settings(body: dict, u=Depends(admin_user)):
    for k, v in body.items():
        if k not in SETTING_KEYS:
            continue
        if k == "smtp_pass" and not v:
            continue  # empty means "keep current"
        if SETTING_KEYS[k] is int:
            try:
                v = int(v)
            except (TypeError, ValueError):
                raise HTTPException(400, f"{k} 必须是数字")
        if k == "check_interval" and v < 60:
            raise HTTPException(400, "检测间隔不能小于 60 秒")
        if k == "smtp_security" and v not in ("ssl", "starttls", "none"):
            raise HTTPException(400, "加密方式无效")
        if k == "client_notice":
            v = str(v or "").strip()
            if len(v) > 500:
                raise HTTPException(400, "客户端公告不超过 500 个字")
        if k in ("default_override", "admin_default_override"):
            if len(v) > 200_000:
                raise HTTPException(400, "规则内容过长")
            try:
                subgen.parse_override(v)
            except subgen.OverrideError as e:
                label = "管理员默认规则" if k == "admin_default_override" else "默认规则"
                raise HTTPException(400, f"{label}：{e}")
            if k == "default_override" and v.strip() == subgen.DEFAULT_OVERRIDE.strip():
                v = ""  # an unedited copy would freeze the built-in rules and hide later code updates
        db.set_setting(k, v)
    engine.wake()
    return {"ok": True}


@app.post("/api/settings/test-email")
async def test_email(u=Depends(admin_user)):
    try:
        text, html = mailer.render(
            "发信配置正常",
            "收到这封邮件，说明 SMTP 设置可用：节点离线提醒、新用户注册通知和注册验证码都会通过它发送。",
            facts=[("SMTP 服务器", db.get_setting("smtp_host")), ("发送人", u["username"]),
                   ("发送时间", time.strftime("%Y-%m-%d %H:%M:%S", time.localtime()))],
            footer=ADMIN_MAIL_FOOTER)
        await mailer.send("[Babel Host] 测试邮件", text, html)
    except Exception as e:
        raise HTTPException(400, f"发送失败：{type(e).__name__}: {e}")
    return {"ok": True}


@app.get("/api/events")
async def events(u=Depends(admin_user)):
    return db.q("select * from events order by id desc limit 200")
