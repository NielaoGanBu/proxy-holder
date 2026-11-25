"""Build per-user mihomo/Clash subscription configs and apply user overrides."""
import copy
import re

import yaml

MAIN_GROUP = "节点选择"
AUTO_GROUP = "自动选择"
FALLBACK_GROUP = "故障转移"
TRANSIT_GROUP = "✈️ 前置中转"
EXIT_GROUP = "🌐 出口"
TEST_URL = "https://www.gstatic.com/generate_204"
UDP_CAPABLE = {"ss", "vmess", "vless", "trojan", "anytls", "hysteria", "hysteria2", "tuic", "socks5", "wireguard"}
BUILTIN_TARGETS = {"DIRECT", "REJECT", "REJECT-DROP", "PASS", "COMPATIBLE"}
LIST_KEYS = ("prepend-rules", "append-rules", "prepend-proxy-groups", "append-proxy-groups",
             "prepend-proxies", "append-proxies", "keep-proxy-groups")

RS = "https://github.com/MetaCubeX/meta-rules-dat/raw/meta/geo"

DEFAULT_OVERRIDE = f"""# 覆写规则（YAML），会合并到订阅生成的配置里。
# 可用代理组：{MAIN_GROUP} / {AUTO_GROUP} / {FALLBACK_GROUP} / 各节点来源名称
#
#   rules:            整体替换默认规则
#   prepend-rules:    插到规则最前面（优先级最高）
#   append-rules:     追加到规则末尾（排在 MATCH 后面的规则不会生效）
#   rule-providers:   规则集，和默认的合并
#   append-proxy-groups / prepend-proxy-groups: 添加自定义代理组
#   keep-proxy-groups: 只保留列出的代理组，其余自动生成的组隐藏（组内节点仍会自动更新）
#   其它顶层键（如 dns、mode）直接覆盖

prepend-rules:
  # 例：让某个网站直连 / 走代理
  # - DOMAIN-SUFFIX,example.com,DIRECT
  # - DOMAIN-KEYWORD,openai,{MAIN_GROUP}

rule-providers:
  private:     {{type: http, behavior: domain, format: mrs, interval: 86400, proxy: {MAIN_GROUP}, path: ./ruleset/private.mrs,     url: "{RS}/geosite/private.mrs"}}
  ads:         {{type: http, behavior: domain, format: mrs, interval: 86400, proxy: {MAIN_GROUP}, path: ./ruleset/ads.mrs,         url: "{RS}/geosite/category-ads-all.mrs"}}
  ai:          {{type: http, behavior: domain, format: mrs, interval: 86400, proxy: {MAIN_GROUP}, path: ./ruleset/ai.mrs,          url: "{RS}/geosite/category-ai-!cn.mrs"}}
  global:      {{type: http, behavior: domain, format: mrs, interval: 86400, proxy: {MAIN_GROUP}, path: ./ruleset/global.mrs,      url: "{RS}/geosite/geolocation-!cn.mrs"}}
  cn:          {{type: http, behavior: domain, format: mrs, interval: 86400, proxy: {MAIN_GROUP}, path: ./ruleset/cn.mrs,          url: "{RS}/geosite/cn.mrs"}}
  telegram_ip: {{type: http, behavior: ipcidr, format: mrs, interval: 86400, proxy: {MAIN_GROUP}, path: ./ruleset/telegram_ip.mrs, url: "{RS}/geoip/telegram.mrs"}}
  cn_ip:       {{type: http, behavior: ipcidr, format: mrs, interval: 86400, proxy: {MAIN_GROUP}, path: ./ruleset/cn_ip.mrs,       url: "{RS}/geoip/cn.mrs"}}

rules:
  - RULE-SET,private,DIRECT
  - RULE-SET,ads,REJECT
  # WebRTC 防泄露：泄露检测站点和 STUN/TURN 必须排在国内规则前面走代理。
  # 国内 STUN（如 stun.miwifi.com）在 cn 规则集里，被判成 DIRECT 后浏览器会从本地网络直连，真实 IP 就暴露了。
  - DOMAIN-SUFFIX,browserleaks.com,{MAIN_GROUP}
  - DOMAIN-SUFFIX,browserleaks.org,{MAIN_GROUP}
  - DOMAIN-SUFFIX,browserleaks.net,{MAIN_GROUP}
  - DOMAIN-SUFFIX,ipleak.net,{MAIN_GROUP}
  - DOMAIN-SUFFIX,dnsleaktest.com,{MAIN_GROUP}
  - DOMAIN-SUFFIX,whatismyipaddress.com,{MAIN_GROUP}
  - DOMAIN-SUFFIX,ip.sb,{MAIN_GROUP}
  - DOMAIN-KEYWORD,stun,{MAIN_GROUP}
  - DOMAIN-KEYWORD,turn,{MAIN_GROUP}
  - AND,((NETWORK,UDP),(DST-PORT,3478)),{MAIN_GROUP}
  - AND,((NETWORK,UDP),(DST-PORT,5349)),{MAIN_GROUP}
  - AND,((NETWORK,UDP),(DST-PORT,19302)),{MAIN_GROUP}
  - RULE-SET,ai,{MAIN_GROUP}
  - RULE-SET,global,{MAIN_GROUP}
  - RULE-SET,cn,DIRECT
  - RULE-SET,telegram_ip,{MAIN_GROUP},no-resolve
  - GEOIP,private,DIRECT,no-resolve
  - RULE-SET,cn_ip,DIRECT
  - MATCH,{MAIN_GROUP}
"""

BASE = {
    "mixed-port": 7890,
    "allow-lan": False,
    "mode": "rule",
    "log-level": "info",
    "ipv6": False,
    "unified-delay": True,
    "tcp-concurrent": True,
    "dns": {
        "enable": True,
        "ipv6": False,
        "enhanced-mode": "fake-ip",
        "fake-ip-range": "198.18.0.1/16",
        "fake-ip-filter": ["*.lan", "*.local", "localhost.ptlogin2.qq.com", "+.msftconnecttest.com"],
        "default-nameserver": ["223.5.5.5", "119.29.29.29"],
        "nameserver": ["https://doh.pub/dns-query", "https://dns.alidns.com/dns-query"],
    },
}


class OverrideError(ValueError):
    pass


def parse_override(text):
    if not (text or "").strip():
        return {}
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as e:
        raise OverrideError(f"YAML 格式错误：{e}") from e
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise OverrideError("覆写内容的最外层必须是键值对（例如 rules: ...）")
    for k in LIST_KEYS + ("rules", "proxy-groups", "proxies"):
        if k in data and data[k] is not None and not isinstance(data[k], list):
            raise OverrideError(f"{k} 必须是列表")
    if "rule-providers" in data and data["rule-providers"] is not None and not isinstance(data["rule-providers"], dict):
        raise OverrideError("rule-providers 必须是键值对")
    return data


def _deep_merge(a, b):
    out = dict(a)
    for k, v in b.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def via_group_name(source_name):
    """Name of a chained source's own first-hop group: "🏠 静态住宅IP" -> "🔗 静态住宅IP 前置"."""
    core = re.sub(r"^[^\w]+", "", source_name).strip() or source_name
    return f"🔗 {core} 前置"


def base_config(nodes, sources):
    """nodes: list of (source_id, proxy dict) with unique names.
    sources: {id: {"name": str, "chain": 0/1, "exclusive": 0/1, "via": [node names]}}.

    chain     -> the source's nodes connect through TRANSIT_GROUP (mihomo dialer-proxy)
    via       -> with chain: instead connect through a fallback group of these nodes, tried in
                 order, with TRANSIT_GROUP as the last resort
    exclusive -> the source's nodes stay out of the automatic groups, so they are only
                 used when a rule or the user picks them explicitly

    With any chained source there is also EXIT_GROUP, a manual pick for where ordinary traffic
    leaves: TRANSIT_GROUP itself, or a chained, non-exclusive node (a landing server) reached
    through its first hop. Landing nodes cannot sit in TRANSIT_GROUP: they dial through it.
    """
    cfg = copy.deepcopy(BASE)
    proxies, chained, exclusive = [], set(), set()
    for sid, p in nodes:
        src = sources.get(sid, {})
        p = {k: v for k, v in p.items() if k != "dialer-proxy"}  # upstream chain refs would dangle
        # mihomo skips a rule for UDP when the chosen node lacks `udp: true` and silently falls back to
        # DIRECT; many panels (S-UI included) omit the flag, so default it on for UDP-capable protocols
        if p.get("type") in UDP_CAPABLE:
            p.setdefault("udp", True)
        if src.get("chain"):
            p["dialer-proxy"] = TRANSIT_GROUP
            chained.add(p["name"])
        if src.get("exclusive"):
            exclusive.add(p["name"])
        proxies.append(p)
    names = [p["name"] for p in proxies]
    taken = set(names) | {MAIN_GROUP, AUTO_GROUP, FALLBACK_GROUP, TRANSIT_GROUP, EXIT_GROUP} | BUILTIN_TARGETS
    src_groups = []
    for sid, src in sources.items():
        members = [p["name"] for (s, _), p in zip(nodes, proxies) if s == sid]
        if not members:
            continue
        gname = src["name"]
        while gname in taken:
            gname += " 组"
        taken.add(gname)
        src_groups.append({"name": gname, "type": "select" if len(members) == 1 else "url-test",
                           "proxies": members,
                           **({} if len(members) == 1 else {"url": TEST_URL, "interval": 300, "tolerance": 50})})
    via_groups = []
    for sid, src in sources.items():
        if not src.get("chain"):
            continue
        # a chained node as a first hop would chain twice (or loop), so only plain nodes qualify
        hops = [n for n in dict.fromkeys(src.get("via") or []) if n in names and n not in chained]
        own = [p for (s, _), p in zip(nodes, proxies) if s == sid]
        if not hops or not own:
            continue
        gname = via_group_name(src["name"])
        while gname in taken:
            gname += " 组"
        taken.add(gname)
        via_groups.append({"name": gname, "type": "fallback", "proxies": hops + [TRANSIT_GROUP],
                           "url": TEST_URL, "interval": 300})
        for p in own:
            p["dialer-proxy"] = gname
    test = {"url": TEST_URL, "interval": 300}
    pool = [n for n in names if n not in exclusive] or names or ["DIRECT"]
    groups = [
        {"name": MAIN_GROUP, "type": "select",
         "proxies": [AUTO_GROUP, FALLBACK_GROUP] + [g["name"] for g in src_groups] + names + ["DIRECT"]},
        {"name": AUTO_GROUP, "type": "url-test", "proxies": pool, "tolerance": 50, **test},
        {"name": FALLBACK_GROUP, "type": "fallback", "proxies": pool, **test},
    ]
    if chained:
        transit = [n for n in names if n not in chained and n not in exclusive] or ["DIRECT"]
        landing = [n for n in names if n in chained and n not in exclusive]
        groups.append({"name": EXIT_GROUP, "type": "select", "proxies": [TRANSIT_GROUP] + landing})
        # manual pick: the first node in the admin's order is the default, the user switches in the client
        groups.append({"name": TRANSIT_GROUP, "type": "select", "proxies": transit})
        groups += via_groups
    cfg["proxies"] = proxies
    cfg["proxy-groups"] = groups + src_groups
    cfg["rules"] = [f"MATCH,{MAIN_GROUP}"]
    return cfg


def apply_override(cfg, ov):
    cfg = copy.deepcopy(cfg)
    for k, v in ov.items():
        if k in LIST_KEYS or v is None:
            continue
        if isinstance(v, dict) and isinstance(cfg.get(k), dict):
            cfg[k] = _deep_merge(cfg[k], v)
        else:
            cfg[k] = copy.deepcopy(v)
    cfg["proxies"] = (ov.get("prepend-proxies") or []) + cfg.get("proxies", []) + (ov.get("append-proxies") or [])
    keep = ov.get("keep-proxy-groups")
    if keep:
        # hide the generated groups the user does not want; their membership stays dynamic
        keep = {str(n) for n in keep}
        # a group a node dials through must stay, or that node cannot connect at all
        by_name = {g.get("name"): g for g in cfg.get("proxy-groups", []) if isinstance(g, dict)}
        need = [p.get("dialer-proxy") for p in cfg["proxies"] if isinstance(p, dict) and p.get("dialer-proxy")]
        while need:
            n = need.pop()
            if n in by_name and n not in keep:
                keep.add(n)
                need += [m for m in by_name[n].get("proxies") or [] if m in by_name]
        cfg["proxy-groups"] = [g for g in cfg.get("proxy-groups", []) if g.get("name") in keep]
    cfg["proxy-groups"] = ((ov.get("prepend-proxy-groups") or []) + cfg.get("proxy-groups", [])
                           + (ov.get("append-proxy-groups") or []))
    cfg["rules"] = (ov.get("prepend-rules") or []) + (cfg.get("rules") or []) + (ov.get("append-rules") or [])
    if not cfg.get("rule-providers"):
        cfg.pop("rule-providers", None)
    return cfg


def validate(cfg):
    """Return a list of human-readable warnings about references that will not resolve."""
    warns = []
    groups = {g.get("name") for g in cfg.get("proxy-groups", []) if isinstance(g, dict)}
    proxies = {p.get("name") for p in cfg.get("proxies", []) if isinstance(p, dict)}
    targets = groups | proxies | BUILTIN_TARGETS
    providers = set((cfg.get("rule-providers") or {}).keys())
    for g in cfg.get("proxy-groups", []):
        for m in g.get("proxies") or []:
            if m not in targets:
                warns.append(f"代理组「{g.get('name')}」引用了不存在的节点或组：{m}")
    for p in cfg.get("proxies", []):
        d = p.get("dialer-proxy") if isinstance(p, dict) else None
        if d and d not in groups | proxies:
            warns.append(f"节点「{p.get('name')}」的前置（dialer-proxy）不存在：{d}")
    has_match = False
    for i, r in enumerate(cfg.get("rules") or []):
        if not isinstance(r, str):
            warns.append(f"第 {i + 1} 条规则不是字符串")
            continue
        parts = [s.strip() for s in r.split(",")]
        kind = parts[0].upper()
        if kind in ("AND", "OR", "NOT", "SUB-RULE"):
            continue
        if kind == "MATCH":
            has_match = True
            target = parts[1] if len(parts) > 1 else ""
        else:
            if len(parts) < 3:
                warns.append(f"规则格式不完整：{r}")
                continue
            target = parts[2]
            if kind == "RULE-SET" and parts[1] not in providers:
                warns.append(f"规则集不存在：{parts[1]}（{r}）")
        if target not in targets:
            warns.append(f"规则指向的代理组不存在：{target}（{r}）")
    if not has_match:
        warns.append("没有 MATCH 兜底规则，未匹配的流量会直连")
    return warns


def dump(cfg):
    order = [k for k in cfg if k not in ("proxies", "proxy-groups", "rule-providers", "rules")]
    order += [k for k in ("proxies", "proxy-groups", "rule-providers", "rules") if k in cfg]
    return yaml.safe_dump({k: cfg[k] for k in order}, allow_unicode=True, sort_keys=False, width=1000)
