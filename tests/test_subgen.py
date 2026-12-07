import os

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


def build_via(via, extra_sources=None, extra_nodes=()):
    sources = {**SOURCES, 3: {**SOURCES[3], "name": "🏠 静态住宅IP", "via": via}, **(extra_sources or {})}
    nodes = [(1, dict(AIRPORT)), (2, dict(SELF)), (3, dict(RESI)), *extra_nodes]
    return subgen.base_config(nodes, sources)


def test_chained_source_with_first_hops_gets_its_own_fallback_group():
    cfg = build_via(["US", "HK 01"])
    g = groups(cfg)
    name = "🔗 静态住宅IP 前置"
    resi = next(p for p in cfg["proxies"] if p["name"] == "SG home")
    assert resi["dialer-proxy"] == name
    assert g[name]["type"] == "fallback"
    assert g[name]["proxies"] == ["US", "HK 01", subgen.TRANSIT_GROUP]   # picked order, transit last
    assert g[subgen.TRANSIT_GROUP]["proxies"] == ["HK 01", "US"]          # transit itself unchanged
    assert subgen.validate(subgen.apply_override(cfg, {"rules": ["MATCH,节点选择"]})) == []


def test_first_hops_skip_missing_and_chained_nodes():
    other = {"name": "JP home", "type": "ss", "server": "j.example.com", "port": 1, "cipher": "aes-128-gcm", "password": "p"}
    cfg = build_via(["gone", "JP home", "US", "US"], {4: {"name": "住宅2", "chain": 1, "exclusive": 1}}, [(4, other)])
    name = "🔗 静态住宅IP 前置"
    assert groups(cfg)[name]["proxies"] == ["US", subgen.TRANSIT_GROUP]
    jp = next(p for p in cfg["proxies"] if p["name"] == "JP home")
    assert jp["dialer-proxy"] == subgen.TRANSIT_GROUP                    # source without via keeps the old behaviour


def test_no_usable_first_hop_falls_back_to_transit():
    for via in ([], ["gone"], None):
        cfg = build_via(via)
        resi = next(p for p in cfg["proxies"] if p["name"] == "SG home")
        assert resi["dialer-proxy"] == subgen.TRANSIT_GROUP
        assert not any(g["name"].startswith("🔗") for g in cfg["proxy-groups"])


def test_keep_proxy_groups_keeps_groups_nodes_dial_through():
    cfg = subgen.apply_override(build_via(["US"]), subgen.parse_override(
        "keep-proxy-groups: ['🏠 静态住宅IP']\nrules: ['MATCH,🏠 静态住宅IP']"))
    assert [g["name"] for g in cfg["proxy-groups"]] == [subgen.TRANSIT_GROUP, "🔗 静态住宅IP 前置", "🏠 静态住宅IP"]
    assert subgen.validate(cfg) == []


def test_validate_reports_missing_dialer_proxy():
    cfg = build()
    cfg["proxy-groups"] = [g for g in cfg["proxy-groups"] if g["name"] != subgen.TRANSIT_GROUP]
    assert any("dialer-proxy" in w for w in subgen.validate(cfg))


LANDING = {"name": "HK landing", "type": "vless", "server": "l.example.com", "port": 443, "uuid": "u"}


def build_landing(override=None):
    sources = {**SOURCES, 3: {**SOURCES[3], "name": "🏠 静态住宅IP", "via": ["US"]},
               4: {"name": "落地", "chain": 1, "exclusive": 0, "via": ["US"]}}
    nodes = [(1, dict(AIRPORT)), (2, dict(SELF)), (3, dict(RESI)), (4, dict(LANDING))]
    cfg = subgen.base_config(nodes, sources)
    return cfg if override is None else subgen.apply_override(cfg, subgen.parse_override(override))


def test_exit_group_offers_transit_and_landing_nodes():
    g = groups(build_landing())
    assert g[subgen.EXIT_GROUP]["type"] == "select"
    # transit first (the default), then chained nodes that are not exclusive; the residential one stays out
    assert g[subgen.EXIT_GROUP]["proxies"] == [subgen.TRANSIT_GROUP, "HK landing"]
    assert "HK landing" not in g[subgen.TRANSIT_GROUP]["proxies"]        # would dial through itself
    assert g["🔗 落地 前置"]["proxies"] == ["US", subgen.TRANSIT_GROUP]


def test_exit_group_only_with_chained_sources():
    nodes = [(1, dict(AIRPORT)), (2, dict(SELF))]
    cfg = subgen.base_config(nodes, {1: SOURCES[1], 2: SOURCES[2]})
    assert subgen.EXIT_GROUP not in groups(cfg)
    assert groups(build())[subgen.EXIT_GROUP]["proxies"] == [subgen.TRANSIT_GROUP]   # only residential: transit alone


def test_example_admin_rules_use_the_exit_group():
    with open(os.path.join(os.path.dirname(__file__), "..", "examples", "ai-residential-override.yaml"), encoding="utf-8") as f:
        cfg = build_landing(f.read())
    assert subgen.validate(cfg) == []
    assert [g["name"] for g in cfg["proxy-groups"]] == [
        subgen.EXIT_GROUP, subgen.TRANSIT_GROUP, "🔗 静态住宅IP 前置", "🔗 落地 前置", "🏠 静态住宅IP"]
    assert cfg["rules"][-1] == f"MATCH,{subgen.EXIT_GROUP}"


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


def test_bilibili_app_goes_direct_before_the_webrtc_rules():
    # its P2P acceleration uses STUN; proxied, it stalls and burns proxy traffic
    example = os.path.join(os.path.dirname(__file__), "..", "examples", "ai-residential-override.yaml")
    with open(example, encoding="utf-8") as f:
        admin = build_landing(f.read())["rules"]
    for rules, stun in ((build(subgen.DEFAULT_OVERRIDE)["rules"], "DOMAIN-KEYWORD,stun,节点选择"),
                        (admin, f"DOMAIN-KEYWORD,stun,{subgen.EXIT_GROUP}")):
        assert rules.index("PROCESS-NAME,tv.danmaku.bili,DIRECT") < rules.index(stun)
        assert rules.index("DOMAIN-SUFFIX,szbdyd.com,DIRECT") < rules.index("RULE-SET,cn,DIRECT")


def test_default_rules_send_ai_to_its_own_group_and_china_direct():
    cfg = build(subgen.DEFAULT_OVERRIDE)
    rules, g = cfg["rules"], groups(cfg)
    ai = g["🤖 AI"]
    assert ai["type"] == "select" and ai["proxies"][0] == "节点选择" and ai["include-all-proxies"]
    assert "🏠 静态住宅IP" not in subgen.DEFAULT_OVERRIDE and "✈️ 前置中转" not in subgen.DEFAULT_OVERRIDE
    # domestic AI stays direct, foreign AI beats the domestic lists, which beat the catch-all
    assert (rules.index("RULE-SET,ai_domestic,DIRECT") < rules.index("RULE-SET,ai_foreign,🤖 AI")
            < rules.index("RULE-SET,cn,DIRECT") < rules.index("RULE-SET,cn_ip,DIRECT"))
    assert rules.index("RULE-SET,global,节点选择") < rules.index("RULE-SET,cn,DIRECT")
    assert "PROCESS-NAME,ChatGPT,🤖 AI" in rules
    assert rules[-1] == "MATCH,节点选择"


def test_default_rules_show_only_the_main_and_ai_groups():
    cfg = build(subgen.DEFAULT_OVERRIDE)
    names = [g["name"] for g in cfg["proxy-groups"]]
    # 住宅 is chained in the fixture, so the groups it dials through stay (hidden groups would break it)
    assert names[0] == "节点选择" and names[-1] == "🤖 AI"
    for gone in ("自动选择", "故障转移", "机场A", "自建", "住宅"):
        assert gone not in names
    main_group = groups(cfg)["节点选择"]["proxies"]
    assert main_group == ["HK 01", "US", "SG home", "DIRECT"]
    assert subgen.validate(cfg) == []


def test_keep_drops_references_to_hidden_groups():
    cfg = build("keep-proxy-groups: ['节点选择']\nrules: ['MATCH,节点选择']")
    assert "自动选择" not in groups(cfg)["节点选择"]["proxies"]
    assert subgen.validate(cfg) == []


def test_default_rules_work_without_any_nodes():
    cfg = subgen.apply_override(subgen.base_config([], {}), subgen.parse_override(subgen.DEFAULT_OVERRIDE))
    assert subgen.validate(cfg) == []


@pytest.mark.parametrize("bad", ["- just a list", "rules: notalist", "rule-providers: [1]", "a: [unclosed"])
def test_bad_overrides_rejected(bad):
    with pytest.raises(subgen.OverrideError):
        subgen.parse_override(bad)
