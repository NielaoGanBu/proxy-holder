"""YAML a user supplies (subscriptions in 「我的节点」, override rules) must not exhaust the server's memory."""
import asyncio
import json
import os
import subprocess
import sys
import textwrap
import time

import pytest

import links
import subgen
import yamlguard

APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app")


def laughs(levels=9, width=10):
    """A few hundred bytes that expand to width**levels elements ("billion laughs")."""
    lines = ["a0: &a0 [" + ", ".join(["x"] * width) + "]"]
    for i in range(1, levels):
        lines.append(f"a{i}: &a{i} [" + ", ".join([f"*a{i - 1}"] * width) + "]")
    return "\n".join(lines), f"*a{levels - 1}"


def bomb_subscription():
    head, top = laughs()
    return head + "\nproxies:\n  - {name: n, type: ss, server: 203.0.113.1, port: 1, cipher: aes-128-gcm, " \
                  f"password: p, x: {top}}}\n"


def test_alias_bomb_in_a_subscription_is_refused_quickly():
    text = bomb_subscription()
    assert len(text) < 1000
    t = time.time()
    with pytest.raises(yamlguard.YAMLTooLarge):
        links.parse_content(text)
    assert time.time() - t < 5


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="needs RLIMIT_AS")
def test_alias_bomb_fails_cleanly_under_a_memory_cap():
    # before the fix this died with MemoryError (or got the server OOM-killed) once the nodes were json.dumps'ed
    code = textwrap.dedent(f"""
        import json, resource, sys
        resource.setrlimit(resource.RLIMIT_AS, (256 * 1024 * 1024,) * 2)
        sys.path.insert(0, {APP!r})
        import links, yamlguard
        try:
            json.dumps(links.parse_content(sys.stdin.read()))
        except yamlguard.YAMLTooLarge:
            print("refused")
    """)
    r = subprocess.run([sys.executable, "-c", code], input=bomb_subscription(), capture_output=True, text=True,
                       timeout=60)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == "refused"


def test_recursive_anchor_is_refused():
    with pytest.raises(yamlguard.YAMLTooLarge, match="循环"):
        yamlguard.safe_load("a: &a [1, *a]")
    with pytest.raises(yamlguard.YAMLTooLarge, match="循环"):
        yamlguard.safe_load("a: &a {b: *a}")


def test_deep_nesting_is_refused():
    with pytest.raises(yamlguard.YAMLTooLarge, match="嵌套"):
        yamlguard.safe_load("[" * 200 + "]" * 200)
    assert yamlguard.safe_load("[" * 20 + "]" * 20) == eval("[" * 20 + "]" * 20)


def test_plain_size_limits():
    with pytest.raises(yamlguard.YAMLTooLarge):
        yamlguard.safe_load("[" + ", ".join(["x"] * 20) + "]", max_nodes=10)
    with pytest.raises(yamlguard.YAMLTooLarge):
        yamlguard.safe_load("a: " + "x" * 100, max_chars=50)
    # one alias is charged the whole size of what it points at
    with pytest.raises(yamlguard.YAMLTooLarge):
        yamlguard.safe_load("a: &a [" + ", ".join(["x"] * 8) + "]\nb: [*a, *a]", max_nodes=20)
    assert yamlguard.safe_load("a: &a [" + ", ".join(["x"] * 8) + "]\nb: [*a]", max_nodes=30)["b"] == [["x"] * 8]


def test_ordinary_anchors_and_merge_keys_still_work():
    text = """
base: &base {type: ss, cipher: aes-128-gcm, password: p, port: 1}
proxies:
  - {<<: *base, name: A, server: a.example.com}
  - {<<: *base, name: B, server: b.example.com, port: 2}
"""
    ps = {p["name"]: p for p in links.parse_content(text)}
    assert ps["A"]["cipher"] == "aes-128-gcm" and ps["A"]["port"] == 1
    assert ps["B"]["port"] == 2 and ps["B"]["server"] == "b.example.com"
    assert yamlguard.safe_load("a: 1\nb: [x, y]") == {"a": 1, "b": ["x", "y"]}
    assert yamlguard.safe_load("") is None


def test_yaml_syntax_errors_still_fall_back_to_share_links():
    # a broken YAML document is not "too large": share links and base64 keep working
    assert links.parse_content("ss://YWVzLTI1Ni1nY206cGFzcw@d.example.com:8388#SS\n: : [") != []


def test_alias_bomb_in_override_rules_is_an_override_error():
    head, top = laughs()
    # keep-proxy-groups used to str() every entry, which expanded the whole structure
    with pytest.raises(subgen.OverrideError, match="过大"):
        subgen.parse_override(f"{head}\nkeep-proxy-groups: [{top}]\n")


def test_user_source_records_a_clear_error_and_keeps_its_nodes():
    pytest.importorskip("httpx")
    import db
    import engine

    db.init()
    good = [{"name": "old", "type": "ss", "server": "203.0.113.9", "port": 1}]
    sid = db.x("insert into sources(name,kind,content,proxies,owner_id,enabled,created_at) "
               "values('mine','links',?,?,1,1,0)", (bomb_subscription(), json.dumps(good)))
    try:
        count, err = asyncio.run(engine.fetch_source(db.one("select * from sources where id=?", (sid,))))
        assert count == 0 and err.startswith("内容展开后超过")
        row = db.one("select * from sources where id=?", (sid,))
        assert json.loads(row["proxies"]) == good and row["last_error"] == err
    finally:
        db.x("delete from sources where id=?", (sid,))
