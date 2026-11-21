#!/usr/bin/env python3
"""Put the files the server agent (app/agent/babel.sh) needs into the download dir.

Servers in mainland China usually cannot reach GitHub, so the agent downloads everything from this site:
the mihomo core for each CPU, the geo databases and the zashboard web panel. This script fetches them from
GitHub (run it on the SubHub server, which can), checks them against the sha256 digests GitHub publishes,
and writes agent-manifest.json next to them, which /api/agent/assets and /api/agent/config read.

    sudo python3 deploy/agent-assets.py                 # into /opt/subhub/downloads
    python3 deploy/agent-assets.py /tmp/dl --arch amd64 # only one CPU (used by CI)

Re-running it is cheap: files already present with the right digest are kept. Bump the versions below to
upgrade; agents pick up a new core with `sudo babel update`.
"""
import argparse
import hashlib
import json
import os
import shutil
import sys
import tempfile
import urllib.request

MIHOMO_VERSION = "v1.19.34"
ZASHBOARD_VERSION = "v3.30.0"
GEO_TAG = "latest"  # MetaCubeX/meta-rules-dat publishes one rolling release

# mihomo build per agent arch: the "compatible" amd64 build runs on CPUs without AVX2
MIHOMO_ASSET = {"amd64": "mihomo-linux-amd64-compatible-{v}.gz",
                "arm64": "mihomo-linux-arm64-{v}.gz",
                "armv7": "mihomo-linux-armv7-{v}.gz"}
GEO_ASSET = {"geoip": "geoip.dat", "geosite": "geosite.dat", "mmdb": "country.mmdb", "asn": "GeoLite2-ASN.mmdb"}
UI_ASSET = "dist-no-fonts.zip"  # system fonts are fine for the panel and the zip is 3 MB instead of 10


def release_assets(repo, tag):
    url = f"https://api.github.com/repos/{repo}/releases/tags/{tag}" if tag != "latest" \
        else f"https://api.github.com/repos/{repo}/releases/latest"
    req = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json", "User-Agent": "agent-assets"})
    if os.environ.get("GITHUB_TOKEN"):
        req.add_header("Authorization", f"Bearer {os.environ['GITHUB_TOKEN']}")
    with urllib.request.urlopen(req, timeout=30) as r:
        rel = json.load(r)
    return {a["name"]: a for a in rel["assets"]}


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch(asset, dest_dir, dest_name):
    """Download a release asset unless an identical copy is already there; return its sha256."""
    want = (asset.get("digest") or "").removeprefix("sha256:")
    dest = os.path.join(dest_dir, dest_name)
    if want and os.path.isfile(dest) and sha256(dest) == want:
        print(f"  已有 {dest_name}")
        return want
    print(f"  下载 {asset['name']}（{asset['size'] / 1e6:.1f} MB）")
    fd, tmp = tempfile.mkstemp(dir=dest_dir, prefix=".part-")
    try:
        with os.fdopen(fd, "wb") as out, urllib.request.urlopen(asset["browser_download_url"], timeout=300) as r:
            shutil.copyfileobj(r, out)
        got = sha256(tmp)
        if want and got != want:
            sys.exit(f"{asset['name']} 的 sha256 不一致：期望 {want}，实际 {got}")
        os.chmod(tmp, 0o644)
        os.replace(tmp, dest)
        return got
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("dir", nargs="?", default=os.environ.get("SUBHUB_DOWNLOAD_DIR", "/opt/subhub/downloads"))
    ap.add_argument("--arch", action="append", choices=sorted(MIHOMO_ASSET), help="只准备这些架构（可重复）")
    args = ap.parse_args()
    os.makedirs(args.dir, exist_ok=True)
    arches = args.arch or sorted(MIHOMO_ASSET)

    print(f"mihomo {MIHOMO_VERSION}")
    rel = release_assets("MetaCubeX/mihomo", MIHOMO_VERSION)
    core = {"version": MIHOMO_VERSION}
    for arch in arches:
        name = MIHOMO_ASSET[arch].format(v=MIHOMO_VERSION)
        core[arch] = {"file": name, "sha256": fetch(rel[name], args.dir, name)}

    print(f"geo 数据（meta-rules-dat {GEO_TAG}）")
    rel = release_assets("MetaCubeX/meta-rules-dat", GEO_TAG)
    geo = {}
    for key, name in GEO_ASSET.items():
        fetch(rel[name], args.dir, name)
        geo[key] = name

    print(f"面板 zashboard {ZASHBOARD_VERSION}")
    rel = release_assets("Zephyruso/zashboard", ZASHBOARD_VERSION)
    ui_name = f"zashboard-{ZASHBOARD_VERSION}.zip"
    fetch(rel[UI_ASSET], args.dir, ui_name)

    manifest = {"core": core, "geo": geo, "ui": {"file": ui_name, "version": ZASHBOARD_VERSION}}
    path = os.path.join(args.dir, "agent-manifest.json")
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    os.chmod(path + ".tmp", 0o644)
    os.replace(path + ".tmp", path)
    print(f"已写入 {path}")


if __name__ == "__main__":
    main()
