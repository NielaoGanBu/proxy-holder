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

MIHOMO_API = os.environ.get("SUBHUB_MIHOMO_API", "http://127.0.0.1:9097")
MIHOMO_DIR = os.environ.get("SUBHUB_MIHOMO_DIR", "/opt/subhub/data/mihomo")
# Where node checks run from. Every round tests from all of them and the node page shows each one's
# delay; online status and alerts follow the main mihomo, or the backup when the main one is
# unreachable or every node fails on it. Labels are shown on the node page and in the event log.
CHECKERS = [{"api": MIHOMO_API, "label": os.environ.get("SUBHUB_MIHOMO_LABEL", "服务器")}]
if os.environ.get("SUBHUB_MIHOMO_API_BACKUP"):
    CHECKERS.append({"api": os.environ["SUBHUB_MIHOMO_API_BACKUP"],
                     "label": os.environ.get("SUBHUB_MIHOMO_BACKUP_LABEL", "备用测速点")})
# plain HTTP, so the proxied request does not add a TLS handshake of its own
TEST_URL = "http://cp.cloudflare.com/generate_204"
ALL_GROUP = "__SUBHUB_ALL__"
FETCH_UA = "clash.meta/1.19 mihomo/1.19 SubHub"
HISTORY_LEN = 60
# Each round tests every node this many times and keeps the median, so one lost packet on a
# lossy China-to-overseas route (a ~1 s TCP retransmit) does not show up as a spike or a failure.
DELAY_SAMPLES = 3

_check_lock = asyncio.Lock()
_sync_lock = asyncio.Lock()
_wake = asyncio.Event()
state = {"last_round": 0, "last_refresh": 0, "running": False, "mihomo_error": "", "backup_error": "",
         "checker": CHECKERS[0]["label"]}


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


def mihomo_config(nodes, api=None):
    # the checker tests every node directly from the server; chain settings only apply to client configs
    proxies = [{k: v for k, v in p.items() if k != "dialer-proxy"} for _, _, p in nodes]
    cfg = {
        "mode": "rule",
        "log-level": "warning",
        "ipv6": True,
        # time the second request so DNS and the TCP/TLS/proxy handshakes are not counted,
        # matching the delay clients show (client configs set this too, see subgen)
        "unified-delay": True,
        "allow-lan": False,
        "geo-auto-update": False,
        # each checker keeps listening where we reach it (127.0.0.1 behind a tunnel, a tailnet address, ...)
        "external-controller": (api or MIHOMO_API).split("://", 1)[1],
        "secret": db.get_setting("mihomo_secret"),
        "profile": {"store-selected": False, "store-fake-ip": False},
        "proxies": proxies,
        "proxy-groups": [{"name": ALL_GROUP, "type": "select", "proxies": [p["name"] for p in proxies] or ["DIRECT"]}],
        "rules": ["MATCH,DIRECT"],
    }
    return yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False)


async def _push_config(api, text):
    async with httpx.AsyncClient(timeout=30) as c:
        r = await c.put(f"{api}/configs?force=true", json={"payload": text}, headers=_headers())
        if r.status_code >= 400:
            raise RuntimeError(r.text[:300])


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
            await _push_config(MIHOMO_API, text)
            state["mihomo_error"] = ""
        except Exception as e:
            state["mihomo_error"] = str(e)[:300]
            db.log_event("error", f"测速内核加载配置失败：{state['mihomo_error']}")
        for ck in CHECKERS[1:]:
            try:
                await _push_config(ck["api"], mihomo_config(nodes, ck["api"]))
                state["backup_error"] = ""
            except Exception as e:
                err = str(e)[:300] or type(e).__name__
                if err != state["backup_error"]:
                    db.log_event("warn", f"{ck['label']}加载配置失败：{err}")
                state["backup_error"] = err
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


def _median(samples):
    """Median of the successful samples (None if every sample failed)."""
    ok = sorted(d for d in samples if d)
    return ok[(len(ok) - 1) // 2] if ok else None


async def _delay_all(api, names, url, timeout, rounds=DELAY_SAMPLES):
    samples = {n: [] for n in names}
    params = {"url": url, "timeout": str(timeout)}
    group = f"{api}/group/{up.quote(ALL_GROUP, safe='')}"
    async with httpx.AsyncClient(timeout=timeout / 1000 + 20) as c:
        try:
            await c.get(f"{api}/version", headers=_headers())
        except httpx.HTTPError:
            return None
        # a restarted checker comes back with its empty bootstrap config: load the nodes again
        try:
            r = await c.get(group, headers=_headers())
            if names and r.status_code == 200 and r.json().get("all") == ["DIRECT"]:
                await _push_config(api, mihomo_config(current_nodes(), api))
        except Exception:
            pass
        for _ in range(rounds):
            try:
                r = await c.get(f"{group}/delay", params=params, headers=_headers())
                if r.status_code == 200 and isinstance(r.json(), dict):
                    for k, v in r.json().items():
                        if k in samples and isinstance(v, (int, float)) and v > 0:
                            samples[k].append(int(v))
            except (httpx.HTTPError, ValueError):
                pass
        sem = asyncio.Semaphore(8)

        async def one(name):
            async with sem:
                try:
                    r = await c.get(f"{api}/proxies/{up.quote(name, safe='')}/delay", params=params, headers=_headers())
                    d = r.json().get("delay") if r.status_code == 200 else None
                    if d:
                        samples[name].append(int(d))
                except (httpx.HTTPError, ValueError):
                    pass

        # retry every node the group tests missed, individually
        await asyncio.gather(*(one(n) for n, s in samples.items() if not s))
    return {n: m for n, s in samples.items() if (m := _median(s))}


async def delay_for_client(names, timeout):
    """Latency test for the app's own test button: each checker in order, main first.

    A node the main checker cannot reach (or every node, when the checker itself is down) is
    tried on the next one. Returns {name: {"delay": ms, "via": checker label}}; names that are not
    nodes, and nodes every checker failed, are left out so the app tests them itself."""
    known = {r["name"] for r in db.q("select name from node_status")}
    left = [n for n in dict.fromkeys(names) if n in known]
    out = {}
    for ck in CHECKERS:
        if not left:
            break
        res = await _delay_all(ck["api"], left, TEST_URL, timeout, rounds=1)
        if res is None:
            continue
        for name, delay in res.items():
            out[name] = {"delay": delay, "via": ck["label"]}
        left = [n for n in left if n not in res]
    return out


async def check_round():
    if _check_lock.locked():
        return
    async with _check_lock:
        state["running"] = True
        try:
            await _check_round()
        finally:
            state["running"] = False
            state["last_round"] = int(time.time())


async def _check_round():
    rows = db.q("select * from node_status")
    if not rows:
        return
    timeout = db.get_int("test_timeout", 5000)
    threshold = max(1, db.get_int("fail_threshold", 3))
    names = [r["name"] for r in rows]
    replies = await asyncio.gather(*(_delay_all(ck["api"], names, TEST_URL, timeout) for ck in CHECKERS))
    results, used = None, None
    for ck, res in zip(CHECKERS, replies):
        if res is None:
            continue
        results, used = res, ck
        if res or len(rows) < 3:
            break
    if used and used["label"] != state["checker"]:
        if used is CHECKERS[0]:
            db.log_event("info", f"{used['label']}恢复，已切回{used['label']}测速")
        else:
            db.log_event("warn", f"{CHECKERS[0]['label']}不可用或所有节点都检测失败，改用{used['label']}测速")
        state["checker"] = used["label"]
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
        per_checker = {ck["label"]: (res or {}).get(r["name"]) for ck, res in zip(CHECKERS, replies)}
        db.x("update node_status set status=?, latency=?, fail_count=?, last_check=?, last_change=?, history=?, "
             "latencies=? where key=?",
             (status, d, fails, now, changed or now, json.dumps(hist),
              json.dumps(per_checker, ensure_ascii=False), r["key"]))
    await _alert(went_down, recovered, threshold)


async def _alert(went_down, recovered, threshold):
    if not went_down and not (recovered and db.get_setting("notify_recovery") == "1"):
        for r, _ in recovered:
            db.log_event("info", f"节点恢复：{r['name']}")
        return
    srcs = {s["id"]: s["name"] for s in db.q("select id,name from sources")}
    sections = []
    if went_down:
        sections.append({"title": f"离线 · {len(went_down)} 个", "tone": "bad", "items": [
            (r["name"], f"{srcs.get(r['source_id'], '?')} · {r['server']}", "离线") for r in went_down]})
    if recovered:
        sections.append({"title": f"已恢复 · {len(recovered)} 个", "tone": "ok", "items": [
            (r["name"], srcs.get(r["source_id"], "?"), f"{d} ms") for r, d in recovered]})
    total = db.one("select count(*) n, sum(status='up') up from node_status")
    if went_down and recovered:
        title = f"{len(went_down)} 个节点离线，{len(recovered)} 个恢复"
    elif went_down:
        title = f"{len(went_down)} 个节点离线"
    else:
        title = f"{len(recovered)} 个节点已恢复"
    text, html = mailer.render(
        title,
        f"下面的节点连续 {threshold} 次检测失败，已判定为离线。" if went_down
        else "下面这些节点重新通过了检测。",
        facts=[("当前在线", f"{total['up'] or 0} / {total['n']} 个节点"),
               ("检测时间", time.strftime("%Y-%m-%d %H:%M:%S", time.localtime()))],
        sections=sections, tone="bad" if went_down else "ok",
        footer="你收到这封邮件，是因为这个地址填在 Babel Host「系统设置 → 邮件发信」的管理员收件邮箱里。")
    subject = f"[Babel Host] {title}"
    for r in went_down:
        db.log_event("error", f"节点离线：{r['name']}")
    for r, _ in recovered:
        db.log_event("info", f"节点恢复：{r['name']}")
    try:
        await mailer.send(subject, text, html)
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
