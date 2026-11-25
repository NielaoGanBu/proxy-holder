"use strict";
// ---------- helpers ----------
const $ = (s, el = document) => el.querySelector(s);
function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "class") el.className = v;
    else if (k === "html") el.innerHTML = v; // only used with static strings
    else if (k === "value") el.value = v;
    else if (k === "checked") el.checked = !!v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const c of kids.flat()) if (c != null && c !== false) el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  return el;
}
async function api(path, opts = {}) {
  const init = { method: opts.method || "GET", headers: {}, credentials: "same-origin" };
  if (opts.body !== undefined) { init.headers["Content-Type"] = "application/json"; init.body = JSON.stringify(opts.body); }
  const r = await fetch(path, init);
  let data = null;
  try { data = await r.json(); } catch { /* empty */ }
  if (r.status === 401 && path !== "/api/login") { showLogin(); throw new Error("请先登录"); }
  if (!r.ok) throw new Error((data && data.detail) || `请求失败（${r.status}）`);
  return data;
}
let toastTimer;
function toast(msg) {
  const t = $("#toast"); t.textContent = msg; t.classList.add("show");
  clearTimeout(toastTimer); toastTimer = setTimeout(() => t.classList.remove("show"), 2600);
}
const fmtTime = (ts) => ts ? new Date(ts * 1000).toLocaleString("zh-CN", { hour12: false }) : "—";
function ago(ts) {
  if (!ts) return "从未";
  const s = Math.max(0, Date.now() / 1000 - ts);
  if (s < 60) return "刚刚";
  if (s < 3600) return `${Math.floor(s / 60)} 分钟前`;
  if (s < 86400) return `${Math.floor(s / 3600)} 小时前`;
  return `${Math.floor(s / 86400)} 天前`;
}
const PLATFORM = { android: "Android", windows: "Windows", macos: "macOS", ios: "iOS", linux: "Linux" };
const STATUS = { up: "在线", warn: "不稳定", down: "离线", unknown: "待检测" };
const latClass = (ms) => !ms ? "" : ms < 300 ? "lat-good" : ms < 800 ? "lat-mid" : "lat-bad";
async function copy(text) {
  try { await navigator.clipboard.writeText(text); toast("已复制"); }
  catch { toast("复制失败，请手动选择复制"); }
}
function busy(btn, fn) {
  return async (...a) => {
    btn.disabled = true;
    try { await fn(...a); } catch (e) { toast(e.message); } finally { btn.disabled = false; }
  };
}
function modal(title, body, onOk, okText = "保存", { cancel = true } = {}) {
  const close = () => bg.remove();
  const ok = h("button", { class: "btn primary" }, okText);
  ok.addEventListener("click", busy(ok, async () => { if ((await onOk()) !== false) close(); }));
  // close on a backdrop click only when the press also started on the backdrop (not a drag out of the dialog)
  let downOnBg = false;
  const bg = h("div", { class: "modal-bg", onmousedown: (e) => { downOnBg = e.target === bg; },
    onclick: (e) => { if (e.target === bg && downOnBg) close(); } },
    h("div", { class: "modal" }, h("h2", null, title), body,
      h("div", { class: "actions" }, cancel ? h("button", { class: "btn", onclick: close }, "取消") : null, ok)));
  document.body.append(bg);
  const first = bg.querySelector("input,textarea,select"); if (first) first.focus();
}
function spark(hist) {
  const w = 96, hgt = 22, n = hist.length;
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("class", "spark"); svg.setAttribute("width", w); svg.setAttribute("height", hgt);
  svg.setAttribute("viewBox", `0 0 ${w} ${hgt}`);
  if (!n) return svg;
  const max = Math.max(300, ...hist);
  const bw = w / 30;
  hist.forEach((v, i) => {
    const r = document.createElementNS("http://www.w3.org/2000/svg", "rect");
    const x = w - (n - i) * bw;
    const bh = v ? Math.max(3, (v / max) * (hgt - 2)) : hgt;
    r.setAttribute("x", x + 0.5); r.setAttribute("width", Math.max(1, bw - 1));
    r.setAttribute("y", hgt - bh); r.setAttribute("height", bh); r.setAttribute("rx", 1);
    r.setAttribute("fill", v ? (v < 300 ? "var(--ok)" : v < 800 ? "var(--warn)" : "var(--bad)") : "var(--bad)");
    r.setAttribute("opacity", v ? "0.75" : "0.35");
    const t = document.createElementNS("http://www.w3.org/2000/svg", "title");
    t.textContent = v ? `${v} ms` : "失败"; r.append(t);
    svg.append(r);
  });
  return svg;
}

// ---------- state & routing ----------
let me = null, refreshTimer = null;
const ROUTES = [
  { id: "nodes", name: "节点状态", render: viewNodes },
  { id: "sub", name: "我的订阅", render: viewSub },
  { id: "rules", name: "分流规则", render: viewRules },
  { id: "download", name: "下载客户端", render: viewDownload },
  { id: "mysources", name: "我的节点", render: viewMySources, user: true },
  { id: "servers", name: "我的服务器", render: viewServers },
  { id: "sources", name: "节点来源", render: viewSources, admin: true },
  { id: "users", name: "用户管理", render: viewUsers, admin: true },
  { id: "settings", name: "系统设置", render: viewSettings, admin: true },
  { id: "events", name: "事件日志", render: viewEvents, admin: true },
];
let shownRoute = null, routeSeq = 0;
// admin: tabs only admins see; user: tabs only ordinary accounts see (admins manage the shared pool instead)
const allowedRoutes = () => ROUTES.filter((r) => me.is_admin ? !r.user : !r.admin);
function showLogin() {
  me = null; clearInterval(refreshTimer);
  routeSeq++; shownRoute = null; $("#view").replaceChildren();
  $("#app").classList.add("hidden"); showAuthPanel();
}
// signed out: #register (optionally #register=CODE from an invite link) shows sign-up, anything else the login form
function showAuthPanel() {
  const m = location.hash.match(/^#register(?:=(.*))?$/);
  $("#login").classList.toggle("hidden", !!m);
  $("#register").classList.toggle("hidden", !m);
  if (m) openRegister(m[1] ? decodeURIComponent(m[1]) : "");
}
async function boot() {
  try { me = await api("/api/me"); } catch { return showLogin(); }
  $("#login").classList.add("hidden"); $("#register").classList.add("hidden"); $("#app").classList.remove("hidden");
  $("#who").textContent = me.username + (me.is_admin ? "（管理员）" : "");
  const nav = $("#nav"); nav.classList.remove("pill-ready");
  nav.replaceChildren(h("span", { class: "nav-pill", "aria-hidden": "true" }),
    ...allowedRoutes().map((x) => h("a", { href: "#" + x.id, "data-id": x.id }, x.name)));
  route();
}
function route() {
  clearInterval(refreshTimer);
  const allowed = allowedRoutes();
  const id = location.hash.slice(1) || "nodes";
  const r = allowed.find((x) => x.id === id) || allowed[0];
  setNav(r.id);
  const view = $("#view"), cur = $(".page:not(.leaving)", view);
  // route() is also called after saving to reload the current tab: swap that in place, no animation
  const reload = r === shownRoute && cur && !cur.classList.contains("skeleton");
  const my = ++routeSeq, page = h("div", { class: "page" });
  let skelTimer = 0, skelAt = 0;
  const showSkeleton = (instant) => { swapPage(skeleton(), instant); skelAt = performance.now(); };
  if (!reload) {
    shownRoute = null;
    if (!cur) showSkeleton(true);
    // keep the old tab for a moment so fast responses don't show a skeleton at all
    else skelTimer = setTimeout(() => { if (my === routeSeq) showSkeleton(); }, 120);
  }
  r.render(page).catch((e) => page.replaceChildren(h("p", { class: "err" }, e.message))).then(async () => {
    clearTimeout(skelTimer);
    // once a skeleton is up, keep it for at least 300 ms so it doesn't blink
    const wait = skelAt ? 300 - (performance.now() - skelAt) : 0;
    if (wait > 0) await new Promise((res) => setTimeout(res, wait));
    if (my !== routeSeq) return;
    shownRoute = r;
    swapPage(page, reload);
  });
}
function setNav(id) {
  const nav = $("#nav");
  let active = null;
  for (const a of nav.querySelectorAll("a")) {
    const on = a.dataset.id === id;
    a.classList.toggle("active", on);
    if (on) { a.setAttribute("aria-current", "page"); active = a; } else a.removeAttribute("aria-current");
  }
  placePill();
  if (active && nav.scrollWidth > nav.clientWidth) {
    nav.scrollTo({ left: active.offsetLeft - (nav.clientWidth - active.offsetWidth) / 2, behavior: reduceMotion.matches ? "auto" : "smooth" });
  }
}
function placePill(jump) {
  const nav = $("#nav"), pill = $(".nav-pill", nav), a = $("a.active", nav);
  if (!pill || !a) return;
  if (jump) nav.classList.remove("pill-ready");
  pill.style.width = a.offsetWidth + "px";
  pill.style.transform = `translateX(${a.offsetLeft}px)`;
  if (!nav.classList.contains("pill-ready")) { void pill.offsetWidth; nav.classList.add("pill-ready"); }
}
window.addEventListener("resize", () => placePill(true));

// ---------- tab transitions ----------
const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)");
function skeleton() {
  const lines = (ws) => ws.map((w) => h("div", { class: "sk sk-line", style: `width:${w}%` }));
  return h("div", { class: "page skeleton", role: "status", "aria-label": "加载中" },
    h("div", { class: "head" }, h("div", { style: "flex:1" }, h("div", { class: "sk sk-title" }), h("div", { class: "sk sk-sub" }))),
    h("div", { class: "card" }, lines([92, 78, 85, 64, 88, 72])),
    h("div", { class: "card" }, lines([80, 66, 74])));
}
// Replace the current page with `next`. The old page is pinned in place and fades out while the new one
// fades in: a skeleton as a whole, real content block by block (header, stat tiles, cards).
function swapPage(next, instant) {
  const view = $("#view");
  view.querySelectorAll(".page.leaving").forEach((el) => el.remove());
  // finish our own transitions only; the skeleton shimmer is an infinite CSS animation and finish() would throw
  view.getAnimations({ subtree: true }).forEach((a) => { if (!(a instanceof CSSAnimation)) a.finish(); });
  const old = $(".page", view);
  if (!old || instant) { view.replaceChildren(next); return; }
  const vr = view.getBoundingClientRect(), r = old.getBoundingClientRect();
  view.style.minHeight = view.offsetHeight + "px";
  old.classList.add("leaving"); old.inert = true;
  Object.assign(old.style, { position: "absolute", top: r.top - vr.top + "px", left: r.left - vr.left + "px", width: r.width + "px", pointerEvents: "none" });
  view.append(next);
  const easeOut = "cubic-bezier(.2,.8,.2,1)";
  old.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 100, easing: "cubic-bezier(.4,0,1,1)", fill: "forwards" });
  let total;
  if (reduceMotion.matches || next.classList.contains("skeleton")) {
    next.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 160, delay: 40, easing: easeOut, fill: "backwards" });
    total = 200;
  } else {
    const blocks = [...next.children].flatMap((c) => c.matches(".stats, .editor-layout, form") ? [...c.children] : [c]);
    blocks.forEach((b, i) => b.animate([{ opacity: 0, transform: "translateY(10px)" }, { opacity: 1, transform: "none" }],
      { duration: 280, delay: 60 + Math.min(i, 8) * 45, easing: easeOut, fill: "backwards" }));
    total = 60 + Math.min(blocks.length, 9) * 45 + 280;
  }
  setTimeout(() => { old.remove(); if (!$(".page.leaving", view)) view.style.minHeight = ""; }, total + 50);
}
window.addEventListener("hashchange", () => me ? route() : showAuthPanel());
$("#login-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = new FormData(e.target);
  $("#login-err").textContent = "";
  try {
    await api("/api/login", { method: "POST", body: { username: f.get("username"), password: f.get("password") } });
    e.target.reset(); boot();
  } catch (err) { $("#login-err").textContent = err.message; }
});
// ---------- invite registration: invite code → email code → account ----------
const rf = $("#reg-form"), rel = (n) => rf.elements[n];
const normInvite = (s) => String(s || "").replace(/[\s-]/g, "").toUpperCase();
let regInvite = "", regTimer = 0;
function regMsg(sel, text, tone) { const el = $(sel); el.textContent = text; el.className = "hint" + (tone ? " " + tone : ""); }
function regReset() {
  regInvite = ""; clearInterval(regTimer);
  rel("invite").readOnly = false; $("#reg-invite-btn").textContent = "验证";
  $("#reg-step1").classList.remove("done");
  $("#reg-step2").disabled = true; $("#reg-step3").disabled = true; $("#reg-submit").disabled = true;
  const send = $("#reg-send"); send.textContent = "发送验证码"; send.disabled = false;
  regMsg("#reg-invite-msg", "邀请码由管理员生成，向邀请你的人索取。");
  regMsg("#reg-mail-msg", "验证邀请码后才能获取邮箱验证码。");
  $("#reg-err").textContent = "";
}
function openRegister(code) {
  if (code && normInvite(code) !== regInvite) { regReset(); rel("invite").value = code; verifyInvite(); }
  else if (!regInvite) setTimeout(() => rel("invite").focus(), 0);
}
async function verifyInvite() {
  const btn = $("#reg-invite-btn");
  if (regInvite) { regReset(); rel("invite").select(); return; } // the button reads 「更换」 once a code is accepted
  const code = rel("invite").value.trim();
  if (!code) { regMsg("#reg-invite-msg", "请先填写邀请码", "bad"); rel("invite").focus(); return; }
  btn.disabled = true;
  try {
    await api("/api/register/invite", { method: "POST", body: { invite: code } });
    regInvite = normInvite(code); rel("invite").readOnly = true; btn.textContent = "更换";
    $("#reg-step1").classList.add("done"); $("#reg-step2").disabled = false;
    regMsg("#reg-invite-msg", "邀请码有效，接着验证邮箱。", "ok");
    regMsg("#reg-mail-msg", "验证码会发到这个邮箱，10 分钟内有效。");
    rel("email").focus();
  } catch (e) { regMsg("#reg-invite-msg", e.message, "bad"); rel("invite").focus(); }
  finally { btn.disabled = false; }
}
function regCountdown(sec) {
  const btn = $("#reg-send"); clearInterval(regTimer); btn.disabled = true;
  const tick = () => {
    if (sec <= 0) { clearInterval(regTimer); btn.disabled = false; btn.textContent = "重新发送"; return; }
    btn.textContent = `重新发送（${sec--}s）`;
  };
  tick(); regTimer = setInterval(tick, 1000);
}
async function sendRegCode() {
  const btn = $("#reg-send"), email = rel("email").value.trim();
  if (!regInvite) return;
  if (!email || !rel("email").checkValidity()) { regMsg("#reg-mail-msg", "请填写正确的邮箱地址", "bad"); rel("email").focus(); return; }
  btn.disabled = true;
  try {
    const r = await api("/api/register/send-code", { method: "POST", body: { invite: rel("invite").value, email } });
    regMsg("#reg-mail-msg", `验证码已发到 ${email}，10 分钟内有效。没收到的话看看垃圾邮件。`, "ok");
    $("#reg-step3").disabled = false; $("#reg-submit").disabled = false;
    rel("code").focus();
    regCountdown(r.cooldown || 60);
  } catch (e) { regMsg("#reg-mail-msg", e.message, "bad"); btn.disabled = false; }
}
$("#reg-invite-btn").addEventListener("click", verifyInvite);
$("#reg-send").addEventListener("click", sendRegCode);
rel("invite").addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); if (!regInvite) verifyInvite(); } });
rel("email").addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); if (!$("#reg-send").disabled) sendRegCode(); } });
rf.addEventListener("submit", async (e) => {
  e.preventDefault();
  const err = $("#reg-err"), v = (n) => rel(n).value.trim();
  const fail = (msg, field) => { err.textContent = msg; if (field) rel(field).focus(); };
  err.textContent = "";
  if (!/^\d{6}$/.test(v("code"))) return fail("请填写邮件里的 6 位验证码", "code");
  if (!v("username")) return fail("请填写用户名", "username");
  if (rel("password").value.length < 8) return fail("密码至少 8 位", "password");
  if (rel("password").value !== rel("password2").value) return fail("两次输入的密码不一致", "password2");
  const btn = $("#reg-submit"); btn.disabled = true;
  try {
    await api("/api/register", { method: "POST", body: { invite: rel("invite").value, email: v("email"), code: v("code"),
      username: v("username"), password: rel("password").value } });
    rf.reset(); regReset();
    history.replaceState(null, "", "/app#sub");
    await boot(); toast("注册成功，欢迎使用 Babel Host");
  } catch (e2) { err.textContent = e2.message; btn.disabled = false; }
});
$("#logout").addEventListener("click", async () => { await api("/api/logout", { method: "POST" }).catch(() => {}); showLogin(); });

// ---------- views ----------
async function viewNodes(view) {
  let filter = { q: "", src: "", st: "" };
  const statsEl = h("div", { class: "stats" });
  const body = h("tbody");
  const headRow = h("tr");
  const srcSel = h("select", { onchange: (e) => { filter.src = e.target.value; draw(); } });
  const stSel = h("select", { onchange: (e) => { filter.st = e.target.value; draw(); } },
    h("option", { value: "" }, "全部状态"), ...Object.entries(STATUS).map(([k, v]) => h("option", { value: k }, v)));
  const search = h("input", { placeholder: "搜索节点名称", oninput: (e) => { filter.q = e.target.value.trim().toLowerCase(); draw(); } });
  const meta = h("p", { class: "muted" });
  const checkBtn = me.is_admin ? h("button", { class: "btn" }, "立即检测") : null;
  const orderBtn = me.is_admin ? h("button", { class: "btn", onclick: () => orderNodes() }, "调整顺序") : null;
  let data = { nodes: [] };
  if (checkBtn) checkBtn.addEventListener("click", busy(checkBtn, async () => {
    await api("/api/check", { method: "POST" }); toast("已开始检测，稍后自动刷新"); setTimeout(load, 8000);
  }));
  view.replaceChildren(
    h("div", { class: "head" }, h("div", null, h("h1", null, "节点状态"), meta), h("div", { class: "row" }, orderBtn, checkBtn)),
    statsEl,
    h("div", { class: "card" },
      h("div", { class: "row", style: "margin-bottom:12px" }, h("div", { style: "flex:1;min-width:180px" }, search),
        h("div", { style: "width:160px" }, srcSel), h("div", { style: "width:130px" }, stSel)),
      h("div", { class: "table-wrap" }, h("table", null,
        h("thead", null, headRow),
        body))));
  // one delay column per checker, in configured order (main first)
  const checkerNames = () => (data.checkers && data.checkers.length > 1 ? data.checkers : ["延迟"]);
  function drawHead() {
    headRow.replaceChildren(h("th", null, "状态"), h("th", null, "节点"), h("th", { class: "hide-sm" }, "来源"),
      h("th", { class: "hide-sm" }, "协议"), ...checkerNames().map((c) => h("th", { class: "num" }, c)),
      h("th", { class: "hide-sm" }, "最近 30 次"), h("th", { class: "hide-sm" }, "状态持续"));
  }
  const latCell = (ms) => h("td", { class: "num " + latClass(ms) }, ms ? [String(ms), h("span", { class: "unit" }, " ms")] : "—");
  function draw() {
    const ns = data.nodes.filter((n) => (!filter.q || n.name.toLowerCase().includes(filter.q))
      && (!filter.src || n.source === filter.src) && (!filter.st || n.status === filter.st));
    if (!data.nodes.length) {
      body.replaceChildren(h("tr", null, h("td", { colspan: 6 + checkerNames().length, class: "empty" },
        me.is_admin ? "还没有节点，去「节点来源」添加订阅或节点链接"
          : data.own_sources ? "管理员还没有给你分配节点。你自己添加的节点不在这里测速，在「我的节点」里查看。"
            : h("span", null, "管理员还没有给你分配节点。你可以在", h("a", { href: "#mysources" }, "「我的节点」"), "添加自己的订阅或节点链接。"))));
      return;
    }
    body.replaceChildren(...ns.map((n) => h("tr", null,
      h("td", { class: `s-${n.status}`, style: "white-space:nowrap" }, h("span", { class: "dot" }), STATUS[n.status] || n.status),
      h("td", null, h("div", { class: "name-row" }, h("span", { class: "name" }, n.name),
          me.is_admin ? h("button", { class: "icon-btn", title: "重命名", "aria-label": "重命名", onclick: () => renameNode(n) }, "✎") : null),
        n.renamed ? h("div", { class: "muted", style: "font-size:12px" }, "原名：", n.orig) : null,
        n.server ? h("div", { class: "muted addr", style: "font-size:12px" }, n.server) : null),
      h("td", { class: "hide-sm" }, h("span", { class: "tag" }, n.source)),
      h("td", { class: "hide-sm" }, n.type),
      ...(checkerNames().length > 1 ? n.latencies.map(latCell) : [latCell(n.latency)]),
      h("td", { class: "hide-sm" }, spark(n.history)),
      h("td", { class: "num muted hide-sm", title: fmtTime(n.last_change) }, n.last_change ? ago(n.last_change).replace("前", "") : "—"))));
  }
  function orderNodes() {
    const items = data.nodes.map((n) => ({ key: n.key, name: n.name, source: n.source }));
    const list = h("ol", { class: "sort-list" });
    let dragIdx = null;
    const move = (from, to) => {
      if (to < 0 || to >= items.length || from === to) return;
      const [it] = items.splice(from, 1); items.splice(to, 0, it); draw();
    };
    function draw() {
      list.replaceChildren(...items.map((it, i) => {
        const li = h("li", { class: "sort-item", draggable: "true" },
          h("span", { class: "grip", "aria-hidden": "true" }, "⠿"),
          h("span", { class: "sort-name" }, it.name),
          h("span", { class: "tag hide-sm" }, it.source),
          h("button", { class: "icon-btn text", type: "button", title: "移到最前", disabled: i === 0, onclick: () => move(i, 0) }, "置顶"),
          h("button", { class: "icon-btn", type: "button", title: "上移", "aria-label": "上移", disabled: i === 0, onclick: () => move(i, i - 1) }, "↑"),
          h("button", { class: "icon-btn", type: "button", title: "下移", "aria-label": "下移", disabled: i === items.length - 1, onclick: () => move(i, i + 1) }, "↓"));
        li.addEventListener("dragstart", (e) => { dragIdx = i; li.classList.add("dragging"); e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", String(i)); });
        li.addEventListener("dragend", () => li.classList.remove("dragging"));
        li.addEventListener("dragover", (e) => { e.preventDefault(); li.classList.add("over"); });
        li.addEventListener("dragleave", () => li.classList.remove("over"));
        li.addEventListener("drop", (e) => { e.preventDefault(); li.classList.remove("over"); if (dragIdx !== null) move(dragIdx, i); dragIdx = null; });
        return li;
      }));
    }
    draw();
    const reset = h("button", { class: "btn ghost sm", type: "button" }, "恢复默认顺序");
    reset.addEventListener("click", busy(reset, async () => {
      if (!confirm("恢复为按节点来源排列的默认顺序？")) return;
      await api("/api/nodes/order", { method: "POST", body: { keys: [] } });
      const bg = reset.closest(".modal-bg"); if (bg) bg.remove();
      toast("已恢复默认顺序"); await load();
    }));
    modal("调整节点顺序", h("div", null,
      h("p", { class: "hint", style: "margin:0 0 10px" }, "拖动或用箭头调整。订阅里的节点列表和各代理组都按这个顺序排列；以后新导入的节点会排在最后。"),
      list, h("div", { style: "margin-top:10px" }, reset)), async () => {
      await api("/api/nodes/order", { method: "POST", body: { keys: items.map((x) => x.key) } });
      toast("顺序已保存，客户端更新订阅后生效"); await load();
    });
  }
  function renameNode(n) {
    const input = h("input", { value: n.renamed ? n.name : "", placeholder: n.orig, maxlength: 64 });
    const f = h("div", { style: "display:grid;gap:8px" },
      h("label", null, "新名称", input),
      h("p", { class: "hint", style: "margin:0" }, "原名：", n.orig, "。留空保存即恢复原名。订阅更新后所有设备都会显示新名称，检测历史保留。"));
    modal("重命名节点", f, async () => {
      const r = await api("/api/nodes/rename", { method: "POST", body: { key: n.key, name: input.value } });
      toast(input.value.trim() ? `已改名为「${r.name}」` : "已恢复原名"); await load();
    });
  }
  async function load() {
    data = await api("/api/nodes");
    const ns = data.nodes, up = ns.filter((n) => n.status === "up");
    const avg = up.length ? Math.round(up.reduce((a, n) => a + (n.latency || 0), 0) / up.length) : 0;
    statsEl.replaceChildren(
      h("div", { class: "stat" }, h("div", { class: "k" }, "节点总数"), h("div", { class: "v" }, ns.length)),
      h("div", { class: "stat" }, h("div", { class: "k" }, "在线"), h("div", { class: "v ok" }, up.length)),
      h("div", { class: "stat" }, h("div", { class: "k" }, "离线 / 不稳定"), h("div", { class: "v bad" }, ns.filter((n) => n.status === "down" || n.status === "warn").length)),
      h("div", { class: "stat" }, h("div", { class: "k" }, "平均延迟"), h("div", { class: "v" }, avg ? `${avg} ms` : "—")));
    const srcs = [...new Set(ns.map((n) => n.source))];
    const cur = srcSel.value;
    srcSel.replaceChildren(h("option", { value: "" }, "全部来源"), ...srcs.map((s) => h("option", { value: s }, s)));
    srcSel.value = srcs.includes(cur) ? cur : "";
    meta.textContent = (data.running ? "正在检测… " : "") +
      `上次检测：${ago(data.last_round)}，每 ${Math.round(data.interval / 60)} 分钟检测一次。` +
      (checkerNames().length > 1
        ? `延迟分别是从${data.checkers.join("、")}测到节点的结果，在线状态以${data.checker}为准。`
        : `延迟是从${data.checker || "服务器"}测到节点的结果。`);
    if (data.mihomo_error && me.is_admin) meta.append(h("span", { class: "err" }, ` 测速内核错误：${data.mihomo_error}`));
    drawHead();
    draw();
  }
  await load();
  // the page is built off-screen and may be dropped if the user switches tabs first: stop polling once it's gone
  const timer = refreshTimer = setInterval(() => view.isConnected ? load().catch(() => {}) : clearInterval(timer), 30000);
}

async function viewSub(view) {
  const info = await api("/api/me");
  const urlInput = h("input", { readonly: true, value: info.sub_url, onfocus: (e) => e.target.select() });
  const reset = h("button", { class: "btn danger" }, "重置链接");
  reset.addEventListener("click", busy(reset, async () => {
    if (!confirm("重置后旧链接立即失效，所有设备需要重新导入新链接。确定？")) return;
    const r = await api("/api/me/token", { method: "POST" }); urlInput.value = r.sub_url; toast("已重置");
  }));
  const pwForm = h("form", { class: "grid3" },
    h("label", null, "原密码", h("input", { name: "old", type: "password", autocomplete: "current-password", required: true })),
    h("label", null, "新密码（至少 8 位）", h("input", { name: "new", type: "password", autocomplete: "new-password", required: true, minlength: 8 })),
    h("label", null, "再输入一次", h("input", { name: "new2", type: "password", autocomplete: "new-password", required: true })),
    h("div", null, h("button", { class: "btn primary", type: "submit" }, "修改密码")));
  pwForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const f = new FormData(pwForm);
    if (f.get("new") !== f.get("new2")) return toast("两次输入的新密码不一致");
    try { await api("/api/me/password", { method: "POST", body: { old: f.get("old"), new: f.get("new") } }); pwForm.reset(); toast("密码已修改"); }
    catch (err) { toast(err.message); }
  });
  const devBody = h("tbody");
  async function loadDevices() {
    const list = await api("/api/me/devices");
    if (!list.length) {
      devBody.replaceChildren(h("tr", null, h("td", { colspan: 4, class: "empty" }, "还没有设备登录过 Babel Host 客户端")));
      return;
    }
    devBody.replaceChildren(...list.map((d) => {
      const off = h("button", { class: "btn sm danger" }, "下线");
      off.addEventListener("click", busy(off, async () => {
        if (!confirm(`让「${d.name}」退出登录？这台设备需要重新登录才能继续同步订阅。`)) return;
        await api(`/api/me/devices/${d.id}`, { method: "DELETE" }); toast("已下线"); await loadDevices();
      }));
      return h("tr", null,
        h("td", null, h("div", { class: "name" }, d.name), h("div", { class: "muted", style: "font-size:12px" }, "首次登录：", fmtTime(d.created_at))),
        h("td", null, PLATFORM[d.platform] || d.platform || "—"),
        h("td", { class: "muted", title: fmtTime(d.last_seen_at) }, ago(d.last_seen_at)),
        h("td", null, off));
    }));
  }
  await loadDevices();
  view.replaceChildren(
    h("div", { class: "head" }, h("div", null, h("h1", null, "我的订阅"),
      h("p", { class: "muted" }, "所有节点和你的分流规则都在这一条链接里，在每台设备上导入一次即可。")),
      h("a", { class: "btn", href: "#download" }, "下载客户端")),
    h("div", { class: "card" }, h("h2", null, "订阅链接"),
      h("div", { class: "sub-url" }, urlInput, h("button", { class: "btn primary", onclick: () => copy(urlInput.value) }, "复制"), reset),
      h("p", { class: "hint" }, "这个链接等同于你的账号凭证，不要分享给别人。上次被客户端拉取：", ago(info.last_sub_at))),
    h("div", { class: "card" }, h("h2", null, "怎么用"),
      h("ol", { style: "margin:0;padding-left:20px" },
        h("li", null, "FlClash / Clash Verge / Mihomo Party：在「配置」或「订阅」里添加，粘贴上面的链接。"),
        h("li", null, "在「分流规则」页面修改规则并保存后，客户端更新一次订阅即可生效（默认 12 小时自动更新）。"),
        h("li", null, "规则集文件由客户端自动下载，不需要在每台设备上单独设置。"),
        h("li", null, "也可以用 Babel Host 客户端：登录账号后自动导入并保持同步，不用复制链接。", h("a", { href: "#download" }, "下载客户端")))),
    h("div", { class: "card" }, h("h2", null, "我的设备"),
      h("p", { class: "hint", style: "margin:0 0 10px" }, "登录过 Babel Host 客户端的设备。下线后该设备需要重新登录；修改密码会让所有设备下线。"),
      h("div", { class: "table-wrap" }, h("table", null,
        h("thead", null, h("tr", null, h("th", null, "设备"), h("th", null, "系统"), h("th", null, "最近同步"), h("th", null, "操作"))),
        devBody))),
    h("div", { class: "card" }, h("h2", null, "修改登录密码"), pwForm));
}

// ---------- 下载客户端：和首页一样按 /api/client/version 的 manifest 出按钮 ----------
// files 的键形如 android-arm64、windows-setup、macos-amd64：前缀决定放进哪张卡片，后缀决定按钮文字
const DL_OS = [
  { os: "android", name: "Android", prefixes: ["android"], req: "Android 7.0 及以上 · 64 位",
    tip: "安装时如果提示「未知来源」，在弹出的设置里允许浏览器安装应用即可。" },
  { os: "windows", name: "Windows", prefixes: ["windows", "win"], req: "Windows 10 / 11 · 64 位",
    tip: "安装包暂未签名。SmartScreen 拦截时点「更多信息」→「仍要运行」。第一次连接需要允许安装辅助服务。" },
  { os: "macos", name: "macOS", prefixes: ["macos", "mac", "darwin"], req: "macOS 11 及以上 · Apple 芯片 / Intel",
    tip: "暂未签名。第一次打开时在「应用程序」里右键 BabelHost →「打开」；如果提示「已损坏」，在终端运行：",
    cmd: "xattr -dr com.apple.quarantine /Applications/BabelHost.app" },
];
const DL_LABEL = { arm64: "ARM64", "arm64-v8a": "ARM64", amd64: "64 位", x64: "64 位", x86_64: "x86_64",
  universal: "通用版", setup: "安装版", portable: "便携版", zip: "压缩包" };
const DL_MAC = { arm64: "Apple 芯片", amd64: "Intel", x64: "Intel", x86_64: "Intel" };
// the most likely pick comes first and gets the primary button: Apple chips before Intel, installer before zip
const DL_PREFER = ["arm64", "arm64-v8a", "setup", "universal", "amd64", "x64", "x86_64", "portable", "zip"];
const dlRank = (k) => { const i = DL_PREFER.indexOf(k.slice(k.indexOf("-") + 1)); return i < 0 ? DL_PREFER.length : i; };

async function viewDownload(view) {
  const v = await api("/api/client/version");
  const files = (v && v.files) || {};
  const keys = Object.keys(files);
  const cards = DL_OS.map((o) => {
    const mine = keys.filter((k) => o.prefixes.some((p) => k === p || k.startsWith(p + "-")))
      .sort((a, b) => dlRank(a) - dlRank(b));
    const buttons = mine.map((k, i) => {
      const suffix = k.includes("-") ? k.slice(k.indexOf("-") + 1) : "";
      const label = mine.length > 1 ? (o.os === "macos" && DL_MAC[suffix]) || DL_LABEL[suffix] || suffix : `${o.name} 版`;
      return h("a", { class: "btn" + (i === 0 ? " primary" : ""), href: files[k] }, `下载 ${label}`);
    });
    return h("div", { class: "card dl-card" },
      h("h2", null, o.name),
      h("p", { class: "muted dl-req" }, o.req),
      h("div", { class: "dl-actions" }, ...(buttons.length ? buttons : [h("span", { class: "muted" }, "即将推出")])),
      h("p", { class: "hint" }, o.tip),
      o.cmd ? h("div", { class: "dl-cmd" }, h("code", null, o.cmd), h("button", { class: "btn sm", onclick: () => copy(o.cmd) }, "复制")) : null);
  });
  view.replaceChildren(
    h("div", { class: "head" }, h("div", null, h("h1", null, "下载客户端"),
      h("p", { class: "muted" }, v && v.version
        ? `最新版本 v${v.version}。用账号密码登录后自动导入订阅并保持同步，网页上改的规则客户端会自己跟上。`
        : "客户端即将推出。"))),
    v && v.notes ? h("div", { class: "card" }, h("h2", null, "更新内容"), h("p", { style: "margin:0" }, v.notes)) : null,
    h("div", { class: "dl-grid" }, ...cards));
}

// ---------- 我的服务器：在 Linux 服务器上装 babel 命令（app/agent/babel.sh），这里看它们的心跳 ----------
const cmdBox = (cmd) => h("div", { class: "dl-cmd" }, h("code", null, cmd),
  h("button", { class: "btn sm", type: "button", onclick: () => copy(cmd) }, "复制"));

async function viewServers(view) {
  const all = !!me.is_admin;
  const meta = h("p", { class: "muted" });
  const body = h("tbody");
  const add = h("button", { class: "btn primary" }, "添加服务器");
  add.addEventListener("click", busy(add, async () => {
    const r = await api("/api/me/servers/code", { method: "POST" });
    modal("添加服务器", h("div", { style: "display:grid;gap:12px" },
      h("p", { class: "hint", style: "margin:0" }, "用 root 或能 sudo 的账号登录服务器，运行下面这条命令。安装码 15 分钟内有效，只能用一次。"),
      h("div", { class: "invite-big" }, r.code),
      cmdBox(r.command),
      h("p", { class: "hint", style: "margin:0" }, "系统里没有 curl 的话用这条："),
      cmdBox(r.command_wget),
      h("p", { class: "hint", style: "margin:0" },
        "支持用 systemd 的 Debian、Ubuntu、Rocky / Alma / CentOS Stream、Fedora、Arch、openSUSE，x86_64 / arm64 / armv7。",
        "代理只监听服务器本机的 127.0.0.1:7890，不对外开放；装好后在这一页能看到它。")),
    () => load(), "完成", { cancel: false });
  }));
  const cols = () => [h("th", null, "服务器"), h("th", null, "状态"), h("th", null, "当前节点"),
    h("th", { class: "hide-sm" }, "系统代理"), h("th", { class: "hide-sm" }, "版本"), h("th", { class: "hide-sm" }, "最近上报"), h("th", null, "操作")];
  let latest = "";
  function row(s) {
    const del = h("button", { class: "btn sm danger" }, "移除");
    del.addEventListener("click", busy(del, async () => {
      if (!confirm(`移除「${s.name}」？这台服务器下次上报时（最多 5 分钟）会自动停止代理。要把文件也清理掉，在服务器上运行 sudo babel uninstall。`)) return;
      await api(`/api/me/servers/${s.id}`, { method: "DELETE" }); toast("已移除"); await load();
    }));
    const state = !s.online ? ["s-down", "离线"] : s.core_active ? ["s-up", "在线"] : ["s-warn", "内核未运行"];
    const sys = [s.os, s.arch].filter(Boolean).join(" · ");
    const owner = all && s.owner && s.owner !== me.username ? h("span", { class: "tag", style: "margin-left:6px" }, s.owner) : null;
    const old = latest && s.agent && s.agent !== latest;
    return h("tr", null,
      h("td", null, h("div", { class: "name" }, s.name, owner),
        h("div", { class: "muted", style: "font-size:12px" }, sys || "—", s.ip ? h("span", { class: "addr" }, ` · ${s.ip}`) : null)),
      h("td", { style: "white-space:nowrap" }, h("span", { class: state[0] }, h("span", { class: "dot" }), state[1])),
      h("td", null, s.node ? [h("div", { class: "name" }, s.node),
        h("div", { class: "muted", style: "font-size:12px" }, s.group || "", s.delay ? [" · ", h("span", { class: latClass(s.delay) }, `${s.delay} ms`)] : "")] : h("span", { class: "muted" }, "—")),
      h("td", { class: "hide-sm" }, s.proxy_env ? h("span", { class: "s-up" }, "已开启") : h("span", { class: "muted" }, "未开启"),
        s.port ? h("div", { class: "muted", style: "font-size:12px" }, `127.0.0.1:${s.port}`) : null),
      h("td", { class: "hide-sm" }, h("div", null, s.agent ? `babel ${s.agent}` : "—", old ? h("span", { class: "tag", style: "margin-left:6px", title: "在服务器上运行 sudo babel update" }, "可更新") : null),
        h("div", { class: "muted", style: "font-size:12px" }, s.core ? `mihomo ${s.core}` : "")),
      h("td", { class: "hide-sm muted", title: fmtTime(s.last_seen_at) }, ago(s.last_seen_at)),
      h("td", null, del));
  }
  async function load() {
    const data = await api("/api/me/servers" + (all ? "?all=1" : ""));
    latest = data.agent_latest || "";
    const online = data.servers.filter((s) => s.online).length;
    meta.textContent = data.servers.length
      ? `共 ${data.servers.length} 台，${online} 台在线。服务器每 5 分钟上报一次，每小时同步一次你的订阅和分流规则。` + (all ? "管理员能看到所有用户的服务器。" : "")
      : "在 Linux 服务器上装一个 babel 命令，服务器就能用你的节点和分流规则上网。";
    body.replaceChildren(...(data.servers.length ? data.servers.map(row)
      : [h("tr", null, h("td", { colspan: 7, class: "empty" }, "还没有服务器。点「添加服务器」，在服务器上运行一条命令就装好了。"))]));
  }
  await load();
  // `…` in the text becomes inline code
  const md = (text) => text.split("`").map((t, i) => (i % 2 ? h("code", null, t) : t));
  view.replaceChildren(
    h("div", { class: "head" }, h("div", null, h("h1", null, "我的服务器"), meta), add),
    h("div", { class: "card" }, h("div", { class: "table-wrap" }, h("table", null, h("thead", null, h("tr", null, cols())), body))),
    h("div", { class: "card" }, h("h2", null, "在服务器上怎么用"),
      h("ul", { style: "margin:0;padding-left:20px;display:grid;gap:6px" }, [
        "`sudo babel on` 让之后登录的 shell 都走代理，国内站点按规则仍然直连；`sudo babel off` 关闭",
        "`curl -x http://127.0.0.1:7890 https://example.com` 只让一条命令走代理（HTTP 和 SOCKS5 共用这个端口）",
        "`babel status` 查看状态；`sudo babel use` 查看和切换节点",
        "`sudo babel panel` 打开本机网页面板：通过 SSH 隧道访问，面板不对公网开放",
        "`sudo babel update` 更新 babel 和 mihomo；`sudo babel uninstall` 卸载",
      ].map((t) => h("li", null, md(t)))),
      h("p", { class: "hint" }, md("服务器用的是你的分流规则。在「分流规则」改完后，服务器每小时自动同步；急的话在服务器上运行 `sudo babel sync`。"))));
  const timer = refreshTimer = setInterval(() => view.isConnected ? load().catch(() => {}) : clearInterval(timer), 30000);
}

async function viewRules(view) {
  const data = await api("/api/me/override");
  const ta = h("textarea", { class: "code", spellcheck: "false", value: data.override });
  ta.addEventListener("keydown", (e) => {
    if (e.key === "Tab") { e.preventDefault(); ta.setRangeText("  ", ta.selectionStart, ta.selectionEnd, "end"); }
    if ((e.metaKey || e.ctrlKey) && e.key === "s") { e.preventDefault(); save.click(); }
  });
  const out = h("div");
  function showResult(r) {
    const kids = [];
    if (r.error) kids.push(h("div", { class: "warns" }, r.error));
    else if (r.warnings && r.warnings.length) kids.push(h("ul", { class: "warns" }, r.warnings.map((w) => h("li", null, w))));
    else kids.push(h("div", { class: "ok-box" }, "检查通过，没有发现问题。"));
    if (r.preview) kids.push(h("details", null, h("summary", { style: "cursor:pointer;margin-top:12px" }, "查看最终生成的配置"), h("pre", { class: "preview" }, r.preview)));
    out.replaceChildren(...kids);
  }
  const check = h("button", { class: "btn" }, "检查并预览");
  check.addEventListener("click", busy(check, async () => showResult(await api("/api/me/override/check", { method: "POST", body: { override: ta.value } }))));
  const save = h("button", { class: "btn primary" }, "保存");
  save.addEventListener("click", busy(save, async () => {
    const r = await api("/api/me/override", { method: "PUT", body: { override: ta.value } });
    showResult({ warnings: r.warnings }); toast("已保存，客户端更新订阅后生效");
  }));
  const reset = h("button", { class: "btn ghost" }, "恢复默认");
  reset.addEventListener("click", busy(reset, async () => {
    if (!confirm("用默认规则替换编辑器里的内容？（点保存后才生效）")) return;
    ta.value = (await api("/api/override/default")).override;
  }));
  const insert = (text) => { ta.focus(); ta.setRangeText(text, ta.selectionStart, ta.selectionEnd, "end"); };
  const help = h("div", { class: "card help" },
    h("h3", null, "可用的代理组（点击插入）"),
    h("div", { class: "chips" }, data.groups.map((g) => h("button", { class: "chip", onclick: () => insert(g) }, g)), ["DIRECT", "REJECT"].map((g) => h("button", { class: "chip", onclick: () => insert(g) }, g))),
    h("h3", null, "常用写法"),
    h("ul", null,
      h("li", null, h("code", null, "DOMAIN-SUFFIX,example.com,DIRECT"), " 域名及子域名"),
      h("li", null, h("code", null, "DOMAIN-KEYWORD,google,节点选择"), " 包含关键字"),
      h("li", null, h("code", null, "IP-CIDR,1.2.3.0/24,DIRECT,no-resolve")),
      h("li", null, h("code", null, "RULE-SET,名称,节点选择"), " 引用规则集"),
      h("li", null, h("code", null, "PROCESS-NAME,WeChat,DIRECT"), " 按程序（电脑端）")),
    h("h3", null, "合并方式"),
    h("ul", null,
      h("li", null, h("code", null, "prepend-rules"), " 插到最前，优先级最高"),
      h("li", null, h("code", null, "rules"), " 整体替换规则列表"),
      h("li", null, h("code", null, "rule-providers"), " 与默认规则集合并"),
      h("li", null, h("code", null, "append-proxy-groups"), " 新增代理组"),
      h("li", null, h("code", null, "keep-proxy-groups"), " 只保留列出的代理组")),
    h("p", { class: "hint" }, "规则从上往下匹配，命中第一条就停止。保存后客户端更新订阅即可生效。"));
  view.replaceChildren(
    h("div", { class: "head" }, h("div", null, h("h1", null, "分流规则"),
      h("p", { class: "muted" }, data.is_default ? (data.admin_default ? "你正在使用管理员默认规则（在「系统设置」里统一修改）。" : "你正在使用默认规则。") + "修改并保存后就是你自己的规则，只影响你的订阅。" : "这是你自己的规则，只影响你的订阅。")),
      h("div", { class: "row" }, reset, check, save)),
    h("div", { class: "editor-layout" }, h("div", { class: "card", style: "padding:12px" }, ta, out), help));
}

// one table for both the shared pool (admins) and a user's own sources; `own` switches API and fields
async function sourcesView(view, own) {
  const base = own ? "/api/me/sources" : "/api/sources";
  const list = await api(base);
  function form(s = {}) {
    const kind = h("select", { name: "kind" }, h("option", { value: "sub" }, "订阅链接（机场 / S-UI 等）"), h("option", { value: "links" }, "节点分享链接（每行一个）"));
    kind.value = s.kind || "sub";
    const url = h("label", null, "订阅地址", h("input", { name: "url", value: s.url || "", placeholder: "https://..." }));
    const content = h("label", null, "节点链接", h("textarea", { name: "content", class: "code", style: "min-height:140px", value: s.content || "", placeholder: "每行一个分享链接：anytls://… vless://… hysteria2://…\n也可以粘贴 Clash 格式：proxies: [...]" }));
    const sync = () => { url.classList.toggle("hidden", kind.value !== "sub"); content.classList.toggle("hidden", kind.value === "sub"); };
    kind.addEventListener("change", sync); sync();
    const check = (name, checked, text) => h("label", { class: "check" }, h("input", { name, type: "checkbox", checked }), text);
    const el = h("div", { style: "display:grid;gap:12px" },
      h("label", null, "名称（也会作为订阅里的分组名）", h("input", { name: "name", value: s.name || "", placeholder: "例如：机场A" })),
      h("label", null, "类型", kind), url, content,
      h("label", null, "排除节点（正则，匹配名称的节点会被忽略）", h("input", { name: "exclude", value: s.exclude ?? "剩余|到期|过期|官网|流量|重置|Expire|Traffic", placeholder: "可留空" })),
      own ? null : check("chain", !!s.chain, "经「✈️ 前置中转」连接（链式代理：先连其它节点，再由它连到这里的节点，适合住宅 IP / 落地节点）"),
      check("exclusive", !!s.exclusive, "专用节点：不参与「自动选择」「故障转移」，只在规则指定或手动选择时使用"),
      own ? null : check("admin_only", s.id ? !!s.admin_only : false, "仅管理员可用：不会出现在普通用户的订阅里，也不能分配给他们（住宅 IP 必须勾选）"),
      own ? h("p", { class: "hint", style: "margin:0" }, "这里的节点只会出现在你自己的订阅里。服务器不会测速这些节点，延迟请在客户端里测。") : null);
    el.read = () => {
      const v = { name: $("[name=name]", el).value, kind: kind.value, url: $("[name=url]", el).value, content: $("[name=content]", el).value,
        exclude: $("[name=exclude]", el).value, exclusive: $("[name=exclusive]", el).checked };
      if (!own) Object.assign(v, { chain: $("[name=chain]", el).checked, admin_only: $("[name=admin_only]", el).checked });
      return v;
    };
    return el;
  }
  const fetched = (r, ok) => toast(r.fetch_error ? `${ok}，但拉取失败：${r.fetch_error}` : `${ok}，解析到 ${r.count} 个节点`);
  const add = h("button", { class: "btn primary" }, "添加来源");
  add.addEventListener("click", () => { const f = form(); modal(own ? "添加我的节点" : "添加节点来源", f, async () => {
    fetched(await api(base, { method: "POST", body: f.read() }), "已添加"); route();
  }, "添加"); });
  const rows = list.map((s) => {
    const refresh = h("button", { class: "btn sm" }, "更新");
    refresh.addEventListener("click", busy(refresh, async () => {
      const r = await api(`${base}/${s.id}/refresh`, { method: "POST" });
      toast(r.fetch_error ? `更新失败：${r.fetch_error}` : `已更新，${r.count} 个节点`); route();
    }));
    const edit = h("button", { class: "btn sm", onclick: () => { const f = form(s); modal(own ? "编辑我的节点" : "编辑节点来源", f, async () => {
      const r = await api(`${base}/${s.id}`, { method: "PUT", body: f.read() });
      toast(r.fetch_error ? `已保存，但拉取失败：${r.fetch_error}` : "已保存"); route(); }); } }, "编辑");
    const tog = h("button", { class: "btn sm" }, s.enabled ? "停用" : "启用");
    tog.addEventListener("click", busy(tog, async () => { await api(`${base}/${s.id}`, { method: "PUT", body: { enabled: !s.enabled } }); route(); }));
    const del = h("button", { class: "btn sm danger" }, "删除");
    del.addEventListener("click", busy(del, async () => {
      if (!confirm(own ? `删除「${s.name}」？它的节点会从你的订阅中移除。` : `删除来源「${s.name}」？它的节点会从所有人的订阅中移除，分配给用户的也会一起收回。`)) return;
      await api(`${base}/${s.id}`, { method: "DELETE" }); toast("已删除"); route();
    }));
    const tags = [s.admin_only ? h("span", { class: "tag tag-lock" }, "仅管理员") : null,
      s.chain ? h("span", { class: "tag" }, "经前置中转") : null, s.exclusive ? h("span", { class: "tag" }, "专用") : null].filter(Boolean);
    return h("tr", null,
      h("td", null, h("div", { class: "name" }, s.name), h("div", { class: "muted", style: "font-size:12px;word-break:break-all" },
        s.kind === "sub" ? s.url.replace(/([?&](token|key|uuid|password)=)[^&]+/gi, "$1***") : "手动添加的节点链接"),
        tags.length ? h("div", { class: "row", style: "margin-top:4px;gap:4px" }, tags) : null),
      h("td", null, s.enabled ? h("span", { class: "s-up" }, h("span", { class: "dot" }), "启用") : h("span", { class: "s-unknown" }, h("span", { class: "dot" }), "停用")),
      h("td", { class: "num" }, s.count),
      h("td", { class: "hide-sm" }, ago(s.last_fetch), s.last_error ? h("div", { class: "err", style: "font-size:12px" }, s.last_error) : null),
      h("td", null, h("div", { class: "row" }, refresh, edit, tog, del)));
  });
  view.replaceChildren(
    h("div", { class: "head" }, h("div", null, h("h1", null, own ? "我的节点" : "节点来源"),
      h("p", { class: "muted" }, own
        ? "添加你自己的订阅或节点链接（最多 10 个），只会出现在你的订阅里。管理员分配给你的节点在「节点状态」里查看。"
        : "订阅链接每 6 小时自动更新一次（可在系统设置里修改）。新用户默认没有节点，需要在「用户管理」里分配；标为「仅管理员」的来源不会给普通用户。")), add),
    h("div", { class: "card" }, h("div", { class: "table-wrap" }, h("table", null,
      h("thead", null, h("tr", null, h("th", null, "名称"), h("th", null, "状态"), h("th", null, "节点数"), h("th", { class: "hide-sm" }, "上次更新"), h("th", null, "操作"))),
      h("tbody", null, rows.length ? rows : h("tr", null, h("td", { colspan: 5, class: "empty" }, own ? "还没有添加节点，点右上角的「添加来源」" : "还没有节点来源")))))));
}
function viewSources(view) { return sourcesView(view, false); }
function viewMySources(view) { return sourcesView(view, true); }

async function viewUsers(view) {
  const [list, inv] = await Promise.all([api("/api/users"), api("/api/invites")]);
  const add = h("button", { class: "btn" }, "添加用户");
  const gen = h("button", { class: "btn primary", onclick: () => newInvite() }, "生成邀请码");
  const inviteLink = (code) => `${location.origin}/app#register=${code}`;
  function showInvite(x, title = "分享邀请码") {
    const link = inviteLink(x.code);
    modal(title, h("div", { style: "display:grid;gap:12px" },
      h("div", { class: "invite-big" }, x.code),
      h("label", null, "注册链接（打开后自动填好邀请码）",
        h("div", { class: "sub-url" }, h("input", { readonly: true, value: link, onfocus: (e) => e.target.select() }),
          h("button", { class: "btn primary", type: "button", onclick: () => copy(link) }, "复制链接"))),
      h("p", { class: "hint", style: "margin:0" }, `可注册 ${x.max_uses} 人（已用 ${x.uses}），`,
        x.expires_at ? `${fmtTime(x.expires_at)} 前有效。` : "不过期。",
        "对方先填邀请码，再用邮箱收验证码完成注册，注册出来的是普通用户。")),
    () => {}, "完成", { cancel: false });
  }
  function newInvite() {
    const days = h("select", null, [["1", "1 天"], ["3", "3 天"], ["7", "7 天"], ["30", "30 天"], ["0", "不过期"]]
      .map(([v, t]) => h("option", { value: v }, t)));
    days.value = "7";
    const f = h("div", { class: "grid2" },
      h("label", null, "可注册人数", h("input", { name: "max_uses", type: "number", min: 1, max: 100, value: 1 })),
      h("label", null, "有效期", days),
      h("div", { class: "span2" }, h("label", null, "备注（可选，只有管理员能看到）", h("input", { name: "note", maxlength: 40, placeholder: "例如：给小王" }))),
      h("p", { class: "hint span2", style: "margin:0" }, "用邀请码注册的都是普通用户，使用默认分流规则，默认没有节点，注册后在这里给他们分配；需要管理员权限的话也在这里设置。"));
    modal("生成邀请码", f, async () => {
      const x = await api("/api/invites", { method: "POST", body: { max_uses: +$("[name=max_uses]", f).value, days: +days.value, note: $("[name=note]", f).value } });
      route(); showInvite(x, "邀请码已生成");
    }, "生成");
  }
  async function grantNodes(u) {
    const g = await api(`/api/users/${u.id}/grants`);
    const groups = g.sources.map((src) => {
      const all = h("input", { type: "checkbox", checked: src.whole, disabled: src.admin_only });
      const nodes = src.nodes.map((n) => ({ n, picked: n.granted, box: h("input", { type: "checkbox", checked: n.granted }) }));
      nodes.forEach((x) => x.box.addEventListener("change", () => { x.picked = x.box.checked; }));
      // a whole source covers every node: show them all ticked, and bring back the single picks if it's unticked
      const sync = () => nodes.forEach((x) => { x.box.disabled = all.checked; x.box.checked = all.checked || x.picked; });
      all.addEventListener("change", sync);
      const head = h("label", { class: "check grant-src" }, all, h("span", { class: "name" }, src.name),
        src.admin_only ? h("span", { class: "tag tag-lock" }, "仅管理员") : null,
        src.enabled ? null : h("span", { class: "tag" }, "已停用"),
        h("span", { class: "muted grant-note" }, src.admin_only ? "不能分配给普通用户" : `整个来源 · ${src.nodes.length} 个节点，以后新增的也会自动分配`));
      const el = h("div", { class: "grant-group" }, head,
        nodes.length ? h("div", { class: "grant-nodes" }, nodes.map(({ n, box }) => h("label", { class: "check" }, box, n.name))) : null);
      queueMicrotask(sync);
      return { src, all, nodes, el };
    });
    const body = h("div", { style: "display:grid;gap:10px" },
      h("p", { class: "hint", style: "margin:0" }, `勾选整个来源，或只勾选其中几个节点。保存后 ${g.user} 下次更新订阅就会生效。`),
      h("div", { class: "grant-list" }, groups.length ? groups.map((x) => x.el) : h("p", { class: "muted" }, "还没有节点来源")));
    modal(`给 ${g.user} 分配节点`, body, async () => {
      const sources = groups.filter((x) => x.all.checked && !x.src.admin_only).map((x) => x.src.id);
      const nodes = groups.filter((x) => !x.all.checked && !x.src.admin_only).flatMap((x) => x.nodes.filter((y) => y.picked).map((y) => y.n.key));
      const r = await api(`/api/users/${u.id}/grants`, { method: "PUT", body: { sources, nodes } });
      toast(r.sources || r.nodes ? `已分配 ${r.sources} 个来源、${r.nodes} 个节点` : "已收回全部节点"); route();
    });
  }
  add.addEventListener("click", () => {
    const f = h("div", { style: "display:grid;gap:12px" },
      h("label", null, "用户名", h("input", { name: "username", autocomplete: "off" })),
      h("label", null, "初始密码（至少 8 位，告诉对方后让其自行修改）", h("input", { name: "password", type: "password", autocomplete: "new-password" })),
      h("label", { class: "check" }, h("input", { name: "is_admin", type: "checkbox" }), "管理员（可以管理节点、用户和设置）"));
    modal("添加用户", f, async () => {
      await api("/api/users", { method: "POST", body: { username: $("[name=username]", f).value, password: $("[name=password]", f).value, is_admin: $("[name=is_admin]", f).checked } });
      toast("已添加"); route();
    }, "添加");
  });
  const rows = list.map((u) => {
    const act = (label, body, confirmText, cls = "btn sm") => {
      const b = h("button", { class: cls }, label);
      b.addEventListener("click", busy(b, async () => {
        if (confirmText && !confirm(confirmText)) return;
        await api(`/api/users/${u.id}`, { method: "PUT", body }); toast("已完成"); route();
      }));
      return b;
    };
    const pw = h("button", { class: "btn sm", onclick: () => {
      const f = h("label", null, "新密码（至少 8 位）", h("input", { type: "password", autocomplete: "new-password" }));
      modal(`重置 ${u.username} 的密码`, f, async () => { await api(`/api/users/${u.id}`, { method: "PUT", body: { password: $("input", f).value } }); toast("密码已重置"); });
    } }, "重置密码");
    const del = h("button", { class: "btn sm danger" }, "删除");
    del.addEventListener("click", busy(del, async () => {
      if (!confirm(`删除用户 ${u.username}？其订阅链接会立即失效。`)) return;
      await api(`/api/users/${u.id}`, { method: "DELETE" }); toast("已删除"); route();
    }));
    const self = u.id === me.id;
    return h("tr", null,
      h("td", null, h("div", { class: "name" }, u.username, u.is_admin ? h("span", { class: "tag", style: "margin-left:6px" }, "管理员") : null),
        u.email ? h("div", { class: "muted", style: "font-size:12px;word-break:break-all" }, u.email, u.invited_by ? ` · 由 ${u.invited_by} 邀请` : "") : null,
        h("div", { class: "muted", style: "font-size:12px" }, u.custom_rules ? "自定义规则" : "默认规则", u.devices ? ` · ${u.devices} 台客户端` : ""),
        u.is_admin ? null : h("div", { class: "muted", style: "font-size:12px" },
          u.granted.sources || u.granted.nodes
            ? `已分配 ${[u.granted.sources ? `${u.granted.sources} 个来源` : "", u.granted.nodes ? `${u.granted.nodes} 个节点` : ""].filter(Boolean).join("、")}`
            : h("span", { class: "warn-text" }, "未分配节点"),
          u.own_sources ? ` · 自己添加 ${u.own_sources} 个来源` : "")),
      h("td", null, u.enabled ? h("span", { class: "s-up" }, h("span", { class: "dot" }), "正常") : h("span", { class: "s-down" }, h("span", { class: "dot" }), "已停用")),
      h("td", { class: "hide-sm muted" }, ago(u.last_sub_at)),
      h("td", null, h("div", { class: "row" },
        h("button", { class: "btn sm", onclick: () => copy(u.sub_url) }, "复制订阅"),
        u.is_admin ? null : (() => { const b = h("button", { class: "btn sm" }, "分配节点"); b.addEventListener("click", busy(b, () => grantNodes(u))); return b; })(),
        pw,
        self ? null : act(u.enabled ? "停用" : "启用", { enabled: !u.enabled }),
        self ? null : act(u.is_admin ? "取消管理员" : "设为管理员", { is_admin: !u.is_admin }),
        act("重置链接", { reset_token: true }, `重置 ${u.username} 的订阅链接？旧链接会立即失效。`),
        u.custom_rules ? act("清空规则", { reset_rules: true }, `把 ${u.username} 的规则恢复为默认？`) : null,
        self ? null : del)));
  });
  const ST = { active: ["s-up", "可用"], used: ["s-unknown", "已用完"], expired: ["s-unknown", "已过期"], revoked: ["s-down", "已失效"] };
  const invRows = inv.invites.map((x) => {
    const del = h("button", { class: "btn sm danger" }, "删除");
    del.addEventListener("click", busy(del, async () => {
      if (!confirm(`删除邀请码 ${x.code}？还没注册的人就不能再用它了，已经注册的账号不受影响。`)) return;
      await api(`/api/invites/${x.id}`, { method: "DELETE" }); toast("已删除"); route();
    }));
    const [cls, label] = ST[x.state] || ["s-unknown", x.state];
    return h("tr", null,
      h("td", null, h("div", { class: "code-text" }, x.code),
        x.note ? h("div", { class: "muted", style: "font-size:12px" }, x.note) : null,
        x.used_by.length ? h("div", { class: "muted", style: "font-size:12px" }, "已注册：", x.used_by.join("、")) : null),
      h("td", { class: "hide-sm" }, x.creator || "—"),
      h("td", { class: "num" }, `${x.uses} / ${x.max_uses}`),
      h("td", { style: "white-space:nowrap" }, h("span", { class: cls }, h("span", { class: "dot" }), label)),
      h("td", { class: "hide-sm muted num", title: x.state === "revoked" ? "生成它的管理员已被删除、停用或取消管理员" : null },
        x.expires_at ? fmtTime(x.expires_at) : "不过期"),
      h("td", null, h("div", { class: "row" },
        x.state === "active" ? h("button", { class: "btn sm", onclick: () => showInvite(x) }, "分享") : null, del)));
  });
  view.replaceChildren(
    h("div", { class: "head" }, h("div", null, h("h1", null, "用户管理"), h("p", { class: "muted" }, "每个用户有自己的登录账号、分流规则和订阅链接。新用户默认没有节点：用「分配节点」把共享节点分给他们，他们也可以在「我的节点」里添加自己的。仅管理员可用的来源（如住宅 IP）不能分配。")),
      h("div", { class: "row" }, add, gen)),
    h("div", { class: "card" }, h("div", { class: "table-wrap" }, h("table", null,
      h("thead", null, h("tr", null, h("th", null, "用户"), h("th", null, "状态"), h("th", { class: "hide-sm" }, "上次拉取订阅"), h("th", null, "操作"))),
      h("tbody", null, rows)))),
    h("div", { class: "card" },
      h("div", { class: "card-head" }, h("div", null, h("h2", null, "邀请码"),
        h("p", { class: "hint" }, "把邀请码或注册链接发给对方：先填邀请码，才能用邮箱收验证码注册。注册出来的都是普通用户。"))),
      inv.smtp_ready ? null : h("div", { class: "warns", style: "margin:4px 0 12px" }, "还没有配置发信邮箱，对方收不到注册验证码。先到「系统设置 → 邮件发信」填好 SMTP。"),
      h("div", { class: "table-wrap" }, h("table", null,
        h("thead", null, h("tr", null, h("th", null, "邀请码"), h("th", { class: "hide-sm" }, "生成人"), h("th", null, "已注册"),
          h("th", null, "状态"), h("th", { class: "hide-sm" }, "到期"), h("th", null, "操作"))),
        h("tbody", null, invRows.length ? invRows : h("tr", null, h("td", { colspan: 6, class: "empty" }, "还没有邀请码，点上方的「生成邀请码」")))))));
}

async function viewSettings(view) {
  const s = await api("/api/settings");
  const inp = (key, label, attrs = {}) => h("label", null, label, h("input", { name: key, value: s[key] ?? "", ...attrs }));
  const chk = (key, label) => h("label", { class: "check" }, h("input", { name: key, type: "checkbox", checked: s[key] === "1" }), label);
  const sec = h("select", { name: "smtp_security" }, h("option", { value: "ssl" }, "SSL（通常端口 465）"), h("option", { value: "starttls" }, "STARTTLS（通常端口 587）"), h("option", { value: "none" }, "不加密"));
  sec.value = s.smtp_security || "ssl";
  const defTa = h("textarea", { name: "default_override", class: "code", spellcheck: "false", style: "min-height:260px", value: s.default_override });
  const adminTa = h("textarea", { name: "admin_default_override", class: "code", spellcheck: "false", style: "min-height:260px", value: s.admin_default_override, placeholder: "留空则管理员和普通用户使用同一套默认规则" });
  const noticeTa = h("textarea", { name: "client_notice", maxlength: 500, style: "min-height:72px", value: s.client_notice || "", placeholder: "例如：今晚 23:00 维护，约 10 分钟。留空则不显示" });
  const form = h("form", null,
    h("div", { class: "card" }, h("h2", null, "检测"),
      h("div", { class: "grid3" },
        h("label", null, "检测间隔（分钟）", h("input", { name: "check_interval_min", type: "number", min: 1, value: Math.round(s.check_interval / 60) })),
        inp("fail_threshold", "连续失败几次判定离线", { type: "number", min: 1 }),
        inp("test_timeout", "单次超时（毫秒）", { type: "number", min: 1000, step: 500 }),
        h("label", null, "订阅自动更新间隔（小时）", h("input", { name: "source_refresh_h", type: "number", min: 1, value: Math.round(s.source_refresh / 3600) }))),
      h("div", { class: "row", style: "margin-top:12px;gap:20px" }, chk("notify_recovery", "节点恢复时也发邮件"), chk("hide_offline", "订阅中隐藏已离线的节点"))),
    h("div", { class: "card" }, h("h2", null, "邮件发信"),
      h("div", { class: "grid3" },
        inp("smtp_host", "SMTP 服务器", { placeholder: "smtp.qq.com" }), inp("smtp_port", "端口", { type: "number" }), h("label", null, "加密方式", sec),
        inp("smtp_user", "SMTP 用户名", { autocomplete: "off" }),
        h("label", null, "SMTP 密码 / 授权码", h("input", { name: "smtp_pass", type: "password", autocomplete: "new-password", placeholder: s.has_smtp_pass ? "已设置（留空表示不修改）" : "" })),
        inp("smtp_from", "发件人（留空则用 SMTP 用户名）"),
        h("div", { class: "span2" }, inp("alert_to", "管理员收件邮箱（多个用分号隔开）"))),
      h("p", { class: "hint" }, "节点离线提醒、新用户注册通知发到上面的管理员收件邮箱；注册验证码也用这个 SMTP 发给注册的人。"),
      h("p", { class: "hint" }, "QQ 邮箱 / 163 邮箱需要在邮箱设置里开启 SMTP 并生成「授权码」，这里填授权码而不是登录密码。")),
    h("div", { class: "card" }, h("h2", null, "客户端公告"),
      h("p", { class: "hint", style: "margin:0 0 8px" }, "显示在所有用户的 Babel Host 客户端里，客户端同步时获取，最多 500 字。"), noticeTa),
    h("div", { class: "card" }, h("h2", null, "普通用户的默认分流规则"),
      h("p", { class: "hint", style: "margin:0 0 8px" }, "没有自定义过规则的普通用户都使用这里的内容。"), defTa),
    h("div", { class: "card" }, h("h2", null, "管理员的默认分流规则"),
      h("p", { class: "hint", style: "margin:0 0 8px" }, "没有自定义过规则的管理员使用这里的内容；留空则和普通用户一样。"), adminTa),
    h("div", { class: "row" }, h("button", { class: "btn primary", type: "submit" }, "保存设置"), h("button", { class: "btn", type: "button", id: "test-mail" }, "发送测试邮件")));
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const v = (n) => form.elements[n].value;
    const body = {
      check_interval: Math.max(1, +v("check_interval_min")) * 60, fail_threshold: v("fail_threshold"), test_timeout: v("test_timeout"),
      source_refresh: Math.max(1, +v("source_refresh_h")) * 3600,
      notify_recovery: form.elements.notify_recovery.checked ? 1 : 0, hide_offline: form.elements.hide_offline.checked ? 1 : 0,
      smtp_host: v("smtp_host"), smtp_port: v("smtp_port"), smtp_security: v("smtp_security"), smtp_user: v("smtp_user"),
      smtp_pass: v("smtp_pass"), smtp_from: v("smtp_from"), alert_to: v("alert_to"), default_override: v("default_override"),
      admin_default_override: v("admin_default_override"), client_notice: v("client_notice"),
    };
    try { await api("/api/settings", { method: "PUT", body }); toast("设置已保存"); form.elements.smtp_pass.value = ""; }
    catch (err) { toast(err.message); }
  });
  view.replaceChildren(h("div", { class: "head" }, h("div", null, h("h1", null, "系统设置"))), form);
  const tm = $("#test-mail", view);
  tm.addEventListener("click", busy(tm, async () => { await api("/api/settings/test-email", { method: "POST" }); toast("测试邮件已发送，请查收"); }));
}

async function viewEvents(view) {
  const list = await api("/api/events");
  const LV = { error: "错误", warn: "警告", info: "信息" };
  view.replaceChildren(
    h("div", { class: "head" }, h("div", null, h("h1", null, "事件日志"), h("p", { class: "muted" }, "节点上下线、邮件发送、订阅更新失败等记录（保留最近 500 条）。"))),
    h("div", { class: "card" }, list.length ? list.map((e) => h("div", { class: "ev" },
      h("span", { class: "muted num" }, fmtTime(e.ts)), h("span", { class: "lv-" + e.level }, LV[e.level] || e.level), h("span", null, e.message)))
      : h("div", { class: "empty" }, "暂无事件")));
}

boot();
