import asyncio
import urllib.parse as up

import httpx
import pytest
import yaml

import engine


def test_checker_config_uses_unified_delay():
    cfg = yaml.safe_load(engine.mihomo_config([("k", 1, {"name": "a", "type": "ss", "server": "203.0.113.1", "port": 1})]))
    assert cfg["unified-delay"] is True


@pytest.mark.parametrize("samples,expected", [
    ([120, 1400, 118], 120),   # a retransmit spike is ignored
    ([0, 130, 0], 130),        # one success is enough to count as up
    ([150, 0, 140], 140),      # two successes: keep the lower one
    ([0, 0, 0], None),
    ([], None),
])
def test_median(samples, expected):
    assert engine._median(samples) == expected


def _fake_mihomo(group_rounds, single):
    """group_rounds: one {name: delay} dict per group test; single: {name: delay} for per-node retries."""
    calls = {"group": 0, "single": []}

    def handler(request):
        path = up.unquote(request.url.path)
        if path == "/version":
            return httpx.Response(200, json={"version": "test"})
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
    return asyncio.run(engine._delay_all(names, "http://cp.cloudflare.com/generate_204", 5000))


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
