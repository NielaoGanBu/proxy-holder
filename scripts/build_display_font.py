"""Build the homepage display font: Noto Serif SC Black, cut down to the headline characters.

The homepage headlines (.hero-title / .sec-title / .cta-title) use Noto Serif SC at weight 900.
A full CJK font is several MB, so we ship only the glyphs those headlines use (~10-20 KB woff2).
Google Fonts does the subsetting for us via the css2 `text=` parameter, so this needs only the
standard library.

Run it again whenever headline copy in app/static/home.html changes, then bump the `?v=N` on the
font URL in home.css and home.html. tests/test_display_font.py fails while the font is stale.

    python3 scripts/build_display_font.py
"""
import os
import re
import sys
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOME = os.path.join(ROOT, "app", "static", "home.html")
FONT_DIR = os.path.join(ROOT, "app", "static", "fonts")
FONT_FILE = os.path.join(FONT_DIR, "noto-serif-sc-black.woff2")
CHARS_FILE = os.path.join(FONT_DIR, "noto-serif-sc-black.chars.txt")
LICENSE_FILE = os.path.join(FONT_DIR, "OFL.txt")

FAMILY = "Noto Serif SC:wght@900"
LICENSE_URL = "https://raw.githubusercontent.com/google/fonts/main/ofl/notoserifsc/OFL.txt"
# Google Fonts picks the file format from the User-Agent; a current browser UA gets woff2.
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"

HEADLINE_RE = re.compile(
    r'<(h[1-6])\b[^>]*\bclass="[^"]*\b(?:hero|sec|cta)-title\b[^"]*"[^>]*>(.*?)</\1>', re.S
)


def headline_chars(html=None):
    """Every character the display font has to cover, sorted and de-duplicated."""
    if html is None:
        with open(HOME, encoding="utf-8") as f:
            html = f.read()
    text = "".join(re.sub(r"<[^>]+>", "", inner) for _, inner in HEADLINE_RE.findall(html))
    return "".join(sorted({c for c in text if not c.isspace()}))


def _get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def main():
    chars = headline_chars()
    if not chars:
        sys.exit("no headline text found in home.html")
    query = urllib.parse.urlencode({"family": FAMILY, "text": chars, "display": "swap"})
    css = _get("https://fonts.googleapis.com/css2?" + query).decode()
    urls = re.findall(r"url\((https://fonts\.gstatic\.com/[^)]+)\)", css)
    if len(urls) != 1:
        sys.exit("expected exactly one font file from Google Fonts, got %d:\n%s" % (len(urls), css))
    font = _get(urls[0])
    if font[:4] != b"wOF2":
        sys.exit("Google Fonts did not return a woff2 file")

    os.makedirs(FONT_DIR, exist_ok=True)
    with open(FONT_FILE, "wb") as f:
        f.write(font)
    with open(CHARS_FILE, "w", encoding="utf-8") as f:
        f.write(chars + "\n")
    if not os.path.exists(LICENSE_FILE):
        with open(LICENSE_FILE, "wb") as f:
            f.write(_get(LICENSE_URL))

    print("%d characters, %.1f KB -> %s" % (len(chars), len(font) / 1024, os.path.relpath(FONT_FILE, ROOT)))
    print("Remember to bump ?v=N on the font URL in home.css and home.html.")


if __name__ == "__main__":
    main()
