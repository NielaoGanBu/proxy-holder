import base64

import links

SAMPLES = """anytls://pw123@a.example.com:443?sni=a.example.com#US%20A
vless://11111111-2222-3333-4444-555555555555@b.example.com:443?security=reality&sni=www.apple.com&pbk=KEY&sid=ab&fp=chrome&type=tcp&flow=xtls-rprx-vision#R1
hysteria2://pass@c.example.com:443,20000-30000?sni=c.example.com&obfs=salamander&obfs-password=x#HY
ss://YWVzLTI1Ni1nY206cGFzcw@d.example.com:8388#SS
trojan://tp@e.example.com:443?type=ws&host=e.example.com&path=%2Fws#TJ
tuic://uuid:pw@f.example.com:443?congestion_control=bbr&alpn=h3&sni=f.example.com#TU"""


def by_name(ps):
    return {p["name"]: p for p in ps}


def test_share_links():
    ps = by_name(links.parse_content(SAMPLES))
    assert set(ps) == {"US A", "R1", "HY", "SS", "TJ", "TU"}
    assert ps["US A"]["type"] == "anytls" and ps["US A"]["password"] == "pw123"
    assert ps["R1"]["reality-opts"] == {"public-key": "KEY", "short-id": "ab"}
    assert ps["R1"]["flow"] == "xtls-rprx-vision"
    assert ps["HY"]["port"] == 443 and ps["HY"]["ports"] == "443,20000-30000"
    assert ps["SS"]["cipher"] == "aes-256-gcm" and ps["SS"]["password"] == "pass"
    assert ps["TJ"]["ws-opts"] == {"path": "/ws", "headers": {"Host": "e.example.com"}}
    assert ps["TU"]["alpn"] == ["h3"]


def test_base64_subscription():
    encoded = base64.b64encode(SAMPLES.encode()).decode()
    assert len(links.parse_content(encoded)) == 6


def test_clash_yaml_and_invalid_entries():
    text = """proxies:
  - {name: ok, type: ss, server: x.example.com, port: 1, cipher: aes-128-gcm, password: p}
  - {name: no-server, type: ss, port: 1}
"""
    assert [p["name"] for p in links.parse_content(text)] == ["ok"]


def test_ss2022_plain_userinfo():
    p = links.parse_uri("ss://2022-blake3-aes-128-gcm:abc%3D%3D@g.example.com:8388#X")
    assert p["cipher"] == "2022-blake3-aes-128-gcm" and p["password"] == "abc=="


def test_garbage_is_ignored():
    assert links.parse_content("") == []
    assert links.parse_content("vmess://not-base64\nhello") == []
