import json
import time

import pytest
import yaml

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient  # noqa: E402

import db  # noqa: E402
import main  # noqa: E402

PW = "correct-horse-1"
SHA = "a" * 64


@pytest.fixture(autouse=True)
def clean(tmp_path, monkeypatch):
    for t in ("servers", "server_codes", "users", "node_status", "sources", "node_grants"):
        db.x(f"delete from {t}")
    db.x("delete from settings where key in ('default_override','admin_default_override')")
    main._fails.clear()
    monkeypatch.setenv("SUBHUB_DOWNLOAD_DIR", str(tmp_path / "downloads"))
    yield


@pytest.fixture
def client():
    with TestClient(main.app, base_url="https://sub.example.com") as c:
        yield c


def add_user(name="alice", is_admin=0, enabled=1, override=""):
    return db.x("insert into users(username,pw_hash,is_admin,enabled,token,created_at,override) values(?,?,?,?,?,?,?)",
                (name, main.hash_pw(PW), is_admin, enabled, db.new_token(), int(time.time()), override))


def login(c, name="alice"):
    c.cookies.clear()
    assert c.post("/api/login", json={"username": name, "password": PW}).status_code == 200


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def enroll(c, name="alice", hostname="web-1"):
    login(c, name)
    code = c.post("/api/me/servers/code").json()["code"]
    c.cookies.clear()
    r = c.post("/api/agent/enroll", json={"code": code, "hostname": hostname, "os": "Debian GNU/Linux 12",
                                          "arch": "x86_64", "agent": "0.1.0"})
    assert r.status_code == 200, r.text
    return r.json()["token"]


def write_manifest(tmp_path, data):
    d = tmp_path / "downloads"
    d.mkdir(exist_ok=True)
    (d / "agent-manifest.json").write_text(json.dumps(data))


# ---------- install code & enrollment ----------

def test_code_and_install_command(client):
    add_user()
    login(client)
    r = client.post("/api/me/servers/code")
    assert r.status_code == 200
    body = r.json()
    assert len(body["code"]) == 9 and body["code"][4] == "-"
    assert body["command"] == f"curl -fsSL https://sub.example.com/install.sh | sudo bash -s -- --code {body['code']}"
    assert body["code"] in body["command_wget"]
    row = db.one("select * from server_codes")
    assert body["code"].replace("-", "") not in json.dumps(row)  # only a keyed hash is stored


def test_code_needs_login(client):
    assert client.post("/api/me/servers/code").status_code == 401


def test_enroll_is_one_time(client):
    add_user()
    login(client)
    code = client.post("/api/me/servers/code").json()["code"]
    r = client.post("/api/agent/enroll", json={"code": code.lower(), "hostname": "db-1"})
    assert r.status_code == 200
    body = r.json()
    assert body["name"] == "db-1"
    s = db.one("select * from servers")
    assert s["token_hash"] == main._token_hash(body["token"])
    assert body["token"] not in json.dumps(s)
    again = client.post("/api/agent/enroll", json={"code": code, "hostname": "db-2"})
    assert again.status_code == 400
    assert db.one("select count(*) n from servers")["n"] == 1


def test_enroll_expired_code(client):
    add_user()
    login(client)
    code = client.post("/api/me/servers/code").json()["code"]
    db.x("update server_codes set expires_at=?", (int(time.time()) - 1,))
    r = client.post("/api/agent/enroll", json={"code": code})
    assert r.status_code == 400
    assert "过期" in r.json()["detail"]


def test_enroll_disabled_user(client):
    uid = add_user()
    login(client)
    code = client.post("/api/me/servers/code").json()["code"]
    db.x("update users set enabled=0 where id=?", (uid,))
    assert client.post("/api/agent/enroll", json={"code": code}).status_code == 400


def test_enroll_wrong_codes_rate_limited(client, monkeypatch):
    async def no_sleep(_):
        return None
    monkeypatch.setattr(main.asyncio, "sleep", no_sleep)
    for _ in range(main.MAX_FAILS):
        assert client.post("/api/agent/enroll", json={"code": "AAAA-AAAA"}).status_code == 400
    assert client.post("/api/agent/enroll", json={"code": "AAAA-AAAA"}).status_code == 429


def test_pending_code_limit(client):
    add_user()
    login(client)
    for _ in range(main.MAX_PENDING_CODES):
        assert client.post("/api/me/servers/code").status_code == 200
    assert client.post("/api/me/servers/code").status_code == 429


# ---------- config ----------

def test_config_is_safe_for_a_server(client, tmp_path):
    override = """
mixed-port: 1080
allow-lan: true
bind-address: "*"
external-controller: 0.0.0.0:9090
secret: leaked
tun: {enable: true, stack: system}
listeners: [{name: open, type: socks, port: 1081, listen: 0.0.0.0}]
dns: {enable: true, listen: 0.0.0.0:53}
log-level: debug
"""
    add_user(override=override)
    token = enroll(client)
    write_manifest(tmp_path, {"geo": {"geoip": "geoip.dat", "geosite": "geosite.dat", "mmdb": "country.mmdb",
                                      "asn": "GeoLite2-ASN.mmdb"}, "ui": {"file": "zashboard-v3.30.0.zip"}})
    r = client.get("/api/agent/config?port=17890", headers=bearer(token))
    assert r.status_code == 200
    cfg = yaml.safe_load(r.text)
    assert cfg["mixed-port"] == 17890
    assert cfg["allow-lan"] is False and cfg["bind-address"] == "127.0.0.1"
    for k in ("external-controller", "secret", "tun", "listeners", "port", "socks-port"):
        assert k not in cfg
    assert "listen" not in cfg["dns"] and cfg["dns"]["enable"] is True
    assert cfg["log-level"] == "warning"
    assert cfg["external-ui"] == "ui"
    assert cfg["external-ui-url"] == "https://sub.example.com/download/zashboard-v3.30.0.zip"
    assert cfg["geox-url"]["mmdb"] == "https://sub.example.com/download/country.mmdb"
    assert cfg["geo-auto-update"] is False
    assert r.headers["x-babel-group"] == main.quote(main.subgen.MAIN_GROUP)
    assert db.one("select last_sync_at from servers")["last_sync_at"] > 0
    # the agent appends these two keys: the served YAML must stay a plain block mapping for that to work
    appended = yaml.safe_load(r.text + "\nexternal-controller: 127.0.0.1:9090\nsecret: \"x\"\n")
    assert appended["secret"] == "x"


def test_config_without_manifest_keeps_default_sources(client):
    add_user()
    token = enroll(client)
    cfg = yaml.safe_load(client.get("/api/agent/config", headers=bearer(token)).text)
    assert cfg["mixed-port"] == 7890
    assert "geox-url" not in cfg and "external-ui-url" not in cfg


def test_config_group_follows_keep_proxy_groups(client):
    add_user(override=f"keep-proxy-groups: [{main.subgen.AUTO_GROUP}]\n")
    token = enroll(client)
    r = client.get("/api/agent/config", headers=bearer(token))
    assert r.headers["x-babel-group"] == main.quote(main.subgen.AUTO_GROUP)


def test_config_has_only_this_users_nodes(client):
    """A server gets the same nodes as the account's subscription: granted ones, never admin-only ones."""
    def source(name, nodes, admin_only=0):
        proxies = [{"name": n, "type": "anytls", "server": f"203.0.113.{i + 1}", "port": 443, "password": "pw"}
                   for i, n in enumerate(nodes)]
        return db.x("insert into sources(name,kind,proxies,admin_only,created_at) values(?,'links',?,?,0)",
                    (name, json.dumps(proxies), admin_only))
    shared = source("pool", ["东京 01", "大阪 02"])
    source("home", ["住宅 01"], admin_only=1)
    uid = add_user()
    token = enroll(client)

    def served():
        cfg = yaml.safe_load(client.get("/api/agent/config", headers=bearer(token)).text)
        return {p["name"] for p in cfg.get("proxies") or []}
    assert served() == set()
    db.x("insert into node_grants(user_id,source_id,node_key) values(?,?,'')", (uid, shared))
    assert served() == {"东京 01", "大阪 02"}


def test_config_bad_port(client):
    add_user()
    token = enroll(client)
    assert client.get("/api/agent/config?port=80", headers=bearer(token)).status_code == 400


def test_agent_auth_required(client):
    add_user()
    token = enroll(client)
    assert client.get("/api/agent/config").status_code == 401
    assert client.get("/api/agent/config", headers=bearer("nope")).status_code == 401
    db.x("update users set enabled=0")
    assert client.get("/api/agent/config", headers=bearer(token)).status_code == 401
    assert client.post("/api/agent/beat", json={}, headers=bearer(token)).status_code == 401


# ---------- heartbeat, listing, removal ----------

def test_beat_and_listing(client):
    add_user()
    token = enroll(client)
    r = client.post("/api/agent/beat", headers=bearer(token), json={
        "hostname": "web-1", "os": "Ubuntu 24.04 LTS", "arch": "x86_64", "agent": "0.1.0", "core": "v1.19.34",
        "core_active": True, "proxy_env": True, "port": 7890, "group": "节点选择", "node": "东京 01", "delay": 88,
        "evil": "x" * 10000})
    assert r.status_code == 200
    assert r.json()["agent_latest"] == main.agent_version() != ""
    login(client)
    servers = client.get("/api/me/servers").json()["servers"]
    assert len(servers) == 1
    s = servers[0]
    assert s["online"] is True and s["core_active"] is True and s["proxy_env"] is True
    assert s["node"] == "东京 01" and s["delay"] == 88 and s["os"] == "Ubuntu 24.04 LTS"
    assert "evil" not in s and "owner" not in s and "token_hash" not in s


def test_beat_rejects_bad_numbers(client):
    add_user()
    token = enroll(client)
    client.post("/api/agent/beat", headers=bearer(token), json={"delay": "88", "port": True, "core_active": "yes"})
    info = json.loads(db.one("select info from servers")["info"])
    assert info["delay"] is None and info["port"] is None and info["core_active"] is False


def test_servers_are_private_but_admin_sees_all(client):
    add_user("alice")
    add_user("bob")
    add_user("root", is_admin=1)
    enroll(client, "alice", "a-1")
    enroll(client, "bob", "b-1")
    login(client, "alice")
    assert [s["name"] for s in client.get("/api/me/servers?all=1").json()["servers"]] == ["a-1"]
    bob_id = db.one("select id from servers where name='b-1'")["id"]
    assert client.delete(f"/api/me/servers/{bob_id}").status_code == 404
    login(client, "root")
    listed = client.get("/api/me/servers?all=1").json()["servers"]
    assert {(s["name"], s["owner"]) for s in listed} == {("a-1", "alice"), ("b-1", "bob")}
    assert client.delete(f"/api/me/servers/{bob_id}").status_code == 200


def test_removed_server_gets_401(client):
    add_user()
    token = enroll(client)
    login(client)
    sid = client.get("/api/me/servers").json()["servers"][0]["id"]
    assert client.delete(f"/api/me/servers/{sid}").status_code == 200
    assert client.get("/api/agent/config", headers=bearer(token)).status_code == 401


def test_leave(client):
    add_user()
    token = enroll(client)
    assert client.post("/api/agent/leave", headers=bearer(token)).status_code == 200
    assert not db.q("select * from servers")


def test_deleting_user_removes_servers(client):
    add_user("root", is_admin=1)
    uid = add_user("alice")
    enroll(client, "alice")
    login(client, "root")
    assert client.delete(f"/api/users/{uid}").status_code == 200
    assert not db.q("select * from servers")


def test_password_change_keeps_servers(client):
    add_user()
    token = enroll(client)
    login(client)
    assert client.post("/api/me/password", json={"old": PW, "new": "another-pass-2"}).status_code == 200
    assert client.get("/api/agent/config", headers=bearer(token)).status_code == 200


# ---------- install script & assets ----------

def test_install_script_has_site_url(client):
    r = client.get("/install.sh")
    assert r.status_code == 200
    assert 'SERVED_BASE="https://sub.example.com"' in r.text
    assert "__BABEL_BASE__" not in r.text
    assert r.text.startswith("#!/usr/bin/env bash")


def test_assets(client, tmp_path):
    assert client.get("/api/agent/assets?arch=amd64").json()["core_url"] == ""
    write_manifest(tmp_path, {"core": {"version": "v1.19.34",
                                       "amd64": {"file": "mihomo-linux-amd64-compatible-v1.19.34.gz", "sha256": SHA},
                                       "arm64": {"file": "../etc/passwd", "sha256": SHA},
                                       "armv7": {"file": "mihomo-armv7.gz", "sha256": "short"}}})
    a = client.get("/api/agent/assets?arch=amd64").json()
    assert a["core_url"] == "https://sub.example.com/download/mihomo-linux-amd64-compatible-v1.19.34.gz"
    assert a["core_sha256"] == SHA and a["core_version"] == "v1.19.34" and a["agent"] == main.agent_version()
    assert client.get("/api/agent/assets?arch=arm64").json()["core_url"] == ""   # unsafe file name
    assert client.get("/api/agent/assets?arch=armv7").json()["core_url"] == ""   # bad digest
    assert client.get("/api/agent/assets?arch=mips").json()["core_url"] == ""
