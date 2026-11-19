import asyncio
import json
import sqlite3

import httpx
import pytest
from fastapi.testclient import TestClient

import db
import engine
import main


@pytest.fixture
def database(tmp_path, monkeypatch):
    path = tmp_path / "subhub.db"
    legacy_schema = db.SCHEMA.replace(",\n  target_checks text not null default '{}'", "")
    with sqlite3.connect(path) as conn:
        conn.executescript(legacy_schema)
        conn.execute("insert into node_status(key,name,status,history) values(?,?,?,?)",
                     ("1:n1", "n1", "up", "[34]"))
    monkeypatch.setattr(db, "DB_PATH", str(path))
    monkeypatch.setattr(db, "_conn", None)
    db.init()
    yield
    db.conn().close()


def test_target_samples_migrate_and_keep_base_health(database, monkeypatch):
    row = db.one("select * from node_status")
    assert (row["target_checks"], row["status"], row["history"]) == ("{}", "up", "[34]")
    db.x("insert into node_status(key,name) values('1:n2','n2')")
    urls = db.TARGET_URLS
    telecom, unicom, mobile = urls
    checks = {telecom: {"url": urls[telecom], "samples": [40] * 30, "checked_at": 1}}
    db.x("update node_status set target_checks=? where key='1:n1'", (json.dumps(checks),))

    def controller(request):
        if request.url.path.endswith("/" + engine.ALL_GROUP):
            return httpx.Response(200, json={"all": ["n1", "n2"]})
        assert request.url.path.endswith("/delay")
        responses = {
            urls[telecom]: (200, {"n1": 90}),
            urls[unicom]: (504, {"message": "get delay: all proxies timeout"}),
            urls[mobile]: (503, {"message": "controller unavailable"}),
        }
        status, body = responses[request.url.params["url"]]
        return httpx.Response(status, json=body)

    real_client = httpx.AsyncClient
    monkeypatch.setattr(engine.httpx, "AsyncClient",
                        lambda **kw: real_client(transport=httpx.MockTransport(controller), **kw))
    asyncio.run(engine._check_targets())
    rows = db.q("select * from node_status order by key")
    first = db.loads(rows[0]["target_checks"], {})
    second = db.loads(rows[1]["target_checks"], {})
    assert first[telecom]["samples"] == [40] * 29 + [90]
    assert first[unicom]["samples"] == second[unicom]["samples"] == [0]
    assert second[telecom]["samples"] == [0]
    assert mobile not in first and mobile not in second
    assert (rows[0]["status"], rows[0]["history"]) == ("up", "[34]")

    monkeypatch.setitem(main.app.dependency_overrides, main.current_user, lambda: {"is_admin": True})
    with TestClient(main.app) as client:
        payload = client.get("/api/nodes").json()
        stats = payload["nodes"][0]["target_metrics"]
        assert stats[telecom]["latency"] == 40 and stats[telecom]["total"] == 30
        assert stats[unicom]["latency"] is None and stats[unicom]["failed"] == 1
        assert mobile not in stats
        assert set(payload["enabled_targets"]) == set(urls)
        assert client.put("/api/settings", json={telecom: "http://example.com/"}).status_code == 400
        assert db.get_setting(telecom) == urls[telecom]
        assert client.put("/api/settings", json={telecom: " https://example.com/new ", mobile: ""}).status_code == 200
        payload = client.get("/api/nodes").json()
        assert telecom not in payload["nodes"][0]["target_metrics"]
        assert mobile not in payload["enabled_targets"]
