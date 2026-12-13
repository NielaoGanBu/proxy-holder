import re
import time

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient  # noqa: E402

import db  # noqa: E402
import mailer  # noqa: E402
import main  # noqa: E402

PW = "correct-horse-1"


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    for t in ("client_devices", "users", "invites", "email_codes", "events"):
        db.x(f"delete from {t}")
    db.set_setting("smtp_host", "smtp.example.com")
    db.set_setting("alert_to", "admin@example.com")
    main._fails.clear()
    yield
    db.set_setting("smtp_host", "")
    db.set_setting("alert_to", "")


@pytest.fixture
def sent(monkeypatch):
    """Capture mail instead of talking to SMTP: list of (subject, text, html, to)."""
    out = []
    monkeypatch.setattr(mailer, "_send", lambda subject, text, html=None, to=None: out.append((subject, text, html, to)))
    return out


@pytest.fixture
def client():
    with TestClient(main.app, base_url="https://sub.example.com") as c:
        yield c


def add_user(name="boss", is_admin=1, enabled=1):
    return db.x("insert into users(username,pw_hash,is_admin,enabled,token,created_at) values(?,?,?,?,?,?)",
                (name, main.hash_pw(PW), is_admin, enabled, db.new_token(), int(time.time())))


def login(c, name="boss"):
    assert c.post("/api/login", json={"username": name, "password": PW}).status_code == 200


def make_invite(c, **body):
    r = c.post("/api/invites", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def code_from(sent):
    return re.search(r"验证码：(\d{6})", sent[-1][1]).group(1)


def full_register(c, sent, invite, email="new@example.com", username="newbie"):
    assert c.post("/api/register/send-code", json={"invite": invite, "email": email}).status_code == 200
    return c.post("/api/register", json={"invite": invite, "email": email, "code": code_from(sent),
                                         "username": username, "password": PW})


# ---------- invites (admin) ----------

def test_only_admins_manage_invites(client):
    add_user("pleb", is_admin=0)
    login(client, "pleb")
    assert client.post("/api/invites", json={}).status_code == 403
    assert client.get("/api/invites").status_code == 403


def test_any_admin_can_create_and_list(client):
    add_user("boss")
    add_user("boss2")
    login(client, "boss")
    a = make_invite(client, max_uses=3, days=0, note="for friends")
    assert re.fullmatch(r"[A-Z2-9]{4}-[A-Z2-9]{4}-[A-Z2-9]{4}", a["code"])
    assert a["max_uses"] == 3 and a["expires_at"] == 0 and a["state"] == "active" and a["creator"] == "boss"
    client.post("/api/logout")
    login(client, "boss2")
    make_invite(client)
    data = client.get("/api/invites").json()
    assert data["smtp_ready"] is True
    assert [x["creator"] for x in data["invites"]] == ["boss2", "boss"]


def test_invite_validation(client):
    add_user()
    login(client)
    assert client.post("/api/invites", json={"max_uses": 0}).status_code == 400
    assert client.post("/api/invites", json={"max_uses": 101}).status_code == 400
    assert client.post("/api/invites", json={"days": 400}).status_code == 400
    assert client.post("/api/invites", json={"days": "x"}).status_code == 400


# ---------- registration flow ----------

def test_full_registration_creates_ordinary_user(client, sent):
    add_user()
    login(client)
    inv = make_invite(client)
    client.post("/api/logout")
    r = full_register(client, sent, inv["code"].lower().replace("-", " "), email="New@Example.com")
    assert r.status_code == 200, r.text
    assert r.json()["username"] == "newbie" and r.json()["is_admin"] == 0
    u = db.one("select * from users where username='newbie'")
    assert u["is_admin"] == 0 and u["email"] == "new@example.com" and u["invite_id"] == inv["id"]
    # registering signs the new user in
    assert client.get("/api/me").json()["username"] == "newbie"
    # the verification mail went to the registrant only, as HTML with a plain-text part
    subject, text, html, to = sent[0]
    assert to == ["new@example.com"] and "验证码" in subject and "<html" in html
    # admins get a separate "new user" notice through the same SMTP settings
    for _ in range(50):
        if len(sent) > 1:
            break
        time.sleep(0.02)
    assert sent[1][3] is None and "newbie" in sent[1][0]
    inv2 = db.one("select * from invites where id=?", (inv["id"],))
    assert inv2["uses"] == 1


def test_register_ignores_is_admin_flag(client, sent):
    add_user()
    login(client)
    inv = make_invite(client)
    client.post("/api/logout")
    client.post("/api/register/send-code", json={"invite": inv["code"], "email": "x@example.com"})
    r = client.post("/api/register", json={"invite": inv["code"], "email": "x@example.com", "code": code_from(sent),
                                           "username": "sneaky", "password": PW, "is_admin": True})
    assert r.status_code == 200
    assert db.one("select is_admin from users where username='sneaky'")["is_admin"] == 0


def test_code_requires_valid_invite_first(client, sent, failure_delays):
    r = client.post("/api/register/send-code", json={"invite": "", "email": "a@example.com"})
    assert r.status_code == 400
    r = client.post("/api/register/send-code", json={"invite": "AAAA-BBBB-CCCC", "email": "a@example.com"})
    assert r.status_code == 400 and "邀请码" in r.json()["detail"]
    assert sent == [] and db.one("select count(*) n from email_codes")["n"] == 0
    assert failure_delays == [0.5, 0.5]


def test_check_invite_endpoint(client, failure_delays):
    add_user()
    login(client)
    inv = make_invite(client)
    client.post("/api/logout")
    assert client.post("/api/register/invite", json={"invite": inv["code"]}).status_code == 200
    assert failure_delays == []
    assert client.post("/api/register/invite", json={"invite": "ZZZZ-ZZZZ-ZZZZ"}).status_code == 400
    assert failure_delays == [0.5]


def test_bad_invite_guesses_are_rate_limited(client, failure_delays):
    for _ in range(main.MAX_FAILS):
        assert client.post("/api/register/invite", json={"invite": "WRONG"}).status_code == 400
    assert client.post("/api/register/invite", json={"invite": "WRONG"}).status_code == 429
    assert failure_delays == [0.5] * main.MAX_FAILS


def test_used_up_expired_and_orphaned_invites(client, sent):
    boss = add_user()
    login(client)
    inv = make_invite(client, max_uses=1)
    client.post("/api/logout")
    assert full_register(client, sent, inv["code"]).status_code == 200
    client.post("/api/logout")
    r = client.post("/api/register/send-code", json={"invite": inv["code"], "email": "b@example.com"})
    assert r.status_code == 400 and "用完" in r.json()["detail"]

    login(client)
    exp = make_invite(client, days=1)
    db.x("update invites set expires_at=? where id=?", (int(time.time()) - 1, exp["id"]))
    r = client.post("/api/register/invite", json={"invite": exp["code"]})
    assert r.status_code == 400 and "过期" in r.json()["detail"]

    orphan = make_invite(client)
    db.x("update users set is_admin=0 where id=?", (boss,))
    r = client.post("/api/register/invite", json={"invite": orphan["code"]})
    assert r.status_code == 400 and "失效" in r.json()["detail"]


def test_wrong_code_attempts_burn_the_code(client, sent):
    add_user()
    login(client)
    inv = make_invite(client)
    client.post("/api/logout")
    client.post("/api/register/send-code", json={"invite": inv["code"], "email": "c@example.com"})
    good = code_from(sent)
    bad = "000000" if good != "000000" else "111111"
    body = {"invite": inv["code"], "email": "c@example.com", "username": "carol", "password": PW}
    for _ in range(main.CODE_MAX_ATTEMPTS):
        assert client.post("/api/register", json={**body, "code": bad}).status_code == 400
    r = client.post("/api/register", json={**body, "code": good})
    assert r.status_code == 400 and "重新获取" in r.json()["detail"]
    assert not db.one("select id from users where username='carol'")


def test_code_is_bound_to_email_and_invite(client, sent):
    add_user()
    login(client)
    a, b = make_invite(client), make_invite(client)
    client.post("/api/logout")
    client.post("/api/register/send-code", json={"invite": a["code"], "email": "d@example.com"})
    code = code_from(sent)
    base = {"code": code, "username": "dave", "password": PW}
    assert client.post("/api/register", json={**base, "invite": b["code"], "email": "d@example.com"}).status_code == 400
    assert client.post("/api/register", json={**base, "invite": a["code"], "email": "e@example.com"}).status_code == 400
    assert client.post("/api/register", json={**base, "invite": a["code"], "email": "d@example.com"}).status_code == 200


def test_expired_code(client, sent):
    add_user()
    login(client)
    inv = make_invite(client)
    client.post("/api/logout")
    client.post("/api/register/send-code", json={"invite": inv["code"], "email": "f@example.com"})
    db.x("update email_codes set expires_at=?", (int(time.time()) - 1,))
    r = client.post("/api/register", json={"invite": inv["code"], "email": "f@example.com", "code": code_from(sent),
                                           "username": "frank", "password": PW})
    assert r.status_code == 400 and "失效" in r.json()["detail"]


def test_send_code_cooldown_and_duplicates(client, sent):
    add_user()
    login(client)
    inv = make_invite(client, max_uses=5)
    client.post("/api/logout")
    assert client.post("/api/register/send-code", json={"invite": inv["code"], "email": "g@example.com"}).status_code == 200
    r = client.post("/api/register/send-code", json={"invite": inv["code"], "email": "g@example.com"})
    assert r.status_code == 429
    assert client.post("/api/register/send-code", json={"invite": inv["code"], "email": "not-an-email"}).status_code == 400
    db.x("update users set email='taken@example.com' where username='boss'")
    r = client.post("/api/register/send-code", json={"invite": inv["code"], "email": "Taken@example.com"})
    assert r.status_code == 400 and "已经注册" in r.json()["detail"]


def test_duplicate_username_rejected(client, sent):
    add_user()
    login(client)
    inv = make_invite(client)
    client.post("/api/logout")
    r = full_register(client, sent, inv["code"], username="boss")
    assert r.status_code == 400 and "占用" in r.json()["detail"]
    assert db.one("select uses from invites where id=?", (inv["id"],))["uses"] == 0


def test_no_smtp_means_no_registration(client, sent):
    add_user()
    login(client)
    inv = make_invite(client)
    client.post("/api/logout")
    db.set_setting("smtp_host", "")
    r = client.post("/api/register/send-code", json={"invite": inv["code"], "email": "h@example.com"})
    assert r.status_code == 503 and sent == []


def test_smtp_failure_does_not_leave_a_code(client, monkeypatch):
    add_user()
    login(client)
    inv = make_invite(client)
    client.post("/api/logout")

    def boom(*a, **k):
        raise OSError("connection refused")
    monkeypatch.setattr(mailer, "_send", boom)
    r = client.post("/api/register/send-code", json={"invite": inv["code"], "email": "i@example.com"})
    assert r.status_code == 502 and "connection refused" not in r.json()["detail"]
    assert db.one("select count(*) n from email_codes")["n"] == 0


# ---------- mail template ----------

def test_render_escapes_and_builds_both_parts():
    text, html = mailer.render("标题 <b>", "介绍 & 说明", code="123456", facts=[("用户名", "<script>")],
                               sections=[{"title": "离线", "tone": "bad", "items": [("节点<1>", "来源", "离线")]}],
                               button=("打开", "https://sub.example.com/app?a=1&b=2"))
    assert "<script>" not in html and "&lt;script&gt;" in html and "节点&lt;1&gt;" in html
    assert "a=1&amp;b=2" in html and f"cid:{mailer.LOGO_CID}" in html
    assert "验证码：123456" in text and "用户名：<script>" in text and "✗  节点<1>  来源  离线" in text


def test_render_header_colour_follows_tone():
    assert mailer.HEADER["info"][0] in mailer.render("t")[1]
    assert mailer.HEADER["bad"][0] in mailer.render("t", tone="bad")[1]
    assert mailer.HEADER["ok"][0] in mailer.render("t", tone="ok")[1]
    # the code is split into one tile per digit
    assert mailer.render("t", code="482915")[1].count('class="bh-tile"') == 6


def test_logo_is_embedded_inline(monkeypatch):
    msgs = []

    class FakeSMTP:
        def __init__(self, *a, **k): pass
        def login(self, *a): pass
        def send_message(self, m): msgs.append(m)
        def quit(self): pass
    monkeypatch.setattr(mailer.smtplib, "SMTP_SSL", FakeSMTP)
    db.set_setting("smtp_from", "bot@example.com")
    try:
        text, html = mailer.render("测试", "hi")
        mailer._send("subj", text, html, to=["x@example.com"])
    finally:
        db.set_setting("smtp_from", "")
    m = msgs[0]
    assert m["From"] == "Babel Host <bot@example.com>" and m["To"] == "x@example.com"
    parts = {p.get_content_type(): p for p in m.walk()}
    assert {"text/plain", "text/html", "image/png"} <= set(parts)
    assert parts["image/png"]["Content-ID"] == f"<{mailer.LOGO_CID}>"
    assert parts["image/png"].get_content_disposition() == "inline"
