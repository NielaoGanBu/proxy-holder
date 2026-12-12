"""Reload the last generated site config into a cold remote mihomo."""

import json
import urllib.request
from pathlib import Path

import yaml


def main():
    path = Path("/opt/subhub/data/mihomo-shanghai/config.yaml")
    if not path.exists():
        return  # Babel Host has not generated its first config yet.
    config = path.read_text(encoding="utf-8")
    parsed = yaml.safe_load(config)
    if not parsed["proxies"]:
        return

    base = "http://127.0.0.1:19097"
    headers = {
        "Authorization": "Bearer " + parsed["secret"],
        "Content-Type": "application/json",
    }
    group = urllib.request.Request(base + "/group/__SUBHUB_ALL__", headers=headers)
    with urllib.request.urlopen(group, timeout=5) as response:
        members = json.load(response)["all"]
    if members != ["DIRECT"]:
        return

    payload = json.dumps({"payload": config}, ensure_ascii=False).encode()
    request = urllib.request.Request(base + "/configs?force=true", payload, headers, method="PUT")
    with urllib.request.urlopen(request, timeout=10) as response:
        if response.status != 204:
            raise RuntimeError(f"Remote configuration returned HTTP {response.status}")
    print(f"Restored remote checker with {len(parsed['proxies'])} nodes")


if __name__ == "__main__":
    main()
