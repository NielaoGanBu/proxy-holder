"""Exercise only fixtures and in-process fakes: no live subscriptions or checkers."""
import asyncio
import sqlite3
from collections import Counter
from unittest.mock import AsyncMock

import pytest
import yaml
from fastapi.testclient import TestClient

import db
import engine
import main
import subgen


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "runtime.db"))
    monkeypatch.setattr(db, "_conn", None)
    db.init()
    monkeypatch.setattr(engine, "state", engine.state.copy())
    monkeypatch.setattr(engine, "_fetch_slots", asyncio.Semaphore(engine.REFRESH_CONCURRENCY))
    monkeypatch.setattr(engine, "_config_revision", 0)
    monkeypatch.setattr(main, "_client_delay", {"revision": None, "results": {}})
    monkeypatch.setattr(main, "_client_delay_lock", asyncio.Lock())
    yield
    db.conn().close()


@pytest.mark.parametrize("override", ["invalid: [", "append-proxies: [{name: extra}, {name: another}]"])
def test_subscription_uses_one_unfiltered_snapshot(monkeypatch, override):
    db.x("insert into users(username,pw_hash,token,created_at,override) values('u','','t',0,?)", (override,))
    db.x("insert into node_status(key, status) values('b','down')")
    db.set_setting("hide_offline", "1")
    calls = []

    def snapshot(user):
        calls.append(user["username"])
        return [(n, 1, {"name": n, "type": "ss"}) for n in ("a", "b")]

    monkeypatch.setattr(engine, "nodes_for", snapshot)
    with TestClient(main.app, base_url="https://test.example") as client:
        response = client.get("/s/t")
    assert response.status_code == 200
    assert response.headers["X-Node-Count"] == "2"
    proxies = yaml.safe_load(response.text)["proxies"]
    assert [p["name"] for p in proxies] == (["a"] if override.startswith("invalid") else ["a", "extra", "another"])
    assert calls == ["u"]


def test_safe_yaml_roundtrip_with_and_without_libyaml(monkeypatch):
    nodes = [(1, {"name": "⚡ 上海: 01", "type": "ss", "password": "true"}),
             (2, {"name": "🚲 '02'", "type": "ss", "password": "001"})]
    cfg = subgen.base_config(nodes, {1: {"name": "一"}, 2: {"name": "二", "chain": True, "via": ["⚡ 上海: 01"]}})
    cfg = subgen.apply_override(cfg, subgen.parse_override(subgen.DEFAULT_OVERRIDE))
    expected = yaml.safe_load(yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False))
    fast = subgen.dump(cfg)
    monkeypatch.delattr(yaml, "CSafeDumper", raising=False)
    slow = subgen.dump(cfg)
    assert yaml.safe_load(fast) == yaml.safe_load(slow) == expected
    assert list(yaml.safe_load(fast)) == list(yaml.safe_load(slow))
    with pytest.raises(yaml.representer.RepresenterError):
        subgen.dump_yaml({"value": object()})


def test_subscription_text_keeps_emoji_unescaped():
    nodes = [(1, {"name": "🇭🇰 香港 01", "type": "ss", "password": "x"})]
    cfg = subgen.base_config(nodes, {1: {"name": "🏠 住宅"}})
    cfg = subgen.apply_override(cfg, subgen.parse_override(subgen.DEFAULT_OVERRIDE))
    text = subgen.dump(cfg)
    order = [k for k in cfg if k not in ("proxies", "proxy-groups", "rule-providers", "rules")]
    order += [k for k in ("proxies", "proxy-groups", "rule-providers", "rules") if k in cfg]
    assert text == yaml.safe_dump({k: cfg[k] for k in order}, allow_unicode=True, sort_keys=False, width=1000)
    assert "🇭🇰 香港 01" in text and "\\U" not in text


def test_failure_rolls_back_whole_replacement():
    db.x("insert into node_order values('old', 0)")
    with pytest.raises(sqlite3.IntegrityError):
        db.batch(("delete from node_order", [()]),
                 ("insert into node_order values(?,?)", [("new", 1), ("new", 2)]))
    assert db.q("select * from node_order") == [{"key": "old", "pos": 0}]
    assert not db.conn().in_transaction


def test_round_commits_once_before_alert(monkeypatch):
    db.batch(("insert into node_status(key,name,status,fail_count) values(?,?,'up',2)", [("a", "A"), ("b", "B")]))
    monkeypatch.setattr(engine, "_delay_all", AsyncMock(return_value={"A": 42}))
    commits = []

    async def alert(down, recovered, threshold):
        assert commits == ["COMMIT"]
        assert not db.conn().in_transaction
        assert [r["key"] for r in down] == ["b"]
        assert db.one("select status from node_status where key='b'")["status"] == "down"

    monkeypatch.setattr(engine, "_alert", alert)
    db.conn().set_trace_callback(lambda sql: commits.append(sql) if sql == "COMMIT" else None)
    asyncio.run(engine._check_round())
    assert commits == ["COMMIT"]


def source(host, owner=1):
    sid = db.x("insert into sources(name,kind,url,owner_id,created_at,proxies) values('fixture','sub',?,?,0,?)",
               (f"https://{host}.example/sub", owner, '[{"name":"old"}]'))
    return db.one("select * from sources where id=?", (sid,))


def test_source_changes_discard_late_success_and_failure(monkeypatch):
    for fail in (False, True):
        src = source("previous")

        async def fetch(url):
            db.x("update sources set url='https://changed.example/sub' where id=?", (src["id"],))
            if fail:
                raise ValueError("late")
            return b"input"

        monkeypatch.setattr(engine, "fetch_user_url", fetch)
        monkeypatch.setattr(engine.links, "parse_content", lambda _: [{"name": "new"}])
        count, error = asyncio.run(engine.fetch_source(src))
        assert not count and error
        row = db.one("select * from sources where id=?", (src["id"],))
        assert not row["last_fetch"] and not row["last_error"] and row["proxies"] == src["proxies"]


def test_refresh_limits_concurrency_and_joins_an_inflight_source(monkeypatch):
    sources = [source(str(i // 2), owner=i + 1) for i in range(12)]
    active = set()
    seen = Counter()
    peak = 0
    ready, release = asyncio.Event(), asyncio.Event()

    async def fetch(url):
        nonlocal peak
        assert url not in active  # two different sources per origin
        active.add(url)
        seen[url] += 1
        peak = max(peak, len(active))
        if url == sources[0]["url"]:
            ready.set()
            await release.wait()
        await asyncio.sleep(0)
        active.remove(url)
        return b"ok"

    async def exercise():
        scheduled = asyncio.create_task(engine.refresh_all())
        await asyncio.wait_for(ready.wait(), 1)
        manual = asyncio.create_task(engine.fetch_source(sources[0]))
        await asyncio.sleep(0)
        release.set()
        await scheduled
        assert await manual == (1, "")

    monkeypatch.setattr(engine, "fetch_user_url", fetch)
    monkeypatch.setattr(engine.links, "parse_content", lambda _: [{"name": "fresh"}])
    monkeypatch.setattr(engine, "sync_mihomo", AsyncMock())
    asyncio.run(exercise())
    assert 1 < peak <= engine.REFRESH_CONCURRENCY
    assert seen == Counter(s["url"] for s in sources)
    assert not engine._fetch_tasks
    engine.sync_mihomo.assert_awaited_once()


def test_delay_cache_overlaps_failures_expiry_and_reload(monkeypatch):
    async def measure(names, timeout):
        return {n: {"delay": 17} for n in names if n != "failed"}

    fake = AsyncMock(side_effect=measure)
    monkeypatch.setattr(engine, "delay_for_client", fake)
    user = ({"is_admin": 1}, {})

    async def exercise():
        async def request(*names):
            return (await main.client_delay({"names": list(names)}, user))["delays"]

        await asyncio.gather(request("a", "failed"), request("a", "failed"))
        await request("b")
        assert await request("a", "b", "failed") == {"a": {"delay": 17}, "b": {"delay": 17}}
        engine._config_revision += 1
        await request("a")
        monkeypatch.setattr(main, "CLIENT_DELAY_FRESH", -1)
        await request("a")

    asyncio.run(exercise())
    assert [c.args[0] for c in fake.await_args_list] == [["a", "failed"], ["b"], ["a"], ["a"]]


def test_sparse_client_measures_only_requested_names(monkeypatch):
    import httpx

    seen = []

    def handle(request):
        path = request.url.path
        seen.append(path)
        if path == "/version":
            return httpx.Response(200, json={})
        if path == f"/group/{engine.ALL_GROUP}":
            return httpx.Response(200, json={"all": list("abcde")})
        assert path == "/proxies/a/delay"
        return httpx.Response(200, json={"delay": 14})

    real = httpx.AsyncClient
    monkeypatch.setattr(engine.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handle), **kw))
    assert asyncio.run(engine._delay_all("http://checker.example", ["a"], "https://test.example", 5000,
                                        rounds=1)) == {"a": 14}
    assert seen == ["/version", f"/group/{engine.ALL_GROUP}", "/proxies/a/delay"]


def test_delay_cache_respects_current_grants(monkeypatch):
    sid = db.x("insert into sources(name,kind,proxies,created_at) values('shared','links',?,0)", ('[{"name":"a"}]',))
    db.x("insert into node_grants(user_id,source_id) values(1,?)", (sid,))
    admin = ({"is_admin": 1}, {})
    member = ({"is_admin": 0, "id": 1}, {})
    fake = AsyncMock(return_value={"a": {"delay": 42}})
    monkeypatch.setattr(engine, "delay_for_client", fake)

    async def exercise():
        body = {"names": ["a"]}
        assert (await main.client_delay(body, admin))["delays"]
        assert (await main.client_delay(body, member))["delays"]
        db.x("delete from node_grants")
        assert not (await main.client_delay(body, member))["delays"]

    asyncio.run(exercise())
    fake.assert_awaited_once()


def test_fetch_deadline_keeps_last_good_list(monkeypatch):
    src = source("slow")

    async def trickle(url):
        await asyncio.sleep(10)

    monkeypatch.setattr(engine, "FETCH_DEADLINE", 0.05)
    monkeypatch.setattr(engine, "fetch_user_url", trickle)
    count, error = asyncio.run(asyncio.wait_for(engine.fetch_source(src), 2))
    assert count == 0 and "拉取超过" in error
    row = db.one("select * from sources where id=?", (src["id"],))
    assert row["last_error"] == error and row["proxies"] == src["proxies"]


def test_one_user_cannot_take_every_fetch_slot(monkeypatch):
    hog = [source(f"hog{i}", owner=7) for i in range(engine.REFRESH_CONCURRENCY)]
    other = source("other", owner=8)
    active = Counter()
    release = asyncio.Event()

    async def fetch(url):
        owner = 7 if "hog" in url else 8
        active[owner] += 1
        assert active[7] <= 1
        if owner == 7:
            await release.wait()
        active[owner] -= 1
        return b"ok"

    async def exercise():
        stuck = [asyncio.create_task(engine.fetch_source(s)) for s in hog]
        await asyncio.sleep(0.01)
        assert await asyncio.wait_for(engine.fetch_source(other), 1) == (1, "")
        release.set()
        assert await asyncio.gather(*stuck) == [(1, "")] * len(hog)

    monkeypatch.setattr(engine, "fetch_user_url", fetch)
    monkeypatch.setattr(engine.links, "parse_content", lambda _: [{"name": "fresh"}])
    asyncio.run(exercise())
