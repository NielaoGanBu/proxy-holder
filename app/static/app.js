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
  if (r.status === 401 && path !== "/api/login") { if (me) showLogin(); throw new Error("请先登录"); }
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
  const close = () => bg.close();
  const ok = h("button", { class: "btn primary" }, okText);
  ok.addEventListener("click", busy(ok, async () => { if ((await onOk()) !== false) close(); }));
  let downOnBg = false;
  const bg = h("dialog", { class: "modal-bg", "aria-label": title, onmousedown: (e) => { downOnBg = e.target === bg; },
    onclick: (e) => { if (e.target === bg && downOnBg) close(); } },
    h("div", { class: "modal" }, h("h2", null, title), body,
      h("div", { class: "actions" }, cancel ? h("button", { class: "btn", onclick: close }, "取消") : null, ok)));
  const message = $("#toast");
  bg.addEventListener("close", () => {
    if (message.parentNode === bg) document.body.append(message);
    bg.remove();
  });
  document.body.append(bg);
  bg.append(message);
  bg.showModal();
  const first = bg.querySelector("input,textarea,select"); if (first) first.focus();
}

// 行内「更多 ⋯」菜单：视口定位防止被表格 overflow 裁切，点击空白或滚动时收起
function closeMenus(except) {
  document.querySelectorAll("details.act-menu[open]").forEach((d) => {
    if (d !== except) d.removeAttribute("open");
  });
}
document.addEventListener("click", (e) => {
  const inside = e.target.closest && e.target.closest("details.act-menu");
  closeMenus(inside);
});
window.addEventListener("scroll", (e) => {
  if (!e.target.closest?.(".act-pop")) closeMenus(null);
}, true);
window.addEventListener("resize", () => closeMenus(null));
function bindMenu(details) {
  details.addEventListener("toggle", () => {
    if (!details.open) return;
    closeMenus(details);
    const sum = details.querySelector("summary"), pop = details.querySelector(".act-pop");
    if (!sum || !pop) return;
    const r = sum.getBoundingClientRect();
    const pw = pop.offsetWidth || 156, ph = pop.offsetHeight || 180;
    const left = Math.max(8, Math.min(r.right - pw, window.innerWidth - pw - 8));
    const top = r.bottom + 6 + ph <= window.innerHeight ? r.bottom + 6 : Math.max(8, r.top - ph - 6);
    pop.style.left = left + "px";
    pop.style.top = top + "px";
  });
  return details;
}

// 导航与操作图标
const ICONS = {
  nodes: '<path d="M2 12h5l3-8 4 16 3-8h5"/>',
  moon: '<path d="M20.5 14A9 9 0 0 1 10 3.5 9 9 0 1 0 20.5 14Z"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.4 1.4m11.2 11.2L19 19M5 19l1.4-1.4M17.6 6.4 19 5"/>',
  menu: '<rect x="3" y="3" width="7" height="7" rx="2"/><rect x="14" y="3" width="7" height="7" rx="2"/><rect x="3" y="14" width="7" height="7" rx="2"/><rect x="14" y="14" width="7" height="7" rx="2"/>',
  search: '<circle cx="10.5" cy="10.5" r="7"/><path d="m16 16 5 5"/>',
  sort: '<path d="M8 20V4l-4 4m12-4v16l4-4"/>',
  android: '<path d="M3 16a9 9 0 0 1 18 0zm5-8L5 4m11 4 3-4M8 12h.1m7.9 0h.1M3 19h18"/>',
  windows: '<path d="M3 4h8v7H3zm10 0h8v7h-8zM3 13h8v7H3zm10 0h8v7h-8z"/>',
  macos: '<path d="M17 2q-4 .5-4.5 4Q16.5 6 17 2ZM12 8C3 3 1 14 7 21q1 1 3 0t4 0q2 1 3 0 2-2 3-5-6-3-1-7-2-4-7-1Z"/>',
  sub: '<path d="M10 13a5 5 0 0 0 7.54.54l2-2a5 5 0 0 0-7.07-7.07l-1.72 1.71"/><path d="M14 11a5 5 0 0 0-7.54-.54l-2 2a5 5 0 0 0 7.07 7.07l1.71-1.71"/>',
  rules: '<polyline points="16 18 22 12 16 6"/><polyline points="8 6 2 12 8 18"/>',
  download: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/>',
  mysources: '<rect x="3" y="4" width="18" height="6" rx="2"/><rect x="3" y="14" width="18" height="6" rx="2"/><line x1="7" y1="7" x2="7.01" y2="7"/><line x1="7" y1="17" x2="7.01" y2="17"/>',
  sources: '<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v6c0 1.66 3.58 3 8 3s8-1.34 8-3V5"/><path d="M4 11v6c0 1.66 3.58 3 8 3s8-1.34 8-3v-6"/>',
  users: '<path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M23 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/>',
  settings: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9c.26.6.85 1 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/>',
  events: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="8" y1="13" x2="16" y2="13"/><line x1="8" y1="17" x2="13" y2="17"/>',
};
function navIcon(id) {
  const s = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  s.setAttribute("viewBox", "0 0 24 24");
  s.setAttribute("fill", "none"); s.setAttribute("stroke", "currentColor");
  s.setAttribute("stroke-width", "1.8");
  s.setAttribute("stroke-linecap", "round"); s.setAttribute("stroke-linejoin", "round");
  s.setAttribute("aria-hidden", "true");
  s.innerHTML = ICONS[id] || "";
  return s;
}

// 胶囊延迟走势图（最右为最新测速，正常基线中性灰，最新有效值钴蓝，中高延迟琥珀/绯红）
function spark(hist) {
  const w = 120, hgt = 22, n = hist.length;
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("class", "spark"); svg.setAttribute("width", w); svg.setAttribute("height", hgt);
  svg.setAttribute("viewBox", `0 0 ${w} ${hgt}`);
  if (!n) return svg;
  const max = Math.max(200, ...hist);
  const bw = w / 30;
  hist.forEach((v, i) => {
    const r = document.createElementNS("http://www.w3.org/2000/svg", "rect");
    const x = w - (n - i) * bw;
    const bh = v ? Math.max(7, (v / max) * (hgt - 2)) : hgt - 2;
    const last = i === n - 1;
    r.setAttribute("x", x + 0.6); r.setAttribute("width", Math.max(1.6, bw - 1.2));
    r.setAttribute("y", hgt - bh); r.setAttribute("height", bh); r.setAttribute("rx", 1.6);
    const fill = !v ? "var(--bad)" : v >= 800 ? "var(--bad)" : v >= 300 ? "var(--warn)" : last ? "var(--accent)" : "var(--spark-base)";
    r.setAttribute("fill", fill);
    r.setAttribute("opacity", !v ? "0.46" : "0.95");
    const t = document.createElementNS("http://www.w3.org/2000/svg", "title");
    t.textContent = v ? `${v} ms${last ? "（最新）" : ""}` : "失败"; r.append(t);
    svg.append(r);
  });
  return svg;
}

// 轻量 YAML 语法着色（安全转义后仅对注释、顶层键、规则类型与 DIRECT/REJECT 上色）
function highlightYaml(text) {
  const esc = (s) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  return text.split("\n").map((raw) => {
    const line = esc(raw);
    if (/^\s*#/.test(line)) return `<span class="yk-c">${line}</span>`;
    if (/^[A-Za-z0-9_-]+:/.test(line)) {
      return line.replace(/^([A-Za-z0-9_-]+:)(.*)$/, '<span class="yk-k">$1</span>$2');
    }
    return line
      .replace(/^(\s*-\s*)(DOMAIN-SUFFIX|DOMAIN-KEYWORD|DOMAIN|IP-CIDR6?|GEOIP|GEOSITE|RULE-SET|PROCESS-NAME|MATCH|AND|OR|NOT|DST-PORT|NETWORK)(,)/,
        '$1<span class="yk-t">$2</span>$3')
      .replace(/(,)(DIRECT)(?=,|$)/g, '$1<span class="yk-ok">$2</span>')
      .replace(/(,)(REJECT(?:-DROP)?)(?=,|$)/g, '$1<span class="yk-bad">$2</span>');
  }).join("\n") + "\n";
}

const systemTheme = matchMedia("(prefers-color-scheme: dark)");
function applyTheme(theme) {
  if (!theme) { try { theme = localStorage.getItem("bh_theme"); } catch {} }
  const dark = theme === "dark" || (theme !== "light" && systemTheme.matches);
  document.documentElement.dataset.theme = dark ? "dark" : "light";
  for (const button of document.querySelectorAll(".theme")) {
    const label = dark ? "切换浅色模式" : "切换深色模式";
    button.setAttribute("aria-label", label);
    button.replaceChildren(navIcon(dark ? "sun" : "moon"), h("span", null, label));
    button.onclick = () => {
      const next = dark ? "light" : "dark";
      try { localStorage.setItem("bh_theme", next); } catch {}
      applyTheme(next);
    };
  }
}
applyTheme();
systemTheme.addEventListener("change", () => applyTheme());
window.addEventListener("storage", (e) => { if (e.key === "bh_theme") applyTheme(); });

const sheet = $(".menu-sheet");
function openMenu() { sheet.showModal(); }
matchMedia("(max-width: 960px)").addEventListener("change", () => sheet.close());
$("#more-top").onclick = openMenu;
sheet.addEventListener("click", (e) => { if (e.target.closest("a")) sheet.close(); });
document.addEventListener("keydown", (e) => {
  if (e.key !== "Escape") return;
  const menu = $("details.act-menu[open]");
  if (menu) { menu.open = false; $("summary", menu).focus(); }
});

// ---------- state & routing ----------
let me = null, stopNodePoll = null;
const ROUTES = [
  { id: "nodes", name: "节点状态", group: "工作台", render: viewNodes },
  { id: "sub", name: "我的订阅", group: "工作台", render: viewSub },
  { id: "rules", name: "分流规则", group: "工作台", render: viewRules },
  { id: "mysources", name: "我的节点", group: "工作台", render: viewMySources, user: true },
  { id: "download", name: "下载客户端", group: "工作台", render: viewDownload },
  { id: "sources", name: "节点来源", group: "管理", render: viewSources, admin: true },
  { id: "users", name: "用户管理", group: "管理", render: viewUsers, admin: true },
  { id: "settings", name: "系统设置", group: "管理", render: viewSettings, admin: true },
  { id: "events", name: "事件日志", group: "管理", render: viewEvents, admin: true },
];
let shownRoute = null, routeSeq = 0;
const allowedRoutes = () => ROUTES.filter((r) => me.is_admin ? !r.user : !r.admin);
function showLogin() {
  document.querySelectorAll("dialog[open]").forEach((dialog) => dialog.close());
  me = null; stopNodePoll?.();
  for (const id of ["who", "who-m", "who-role", "who-avatar", "more-top"]) $("#" + id).textContent = "";
  routeSeq++; shownRoute = null; $("#view").replaceChildren();
  $("#app").classList.add("hidden"); showAuthPanel();
}
function showAuthPanel() {
  const m = location.hash.match(/^#register(?:=(.*))?$/);
  document.title = (m ? "用邀请码注册" : "登录控制台") + " · Babel Host";
  $("#login").classList.toggle("hidden", !!m);
  $("#register").classList.toggle("hidden", !m);
  if (m) openRegister(m[1] ? decodeURIComponent(m[1]) : "");
}
async function boot() {
  try { me = await api("/api/me"); } catch { return showLogin(); }
  $("#login").classList.add("hidden"); $("#register").classList.add("hidden"); $("#app").classList.remove("hidden");
  $("#who").textContent = me.username;
  $("#who-role").textContent = me.is_admin ? "管理员" : "普通用户";
  $("#who-avatar").textContent = (me.username || "U").slice(0, 1);
  $("#who-m").textContent = me.username;
  $("#more-top").textContent = $("#who-avatar").textContent;
  const nav = $("#nav");
  const nodes = [];
  let lastGroup = "";
  for (const x of allowedRoutes()) {
    if (x.group !== lastGroup) { nodes.push(h("div", { class: "nav-group" }, x.group)); lastGroup = x.group; }
    nodes.push(h("a", { href: "#" + x.id, "data-id": x.id }, navIcon(x.id), h("span", null, x.name)));
  }
  nav.replaceChildren(...nodes);
  $("#menu-links").replaceChildren(...nodes.map((el) => el.cloneNode(true)));
  const quick = [...nav.querySelectorAll("a")].slice(0, 4);
  $(".dock").replaceChildren(...quick.map((a) => a.cloneNode(true)),
    h("button", { type: "button", "aria-haspopup": "dialog", onclick: openMenu }, navIcon("menu"), "更多"));
  route();
}
function route() {
  stopNodePoll?.();
  const allowed = allowedRoutes();
  const id = location.hash.slice(1) || "nodes";
  const r = allowed.find((x) => x.id === id) || allowed[0];
  setNav(r.id);
  document.title = r.name + " · Babel Host";
  const view = $("#view"), cur = $(".page:not(.leaving)", view);
  const reload = r === shownRoute && cur && !cur.classList.contains("skeleton");
  const my = ++routeSeq, page = h("div", { class: "page", "data-view": r.id });
  let skelTimer = 0, skelAt = 0;
  const showSkeleton = (instant) => { swapPage(skeleton(), instant); skelAt = performance.now(); };
  if (!reload) {
    shownRoute = null;
    if (!cur) showSkeleton(true);
    else skelTimer = setTimeout(() => { if (my === routeSeq) showSkeleton(); }, 120);
  }
  r.render(page).catch((e) => page.replaceChildren(h("p", { class: "err" }, e.message))).then(async () => {
    clearTimeout(skelTimer);
    const wait = skelAt ? 280 - (performance.now() - skelAt) : 0;
    if (wait > 0) await new Promise((res) => setTimeout(res, wait));
    if (my !== routeSeq) return;
    shownRoute = r;
    swapPage(page, reload);
  });
}
function setNav(id) {
  for (const a of document.querySelectorAll("#app a[data-id]")) {
    const on = a.dataset.id === id;
    a.classList.toggle("active", on);
    if (on) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
  }
  $(".dock button").classList.toggle("active", !$(".dock .active[data-id]"));
}

// ---------- tab transitions ----------
const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)");
function skeleton() {
  const lines = (ws) => ws.map((w) => h("div", { class: "sk sk-line", style: `width:${w}%` }));
  return h("div", { class: "page skeleton", role: "status", "aria-label": "加载中" },
    h("div", { class: "head" }, h("div", { style: "flex:1" }, h("div", { class: "sk sk-title" }), h("div", { class: "sk sk-sub" }))),
    h("div", { class: "card" }, lines([92, 78, 85, 64, 88, 72])),
    h("div", { class: "card" }, lines([80, 66, 74])));
}
function swapPage(next, instant) {
  const view = $("#view");
  view.querySelectorAll(".page.leaving").forEach((el) => el.remove());
  view.getAnimations({ subtree: true }).forEach((a) => { if (!(a instanceof CSSAnimation)) a.finish(); });
  const old = $(".page", view);
  if (!old || instant || reduceMotion.matches) { view.replaceChildren(next); view.style.minHeight = ""; return; }
  const vr = view.getBoundingClientRect(), r = old.getBoundingClientRect();
  view.style.minHeight = view.offsetHeight + "px";
  old.classList.add("leaving"); old.inert = true;
  Object.assign(old.style, { position: "absolute", top: r.top - vr.top + "px", left: r.left - vr.left + "px", width: r.width + "px", pointerEvents: "none" });
  view.append(next);
  const easeOut = "cubic-bezier(.2,.8,.2,1)";
  old.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 90, easing: "cubic-bezier(.4,0,1,1)", fill: "forwards" });
  let total;
  if (next.classList.contains("skeleton")) {
    next.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 150, delay: 30, easing: easeOut, fill: "backwards" });
    total = 190;
  } else {
    const blocks = [...next.children].flatMap((c) => c.matches(".stats, .editor-layout, form") ? [...c.children] : [c]);
    blocks.forEach((b, i) => b.animate([{ opacity: 0, transform: "translateY(8px)" }, { opacity: 1, transform: "none" }],
      { duration: 240, delay: 40 + Math.min(i, 7) * 35, easing: easeOut, fill: "backwards" }));
    total = 40 + Math.min(blocks.length, 8) * 35 + 240;
  }
  setTimeout(() => { old.remove(); if (!$(".page.leaving", view)) view.style.minHeight = ""; }, total + 40);
}
window.addEventListener("hashchange", () => {
  if (!me) return showAuthPanel();
  document.querySelectorAll("dialog[open]").forEach((dialog) => dialog.close());
  window.scrollTo(0, 0);
  route();
});
$("#login-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = new FormData(e.target);
  $("#login-err").textContent = "";
  try {
    await api("/api/login", { method: "POST", body: { username: f.get("username"), password: f.get("password") } });
    e.target.reset(); boot();
  } catch (err) { $("#login-err").textContent = err.message; }
});

// ---------- invite registration ----------
const rf = $("#reg-form"), rel = (n) => rf.elements[n];
const normInvite = (s) => String(s || "").replace(/[\s-]/g, "").toUpperCase();
let regInvite = "", regTimer = 0;
function regMsg(sel, text, tone) { const el = $(sel); el.textContent = text; el.className = "hint" + (tone ? " " + tone : ""); }
function regFocusPrimary(step) {
  $("#reg-invite-btn").classList.toggle("primary", step === 1);
  $("#reg-send").classList.toggle("primary", step === 2);
  $("#reg-submit").classList.toggle("primary", step === 3);
}
function regReset() {
  regInvite = ""; clearInterval(regTimer);
  rel("invite").readOnly = false; $("#reg-invite-btn").textContent = "验证";
  $("#reg-step1").classList.remove("done");
  $("#reg-step2").disabled = true; $("#reg-step3").disabled = true; $("#reg-submit").disabled = true;
  const send = $("#reg-send"); send.textContent = "发送验证码"; send.disabled = false;
  regMsg("#reg-invite-msg", "邀请码由管理员生成，向邀请你的人索取。");
  regMsg("#reg-mail-msg", "验证邀请码后才能获取邮箱验证码。");
  $("#reg-err").textContent = "";
  regFocusPrimary(1);
}
function openRegister(code) {
  if (code && normInvite(code) !== regInvite) { regReset(); rel("invite").value = code; verifyInvite(); }
  else if (!regInvite) { regFocusPrimary(1); setTimeout(() => rel("invite").focus(), 0); }
}
async function verifyInvite() {
  const btn = $("#reg-invite-btn");
  if (regInvite) { regReset(); rel("invite").select(); return; }
  const code = rel("invite").value.trim();
  if (!code) { regMsg("#reg-invite-msg", "请先填写邀请码", "bad"); rel("invite").focus(); return; }
  btn.disabled = true;
  try {
    await api("/api/register/invite", { method: "POST", body: { invite: code } });
    regInvite = normInvite(code); rel("invite").readOnly = true; btn.textContent = "更换";
    $("#reg-step1").classList.add("done"); $("#reg-step2").disabled = false;
    regFocusPrimary(2);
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
    regFocusPrimary(3);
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
const doLogout = async () => { await api("/api/logout", { method: "POST" }).catch(() => {}); showLogin(); };
$("#logout").addEventListener("click", doLogout);
$("#logout-m").addEventListener("click", doLogout);

// ---------- views ----------
// 各节点的检测历史从右端对齐，缺失和失败的样本均不参与平均值。
function latencyChart(nodes, checker) {
  const samples = Array.from({ length: 30 }, (_, i) => {
    let sum = 0, count = 0;
    for (const node of nodes) {
      const ms = node.history.at(i - 30);
      if (ms > 0) { sum += ms; count++; }
    }
    return count ? Math.round(sum / count) : null;
  });
  const values = samples.filter((v) => v !== null);
  const caption = h("span", { class: "chart-caption" }, "最近 30 次");
  const chart = h("div", { class: "trend" },
    h("div", { class: "trend-head" }, h("h2", null, "平均延迟"), caption));
  const latest = samples.at(-1);
  chart.append(h("div", { class: "trend-value" }, latest ?? "—", h("small", null, "ms"),
    h("span", { class: "chart-checker" }, checker || "服务器")));
  if (!values.length) {
    chart.append(h("div", { class: "no-history" }, "暂无有效测速记录"));
    return chart;
  }
  const top = Math.ceil(Math.max(...values) / 50) * 50;
  const plot = h("div", { class: "plot" });
  const label = (i) => (i === 29 ? "最新" : (29 - i) + " 次前") + " · " +
    (samples[i] === null ? "无有效样本" : samples[i] + " ms");
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 580 88");
  svg.setAttribute("preserveAspectRatio", "none");
  svg.setAttribute("aria-hidden", "true");
  let line = "", area = "", dots = "";
  samples.forEach((v, i) => {
    if (v === null) return;
    const x = i * 20, y = 88 - 84 * v / top;
    const start = samples[i - 1] == null, end = samples[i + 1] == null;
    line += (start ? "M" : "L") + x + " " + y;
    area += (start ? "M" + x + " 88" : "") + "L" + x + " " + y + (end ? "V88Z" : "");
    if (end) dots += '<circle cx="' + x + '" cy="' + y + '" r="4" stroke="var(--panel)" stroke-width="2"/>';
  });
  svg.innerHTML = '<defs><linearGradient id="wave" x2="0" y2="1"><stop stop-color="currentColor" stop-opacity=".26"/>' +
    '<stop offset="1" stop-color="currentColor" stop-opacity=".02"/></linearGradient></defs>' +
    '<path fill="url(#wave)" d="' + area + '"/><path fill="none" stroke="currentColor" stroke-width="2.5" ' +
    'stroke-linejoin="round" stroke-linecap="round" vector-effect="non-scaling-stroke" d="' + line + '"/>' + dots;
  const cursor = h("input", { type: "range", min: 0, max: 29, value: 29, "aria-label": "查看历次平均延迟" });
  function inspect(i) {
    cursor.value = i;
    cursor.setAttribute("aria-valuetext", label(i));
    caption.textContent = label(i);
    plot.style.setProperty("--cursor", 100 * i / 29 + "%");
  }
  cursor.setAttribute("aria-valuetext", label(29));
  cursor.addEventListener("input", () => inspect(+cursor.value));
  cursor.addEventListener("focus", () => inspect(+cursor.value));
  cursor.addEventListener("pointermove", (e) => {
    if (e.pointerType === "mouse") inspect(Math.min(29, Math.max(0, Math.round(29 * e.offsetX / cursor.clientWidth))));
  });
  cursor.addEventListener("pointerleave", () => { if (!cursor.matches(":focus-visible")) caption.textContent = "最近 30 次"; });
  cursor.addEventListener("blur", () => { caption.textContent = "最近 30 次"; });
  plot.append(svg, cursor, h("span", { class: "axis" }, top, h("span", null, "0")));
  chart.append(plot);
  return chart;
}

async function viewNodes(view) {
  const visit = routeSeq;
  let filter = { q: "", src: "", st: "" };
  const statsEl = h("div", { class: "stats" });
  const resultCount = h("span", { class: "result-count", "aria-live": "polite" });
  const body = h("tbody");
  const headRow = h("tr");
  const srcSel = h("select", { "aria-label": "节点来源", onchange: (e) => { filter.src = e.target.value; draw(); } });
  const stSel = h("select", { "aria-label": "节点状态", onchange: (e) => { filter.st = e.target.value; draw(); } },
    h("option", { value: "" }, "全部状态"),
    h("option", { value: "abnormal" }, "离线 / 不稳定"),
    ...Object.entries(STATUS).map(([k, v]) => h("option", { value: k }, v)));
  const search = h("input", { type: "search", "aria-label": "搜索节点", placeholder: "搜索节点名称", oninput: (e) => { filter.q = e.target.value.trim().toLowerCase(); draw(); } });
  const pill = h("span", { class: "status-pill" });
  const metaErr = h("span", { class: "err", style: "margin:0" });
  const checkBtn = me.is_admin ? h("button", { class: "btn primary" }, navIcon("nodes"), "立即检测") : null;
  const orderBtn = me.is_admin ? h("button", { class: "btn sort-btn", "aria-label": "调整顺序", title: "调整顺序",
    onclick: orderNodes }, navIcon("sort"), h("span", null, "调整顺序")) : null;
  let data = { nodes: [] };
  if (checkBtn) checkBtn.addEventListener("click", busy(checkBtn, async () => {
    await api("/api/check", { method: "POST" }); toast("已开始检测，稍后自动刷新"); setTimeout(poll, 8000);
  }));
  view.replaceChildren(
    h("div", { class: "head" },
      h("div", { class: "head-left" },
        h("h1", null, "节点状态"), pill,
        metaErr),
      h("div", { class: "row" }, orderBtn, checkBtn)),
    statsEl,
    h("div", { class: "card card-flush" },
      h("div", { class: "card-toolbar node-tools" },
        h("h2", null, "节点列表", resultCount),
        h("div", { class: "node-search" }, navIcon("search"), search), srcSel, stSel),
      h("div", { class: "table-wrap" }, h("table", null,
        h("thead", null, headRow),
        body))));
  const checkerNames = () => (data.checkers && data.checkers.length > 1 ? data.checkers : ["延迟"]);
  function drawHead() {
    headRow.replaceChildren(h("th", null, "状态"), h("th", null, "节点"), h("th", { class: "hide-sm" }, "来源"),
      h("th", { class: "hide-sm" }, "协议"),
      ...checkerNames().map((c) => h("th", { class: "num" }, c, h("span", { class: "unit-h" }, " (ms)"))),
      h("th", { class: "hide-sm", title: "从左到右为最近 30 次测速，最右蓝色为最新一次" }, "最近 30 次"),
      h("th", { class: "num hide-sm" }, "持续"));
  }
  const latCell = (ms) => h("td", { class: "num " + latClass(ms) }, ms ? [String(ms), h("span", { class: "unit" }, " ms")] : "—");
  function drawStats() {
    const ns = data.nodes, up = ns.filter((n) => n.status === "up");
    const downCnt = ns.filter((n) => n.status === "down").length;
    const warnCnt = ns.filter((n) => n.status === "warn").length;
    const badCnt = downCnt + warnCnt;
    const pct = ns.length ? up.length / ns.length * 100 : 0;
    const unknown = ns.length - up.length - badCnt;
    const share = (n) => ns.length ? n / ns.length * 100 : 0;
    const ring = h("div", { class: "health-ring" },
      h("strong", null, ns.length ? Math.round(pct) + "%" : "—"), h("span", null, "在线率"));
    ring.style.setProperty("--online", pct + "%");
    ring.style.setProperty("--unstable", share(up.length + warnCnt) + "%");
    ring.style.setProperty("--offline", share(ns.length - unknown) + "%");
    const filterButton = (key, name, count) => {
      return h("button", { class: "health-filter", type: "button", "data-status": key,
        "aria-pressed": String(filter.st === key), onclick: () => {
          filter.st = filter.st === key ? "" : key;
          stSel.value = filter.st;
          draw();
        } }, h("span", null, name), h("b", null, count));
    };
    statsEl.replaceChildren(
      h("div", { class: "health" },
        h("div", { class: "trend-head" }, h("h2", null, "节点概览"),
          h("span", null, new Set(ns.map((n) => n.source)).size + " 个来源")),
        h("div", { class: "health-body" }, ring,
          h("div", { class: "health-list" }, filterButton("", "全部节点", ns.length),
            filterButton("up", "在线", up.length), filterButton("abnormal", "离线 / 不稳定", badCnt),
            filterButton("unknown", "待检测", unknown)))),
      latencyChart(ns, data.checker));
  }
  function draw() {
    const matchSt = (n) => !filter.st ? true : filter.st === "abnormal" ? (n.status === "down" || n.status === "warn") : n.status === filter.st;
    const ns = data.nodes.filter((n) => (!filter.q || n.name.toLowerCase().includes(filter.q))
      && (!filter.src || n.source === filter.src) && matchSt(n));
    resultCount.textContent = ns.length === data.nodes.length ? ns.length : ns.length + " / " + data.nodes.length;
    for (const btn of statsEl.querySelectorAll(".health-filter")) {
      btn.setAttribute("aria-pressed", String(btn.dataset.status === filter.st));
    }
    if (!data.nodes.length) {
      body.replaceChildren(h("tr", null, h("td", { colspan: 6 + checkerNames().length, class: "empty" },
        me.is_admin ? "还没有节点，去「节点来源」添加订阅或节点链接"
          : data.own_sources ? "管理员还没有给你分配节点。你自己添加的节点不在这里测速，在「我的节点」里查看。"
            : h("span", null, "管理员还没有给你分配节点。你可以在", h("a", { href: "#mysources" }, "「我的节点」"), "添加自己的订阅或节点链接。"))));
      return;
    }
    if (!ns.length) {
      body.replaceChildren(h("tr", null, h("td", { colspan: 6 + checkerNames().length, class: "empty" }, "没有符合筛选条件的节点")));
      return;
    }
    body.replaceChildren(...ns.map((n) => h("tr", null,
      h("td", null, h("span", { class: "state s-" + n.status }, h("span", { class: "dot" }), STATUS[n.status] || n.status)),
      h("td", null, h("div", { class: "name-row" }, h("span", { class: "name" }, n.name),
          me.is_admin ? h("button", { class: "icon-btn", title: "重命名", "aria-label": "重命名", onclick: () => renameNode(n) }, "✎") : null),
        n.renamed ? h("div", { class: "muted", style: "font-size:12px" }, "原名：", n.orig) : null,
        n.server ? h("div", { class: "muted addr", style: "font-size:11.5px" }, n.server) : null),
      h("td", { class: "hide-sm" }, h("span", { class: "tag" }, n.source)),
      h("td", { class: "hide-sm" }, h("span", { class: "proto-tag" }, n.type)),
      ...(checkerNames().length > 1 ? n.latencies.map(latCell) : [latCell(n.latency)]),
      h("td", { class: "hide-sm" }, spark(n.history)),
      h("td", { class: "num muted hide-sm", title: fmtTime(n.last_change), "data-since": n.last_change },
        since(n.last_change)))));
  }
  function orderNodes() {
    const items = data.nodes.map((n) => ({ key: n.key, name: n.name, source: n.source }));
    const list = h("ol", { class: "sort-list" });
    let dragIdx = null;
    const move = (from, to) => {
      if (to < 0 || to >= items.length || from === to) return;
      const [it] = items.splice(from, 1); items.splice(to, 0, it); drawSort();
    };
    function drawSort() {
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
    drawSort();
    const reset = h("button", { class: "btn ghost sm", type: "button" }, "恢复默认顺序");
    reset.addEventListener("click", busy(reset, async () => {
      if (!confirm("恢复为按节点来源排列的默认顺序？")) return;
      await api("/api/nodes/order", { method: "POST", body: { keys: [] } });
      const bg = reset.closest(".modal-bg"); if (bg) bg.close();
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
  let loading = null, previous = null;
  function since(ts) { return ts ? ago(ts).replace("前", "") : "—"; }
  function poll() {
    if (!document.hidden && !loading && visit === routeSeq) load().catch(() => {});
  }
  async function load() {
    // A save must refresh *after* any in-flight poll; timer/visibility events can just coalesce.
    while (loading) await loading.catch(() => {});
    if (visit !== routeSeq) return;
    loading = api("/api/nodes");
    try { data = await loading; } finally { loading = null; }
    if (visit !== routeSeq) return;
    const statusText = (data.running ? "正在检测 · " : "") +
      `上次 ${ago(data.last_round)} · 每 ${Math.round(data.interval / 60)} 分钟` +
      (checkerNames().length > 1 ? ` · 测速点：${data.checkers.join(" / ")}` : "");
    pill.replaceChildren(h("span", { class: "dot", style: `background:${data.running ? "var(--accent)" : "var(--ok)"}` }), statusText);
    metaErr.textContent = (data.mihomo_error && me.is_admin) ? `测速内核错误：${data.mihomo_error}` : "";
    const snapshot = JSON.stringify([data.nodes, data.checkers, data.checker, data.own_sources]);
    if (snapshot === previous) {
      for (const cell of body.querySelectorAll("[data-since]")) {
        const value = since(Number(cell.dataset.since));
        if (cell.textContent !== value) cell.textContent = value;
      }
      return;
    }
    previous = snapshot;
    drawStats();
    const srcs = [...new Set(data.nodes.map((n) => n.source))];
    const cur = srcSel.value;
    srcSel.replaceChildren(h("option", { value: "" }, "全部来源"), ...srcs.map((s) => h("option", { value: s }, s)));
    filter.src = srcSel.value = srcs.includes(cur) ? cur : "";
    drawHead();
    draw();
  }
  await load();
  if (visit !== routeSeq) return;
  const timer = setInterval(poll, 30000);
  document.addEventListener("visibilitychange", poll);
  stopNodePoll = () => {
    clearInterval(timer);
    document.removeEventListener("visibilitychange", poll);
    stopNodePoll = null;
  };
}

async function viewSub(view) {
  const info = await api("/api/me");
  const urlInput = h("input", { "aria-label": "订阅链接", readonly: true, value: info.sub_url, onfocus: (e) => e.target.select() });
  const reset = h("button", { class: "btn dark-danger" }, "重置链接");
  reset.addEventListener("click", busy(reset, async () => {
    if (!confirm("重置后旧链接立即失效，所有设备需要重新导入新链接。确定？")) return;
    const r = await api("/api/me/token", { method: "POST" }); urlInput.value = r.sub_url; toast("已重置");
  }));
  const pwForm = h("form", { class: "grid3 pw-form" },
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
        h("td", { style: "text-align:right" }, off));
    }));
  }
  await loadDevices();
  view.replaceChildren(
    h("div", { class: "head" },
      h("div", { class: "head-left" }, h("h1", null, "我的订阅"),
        h("p", { class: "muted" }, "所有节点和你的分流规则都在这一条链接里，每台设备导入一次即可。")),
      h("a", { class: "btn", href: "#download" }, "下载客户端")),
    h("div", { class: "sub-hero" },
      h("div", { class: "sub-hero-head" },
        h("h2", null, h("span", { class: "sub-badge" }, "SUB"), "你的订阅链接"),
        h("span", { class: "hint", style: "margin:0" }, "上次拉取：", ago(info.last_sub_at))),
      h("div", { class: "sub-url" }, urlInput, h("button", { class: "btn inv-primary", onclick: () => copy(urlInput.value) }, "复制链接"), reset),
      h("p", { class: "hint" }, "此链接等同于账号凭证，请勿分享给他人。")),
    h("details", { class: "card instructions" }, h("summary", null, "如何在其他客户端使用订阅"),
      h("ol", { class: "sub-steps" },
        h("li", null, "FlClash / Clash Verge Rev / Mihomo Party：在「配置」或「订阅」中粘贴上方链接即可。"),
        h("li", null, "在「分流规则」修改并保存后，客户端更新一次订阅即生效（默认每 12 小时自动更新）。"),
        h("li", null, "规则集文件由客户端自动下载，也可用 Babel Host 客户端登录账号自动同步。"))),
    h("div", { class: "card card-flush" },
      h("div", { class: "card-top" }, h("div", null, h("h2", null, "我的设备"),
        h("p", { class: "hint", style: "margin:0" }, "登录过 Babel Host 客户端的设备；下线后需重新登录，改密会让所有设备下线。"))),
      h("div", { class: "table-wrap" }, h("table", null,
        h("thead", null, h("tr", null,
          h("th", { style: "width:42%" }, "设备"), h("th", { style: "width:22%" }, "系统"),
          h("th", { style: "width:22%" }, "最近同步"), h("th", { style: "text-align:right;width:14%" }, "操作"))),
        devBody))),
    h("div", { class: "card" }, h("h2", null, "修改登录密码"), pwForm));
}

// ---------- 下载客户端 ----------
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
      h("div", { class: "platform-icon" }, navIcon(o.os)), h("h2", null, o.name),
      h("p", { class: "muted dl-req" }, o.req),
      h("div", { class: "dl-actions" }, ...(buttons.length ? buttons : [h("span", { class: "muted" }, "即将推出")])),
      h("p", { class: "hint" }, o.tip),
      o.cmd ? h("div", { class: "dl-cmd" }, h("code", null, o.cmd), h("button", { class: "btn sm", onclick: () => copy(o.cmd) }, "复制")) : null);
  });
  view.replaceChildren(
    h("div", { class: "head" }, h("div", { class: "head-left" },
      h("div", { class: "head-title-row" }, h("h1", null, "下载客户端"),
        v && v.version ? h("span", { class: "status-pill" }, `v${v.version}`) : null),
      h("p", { class: "muted" }, v && v.version
        ? "用账号密码登录后自动导入订阅并保持同步，网页上改的规则客户端会自己跟上。"
        : "客户端即将推出。"))),
    v && v.notes ? h("div", { class: "card" }, h("h2", null, "更新内容"), h("p", { style: "margin:0;white-space:pre-line" }, v.notes)) : null,
    h("div", { class: "dl-grid" }, ...cards));
}

async function viewRules(view) {
  const data = await api("/api/me/override");
  const ta = h("textarea", { class: "code-dark", "aria-label": "YAML 覆写规则", spellcheck: "false", value: data.override });
  const hl = h("pre", { class: "code-hl", "aria-hidden": "true" });
  const gutter = h("div", { class: "code-gutter", "aria-hidden": "true" });
  const lineCountEl = h("span");
  function syncEditor() {
    const n = Math.max(1, ta.value.split("\n").length);
    lineCountEl.textContent = `UTF-8 · ${n} 行`;
    gutter.textContent = Array.from({ length: n }, (_, i) => i + 1).join("\n");
    hl.innerHTML = highlightYaml(ta.value);
    if (ta.offsetHeight) gutter.style.height = ta.offsetHeight + "px";
    gutter.scrollTop = ta.scrollTop;
    hl.scrollTop = ta.scrollTop;
    hl.scrollLeft = ta.scrollLeft;
  }
  ta.addEventListener("input", syncEditor);
  ta.addEventListener("scroll", () => { gutter.scrollTop = ta.scrollTop; hl.scrollTop = ta.scrollTop; hl.scrollLeft = ta.scrollLeft; });
  if (typeof ResizeObserver !== "undefined") new ResizeObserver(() => { gutter.style.height = ta.offsetHeight + "px"; }).observe(ta);
  ta.addEventListener("keydown", (e) => {
    if (e.key === "Tab" && !e.shiftKey) { e.preventDefault(); ta.setRangeText("  ", ta.selectionStart, ta.selectionEnd, "end"); syncEditor(); }
    if ((e.metaKey || e.ctrlKey) && e.key === "s") { e.preventDefault(); save.click(); }
  });
  const out = h("div");
  function showResult(r) {
    const kids = [];
    if (r.error) kids.push(h("div", { class: "warns" }, r.error));
    else if (r.warnings && r.warnings.length) kids.push(h("ul", { class: "warns" }, r.warnings.map((w) => h("li", null, w))));
    else kids.push(h("div", { class: "ok-box" }, "✓ 检查通过，没有发现问题。"));
    if (r.preview) kids.push(h("details", null, h("summary", { style: "cursor:pointer;margin-top:12px;font-size:13px;color:var(--muted)" }, "查看最终生成的完整配置"), h("pre", { class: "preview" }, r.preview)));
    out.replaceChildren(...kids);
  }
  const check = h("button", { class: "btn" }, "检查并预览");
  check.addEventListener("click", busy(check, async () => showResult(await api("/api/me/override/check", { method: "POST", body: { override: ta.value } }))));
  const save = h("button", { class: "btn primary" }, "保存配置");
  save.addEventListener("click", busy(save, async () => {
    const r = await api("/api/me/override", { method: "PUT", body: { override: ta.value } });
    showResult({ warnings: r.warnings }); toast("已保存，客户端更新订阅后生效");
  }));
  const reset = h("button", { class: "btn danger" }, "恢复默认");
  reset.addEventListener("click", busy(reset, async () => {
    if (!confirm("用默认规则替换编辑器里的内容？（点保存后才生效）")) return;
    ta.value = (await api("/api/override/default")).override;
    syncEditor();
  }));
  const insert = (text) => { ta.focus(); ta.setRangeText(text, ta.selectionStart, ta.selectionEnd, "end"); syncEditor(); };
  const snippets = [
    ["DOMAIN-SUFFIX", "域名及子域名", "  - DOMAIN-SUFFIX,example.com,DIRECT\n"],
    ["DOMAIN-KEYWORD", "包含关键字", "  - DOMAIN-KEYWORD,google,节点选择\n"],
    ["IP-CIDR", "IP 网段分流", "  - IP-CIDR,203.0.113.0/24,DIRECT,no-resolve\n"],
    ["RULE-SET", "引用规则集", "  - RULE-SET,名称,节点选择\n"],
    ["PROCESS-NAME", "按程序（电脑端）", "  - PROCESS-NAME,WeChat,DIRECT\n"],
  ];
  const help = h("div", { class: "card help" },
    h("h2", null, "规则助手"),
    h("h3", null, "可用代理组（点击插入）"),
    h("div", { class: "chips" },
      data.groups.map((g) => h("button", { type: "button", class: "chip", onclick: () => insert(g) }, g)),
      ["DIRECT", "REJECT"].map((g) => h("button", { type: "button", class: "chip", onclick: () => insert(g) }, g))),
    h("h3", null, "规则语法片段（点击插入）"),
    h("div", { class: "snippet-list" }, snippets.map(([k, desc, tpl]) =>
      h("button", { type: "button", class: "snippet-btn", onclick: () => insert(tpl) },
        h("span", null, h("code", null, k), h("small", null, desc)),
        h("span", { class: "plus" }, "+")))),
    h("h3", null, "合并方式"),
    h("ul", null,
      h("li", null, h("code", null, "prepend-rules"), " 插到最前，优先级最高"),
      h("li", null, h("code", null, "rules"), " 整体替换规则列表"),
      h("li", null, h("code", null, "rule-providers"), " 与默认规则集合并"),
      h("li", null, h("code", null, "append-proxy-groups"), " 新增代理组"),
      h("li", null, h("code", null, "keep-proxy-groups"), " 仅保留指定代理组")),
    h("p", { class: "hint", style: "margin-top:12px" }, "规则从上往下匹配，命中第一条即停止。支持 Tab 缩进与 ⌘S / Ctrl+S 保存。"));
  const badgeText = data.is_default ? (data.admin_default ? "管理员默认规则" : "默认规则") : "自定义规则";
  view.replaceChildren(
    h("div", { class: "head" },
      h("div", { class: "head-left" },
        h("div", { class: "head-title-row" }, h("h1", null, "分流规则"),
          h("span", { class: "status-pill" }, h("span", { class: "dot", style: `background:${data.is_default ? "var(--idle)" : "var(--accent)"}` }), badgeText)),
        h("p", { class: "muted" }, data.is_default
          ? (data.admin_default ? "当前继承管理员默认规则（可在「系统设置」统一修改）；保存后仅覆盖你自己的订阅。" : "当前使用默认规则，修改并保存后只影响你的订阅。")
          : "当前为你自己的覆写规则，只影响你的订阅。")),
      h("div", { class: "row" }, reset, check, save)),
    h("div", { class: "editor-layout" },
      h("div", null,
        h("div", { class: "code-shell" },
          h("div", { class: "code-bar" }, h("b", null, "override.yaml"), lineCountEl),
          h("div", { class: "code-body" }, gutter, h("div", { class: "code-stage" }, hl, ta))),
        out),
      help));
  syncEditor();
}

// one table for both the shared pool (admins) and a user's own sources; `own` switches API and fields
async function sourcesView(view, own) {
  const base = own ? "/api/me/sources" : "/api/sources";
  const list = await api(base);
  const nodeData = own ? { nodes: [] } : await api("/api/nodes");
  const nodeByKey = new Map(nodeData.nodes.map((n) => [n.key, n]));
  const chainedIds = new Set(list.filter((s) => s.chain).map((s) => s.id));
  const keyLabel = (k) => nodeByKey.get(k)?.name || k.replace(/^\d+:/, "").replace(/#\d+$/, "");
  function viaPicker(s) {
    const picked = (s.via || []).slice();
    const candidates = nodeData.nodes.filter((n) => n.source_id !== s.id && !chainedIds.has(n.source_id));
    const sel = h("div", { class: "chips" }), pool = h("div", { class: "chips" });
    const lat = (n) => n.latency ? ` · ${n.latency}ms` : n.status === "down" ? " · 离线" : "";
    function draw() {
      sel.replaceChildren(...(picked.length ? picked.map((k, i) => h("button", { type: "button", class: "chip on", title: "点击移除",
        onclick: () => { picked.splice(i, 1); draw(); } }, `${i + 1}. ${keyLabel(k)}${nodeByKey.has(k) ? "" : "（已不存在）"} ×`))
        : [h("span", { class: "hint", style: "margin:0" }, "未指定：跟随「✈️ 前置中转」里选中的节点")]));
      const rest = candidates.filter((n) => !picked.includes(n.key));
      pool.replaceChildren(...(rest.length ? rest.map((n) => h("button", { type: "button", class: "chip",
        onclick: () => { if (picked.length < 10) { picked.push(n.key); draw(); } else toast("最多选 10 个"); } }, `+ ${n.name}${lat(n)}`))
        : [h("span", { class: "hint", style: "margin:0" }, candidates.length ? "已全部选上" : "没有可选的节点（需要其它未勾选链式代理的来源）")]));
    }
    draw();
    const el = h("div", { class: "via", style: "display:grid;gap:8px" },
      h("div", null, "第一跳（可选）", h("p", { class: "hint" },
        "单独指定这个来源先经哪些节点连接，不影响「✈️ 前置中转」本身。按顺序尝试，前面的不可用时自动换下一个，都不可用时退回「✈️ 前置中转」。客户端里显示为「🔗 … 前置」组，也能手动切换。")),
      sel, h("div", { class: "hint", style: "margin:0" }, nodeData.checker ? `点击添加（延迟是「${nodeData.checker}」测速点的结果）：` : "点击添加："), pool);
    el.read = () => picked.slice();
    return el;
  }
  function form(s = {}) {
    const kind = h("select", { name: "kind" }, h("option", { value: "sub" }, "订阅链接（机场 / S-UI 等）"), h("option", { value: "links" }, "节点分享链接（每行一个）"));
    kind.value = s.kind || "sub";
    const url = h("label", null, "订阅地址", h("input", { name: "url", value: s.url || "", placeholder: "https://..." }));
    const content = h("label", null, "节点链接", h("textarea", { name: "content", class: "code", style: "min-height:140px", value: s.content || "", placeholder: "每行一个分享链接：anytls://… vless://… hysteria2://…\n也可以粘贴 Clash 格式：proxies: [...]" }));
    const sync = () => { url.classList.toggle("hidden", kind.value !== "sub"); content.classList.toggle("hidden", kind.value === "sub"); };
    kind.addEventListener("change", sync); sync();
    const check = (name, checked, text) => h("label", { class: "check" }, h("input", { name, type: "checkbox", checked }), text);
    const via = viaPicker(s);
    const el = h("div", { style: "display:grid;gap:12px" },
      h("label", null, "名称（也会作为订阅里的分组名）", h("input", { name: "name", value: s.name || "", placeholder: "例如：机场A" })),
      h("label", null, "类型", kind), url, content,
      h("label", null, "排除节点（正则，匹配名称的节点会被忽略）", h("input", { name: "exclude", value: s.exclude ?? "剩余|到期|过期|官网|流量|重置|Expire|Traffic", placeholder: "可留空" })),
      own ? null : check("chain", !!s.chain, "经「✈️ 前置中转」连接（链式代理：先连其它节点，再由它连到这里的节点，适合住宅 IP / 落地节点）"),
      own ? null : via,
      check("exclusive", !!s.exclusive, "专用节点：不参与「自动选择」「故障转移」，只在规则指定或手动选择时使用"),
      own ? null : check("admin_only", s.id ? !!s.admin_only : false, "仅管理员可用：不会出现在普通用户的订阅里，也不能分配给他们（住宅 IP 必须勾选）"),
      own ? h("p", { class: "hint", style: "margin:0" }, "这里的节点只会出现在你自己的订阅里。服务器不会测速这些节点，延迟请在客户端里测。") : null);
    const chain = $("[name=chain]", el);
    if (chain) { const syncVia = () => via.classList.toggle("hidden", !chain.checked); chain.addEventListener("change", syncVia); syncVia(); }
    el.read = () => {
      const v = { name: $("[name=name]", el).value, kind: kind.value, url: $("[name=url]", el).value, content: $("[name=content]", el).value,
        exclude: $("[name=exclude]", el).value, exclusive: $("[name=exclusive]", el).checked };
      if (!own) Object.assign(v, { chain: chain.checked, admin_only: $("[name=admin_only]", el).checked, via: via.read() });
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
    const del = h("button", { class: "btn sm danger act-gap" }, "删除");
    del.addEventListener("click", busy(del, async () => {
      if (!confirm(own ? `删除「${s.name}」？它的节点会从你的订阅中移除。` : `删除来源「${s.name}」？它的节点会从所有人的订阅中移除，分配给用户的也会一起收回。`)) return;
      await api(`${base}/${s.id}`, { method: "DELETE" }); toast("已删除"); route();
    }));
    const tags = [s.admin_only ? h("span", { class: "tag tag-lock" }, "仅管理员") : null,
      s.chain ? h("span", { class: "tag", title: (s.via || []).map(keyLabel).join(" → ") || null },
        s.via && s.via.length ? `第一跳 ${keyLabel(s.via[0])}${s.via.length > 1 ? ` 等 ${s.via.length} 个` : ""}` : "经前置中转") : null, s.exclusive ? h("span", { class: "tag" }, "专用") : null].filter(Boolean);
    const errEl = s.last_error
      ? h("div", { class: s.enabled ? "err" : "muted", style: "font-size:12px;margin-top:2px" },
          s.enabled ? s.last_error : `上次失败（已停用）：${s.last_error}`)
      : null;
    return h("tr", null,
      h("td", null, h("div", { class: "name" }, s.name), h("div", { class: "muted", style: "font-size:12px;word-break:break-all" },
        s.kind === "sub" ? s.url.replace(/([?&](token|key|uuid|password)=)[^&]+/gi, "$1***") : "手动添加的节点链接"),
        tags.length ? h("div", { class: "row", style: "margin-top:5px;gap:5px" }, tags) : null),
      h("td", { style: "white-space:nowrap" }, s.enabled ? h("span", { class: "s-up" }, h("span", { class: "dot" }), "启用") : h("span", { class: "s-unknown" }, h("span", { class: "dot" }), "停用")),
      h("td", { class: "num" }, s.count),
      h("td", { class: "hide-sm muted" }, ago(s.last_fetch), errEl),
      h("td", null, h("div", { class: "row" }, refresh, edit, tog, del)));
  });
  view.replaceChildren(
    h("div", { class: "head" }, h("div", { class: "head-left" }, h("h1", null, own ? "我的节点" : "节点来源"),
      h("p", { class: "muted" }, own
        ? "添加你自己的订阅或节点链接（最多 10 个），只会出现在你的订阅里。管理员分配给你的节点在「节点状态」里查看。"
        : "订阅链接每 6 小时自动更新一次（可在系统设置里修改）。新用户默认没有节点，需要在「用户管理」里分配；标为「仅管理员」的来源不会给普通用户。")), add),
    h("div", { class: "card card-flush" }, h("div", { class: "table-wrap" }, h("table", null,
      h("thead", null, h("tr", null,
        h("th", { style: "width:34%" }, "名称"), h("th", { style: "width:10%" }, "状态"),
        h("th", { class: "num", style: "width:9%" }, "节点数"), h("th", { class: "hide-sm", style: "width:23%" }, "上次更新"),
        h("th", { style: "width:24%" }, "操作"))),
      h("tbody", null, rows.length ? rows : h("tr", null, h("td", { colspan: 5, class: "empty" }, own ? "还没有添加节点，点右上角的「添加来源」" : "还没有节点来源")))))));
}
function viewSources(view) { return sourcesView(view, false); }
function viewMySources(view) { return sourcesView(view, true); }

async function viewUsers(view) {
  const [list, inv] = await Promise.all([api("/api/users"), api("/api/invites")]);
  const add = h("button", { class: "btn primary" }, "添加用户");
  const gen = h("button", { class: "btn", onclick: () => newInvite() }, "生成邀请码");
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
  async function grantNodes(u, trigger) {
    const g = await api(`/api/users/${u.id}/grants`);
    if (!trigger.isConnected || trigger.closest(".leaving")) return;
    trigger.disabled = false;
    trigger.focus({ preventScroll: true });
    const groups = g.sources.map((src) => {
      const blocked = src.admin_only || (g.gateway && src.chain);
      const all = h("input", { type: "checkbox", checked: !blocked && src.whole, disabled: blocked });
      const nodes = src.nodes.map((n) => ({ n, picked: n.granted, box: h("input", { type: "checkbox", checked: n.granted }) }));
      nodes.forEach((x) => x.box.addEventListener("change", () => { x.picked = x.box.checked; }));
      const sync = () => nodes.forEach((x) => { x.box.disabled = blocked || all.checked; x.box.checked = !blocked && (all.checked || x.picked); });
      all.addEventListener("change", sync);
      const head = h("label", { class: "check grant-src" }, all, h("span", { class: "name" }, src.name),
        src.admin_only ? h("span", { class: "tag tag-lock" }, "仅管理员") : null,
        src.enabled ? null : h("span", { class: "tag" }, "已停用"),
        h("span", { class: "muted grant-note" }, src.admin_only ? "不能分配给普通用户" :
          blocked ? "网关暂不支持手动前置中转" : `整个来源 · ${src.nodes.length} 个节点，以后新增的也会自动分配`));
      const el = h("div", { class: "grant-group" }, head,
        nodes.length ? h("div", { class: "grant-nodes" }, nodes.map(({ n, box }) => h("label", { class: "check" }, box, n.name))) : null);
      queueMicrotask(sync);
      return { src, all, nodes, el, blocked };
    });
    const body = h("div", { style: "display:grid;gap:10px" },
      h("p", { class: "hint", style: "margin:0" }, g.gateway
        ? "网关鉴权已配置。新增节点需更新订阅，撤销后网关拒绝新连接并断开已有连接。历史直连配置仍需上游更换凭据。"
        : "直连模式。变更将在下次更新订阅时显示。撤销分配无法停用已经下载的直连凭据。"),
      h("div", { class: "grant-list" }, groups.length ? groups.map((x) => x.el) : h("p", { class: "muted" }, "还没有节点来源")));
    modal(`给 ${g.user} 分配节点`, body, async () => {
      const sources = groups.filter((x) => x.all.checked && !x.src.admin_only).map((x) => x.src.id);
      const nodes = groups.filter((x) => !x.all.checked && !x.blocked).flatMap((x) => x.nodes.filter((y) => y.picked).map((y) => y.n.key));
      const r = await api(`/api/users/${u.id}/grants`, { method: "PUT", body: { sources, nodes } });
      toast(r.sources || r.nodes ? `已分配 ${r.sources} 个来源、${r.nodes} 个节点` : "已清空共享节点分配"); route();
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
    const self = u.id === me.id;
    const noGrant = !u.is_admin && !u.granted.sources && !u.granted.nodes;
    const menuItem = (label, fn, danger = false) => h("button", {
      type: "button", class: danger ? "danger" : null,
      onclick: async (e) => {
        const d = e.currentTarget.closest("details");
        if (d) { d.open = false; $("summary", d).focus(); }
        try { await fn(); } catch (err) { toast(err.message); }
      },
    }, label);
    const putAct = (label, body, confirmText, danger = false) => menuItem(label, async () => {
      if (confirmText && !confirm(confirmText)) return;
      await api(`/api/users/${u.id}`, { method: "PUT", body }); toast("已完成"); route();
    }, danger);
    const primaryGroup = [
      menuItem("重置密码", () => {
        const f = h("label", null, "新密码（至少 8 位）", h("input", { type: "password", autocomplete: "new-password" }));
        modal(`重置 ${u.username} 的密码`, f, async () => { await api(`/api/users/${u.id}`, { method: "PUT", body: { password: $("input", f).value } }); toast("密码已重置"); });
      }),
      self ? null : putAct(u.is_admin ? "取消管理员" : "设为管理员", { is_admin: !u.is_admin },
        u.is_admin ? `取消 ${u.username} 的管理员权限？` : `将 ${u.username} 设为管理员？管理员可以查看并修改所有节点和系统设置。`),
    ].filter(Boolean);
    const riskGroup = [
      self ? null : putAct(u.enabled ? "停用账号" : "启用账号", { enabled: !u.enabled },
        u.enabled ? `停用 ${u.username}？该用户将无法登录和拉取订阅。` : null, u.enabled),
      putAct("重置订阅链接", { reset_token: true }, `重置 ${u.username} 的订阅链接？旧链接会立即失效。`, true),
      u.custom_rules ? putAct("清空自定义规则", { reset_rules: true }, `把 ${u.username} 的规则恢复为默认？`, true) : null,
      self ? null : menuItem("删除用户", async () => {
        if (!confirm(`删除用户 ${u.username}？其订阅链接会立即失效。`)) return;
        await api(`/api/users/${u.id}`, { method: "DELETE" }); toast("已删除"); route();
      }, true),
    ].filter(Boolean);
    const more = bindMenu(h("details", { class: "act-menu" },
      h("summary", { class: "btn sm", "aria-label": `${u.username} 更多操作` }, "更多 ⋯"),
      h("div", { class: "act-pop" }, ...primaryGroup, h("div", { class: "act-sep" }), ...riskGroup)));
    const grantBtn = u.is_admin ? null : (() => {
      const b = h("button", { class: "btn sm" + (noGrant ? " accent-outline" : "") }, "分配节点");
      b.addEventListener("click", busy(b, () => grantNodes(u, b))); return b;
    })();
    return h("tr", null,
      h("td", null, h("div", { class: "name" }, u.username, u.is_admin ? h("span", { class: "tag", style: "margin-left:6px" }, "管理员") : null),
        u.email ? h("div", { class: "muted", style: "font-size:12px;word-break:break-all" }, u.email, u.invited_by ? ` · 由 ${u.invited_by} 邀请` : "") : null,
        h("div", { class: "muted", style: "font-size:12px" }, u.custom_rules ? "自定义规则" : "默认规则", u.devices ? ` · ${u.devices} 台客户端` : ""),
        u.is_admin ? null : h("div", { class: "muted", style: "font-size:12px" },
          !noGrant
            ? `已分配 ${[u.granted.sources ? `${u.granted.sources} 个来源` : "", u.granted.nodes ? `${u.granted.nodes} 个节点` : ""].filter(Boolean).join("、")}`
            : h("span", { class: "warn-text" }, "待分配节点"),
          u.own_sources ? ` · 自己添加 ${u.own_sources} 个来源` : "")),
      h("td", { style: "white-space:nowrap" }, u.enabled ? h("span", { class: "s-up" }, h("span", { class: "dot" }), "正常") : h("span", { class: "s-down" }, h("span", { class: "dot" }), "已停用")),
      h("td", { class: "hide-sm muted" }, ago(u.last_sub_at)),
      h("td", null, h("div", { class: "row", style: "justify-content:flex-end" },
        grantBtn,
        h("button", { class: "btn sm", onclick: () => copy(u.sub_url) }, "复制订阅"),
        more)));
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
      h("td", null, h("div", { class: "row", style: "justify-content:flex-end" },
        x.state === "active" ? h("button", { class: "btn sm", onclick: () => showInvite(x) }, "分享") : null, del)));
  });
  view.replaceChildren(
    h("div", { class: "head" }, h("div", { class: "head-left" }, h("h1", null, "用户管理"), h("p", { class: "muted" }, "每个用户有自己的账号、分流规则和订阅链接。新用户默认没有节点，用「分配节点」授权，仅管理员来源不可分配。")), add),
    h("div", { class: "card card-flush" }, h("div", { class: "table-wrap" }, h("table", null,
      h("thead", null, h("tr", null,
        h("th", { style: "width:42%" }, "用户"), h("th", { style: "width:14%" }, "状态"),
        h("th", { class: "hide-sm", style: "width:16%" }, "上次拉取订阅"), h("th", { style: "text-align:right;width:28%" }, "操作"))),
      h("tbody", null, rows)))),
    h("div", { class: "card card-flush" },
      h("div", { class: "card-top" },
        h("div", null, h("h2", null, "邀请码"),
          h("p", { class: "hint", style: "margin:0" }, "把邀请码或注册链接发给对方：先填邀请码，再用邮箱收验证码注册（一律为普通用户）。"),
          inv.smtp_ready ? null : h("div", { class: "warns", style: "margin-top:10px" }, "还没有配置发信邮箱，对方收不到注册验证码。先到「系统设置 → 邮件发信」填好 SMTP。")),
        gen),
      h("div", { class: "table-wrap" }, h("table", null,
        h("thead", null, h("tr", null,
          h("th", { style: "width:28%" }, "邀请码"), h("th", { class: "hide-sm", style: "width:12%" }, "生成人"),
          h("th", { class: "num", style: "width:11%" }, "已注册"), h("th", { style: "width:14%" }, "状态"),
          h("th", { class: "hide-sm num", style: "width:21%" }, "到期"), h("th", { style: "text-align:right;width:14%" }, "操作"))),
        h("tbody", null, invRows.length ? invRows : h("tr", null, h("td", { colspan: 6, class: "empty" }, "还没有邀请码，点右上角的「生成邀请码」")))))));
}

async function viewSettings(view) {
  const s = await api("/api/settings");
  const inp = (key, label, attrs = {}) => h("label", null, label, h("input", { name: key, value: s[key] ?? "", ...attrs }));
  const chk = (key, label) => h("label", { class: "check" }, h("input", { name: key, type: "checkbox", checked: s[key] === "1" }), label);
  const sec = h("select", { name: "smtp_security" }, h("option", { value: "ssl" }, "SSL（端口 465）"), h("option", { value: "starttls" }, "STARTTLS（端口 587）"), h("option", { value: "none" }, "不加密"));
  sec.value = s.smtp_security || "ssl";
  const defTa = h("textarea", { name: "default_override", class: "code", "aria-label": "普通用户的默认分流规则", spellcheck: "false", style: "min-height:240px", value: s.default_override });
  const adminTa = h("textarea", { name: "admin_default_override", "aria-label": "管理员的默认分流规则", class: "code", spellcheck: "false", style: "min-height:240px", value: s.admin_default_override, placeholder: "留空则管理员和普通用户使用同一套默认规则" });
  const noticeTa = h("textarea", { name: "client_notice", "aria-label": "客户端公告", maxlength: 500, style: "min-height:72px", value: s.client_notice || "", placeholder: "例如：今晚 23:00 维护，约 10 分钟。留空则不显示" });
  const saveTop = h("button", { class: "btn primary", type: "submit", form: "settings-form" }, "保存设置");
  const testTop = h("button", { class: "btn", type: "button" }, "发送测试邮件");
  const testBot = h("button", { class: "btn", type: "button" }, "发送测试邮件");
  const runTestMail = async () => { await api("/api/settings/test-email", { method: "POST" }); toast("测试邮件已发送，请查收"); };
  testTop.addEventListener("click", busy(testTop, runTestMail));
  testBot.addEventListener("click", busy(testBot, runTestMail));

  const form = h("form", { id: "settings-form" },
    h("div", { class: "card" }, h("h2", null, "检测与订阅"),
      h("div", { class: "grid4" },
        h("label", null, "检测间隔（分钟）", h("input", { name: "check_interval_min", type: "number", min: 1, value: Math.round(s.check_interval / 60) })),
        inp("fail_threshold", "连续失败判定离线", { type: "number", min: 1 }),
        inp("test_timeout", "单次超时（毫秒）", { type: "number", min: 1000, step: 500 }),
        h("label", null, "订阅更新间隔（小时）", h("input", { name: "source_refresh_h", type: "number", min: 1, value: Math.round(s.source_refresh / 3600) }))),
      h("div", { class: "row", style: "margin-top:14px;gap:20px" }, chk("notify_recovery", "节点恢复时也发邮件"), chk("hide_offline", "订阅中隐藏已离线的节点"))),
    h("div", { class: "card" }, h("h2", null, "邮件发信"),
      h("div", { class: "grid3" },
        inp("smtp_host", "SMTP 服务器", { placeholder: "smtp.example.com" }), inp("smtp_port", "端口", { type: "number" }), h("label", null, "加密方式", sec),
        inp("smtp_user", "SMTP 用户名", { autocomplete: "off" }),
        h("label", null, "SMTP 密码 / 授权码",
          h("input", { name: "smtp_pass", type: "password", autocomplete: "new-password", placeholder: s.has_smtp_pass ? "已设置（留空不改）" : "QQ / 163 填授权码" })),
        inp("smtp_from", "发件人（留空用用户名）"),
        h("div", { class: "span2" }, inp("alert_to", "管理员收件邮箱（离线告警与新用户通知，多个用分号隔开）"))),
      h("p", { class: "hint" }, "注册验证码与离线告警共用此 SMTP 配置；QQ / 163 邮箱请填写授权码而非登录密码。")),
    h("div", { class: "card" }, h("h2", null, "客户端公告"),
      h("p", { class: "hint", style: "margin:0 0 8px" }, "显示在所有用户的 Babel Host 客户端里，客户端同步时获取，最多 500 字。"), noticeTa),
    h("div", { class: "card" }, h("h2", null, "普通用户的默认分流规则"),
      h("p", { class: "hint", style: "margin:0 0 8px" }, "没有自定义过规则的普通用户都使用这里的内容。"), defTa),
    h("div", { class: "card" }, h("h2", null, "管理员的默认分流规则"),
      h("p", { class: "hint", style: "margin:0 0 8px" }, "没有自定义过规则的管理员使用这里的内容；留空则和普通用户一样。"), adminTa),
    h("div", { class: "row" }, h("button", { class: "btn primary", type: "submit" }, "保存设置"), testBot));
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
  view.replaceChildren(
    h("div", { class: "head" },
      h("div", { class: "head-left" }, h("h1", null, "系统设置"), h("p", { class: "muted" }, "检测频率、SMTP 发信、客户端公告与默认分流规则。")),
      h("div", { class: "row" }, testTop, saveTop)),
    form);
}

async function viewEvents(view) {
  let list = await api("/api/events");
  let lv = "", q = "";
  const LV = { error: ["s-down", "错误"], warn: ["s-warn", "警告"], info: ["s-unknown", "信息"] };
  const body = h("tbody");
  const seg = h("div", { class: "seg" });
  const search = h("input", { type: "search", "aria-label": "搜索日志", placeholder: "搜索日志内容", oninput: (e) => { q = e.target.value.trim().toLowerCase(); draw(); } });
  const refresh = h("button", { class: "btn" }, "刷新");
  refresh.addEventListener("click", busy(refresh, async () => { list = await api("/api/events"); draw(); toast("已刷新"); }));
  function drawSeg() {
    seg.replaceChildren(...[["", "全部"], ["error", "错误"], ["warn", "警告"], ["info", "信息"]].map(([k, label]) =>
      h("button", { type: "button", class: lv === k ? "on" : null, onclick: () => { lv = k; drawSeg(); draw(); } }, label)));
  }
  function draw() {
    const rows = list.filter((e) => (!lv || e.level === lv) && (!q || e.message.toLowerCase().includes(q)));
    if (!rows.length) {
      body.replaceChildren(h("tr", null, h("td", { colspan: 3, class: "empty" }, list.length ? "没有匹配的日志记录" : "暂无事件")));
      return;
    }
    body.replaceChildren(...rows.map((e) => {
      const [cls, label] = LV[e.level] || ["s-unknown", e.level];
      return h("tr", null,
        h("td", { class: "muted", style: "font-family:var(--mono);font-size:12.5px;white-space:nowrap" }, fmtTime(e.ts)),
        h("td", { style: "white-space:nowrap" }, h("span", { class: cls }, h("span", { class: "dot" }), label)),
        h("td", null, e.message));
    }));
  }
  drawSeg();
  draw();
  view.replaceChildren(
    h("div", { class: "head" },
      h("div", { class: "head-left" }, h("h1", null, "事件日志"), h("p", { class: "muted" }, "节点上下线、邮件发送、订阅更新失败等记录（保留最近 500 条）。")),
      refresh),
    h("div", { class: "card card-flush" },
      h("div", { class: "card-toolbar" }, seg, h("div", { style: "flex:1;min-width:180px;max-width:300px" }, search)),
      h("div", { class: "table-wrap" }, h("table", null,
        h("thead", null, h("tr", null,
          h("th", { style: "width:188px" }, "时间"), h("th", { style: "width:96px" }, "级别"), h("th", null, "内容"))),
        body))));
}

boot();
