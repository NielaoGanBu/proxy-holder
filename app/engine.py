"""Source fetching, node list assembly, mihomo-backed health checks and alerting."""
import asyncio
import json
import os
import re
import time
import urllib.parse as up

import httpx
import yaml

import db
import mailer
import links
import tcp_probe

MIHOMO_API = os.environ.get("SUBHUB_MIHOMO_API", "http://127.0.0.1:9097")
MIHOMO_DIR = os.environ.get("SUBHUB_MIHOMO_DIR", "/opt/subhub/data/mihomo")
ALL_GROUP = "__SUBHUB_ALL__"
FETCH_UA = "clash.meta/1.19 mihomo/1.19 SubHub"
HISTORY_LEN = 60
TCP_WINDOW = 30
TCP_PROBE_CONFIG = os.environ.get("SUBHUB_TCP_PROBE_SSH_CONFIG", "")

_check_lock = asyncio.Lock()
_sync_lock = asyncio.Lock()
_wake = asyncio.Event()
state = {"last_round": 0, "last_refresh": 0, "running": False, "mihomo_error": "", "tcp_probe_available": None}


# ---------- sources ----------

async def fetch_source(src):
    """Fetch/parse one source and store its proxies. Returns (count, error)."""
    try:
        if src["kind"] == "sub":
            async with httpx.AsyncClient(timeout=25, follow_redirects=True, headers={"User-Agent": FETCH_UA}) as c:
                r = await c.get(src["url"])
                r.raise_for_status()
                proxies = links.parse_content(r.content)
        else:
            proxies = links.parse_content(src["content"])
        if not proxies:
            raise ValueError("没有解析到任何节点")
        db.x("update sources set proxies=?, last_fetch=?, last_error='' where id=?",
             (json.dumps(proxies, ensure_ascii=False), int(time.time()), src["id"]))
        return len(proxies), ""
    except Exception as e:  # keep the last good node list on failure
        err = f"{type(e).__name__}: {e}"[:300]
        db.x("update sources set last_fetch=?, last_error=? where id=?", (int(time.time()), err, src["id"]))
        db.log_event("warn", f"节点来源「{src['name']}」更新失败：{err}")
        return 0, err


async def refresh_all():
    for src in db.q("select * from sources where enabled=1"):
        await fetch_source(src)
    state["last_refresh"] = int(time.time())
    await sync_mihomo()


def current_nodes():
    """Return [(key, source_id, proxy)] with globally unique proxy names."""
    out, used = [], set()
    custom = {r["key"]: r["name"] for r in db.q("select key, name from node_names")}
    for src in db.q("select * from sources where enabled=1 order by id"):
        try:
            rx = re.compile(src["exclude"], re.I) if src["exclude"].strip() else None
        except re.error:
            rx = None
        seen = {}
        for p in db.loads(src["proxies"], []):
            orig = str(p.get("name", "")).strip()
            if not orig or (rx and rx.search(orig)):
                continue
            seen[orig] = seen.get(orig, 0) + 1
            key = f"{src['id']}:{orig}" + (f"#{seen[orig]}" if seen[orig] > 1 else "")
            base = custom.get(key) or orig  # admin-chosen display name, keyed by the original
            name = base
            n = 2
            while name in used:
                name = f"{base} ({src['name']}{'' if n == 2 else ' ' + str(n - 1)})"
                n += 1
            used.add(name)
            q = dict(p)
            q["name"] = name
            out.append((key, src["id"], q))
    # admin-defined order first; nodes never placed (e.g. newly imported) follow in their natural order
    pos = {r["key"]: r["pos"] for r in db.q("select key, pos from node_order")}
    if pos:
        natural = {t[0]: i for i, t in enumerate(out)}
        out.sort(key=lambda t: (0, pos[t[0]]) if t[0] in pos else (1, natural[t[0]]))
    return out


# ---------- mihomo ----------

def _headers():
    return {"Authorization": f"Bearer {db.get_setting('mihomo_secret')}"}


def mihomo_config(nodes):
    # the checker tests every node directly from the server; chain settings only apply to client configs
    proxies = [{k: v for k, v in p.items() if k != "dialer-proxy"} for _, _, p in nodes]
    cfg = {
        "mode": "rule",
        "log-level": "warning",
        "ipv6": True,
        "allow-lan": False,
        "geo-auto-update": False,
        "external-controller": MIHOMO_API.split("://", 1)[1],
        "secret": db.get_setting("mihomo_secret"),
        "profile": {"store-selected": False, "store-fake-ip": False},
        "proxies": proxies,
        "proxy-groups": [{"name": ALL_GROUP, "type": "select", "proxies": [p["name"] for p in proxies] or ["DIRECT"]}],
        "rules": ["MATCH,DIRECT"],
    }
    return yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False)


async def sync_mihomo():
    async with _sync_lock:
        nodes = current_nodes()
        text = mihomo_config(nodes)
        os.makedirs(MIHOMO_DIR, exist_ok=True)
        path = os.path.join(MIHOMO_DIR, "config.yaml")
        with open(path + ".tmp", "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(path + ".tmp", path)
        try:
            async with httpx.AsyncClient(timeout=30) as c:
                r = await c.put(f"{MIHOMO_API}/configs?force=true", json={"payload": text}, headers=_headers())
                if r.status_code >= 400:
                    raise RuntimeError(r.text[:300])
            state["mihomo_error"] = ""
        except Exception as e:
            state["mihomo_error"] = str(e)[:300]
            db.log_event("error", f"测速内核加载配置失败：{state['mihomo_error']}")
        # forget status rows for nodes that no longer exist
        keys = {k for k, _, _ in nodes}
        for row in db.q("select key from node_status"):
            if row["key"] not in keys:
                db.x("delete from node_status where key=?", (row["key"],))
        for k, sid, p in nodes:
            db.x("insert into node_status(key,source_id,name,type,server) values(?,?,?,?,?) "
                 "on conflict(key) do update set source_id=excluded.source_id, name=excluded.name, "
                 "type=excluded.type, server=excluded.server",
                 (k, sid, p["name"], p.get("type", ""), f"{p.get('server')}:{p.get('port')}"))


async def _delay_all(names, url, timeout):
    res = {}
    params = {"url": url, "timeout": str(timeout)}
    async with httpx.AsyncClient(timeout=timeout / 1000 + 20) as c:
        try:
            await c.get(f"{MIHOMO_API}/version", headers=_headers())
        except httpx.HTTPError:
            return None
        try:
            r = await c.get(f"{MIHOMO_API}/group/{up.quote(ALL_GROUP, safe='')}/delay", params=params, headers=_headers())
            if r.status_code == 200 and isinstance(r.json(), dict):
                res = {k: int(v) for k, v in r.json().items() if isinstance(v, (int, float)) and v > 0}
        except (httpx.HTTPError, ValueError):
            res = {}
        sem = asyncio.Semaphore(8)

        async def one(name):
            async with sem:
                try:
                    r = await c.get(f"{MIHOMO_API}/proxies/{up.quote(name, safe='')}/delay", params=params, headers=_headers())
                    d = r.json().get("delay") if r.status_code == 200 else None
                    if d:
                        res[name] = int(d)
                except (httpx.HTTPError, ValueError):
                    pass

        # retry every node the group test missed, individually
        await asyncio.gather(*(one(n) for n in names if n not in res))
    return res


async def check_round():
    if _check_lock.locked():
        return
    async with _check_lock:
        state["running"] = True
        try:
            await _check_round()
            await _check_tcp_targets()
        finally:
            state["running"] = False
            state["last_round"] = int(time.time())


async def _check_round():
    rows = db.q("select * from node_status")
    if not rows:
        return
    url = db.get_setting("test_url")
    timeout = db.get_int("test_timeout", 5000)
    threshold = max(1, db.get_int("fail_threshold", 3))
    results = await _delay_all([r["name"] for r in rows], url, timeout)
    if results is None:
        db.log_event("warn", "测速内核无法访问，本轮检测跳过")
        return
    if not results and len(rows) >= 3:
        db.log_event("warn", "本轮所有节点都检测失败，可能是服务器自身网络异常，本轮不计入")
        return
    now = int(time.time())
    went_down, recovered = [], []
    for r in rows:
        hist = db.loads(r["history"], [])
        d = results.get(r["name"])
        hist = (hist + [d or 0])[-HISTORY_LEN:]
        status, fails, changed = r["status"], r["fail_count"], r["last_change"]
        if d:
            if status == "down":
                recovered.append((r, d))
            if status != "up":
                changed = now
            status, fails = "up", 0
        else:
            fails += 1
            if fails >= threshold:
                if status != "down":
                    # only alert for nodes that used to work; never-working new nodes go down quietly
                    if status in ("up", "warn"):
                        went_down.append(r)
                    status, changed = "down", now
            elif status == "up":
                status, changed = "warn", now
        db.x("update node_status set status=?, latency=?, fail_count=?, last_check=?, last_change=?, history=? where key=?",
             (status, d, fails, now, changed or now, json.dumps(hist), r["key"]))
    await _alert(went_down, recovered, threshold)


async def _tcp_batch(targets, timeout_ms):
    try:
        process = await asyncio.create_subprocess_exec(
            "ssh", "-F", TCP_PROBE_CONFIG, "-o", "BatchMode=yes", "-o", "ConnectTimeout=8",
            "-T", "babel-tcp-probe",
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
        )
    except OSError:
        return None
    try:
        payload = json.dumps({"targets": targets, "timeout_ms": timeout_ms}).encode()
        budget = ((len(targets) + 7) // 8) * (timeout_ms / 1000 + 1) + 15
        stdout, _ = await asyncio.wait_for(process.communicate(payload), timeout=budget)
    except (TimeoutError, asyncio.CancelledError, OSError) as exc:
        if process.returncode is None:
            try:
                process.kill()
            except ProcessLookupError:
                pass
        await process.wait()
        if isinstance(exc, asyncio.CancelledError):
            raise
        return None
    if process.returncode:
        return None
    samples = db.loads(stdout, None)
    if isinstance(samples, list) and len(samples) == len(targets):
        return samples
    return None


async def _check_tcp_targets():
    if not TCP_PROBE_CONFIG:
        return
    endpoints = {key: tcp_probe.endpoint(proxy) for key, _, proxy in current_nodes()}
    targets = list(dict.fromkeys(target for target in endpoints.values() if target is not None))
    timeout = min(10000, max(100, db.get_int("test_timeout", 5000)))
    results = {}
    available = True
    for start in range(0, len(targets), tcp_probe.MAX_TARGETS):
        batch = targets[start:start + tcp_probe.MAX_TARGETS]
        samples = await _tcp_batch(batch, timeout)
        if samples is None:
            available = False
        else:
            results.update(zip(batch, samples))
    state["tcp_probe_available"] = available if targets else None
    now = int(time.time())
    for row in db.q("select key,tcp_checks from node_status"):
        target = endpoints.get(row["key"])
        sample = results.get(target)
        connected = type(sample) is int and sample > 0
        connection_failed = sample in ("timeout", "refused", "failed")
        if not (connected or connection_failed or sample in ("dns", "no_public_ip")):
            continue
        old = db.loads(row["tcp_checks"], {})
        history = old["samples"] if old.get("endpoint") == list(target) else []
        if connected or connection_failed:
            history = (history + [sample])[-TCP_WINDOW:]
        check = {"endpoint": target, "samples": history, "last": "ok" if connected else sample, "checked_at": now}
        db.x("update node_status set tcp_checks=? where key=?", (json.dumps(check), row["key"]))


async def _alert(went_down, recovered, threshold):
    if not went_down and not (recovered and db.get_setting("notify_recovery") == "1"):
        for r, _ in recovered:
            db.log_event("info", f"节点恢复：{r['name']}")
        return
    srcs = {s["id"]: s["name"] for s in db.q("select id,name from sources")}
    lines = []
    if went_down:
        lines.append(f"以下 {len(went_down)} 个节点连续 {threshold} 次检测失败，已判定为离线：")
        lines += [f"  ✗ {r['name']}  [{srcs.get(r['source_id'], '?')}]  {r['server']}" for r in went_down]
        lines.append("")
    if recovered:
        lines.append(f"以下 {len(recovered)} 个节点已恢复：")
        lines += [f"  ✓ {r['name']}  [{srcs.get(r['source_id'], '?')}]  {d} ms" for r, d in recovered]
        lines.append("")
    total = db.one("select count(*) n, sum(status='up') up from node_status")
    lines.append(f"当前在线 {total['up'] or 0} / {total['n']} 个节点。")
    lines.append(f"检测时间：{time.strftime('%Y-%m-%d %H:%M:%S', time.localtime())}")
    subject = (f"[Babel Host] {len(went_down)} 个节点离线" if went_down else f"[Babel Host] {len(recovered)} 个节点恢复")
    for r in went_down:
        db.log_event("error", f"节点离线：{r['name']}")
    for r, _ in recovered:
        db.log_event("info", f"节点恢复：{r['name']}")
    try:
        await mailer.send(subject, "\n".join(lines))
        db.log_event("info", f"已发送提醒邮件：{subject}")
    except Exception as e:
        db.log_event("error", f"提醒邮件发送失败：{e}")


def wake():
    _wake.set()


async def loop():
    await asyncio.sleep(3)
    try:
        await refresh_all()
    except Exception as e:
        db.log_event("error", f"初始化失败：{e}")
    while True:
        try:
            if time.time() - state["last_refresh"] >= max(600, db.get_int("source_refresh", 21600)):
                await refresh_all()
            await asyncio.sleep(2)  # give mihomo a moment after a reload
            await check_round()
        except Exception as e:
            db.log_event("error", f"检测循环出错：{type(e).__name__}: {e}")
        interval = max(60, db.get_int("check_interval", 300))
        try:
            await asyncio.wait_for(_wake.wait(), timeout=interval)
        except asyncio.TimeoutError:
            pass
        _wake.clear()
