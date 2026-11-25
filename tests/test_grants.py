"""Who gets which nodes: grants from the shared pool, admin-only sources, and users' own sources."""
import asyncio
import json
import time

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient  # noqa: E402

import db  # noqa: E402
import engine  # noqa: E402
import main  # noqa: E402
import subgen  # noqa: E402

PW = "correct-horse-1"


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    for t in ("client_devices", "users", "node_status", "sources", "node_grants", "node_names", "node_order"):
        db.x(f"delete from {t}")
    main._fails.clear()
    main._client_delay.update(at=0.0, tested=frozenset(), results={})

    async def no_sync():
        return None
    monkeypatch.setattr(engine, "sync_mihomo", no_sync)
    yield


@pytest.fixture
def client():
    with TestClient(main.app, base_url="https://sub.example.com") as c:
        yield c


def add_user(name, is_admin=0):
    return db.x("insert into users(username,pw_hash,is_admin,enabled,token,created_at) values(?,?,?,?,?,?)",
                (name, main.hash_pw(PW), is_admin, 1, db.new_token(), int(time.time())))


def user(uid):
    return db.one("select * from users where id=?", (uid,))


def login(c, name):
    assert c.post("/api/login", json={"username": name, "password": PW}).status_code == 200


def add_source(name, nodes, owner=0, admin_only=0, chain=0):
    proxies = [{"name": n, "type": "anytls", "server": f"203.0.113.{i + 1}", "port": 443, "password": "pw"}
               for i, n in enumerate(nodes)]
    return db.x("insert into sources(name,kind,proxies,owner_id,admin_only,chain,created_at) "
                "values(?,'links',?,?,?,?,0)", (name, json.dumps(proxies), owner, admin_only, chain))


def grant(uid, sid, key=""):
    db.x("insert into node_grants(user_id,source_id,node_key) values(?,?,?)", (uid, sid, key))


def names(u):
    return [p["name"] for _, _, p in engine.nodes_for(u)]


def sub_proxies(c, uid):
    r = c.get(f"/s/{user(uid)['token']}")
    assert r.status_code == 200
    import yaml
    return [p["name"] for p in yaml.safe_load(r.text)["proxies"]]


@pytest.fixture
def pool():
    return {"hk": add_source("香港", ["HK 01", "HK 02"]),
            "jp": add_source("日本", ["JP 01"]),
            "home": add_source("🏠 静态住宅IP", ["Home US"], admin_only=1, chain=1)}


# ---------- what each account gets ----------

def test_new_users_start_with_no_nodes(client, pool):
    uid = add_user("bob")
    assert names(user(uid)) == []
    assert sub_proxies(client, uid) == []
    cfg = main.build_for(subgen.DEFAULT_OVERRIDE, user(uid))
    main_group = next(g for g in cfg["proxy-groups"] if g["name"] == subgen.MAIN_GROUP)
    assert main_group["proxies"][-1] == "DIRECT"  # still a loadable config, everything goes direct


def test_admins_get_the_whole_pool_including_admin_only(pool):
    aid = add_user("root", is_admin=1)
    assert names(user(aid)) == ["HK 01", "HK 02", "JP 01", "Home US"]


def test_grant_a_whole_source_or_single_nodes(client, pool):
    uid = add_user("bob")
    grant(uid, pool["hk"])
    grant(uid, pool["jp"], f"{pool['jp']}:JP 01")
    assert names(user(uid)) == ["HK 01", "HK 02", "JP 01"]
    db.x("delete from node_grants")
    grant(uid, pool["hk"], f"{pool['hk']}:HK 02")
    assert sub_proxies(client, uid) == ["HK 02"]


def test_admin_only_nodes_never_reach_ordinary_users(client, pool):
    uid = add_user("bob")
    grant(uid, pool["home"])  # a stale grant, e.g. from before the source became admin-only
    grant(uid, pool["home"], f"{pool['home']}:Home US")
    assert "Home US" not in names(user(uid))
    assert "Home US" not in sub_proxies(client, uid)
    cfg = main.build_for(subgen.DEFAULT_OVERRIDE, user(uid))
    assert subgen.TRANSIT_GROUP not in {g["name"] for g in cfg["proxy-groups"]}
    assert "🏠 静态住宅IP" not in {g["name"] for g in cfg["proxy-groups"]}


def test_demoted_admin_loses_admin_only_nodes(pool):
    uid = add_user("ex-admin", is_admin=1)
    assert "Home US" in names(user(uid))
    db.x("update users set is_admin=0 where id=?", (uid,))
    assert names(user(uid)) == []


def test_node_page_only_lists_granted_nodes(client, pool):
    for k, sid, p in engine.current_nodes():
        db.x("insert into node_status(key,source_id,name,server) values(?,?,?,?)", (k, sid, p["name"], "203.0.113.9:1"))
    uid = add_user("bob")
    grant(uid, pool["jp"])
    grant(uid, pool["home"])
    login(client, "bob")
    body = client.get("/api/nodes").json()
    assert [n["name"] for n in body["nodes"]] == ["JP 01"]
    assert "server" not in body["nodes"][0]


def test_rule_help_lists_only_the_accounts_groups(client, pool):
    uid = add_user("bob")
    grant(uid, pool["jp"])
    login(client, "bob")
    groups = client.get("/api/me/override").json()["groups"]
    assert "日本" in groups and "香港" not in groups and "🏠 静态住宅IP" not in groups
    assert subgen.TRANSIT_GROUP not in groups


def test_client_delay_only_tests_granted_shared_nodes(client, pool, monkeypatch):
    calls = []

    async def fake(ns, timeout):
        calls.append(list(ns))
        return {n: {"delay": 50, "via": "上海"} for n in ns}
    monkeypatch.setattr(engine, "delay_for_client", fake)
    uid = add_user("bob")
    grant(uid, pool["jp"])
    add_source("mine", ["HK 01"], owner=uid)  # same name as a shared node bob was not given
    token = client.post("/api/client/login", json={"username": "bob", "password": PW, "device": "p",
                                                   "platform": "android"}).json()["token"]
    r = client.post("/api/client/delay", json={"names": ["JP 01", "HK 01", "Home US"]},
                    headers={"Authorization": f"Bearer {token}"})
    assert r.json() == {"delays": {"JP 01": {"delay": 50, "via": "上海"}}}
    assert calls == [["JP 01"]]


# ---------- the grant API ----------

def test_grant_api_round_trip(client, pool):
    add_user("root", is_admin=1)
    uid = add_user("bob")
    login(client, "root")
    r = client.put(f"/api/users/{uid}/grants", json={"sources": [pool["hk"]], "nodes": [f"{pool['jp']}:JP 01",
                                                                                        f"{pool['hk']}:HK 01"]})
    assert r.json() == {"ok": True, "sources": 1, "nodes": 1}  # HK 01 is covered by the whole source
    g = client.get(f"/api/users/{uid}/grants").json()
    src = {s["name"]: s for s in g["sources"]}
    assert src["香港"]["whole"] is True
    assert [n["granted"] for n in src["日本"]["nodes"]] == [True]
    assert src["🏠 静态住宅IP"]["admin_only"] is True and src["🏠 静态住宅IP"]["nodes"] == []
    users = {x["username"]: x for x in client.get("/api/users").json()}
    assert users["bob"]["granted"] == {"sources": 1, "nodes": 1}


def test_grant_api_refuses_admin_only_sources(client, pool):
    add_user("root", is_admin=1)
    uid = add_user("bob")
    login(client, "root")
    for body in ({"sources": [pool["home"]]}, {"nodes": [f"{pool['home']}:Home US"]}):
        r = client.put(f"/api/users/{uid}/grants", json=body)
        assert r.status_code == 400 and "仅限管理员" in r.json()["detail"]
    assert db.q("select * from node_grants") == []


def test_grant_api_is_admin_only(client, pool):
    uid = add_user("bob")
    login(client, "bob")
    assert client.put(f"/api/users/{uid}/grants", json={"sources": [pool["hk"]]}).status_code == 403
    assert client.get(f"/api/users/{uid}/grants").status_code == 403


def test_marking_a_source_admin_only_drops_its_grants(client, pool):
    add_user("root", is_admin=1)
    uid = add_user("bob")
    grant(uid, pool["hk"])
    login(client, "root")
    assert client.put(f"/api/sources/{pool['hk']}", json={"admin_only": True}).status_code == 200
    assert db.q("select * from node_grants") == []
    assert names(user(uid)) == []


def test_deleting_a_source_or_user_cleans_up(client, pool):
    add_user("root", is_admin=1)
    uid = add_user("bob")
    grant(uid, pool["hk"])
    add_source("mine", ["X"], owner=uid)
    login(client, "root")
    client.delete(f"/api/sources/{pool['hk']}")
    assert db.q("select * from node_grants") == []
    client.delete(f"/api/users/{uid}")
    assert db.q("select * from sources where owner_id=?", (uid,)) == []


def test_migration_keeps_existing_users_nodes_except_admin_only(pool):
    uid = add_user("old-user")
    aid = add_user("root", is_admin=1)
    db.x("delete from settings where key='grants_migrated'")
    db.init()
    rows = {(g["user_id"], g["source_id"], g["node_key"]) for g in db.q("select * from node_grants")}
    assert rows == {(uid, pool["hk"], ""), (uid, pool["jp"], "")}
    assert all(r[0] != aid for r in rows)
    add_user("new-user")
    db.init()  # runs once: later accounts get nothing
    assert len(db.q("select * from node_grants")) == 2


# ---------- a user's own sources ----------

def test_own_sources_are_private_and_never_tested(client, pool):
    uid, other = add_user("bob"), add_user("carol")
    login(client, "bob")
    r = client.post("/api/me/sources", json={"name": "我的机场", "kind": "links",
                                             "content": "anytls://pw@203.0.113.50:443#Mine 01"})
    assert r.status_code == 200 and r.json()["count"] == 1 and "admin_only" not in r.json()
    assert sub_proxies(client, uid) == ["Mine 01"]
    assert sub_proxies(client, other) == []
    assert "Mine 01" not in [p["name"] for _, _, p in engine.current_nodes()]  # not sent to the checkers
    login(client, "carol")
    assert client.get("/api/me/sources").json() == []
    sid = r.json()["id"]
    assert client.put(f"/api/me/sources/{sid}", json={"enabled": False}).status_code == 404
    assert client.delete(f"/api/me/sources/{sid}").status_code == 404


def test_own_node_names_do_not_clash_with_granted_ones(pool):
    uid = add_user("bob")
    grant(uid, pool["jp"])
    add_source("mine", ["JP 01"], owner=uid)
    assert names(user(uid)) == ["JP 01", "JP 01 (mine)"]


def test_own_sources_ignore_admin_flags_and_have_a_limit(client):
    add_user("bob")
    login(client, "bob")
    r = client.post("/api/me/sources", json={"name": "s", "kind": "links", "chain": True, "admin_only": True,
                                             "content": "anytls://pw@203.0.113.50:443#A"})
    s = db.one("select * from sources where id=?", (r.json()["id"],))
    assert s["chain"] == 0 and s["admin_only"] == 0
    for i in range(main.USER_MAX_SOURCES - 1):
        db.x("insert into sources(name,kind,owner_id,created_at) values(?,?,?,0)", (f"x{i}", "links", s["owner_id"]))
    r = client.post("/api/me/sources", json={"name": "one-too-many", "kind": "links", "content": "x"})
    assert r.status_code == 400


def test_admin_source_list_hides_users_sources(client):
    add_user("root", is_admin=1)
    uid = add_user("bob")
    add_source("shared", ["A"])
    add_source("bobs", ["B"], owner=uid)
    login(client, "root")
    assert [s["name"] for s in client.get("/api/sources").json()] == ["shared"]


# ---------- fetching a user's subscription URL ----------

@pytest.mark.parametrize("addr", ["127.0.0.1", "10.0.0.5", "100.99.1.2", "169.254.169.254", "192.168.1.1",
                                  "::1", "fd00::1", "::ffff:127.0.0.1"])
def test_user_urls_cannot_reach_private_addresses(monkeypatch, addr):
    async def fake_resolve(host, port):
        return ["203.0.113.7", addr]  # one bad address among good ones is enough to refuse
    monkeypatch.setattr(engine, "_resolve", fake_resolve)
    with pytest.raises(engine.UnsafeURL):
        asyncio.run(engine.fetch_user_url("https://sub.example.com/link"))


def test_user_url_error_is_stored_not_logged(monkeypatch):
    uid = add_user("bob")
    sid = db.x("insert into sources(name,kind,url,owner_id,created_at) values('s','sub','http://127.0.0.1:9097/',?,0)",
               (uid,))
    before = db.one("select count(*) n from events")["n"]
    count, err = asyncio.run(engine.fetch_source(db.one("select * from sources where id=?", (sid,))))
    assert count == 0 and "内网" in err
    assert db.one("select last_error from sources where id=?", (sid,))["last_error"] == err
    assert db.one("select count(*) n from events")["n"] == before
