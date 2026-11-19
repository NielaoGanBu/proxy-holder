import pytest

import subgen

AIRPORT = {"name": "HK 01", "type": "vless", "server": "h.example.com", "port": 443, "uuid": "u"}
SELF = {"name": "US", "type": "anytls", "server": "u.example.com", "port": 8443, "password": "p"}
RESI = {"name": "SG home", "type": "ss", "server": "s.example.com", "port": 8388,
        "cipher": "aes-128-gcm", "password": "p", "dialer-proxy": "stale-upstream-group"}
SOURCES = {
    1: {"name": "机场A", "chain": 0, "exclusive": 0},
    2: {"name": "自建", "chain": 0, "exclusive": 0},
    3: {"name": "住宅", "chain": 1, "exclusive": 1},
}


def build(override=""):
    nodes = [(1, dict(AIRPORT)), (2, dict(SELF)), (3, dict(RESI))]
    return subgen.apply_override(subgen.base_config(nodes, SOURCES), subgen.parse_override(override))


def groups(cfg):
    return {g["name"]: g for g in cfg["proxy-groups"]}


def test_chain_and_exclusive_sources():
    cfg = build()
    g = groups(cfg)
    resi = next(p for p in cfg["proxies"] if p["name"] == "SG home")
    assert resi["dialer-proxy"] == subgen.TRANSIT_GROUP          # upstream value replaced
    transit = g[subgen.TRANSIT_GROUP]
    assert transit["type"] == "select" and transit["proxies"] == ["HK 01", "US"]
    assert "SG home" not in g[subgen.AUTO_GROUP]["proxies"]       # exclusive stays out of auto groups
    assert "SG home" in g[subgen.MAIN_GROUP]["proxies"]           # but can still be picked manually


def test_udp_defaults_on_for_capable_protocols():
    for p in build()["proxies"]:
        assert p.get("udp") is True


def test_keep_proxy_groups_hides_the_rest():
    cfg = build("keep-proxy-groups: ['✈️ 前置中转', '住宅']\nrules: ['MATCH,✈️ 前置中转']")
    assert [g["name"] for g in cfg["proxy-groups"]] == [subgen.TRANSIT_GROUP, "住宅"]
    assert subgen.validate(cfg) == []


def test_prepend_append_and_dict_merge():
    cfg = build("prepend-rules: ['DOMAIN,a.com,DIRECT']\nappend-rules: ['DOMAIN,z.com,DIRECT']\ndns: {ipv6: true}")
    assert cfg["rules"][0] == "DOMAIN,a.com,DIRECT" and cfg["rules"][-1] == "DOMAIN,z.com,DIRECT"
    assert cfg["dns"]["ipv6"] is True and cfg["dns"]["enhanced-mode"] == "fake-ip"


def test_validate_reports_missing_targets():
    warns = subgen.validate(build("rules: ['DOMAIN,x.com,NoSuchGroup', 'RULE-SET,nope,DIRECT']"))
    assert any("NoSuchGroup" in w for w in warns)
    assert any("nope" in w for w in warns)
    assert any("MATCH" in w for w in warns)


def test_default_override_is_valid():
    assert subgen.validate(build(subgen.DEFAULT_OVERRIDE)) == []


def test_default_rules_send_webrtc_through_the_proxy_before_domestic_rules():
    rules = build(subgen.DEFAULT_OVERRIDE)["rules"]
    first_domestic = rules.index("RULE-SET,cn,DIRECT")
    for rule in ("DOMAIN-KEYWORD,stun,节点选择",
                 "AND,((NETWORK,UDP),(DST-PORT,3478)),节点选择",
                 "AND,((NETWORK,UDP),(DST-PORT,19302)),节点选择",
                 "DOMAIN-SUFFIX,browserleaks.com,节点选择"):
        assert rules.index(rule) < first_domestic
    assert rules.index("RULE-SET,private,DIRECT") < rules.index("DOMAIN-KEYWORD,stun,节点选择")


@pytest.mark.parametrize("bad", ["- just a list", "rules: notalist", "rule-providers: [1]", "a: [unclosed"])
def test_bad_overrides_rejected(bad):
    with pytest.raises(subgen.OverrideError):
        subgen.parse_override(bad)
