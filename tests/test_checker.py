import asyncio
import json
import urllib.parse as up

import httpx
import pytest
import yaml

import db
import engine

db.init()


NODE = ("k", 1, {"name": "a", "type": "ss", "server": "203.0.113.1", "port": 1})


def test_checker_config_uses_unified_delay():
    cfg = yaml.safe_load(engine.mihomo_config([NODE]))
    assert cfg["unified-delay"] is True


def test_checker_config_keeps_each_controller_address():
    cfg = yaml.safe_load(engine.mihomo_config([NODE], "http://100.64.0.2:19097"))
    assert cfg["external-controller"] == "100.64.0.2:19097"


@pytest.mark.parametrize("samples,expected", [
    ([120, 1400, 118], 120),   # a retransmit spike is ignored
    ([0, 130, 0], 130),        # one success is enough to count as up
    ([150, 0, 140], 140),      # two successes: keep the lower one
    ([0, 0, 0], None),
    ([], None),
])
def test_median(samples, expected):
    assert engine._median(samples) == expected


def _fake_mihomo(group_rounds, single, members=("a",)):
    """group_rounds: one {name: delay} dict per group test; single: {name: delay} for per-node retries."""
    calls = {"group": 0, "single": [], "put": []}

    def handler(request):
        path = up.unquote(request.url.path)
        if path == "/version":
            return httpx.Response(200, json={"version": "test"})
        if path == "/configs" and request.method == "PUT":
            calls["put"].append(yaml.safe_load(__import__("json").loads(request.content)["payload"]))
            return httpx.Response(204)
        if path == f"/group/{engine.ALL_GROUP}":
            return httpx.Response(200, json={"all": list(members)})
        if path.startswith("/group/"):
            i = calls["group"]
            calls["group"] += 1
            return httpx.Response(200, json=group_rounds[i] if i < len(group_rounds) else {})
        if path.startswith("/proxies/"):
            name = path.split("/")[2]
            calls["single"].append(name)
            d = single.get(name)
            return httpx.Response(200, json={"delay": d}) if d else httpx.Response(408, json={"message": "timeout"})
        return httpx.Response(404)

    return handler, calls


def _run(monkeypatch, handler, names):
    real = httpx.AsyncClient
    monkeypatch.setattr(engine.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    monkeypatch.setattr(engine, "_headers", lambda: {})
    return asyncio.run(engine._delay_all("http://127.0.0.1:9097", names, engine.TEST_URL, 5000))


def test_delay_all_takes_median_of_group_rounds(monkeypatch):
    handler, calls = _fake_mihomo(
        [{"a": 120, "b": 300}, {"a": 1400, "b": 310}, {"a": 118}],
        {"c": 90},
    )
    res = _run(monkeypatch, handler, ["a", "b", "c", "d"])
    assert calls["group"] == engine.DELAY_SAMPLES
    assert res == {"a": 120, "b": 300, "c": 90}
    # only nodes that failed every group round are retried individually
    assert sorted(calls["single"]) == ["c", "d"]


def test_delay_all_returns_none_when_mihomo_is_down(monkeypatch):
    res = _run(monkeypatch, lambda request: (_ for _ in ()).throw(httpx.ConnectError("down")), ["a"])
    assert res is None


def test_delay_all_reloads_a_restarted_checker(monkeypatch):
    handler, calls = _fake_mihomo([{"a": 50}] * 3, {}, members=["DIRECT"])
    monkeypatch.setattr(engine, "current_nodes", lambda: [NODE])
    assert _run(monkeypatch, handler, ["a"]) == {"a": 50}
    assert len(calls["put"]) == 1
    assert calls["put"][0]["external-controller"] == "127.0.0.1:9097"
    assert [p["name"] for p in calls["put"][0]["proxies"]] == ["a"]


def test_delay_all_leaves_a_loaded_checker_alone(monkeypatch):
    handler, calls = _fake_mihomo([{"a": 50}] * 3, {}, members=["a"])
    _run(monkeypatch, handler, ["a"])
    assert calls["put"] == []


@pytest.fixture
def two_checkers(monkeypatch):
    db.x("delete from node_status")
    db.x("delete from events")
    for i, n in enumerate("abc"):
        db.x("insert into node_status(key,source_id,name,type,server,status) values(?,?,?,?,?,?)",
             (f"k{i}", 1, n, "ss", "203.0.113.1:1", "up"))
    main, backup = {"api": "http://main", "label": "上海"}, {"api": "http://backup", "label": "北京"}
    monkeypatch.setattr(engine, "CHECKERS", [main, backup])
    monkeypatch.setitem(engine.state, "checker", "上海")
    replies, used = {}, []

    async def fake(api, names, url, timeout):
        used.append(api)
        return replies.get(api)

    monkeypatch.setattr(engine, "_delay_all", fake)
    yield replies, used
    db.x("delete from node_status")


def _latencies():
    return {r["name"]: r["latency"] for r in db.q("select name, latency from node_status")}


def _per_checker():
    return {r["name"]: json.loads(r["latencies"]) for r in db.q("select name, latencies from node_status")}


def _events():
    return [r["message"] for r in db.q("select message from events order by id")]


def test_main_checker_is_used_when_it_works(two_checkers):
    replies, used = two_checkers
    replies["http://main"] = {"a": 10, "b": 20, "c": 30}
    replies["http://backup"] = {"a": 1, "b": 2, "c": 3}
    asyncio.run(engine._check_round())
    assert sorted(used) == ["http://backup", "http://main"]  # both measured every round
    assert _latencies() == {"a": 10, "b": 20, "c": 30}       # status follows the main checker
    assert _per_checker()["a"] == {"上海": 10, "北京": 1}
    assert _events() == []


def test_backup_is_used_when_main_is_unreachable(two_checkers):
    replies, used = two_checkers
    replies["http://backup"] = {"a": 1, "b": 2, "c": 3}
    asyncio.run(engine._check_round())
    assert _latencies() == {"a": 1, "b": 2, "c": 3}
    assert _per_checker()["a"] == {"上海": None, "北京": 1}
    assert engine.state["checker"] == "北京"
    assert "改用北京测速" in _events()[-1]

    # main comes back: switch back and say so
    replies["http://main"] = {"a": 10, "b": 20, "c": 30}
    asyncio.run(engine._check_round())
    assert engine.state["checker"] == "上海"
    assert _latencies()["a"] == 10
    assert "已切回上海测速" in _events()[-1]


def test_backup_is_used_when_every_node_fails_on_main(two_checkers):
    replies, used = two_checkers
    replies["http://main"] = {}
    replies["http://backup"] = {"a": 1, "b": 2, "c": 3}
    asyncio.run(engine._check_round())
    assert _latencies() == {"a": 1, "b": 2, "c": 3}


def test_round_is_skipped_when_no_checker_answers(two_checkers):
    asyncio.run(engine._check_round())
    assert _latencies() == {"a": None, "b": None, "c": None}
    assert engine.state["checker"] == "上海"
    assert "无法访问" in _events()[-1]


def _two_checkers(monkeypatch, replies):
    monkeypatch.setattr(engine, "CHECKERS", [{"api": "sh", "label": "上海"}, {"api": "bj", "label": "北京"}])
    monkeypatch.setattr(engine.db, "q", lambda *a, **k: [{"name": "a"}, {"name": "b"}, {"name": "c"}])
    calls = []

    async def fake_delay_all(api, names, url, timeout, rounds=engine.DELAY_SAMPLES):
        calls.append((api, list(names), rounds))
        return replies[api]

    monkeypatch.setattr(engine, "_delay_all", fake_delay_all)
    return calls


def test_delay_for_client_retries_shanghai_failures_on_beijing(monkeypatch):
    calls = _two_checkers(monkeypatch, {"sh": {"a": 50}, "bj": {"b": 80}})
    res = asyncio.run(engine.delay_for_client(["a", "b", "c", "DIRECT", "a"], 5000))
    assert res == {"a": {"delay": 50, "via": "上海"}, "b": {"delay": 80, "via": "北京"}}
    assert calls == [("sh", ["a", "b", "c"], 1), ("bj", ["b", "c"], 1)]


def test_delay_for_client_moves_on_when_a_checker_is_down(monkeypatch):
    calls = _two_checkers(monkeypatch, {"sh": None, "bj": {"a": 90, "b": 95, "c": 99}})
    res = asyncio.run(engine.delay_for_client(["a", "b", "c"], 5000))
    assert {n: r["via"] for n, r in res.items()} == {"a": "北京", "b": "北京", "c": "北京"}
    assert [api for api, _, _ in calls] == ["sh", "bj"]


def test_delay_for_client_stops_once_every_node_has_a_result(monkeypatch):
    calls = _two_checkers(monkeypatch, {"sh": {"a": 1, "b": 2, "c": 3}, "bj": {}})
    asyncio.run(engine.delay_for_client(["a", "b", "c"], 5000))
    assert [api for api, _, _ in calls] == ["sh"]
