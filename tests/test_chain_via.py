import json
import time

import pytest

pytest.importorskip("fastapi")

from fastapi import HTTPException  # noqa: E402

import db  # noqa: E402
import main  # noqa: E402

JP = {"name": "JP aws", "type": "anytls", "server": "j.example.com", "port": 8443, "password": "p"}
US = {"name": "US", "type": "anytls", "server": "u.example.com", "port": 8443, "password": "p"}
RESI = {"name": "SG home", "type": "ss", "server": "s.example.com", "port": 8388, "cipher": "aes-128-gcm", "password": "p"}


@pytest.fixture(autouse=True)
def clean():
    for t in ("sources", "node_names", "node_status"):
        db.x(f"delete from {t}")
    yield
    for t in ("sources", "node_names"):
        db.x(f"delete from {t}")


def add_source(name, proxies, chain=0, via=()):
    return db.x("insert into sources(name,kind,proxies,chain,exclusive,via,created_at) values(?,?,?,?,?,?,?)",
                (name, "links", json.dumps(proxies), chain, chain, json.dumps(list(via)), int(time.time())))


def test_first_hops_are_stored_by_key_and_follow_renames():
    a = add_source("机场", [US, JP])
    add_source("🏠 静态住宅IP", [RESI], chain=1, via=[f"{a}:JP aws", f"{a}:gone"])
    db.x("insert into node_names(key,name) values(?,?)", (f"{a}:JP aws", "🇯🇵 东京"))
    cfg = main.build_for("rules: ['MATCH,节点选择']", hide_offline=False)
    groups = {g["name"]: g for g in cfg["proxy-groups"]}
    assert groups["🔗 静态住宅IP 前置"]["proxies"] == ["🇯🇵 东京", "✈️ 前置中转"]
    resi = next(p for p in cfg["proxies"] if p["name"] == "SG home")
    assert resi["dialer-proxy"] == "🔗 静态住宅IP 前置"


def test_source_fields_validate_via():
    f = main._source_fields({"via": ["1:a", "1:b", "1:a"]}, partial=True)
    assert json.loads(f["via"]) == ["1:a", "1:b"]
    assert main._source_fields({"via": None}, partial=True)["via"] == "[]"
    assert "via" not in main._source_fields({"via": ["1:a"]}, partial=True, flags=main.USER_FLAGS)  # users' own sources cannot chain
    for bad in ("1:a", [1], [""], [f"1:{i}" for i in range(main.MAX_VIA + 1)]):
        with pytest.raises(HTTPException):
            main._source_fields({"via": bad}, partial=True)
