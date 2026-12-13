import json
import time

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient  # noqa: E402

import db  # noqa: E402
import main  # noqa: E402
import subgen  # noqa: E402

PW = "correct-horse-1"


@pytest.fixture(autouse=True)
def clean(tmp_path, monkeypatch):
    for t in ("client_devices", "users", "node_status"):
        db.x(f"delete from {t}")
    db.x("delete from settings where key='client_notice'")
    main._fails.clear()
    monkeypatch.setenv("SUBHUB_DOWNLOAD_DIR", str(tmp_path / "downloads"))
    yield


@pytest.fixture
def client():
    with TestClient(main.app, base_url="https://sub.example.com") as c:
        yield c


def add_user(name="alice", pw=PW, is_admin=0, enabled=1):
    return db.x("insert into users(username,pw_hash,is_admin,enabled,token,created_at) values(?,?,?,?,?,?)",
                (name, main.hash_pw(pw), is_admin, enabled, db.new_token(), int(time.time())))


def client_login(c, name="alice", pw=PW, device="Pixel 8", platform="android"):
    return c.post("/api/client/login", json={"username": name, "password": pw, "device": device, "platform": platform})


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def web_login(c, name="alice", pw=PW):
    r = c.post("/api/login", json={"username": name, "password": pw})
    assert r.status_code == 200
    return r


# ---------- login ----------

def test_login_ok_stores_only_hash(client):
    add_user(is_admin=1)
    r = client_login(client)
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"token", "username", "is_admin"}
    assert body["username"] == "alice" and body["is_admin"] is True
    rows = db.q("select * from client_devices")
    assert len(rows) == 1
    assert rows[0]["token_hash"] == main._token_hash(body["token"])
    assert body["token"] not in json.dumps(rows)
    assert rows[0]["name"] == "Pixel 8" and rows[0]["platform"] == "android"


def test_login_wrong_password(client, failure_delays):
    add_user()
    r = client_login(client, pw="nope-nope")
    assert r.status_code == 401
    assert r.json()["detail"] == "用户名或密码错误"
    assert not db.q("select * from client_devices")
    assert failure_delays == [0.5]


def test_login_rate_limit_shared_with_web(client, failure_delays):
    add_user()
    for _ in range(5):
        assert client.post("/api/login", json={"username": "alice", "password": "bad"}).status_code == 401
    for _ in range(5):
        assert client_login(client, pw="bad").status_code == 401
    r = client_login(client)  # even the right password is refused now
    assert r.status_code == 429
    assert r.json()["detail"].startswith("失败次数过多")
    assert client.post("/api/login", json={"username": "alice", "password": PW}).status_code == 429
    assert failure_delays == [0.5] * main.MAX_FAILS


def test_disabled_user_cannot_login_and_token_dies(client, failure_delays):
    uid = add_user()
    token = client_login(client).json()["token"]
    db.x("update users set enabled=0 where id=?", (uid,))
    r = client.get("/api/client/profile", headers=bearer(token))
    assert r.status_code == 401 and r.json()["detail"] == "登录已失效"
    assert client_login(client).status_code == 401
    assert failure_delays == [0.5]


# ---------- bearer ----------

@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer"}, {"Authorization": "Bearer nope"},
                                     {"Authorization": "Basic YWxpY2U6eA=="}])
def test_bearer_missing_or_invalid(client, headers):
    add_user()
    client_login(client)
    r = client.get("/api/client/profile", headers=headers)
    assert r.status_code == 401
    assert r.json() == {"detail": "登录已失效"}


def test_password_change_invalidates_devices(client):
    add_user()
    token = client_login(client).json()["token"]
    assert client.get("/api/client/profile", headers=bearer(token)).status_code == 200
    web_login(client)
    r = client.post("/api/me/password", json={"old": PW, "new": "another-pass-2"})
    assert r.status_code == 200
    assert client.get("/api/client/profile", headers=bearer(token)).status_code == 401


def test_password_changed_behind_the_back_invalidates(client):
    uid = add_user()
    token = client_login(client).json()["token"]
    db.x("update users set pw_hash=? where id=?", (main.hash_pw("another-pass-2"), uid))
    assert client.get("/api/client/profile", headers=bearer(token)).status_code == 401


def test_logout_revokes(client):
    add_user()
    token = client_login(client).json()["token"]
    other = client_login(client, device="Mac").json()["token"]
    assert client.post("/api/client/logout", headers=bearer(token)).json() == {"ok": True}
    assert client.get("/api/client/profile", headers=bearer(token)).status_code == 401
    assert client.post("/api/client/logout", headers=bearer(token)).status_code == 401
    assert client.get("/api/client/profile", headers=bearer(other)).status_code == 200


# ---------- profile ----------

def test_profile_fields(client):
    uid = add_user()
    db.x("delete from sources")
    links = "\n".join(f"anytls://pw@203.0.113.{i}:443#n{i}" for i in range(3))
    sid = db.x("insert into sources(name,kind,content,proxies,created_at) values('s','links',?,?,0)",
               (links, json.dumps([{"name": f"n{i}", "type": "anytls", "server": f"203.0.113.{i}", "port": 443}
                                   for i in range(3)])))
    db.x("insert into node_grants(user_id,source_id,node_key) values(?,?,'')", (uid, sid))
    db.set_setting("client_notice", "今晚维护")
    token = client_login(client).json()["token"]
    db.x("update client_devices set last_seen_at=1")
    r = client.get("/api/client/profile", headers=bearer(token))
    assert r.status_code == 200
    u = db.one("select * from users where id=?", (uid,))
    assert r.json() == {"username": "alice", "sub_url": f"https://sub.example.com/s/{u['token']}",
                        "update_interval_hours": 12, "node_count": 3, "notice": "今晚维护"}
    assert db.one("select last_seen_at from client_devices")["last_seen_at"] > 1


def test_profile_notice_defaults_empty(client):
    add_user()
    token = client_login(client).json()["token"]
    assert client.get("/api/client/profile", headers=bearer(token)).json()["notice"] == ""


def test_admin_can_set_notice(client):
    add_user(is_admin=1)
    web_login(client)
    assert client.put("/api/settings", json={"client_notice": "  周末升级  "}).status_code == 200
    assert client.get("/api/settings").json()["client_notice"] == "周末升级"
    assert client.put("/api/settings", json={"client_notice": "x" * 501}).status_code == 400


def test_saving_the_unedited_default_rules_keeps_following_the_code(client):
    add_user(is_admin=1)
    web_login(client)
    shown = client.get("/api/settings").json()["default_override"]
    assert shown == subgen.DEFAULT_OVERRIDE
    assert client.put("/api/settings", json={"default_override": shown + "\n"}).status_code == 200
    assert db.get_setting("default_override") == ""
    assert client.put("/api/settings", json={"default_override": "rules: ['MATCH,DIRECT']"}).status_code == 200
    assert db.get_setting("default_override") == "rules: ['MATCH,DIRECT']"


# ---------- console devices ----------

def test_devices_list_and_delete_scoped_to_owner(client):
    add_user("alice")
    add_user("bob")
    a_token = client_login(client, "alice", device="Alice Mac", platform="macos").json()["token"]
    b_token = client_login(client, "bob", device="Bob Phone").json()["token"]
    b_id = db.one("select id from client_devices where name='Bob Phone'")["id"]

    web_login(client, "alice")
    devs = client.get("/api/me/devices").json()
    assert [d["name"] for d in devs] == ["Alice Mac"]
    assert set(devs[0]) == {"id", "name", "platform", "created_at", "last_seen_at"}

    assert client.delete(f"/api/me/devices/{b_id}").status_code == 404
    assert client.get("/api/client/profile", headers=bearer(b_token)).status_code == 200

    assert client.delete(f"/api/me/devices/{devs[0]['id']}").json() == {"ok": True}
    assert client.get("/api/me/devices").json() == []
    assert client.get("/api/client/profile", headers=bearer(a_token)).status_code == 401


def test_devices_need_web_login(client):
    assert client.get("/api/me/devices").status_code == 401


def test_admin_user_list_shows_device_count(client):
    add_user("root", is_admin=1)
    add_user("bob")
    client_login(client, "bob")
    client_login(client, "bob", device="second")
    web_login(client, "root")
    counts = {u["username"]: u["devices"] for u in client.get("/api/users").json()}
    assert counts == {"root": 0, "bob": 2}


def test_deleting_user_drops_devices(client):
    add_user("root", is_admin=1)
    bob = add_user("bob")
    client_login(client, "bob")
    web_login(client, "root")
    assert client.delete(f"/api/users/{bob}").status_code == 200
    assert not db.q("select * from client_devices")


def test_device_cap(client, monkeypatch):
    monkeypatch.setattr(main, "MAX_DEVICES", 3)
    add_user()
    for i in range(5):
        client_login(client, device=f"d{i}")
    assert len(db.q("select * from client_devices")) == 3


# ---------- version & downloads ----------

def test_version_without_manifest(client):
    r = client.get("/api/client/version")
    assert r.status_code == 200
    assert r.json() == {"version": None, "files": {}}


def test_version_with_manifest(client, tmp_path):
    d = tmp_path / "downloads"
    d.mkdir()
    (d / "manifest.json").write_text(json.dumps({
        "version": "1.0.0", "build": 1, "notes": "首个版本",
        "files": {"android-arm64": "babel-host-1.0.0-android-arm64-v8a.apk",
                  "windows-x64": "babel-host-1.0.0-windows-x64-setup.exe",
                  "evil": "../etc/passwd"},
    }), encoding="utf-8")
    r = client.get("/api/client/version")
    assert r.status_code == 200
    assert r.json() == {
        "version": "1.0.0", "build": 1, "notes": "首个版本",
        "files": {"android-arm64": "https://sub.example.com/download/babel-host-1.0.0-android-arm64-v8a.apk",
                  "windows-x64": "https://sub.example.com/download/babel-host-1.0.0-windows-x64-setup.exe"},
    }


def test_version_with_broken_manifest(client, tmp_path):
    d = tmp_path / "downloads"
    d.mkdir()
    (d / "manifest.json").write_text("{not json", encoding="utf-8")
    assert client.get("/api/client/version").json() == {"version": None, "files": {}}


def test_download_serves_file(client, tmp_path):
    d = tmp_path / "downloads"
    d.mkdir()
    (d / "babel-host-1.0.0.apk").write_bytes(b"APK")
    r = client.get("/download/babel-host-1.0.0.apk")
    assert r.status_code == 200 and r.content == b"APK"
    assert "attachment" in r.headers["content-disposition"]
    assert client.get("/download/missing.apk").status_code == 404


@pytest.mark.parametrize("path", ["/download/..%2Fsecret.txt", "/download/%2E%2E%2Fsecret.txt",
                                  "/download/.secret", "/download/%2E%2E", "/download/sub%2Fx.apk"])
def test_download_traversal_blocked(client, tmp_path, path):
    d = tmp_path / "downloads"
    (d / "sub").mkdir(parents=True)
    (d / "sub" / "x.apk").write_bytes(b"x")
    (d / ".secret").write_text("hidden")
    (tmp_path / "secret.txt").write_text("outside")
    r = client.get(path)
    assert r.status_code == 404
    assert b"outside" not in r.content and b"hidden" not in r.content


def test_download_symlink_out_of_dir_blocked(client, tmp_path):
    d = tmp_path / "downloads"
    d.mkdir()
    (tmp_path / "secret.txt").write_text("outside")
    (d / "link.apk").symlink_to(tmp_path / "secret.txt")
    assert client.get("/download/link.apk").status_code == 404


# ---------- node page ----------

def test_nodes_show_each_checker_in_order(client, monkeypatch):
    import engine
    monkeypatch.setattr(engine, "CHECKERS", [{"api": "http://main", "label": "上海"},
                                             {"api": "http://backup", "label": "北京"}])
    monkeypatch.setattr(main.engine, "current_nodes", lambda: [])
    db.x("insert into node_status(key,source_id,name,type,server,status,latency,latencies) values(?,?,?,?,?,?,?,?)",
         ("k1", 1, "a", "ss", "203.0.113.1:1", "up", 120, json.dumps({"北京": 95, "上海": 120})))
    db.x("insert into node_status(key,source_id,name,type,server,status,latency) values(?,?,?,?,?,?,?)",
         ("k2", 1, "b", "ss", "203.0.113.2:1", "up", 200))  # not re-checked since the upgrade
    add_user(is_admin=1)
    web_login(client)
    body = client.get("/api/nodes").json()
    assert body["checkers"] == ["上海", "北京"]
    by_name = {n["name"]: n["latencies"] for n in body["nodes"]}
    assert by_name == {"a": [120, 95], "b": [200, None]}


# ---------- latency test from the server's checkers ----------

@pytest.fixture
def delay_calls(monkeypatch):
    main._client_delay.update(at=0.0, tested=frozenset(), results={})
    calls = []

    async def fake(names, timeout):
        calls.append(list(names))
        return {n: {"delay": 40 + i, "via": "上海"} for i, n in enumerate(names) if n != "DIRECT"}

    monkeypatch.setattr(main.engine, "delay_for_client", fake)
    return calls


def test_delay_needs_a_device_token(client, delay_calls):
    assert client.post("/api/client/delay", json={"names": ["a"]}).status_code == 401
    assert delay_calls == []


def test_delay_returns_what_the_checkers_measured(client, delay_calls):
    add_user(is_admin=1)
    token = client_login(client).json()["token"]
    r = client.post("/api/client/delay", json={"names": ["HK 01", "DIRECT", "HK 01"]}, headers=bearer(token))
    assert r.status_code == 200
    assert r.json() == {"delays": {"HK 01": {"delay": 40, "via": "上海"}}}
    assert delay_calls == [["HK 01", "DIRECT"]]


def test_delay_rejects_a_bad_name_list(client, delay_calls):
    add_user(is_admin=1)
    token = client_login(client).json()["token"]
    too_many = [f"n{i}" for i in range(main.CLIENT_DELAY_MAX_NAMES + 1)]
    for body in ({"names": "HK 01"}, {"names": too_many}, {}):
        assert client.post("/api/client/delay", json=body, headers=bearer(token)).status_code == 400
    assert delay_calls == []


def test_delay_reuses_a_fresh_result_that_covers_the_names(client, delay_calls):
    add_user(is_admin=1)
    token = client_login(client).json()["token"]
    client.post("/api/client/delay", json={"names": ["a", "b"]}, headers=bearer(token))
    r = client.post("/api/client/delay", json={"names": ["b"]}, headers=bearer(token))
    assert r.json() == {"delays": {"b": {"delay": 41, "via": "上海"}}}
    client.post("/api/client/delay", json={"names": ["c"]}, headers=bearer(token))
    assert delay_calls == [["a", "b"], ["c"]]
