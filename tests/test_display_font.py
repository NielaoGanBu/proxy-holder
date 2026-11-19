"""The homepage headline font is a subset; make sure it still covers every headline character."""
import importlib.util
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_spec = importlib.util.spec_from_file_location("build_display_font", os.path.join(ROOT, "scripts", "build_display_font.py"))
bdf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bdf)


def test_headline_chars_parser():
    html = '<h1 class="hero-title"><span>多份，</span><em>链接</em></h1><h2 id="x" class="sec-title" data-rise>所有<br>来源</h2><h2 class="other">不算</h2>'
    assert bdf.headline_chars(html) == "".join(sorted(set("多份，链接所有来源")))


def test_font_covers_homepage_headlines():
    with open(bdf.CHARS_FILE, encoding="utf-8") as f:
        built = set(f.read().strip())
    needed = bdf.headline_chars()
    assert needed, "no headlines found in home.html"
    missing = "".join(c for c in needed if c not in built)
    assert not missing, "headline font is missing %r: run python3 scripts/build_display_font.py and bump ?v=N" % missing


def test_font_file_is_small_woff2():
    with open(bdf.FONT_FILE, "rb") as f:
        data = f.read()
    assert data[:4] == b"wOF2"
    assert len(data) < 100 * 1024


def test_font_version_matches_between_css_and_preload():
    static = os.path.join(ROOT, "app", "static")
    pat = re.compile(r"fonts/noto-serif-sc-black\.woff2\?v=(\d+)")
    with open(os.path.join(static, "home.css"), encoding="utf-8") as f:
        css = set(pat.findall(f.read()))
    with open(os.path.join(static, "home.html"), encoding="utf-8") as f:
        html = set(pat.findall(f.read()))
    assert len(css) == 1 and css == html
