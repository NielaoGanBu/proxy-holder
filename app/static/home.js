"use strict";
(() => {
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];

  // 旧书签（/#nodes 之类）是控制台的页面，直接带过去
  const APP_ROUTES = ["nodes", "sub", "sources", "users", "settings", "events"];
  const hash = location.hash.slice(1);
  if (APP_ROUTES.includes(hash)) { location.replace("/app#" + hash); return; }

  let toastTimer;
  function toast(msg) {
    const t = $("#toast"); t.textContent = msg; t.classList.add("show");
    clearTimeout(toastTimer); toastTimer = setTimeout(() => t.classList.remove("show"), 2600);
  }

  // ---------- 登录状态与注册入口 ----------
  fetch("/api/me", { credentials: "same-origin" }).then((r) => (r.ok ? r.json() : null)).then((me) => {
    if (!me) return;
    $$("[data-login]").forEach((a) => { a.textContent = "进入控制台"; });
    $$(".nav-actions [data-register]").forEach((a) => a.remove());
    $(".nav-actions [data-login]").className = "btn primary";
  }).catch(() => {});

  const dlg = $("#register-dlg");
  $$("[data-register]").forEach((a) => a.addEventListener("click", (e) => {
    if (!dlg.showModal) return;
    e.preventDefault(); dlg.showModal();
  }));
  if (hash === "register" && dlg.showModal) dlg.showModal();
  $(".lc-copy").addEventListener("click", () => toast("登录后在「我的订阅」里复制你自己的链接"));

  // ---------- 客户端下载：按 /api/client/version 的 manifest 填按钮 ----------
  // files 的键形如 android-arm64、windows-x64、macos-universal：前缀决定放进哪张卡片，后缀决定按钮文字
  const ARCH = { arm64: "ARM64", "arm64-v8a": "ARM64", armv7: "ARMv7", "armeabi-v7a": "ARMv7", x86_64: "x86_64", x64: "64 位", amd64: "64 位",
    universal: "通用版", apple: "Apple 芯片", intel: "Intel", setup: "安装版", portable: "便携版", zip: "压缩包" };
  const OS_PREFIX = { android: ["android"], windows: ["windows", "win"], macos: ["macos", "mac", "darwin"] };
  const OS_NAME = { android: "Android", windows: "Windows", macos: "macOS" };
  // 最常用的排第一个（主按钮）：Apple 芯片在 Intel 前，安装版在压缩包前
  const PREFER = ["arm64", "arm64-v8a", "setup", "universal", "amd64", "x64", "x86_64", "portable", "zip"];
  const rank = (k) => { const i = PREFER.indexOf(k.slice(k.indexOf("-") + 1)); return i < 0 ? PREFER.length : i; };
  fetch("/api/client/version", { credentials: "same-origin" }).then((r) => (r.ok ? r.json() : null)).then((v) => {
    if (!v || !v.version || !v.files) return;
    $("#dl-version").textContent = `最新版本 v${v.version}`;
    if (v.notes) { const n = $("#dl-notes"); n.textContent = `更新内容：${v.notes}`; n.hidden = false; }
    const keys = Object.keys(v.files);
    $$(".dl-card").forEach((card) => {
      const os = card.dataset.os;
      const mine = keys.filter((k) => OS_PREFIX[os].some((p) => k === p || k.startsWith(p + "-")))
        .sort((a, b) => rank(a) - rank(b));
      if (!mine.length) return;
      const multi = mine.length > 1;
      card.querySelector(".dl-actions").replaceChildren(...mine.map((k, i) => {
        const a = document.createElement("a");
        const suffix = k.slice(k.indexOf("-") + 1);
        a.className = "btn" + (i === 0 ? " primary" : "");
        a.href = v.files[k];
        const label = (os === "macos" && { arm64: "Apple 芯片", amd64: "Intel", x64: "Intel", x86_64: "Intel" }[suffix]) || ARCH[suffix] || suffix;
        a.textContent = multi && k.includes("-") ? `下载 ${label}` : `下载 ${OS_NAME[os]} 版`;
        return a;
      }));
    });
  }).catch(() => {});
  $$("[data-copy]").forEach((b) => b.addEventListener("click", async () => {
    try { await navigator.clipboard.writeText($(b.dataset.copy).textContent); toast("已复制"); }
    catch { toast("复制失败，请手动选择复制"); }
  }));

  // ---------- 页内锚点 ----------
  $$('a[href^="#"]').forEach((a) => a.addEventListener("click", (e) => {
    const id = a.getAttribute("href").slice(1), el = id && document.getElementById(id);
    if (!el) return;
    e.preventDefault();
    el.scrollIntoView({ behavior: reduce() ? "auto" : "smooth" });
    history.replaceState(null, "", "#" + id);
  }));

  // ---------- 顶栏 ----------
  const nav = $("#nav");
  const onScroll = () => nav.classList.toggle("scrolled", scrollY > 8);
  addEventListener("scroll", onScroll, { passive: true }); onScroll();

  // ---------- 延迟走势小图（和控制台同一种画法）----------
  const NS = "http://www.w3.org/2000/svg";
  $$("[data-spark]").forEach((td) => {
    const v = td.dataset.spark.split(",").map(Number), w = 120, ht = 22, bw = w / 30, max = Math.max(300, ...v);
    const svg = document.createElementNS(NS, "svg");
    svg.setAttribute("width", w); svg.setAttribute("height", ht); svg.setAttribute("viewBox", `0 0 ${w} ${ht}`);
    svg.setAttribute("role", "img"); svg.setAttribute("aria-label", "最近 30 次延迟");
    v.forEach((x, i) => {
      const r = document.createElementNS(NS, "rect"), bh = x ? Math.max(3, (x / max) * (ht - 2)) : ht;
      r.setAttribute("x", w - (v.length - i) * bw + 0.5); r.setAttribute("width", Math.max(1, bw - 1));
      r.setAttribute("y", ht - bh); r.setAttribute("height", bh); r.setAttribute("rx", 1);
      r.setAttribute("fill", x ? (x < 300 ? "var(--ok)" : x < 800 ? "var(--warn)" : "var(--bad)") : "var(--bad)");
      r.setAttribute("opacity", x ? "0.75" : "0.35");
      svg.append(r);
    });
    td.append(svg);
  });

  // ---------- 规则试一试 ----------
  const src = $("#rule-src"), dom = $("#rule-domain"), out = $("#rule-out");
  const DEFAULT_RULES = 9; // 默认规则：private / ads / ai / global / cn / telegram_ip / GEOIP private / cn_ip / MATCH
  const SETS = [ // 默认规则集里挑了一小部分常见域名，用来演示匹配顺序
    { name: "RULE-SET,private", target: "DIRECT", list: ["localhost", "local", "lan"] },
    { name: "RULE-SET,ads", target: "REJECT", list: ["doubleclick.net", "googlesyndication.com", "adservice.google.com"] },
    { name: "RULE-SET,ai", target: "节点选择", list: ["openai.com", "chatgpt.com", "anthropic.com", "claude.ai", "gemini.google.com", "perplexity.ai"] },
    { name: "RULE-SET,global", target: "节点选择", list: ["google.com", "youtube.com", "github.com", "twitter.com", "x.com", "telegram.org", "wikipedia.org", "steampowered.com", "netflix.com"] },
    { name: "RULE-SET,cn", target: "DIRECT", list: ["cn", "baidu.com", "qq.com", "bilibili.com", "taobao.com", "jd.com", "163.com", "zhihu.com", "weibo.com", "douyin.com", "alipay.com"] },
  ];
  const suffix = (host, d) => host === d || host.endsWith("." + d);
  function parse() {
    const rules = [], bad = [];
    src.value.split("\n").forEach((line, i) => {
      if (!/^\s*-/.test(line)) return;
      const m = line.match(/^\s*-\s*(DOMAIN|DOMAIN-SUFFIX|DOMAIN-KEYWORD|IP-CIDR|GEOIP|GEOSITE|PROCESS-NAME|RULE-SET)\s*,\s*([^,\s]+)\s*,\s*([^,]+?)\s*(,\s*no-resolve)?\s*$/i);
      if (m) rules.push({ type: m[1].toUpperCase(), value: m[2].toLowerCase(), target: m[3] });
      else bad.push(i + 1);
    });
    return { rules, bad };
  }
  function match(host, rules) {
    for (const r of rules) {
      const hit = r.type === "DOMAIN" ? host === r.value : r.type === "DOMAIN-SUFFIX" ? suffix(host, r.value) : r.type === "DOMAIN-KEYWORD" ? host.includes(r.value) : false;
      if (hit) return { rule: `${r.type},${r.value}`, target: r.target, mine: true };
    }
    for (const s of SETS) if (s.list.some((d) => suffix(host, d))) return { rule: s.name, target: s.target };
    return { rule: "MATCH", target: "节点选择" };
  }
  let ruleCount = 13, lastKey = "", userEdited = false, typing = false;
  const baseRules = src.value;
  function run() {
    const { rules, bad } = parse();
    ruleCount = rules.length + DEFAULT_RULES;
    const st = $("#ed-status");
    st.querySelector(".dot").className = "dot " + (bad.length ? "warn" : "ok");
    st.querySelector(".dot").className = "dot " + (typing ? "" : bad.length ? "warn" : "ok");
    $("#ed-status-text").textContent = typing ? "正在输入…"
      : bad.length ? `第 ${bad.join("、")} 行写法不对，保存前要改一下`
      : `检查通过 · ${ruleCount} 条规则 · 没有警告`;
    const host = dom.value.trim().toLowerCase().replace(/^[a-z]+:\/\//, "").replace(/[/:?#].*$/, "");
    const res = host ? match(host, rules) : { rule: "—", target: "输入一个域名" };
    const [ruleEl, tgtEl] = out.children;
    ruleEl.textContent = res.rule;
    tgtEl.className = "v-target" + (res.target.startsWith("DIRECT") ? " direct" : res.target.startsWith("REJECT") ? " reject" : "");
    tgtEl.textContent = res.target;
    if (res.mine) { const s = document.createElement("small"); s.textContent = "你写的规则"; tgtEl.append(s); }
    const key = res.rule + res.target;
    if (key !== lastKey && window.gsap && !reduce()) gsap.fromTo(out, { scale: 0.97, opacity: 0.6 }, { scale: 1, opacity: 1, duration: 0.35, ease: "back.out(2)" });
    lastKey = key;
  }
  src.addEventListener("input", () => { userEdited = true; typing = false; run(); });
  dom.addEventListener("input", run);
  $$("#rule-chips button").forEach((b) => b.addEventListener("click", () => { dom.value = b.textContent; run(); }));
  run();

  // 保存：规则沿着线送到每台设备，规则数跳到新值
  const saveBtn = $("#rule-save");
  saveBtn.addEventListener("click", () => {
    typing = false;
    if (parse().bad.length) { toast("有规则写法不对，先改好再保存"); return; }
    const devices = $$(".device");
    const finish = () => {
      devices.forEach((d, i) => {
        const rc = $("[data-rc]", d), state = $(".d-state", d);
        if (i < 2) { state.textContent = "已更新 · 刚刚"; state.className = "d-state ok-t"; }
        else { state.textContent = "下次更新订阅时生效"; state.className = "d-state"; }
        if (window.gsap && !reduce()) {
          const o = { v: Number(rc.textContent) };
          gsap.to(o, { v: ruleCount, duration: 0.5, delay: i * 0.08, ease: "power2.out", onUpdate: () => { rc.textContent = Math.round(o.v); } });
          gsap.fromTo(d, { y: 0 }, { y: -6, duration: 0.16, delay: i * 0.08, yoyo: true, repeat: 1, ease: "power2.out" });
          d.classList.add("bump"); setTimeout(() => d.classList.remove("bump"), 900);
        } else rc.textContent = ruleCount;
      });
      toast("已保存，客户端下次更新订阅时就会拿到新规则");
    };
    if (!window.gsap || reduce()) return finish();
    saveBtn.disabled = true;
    const paths = $$(".sync-lines path");
    const flows = paths.map((p) => {
      const f = p.cloneNode(); f.classList.add("flow"); p.after(f);
      const len = f.getTotalLength(); f.style.strokeDasharray = `${len * 0.25} ${len}`; f.style.strokeDashoffset = len * 0.25;
      return { f, len };
    });
    gsap.timeline({ onComplete: () => { flows.forEach(({ f }) => f.remove()); saveBtn.disabled = false; finish(); } })
      .to(saveBtn, { scale: 0.96, duration: 0.08 })
      .to(saveBtn, { scale: 1, duration: 0.25, ease: "back.out(3)" })
      .to(flows.map((x) => x.f), { strokeDashoffset: (i) => -flows[i].len, duration: 0.6, ease: "power1.in", stagger: 0.05 }, "<");
  });

  // ---------- 动效（GSAP）----------
  function reduce() { return matchMedia("(prefers-reduced-motion: reduce)").matches; }
  if (!window.gsap || !window.ScrollTrigger) return;
  gsap.registerPlugin(ScrollTrigger);
  ScrollTrigger.config({ ignoreMobileResize: true });

  // 当前区块高亮导航
  $$(".nav-links a").forEach((a) => {
    const sec = $(a.getAttribute("href"));
    if (sec) ScrollTrigger.create({ trigger: sec, start: "top 50%", end: "bottom 50%", onToggle: (s) => a.classList.toggle("active", s.isActive) });
  });

  const mm = gsap.matchMedia();
  mm.add({ motion: "(prefers-reduced-motion: no-preference)", small: "(max-width: 680px)" }, (ctx) => {
    if (!ctx.conditions.motion) return;
    const small = ctx.conditions.small;

    // 1. 首屏出场：大标题逐字从遮罩里升起，字距收紧；随后芯片落下
    const title = $(".hero-title");
    $$(".line", title).forEach((line) => {
      line.style.overflow = "hidden"; line.style.paddingBottom = "0.08em";
      const walk = (node) => [...node.childNodes].forEach((n) => {
        if (n.nodeType === 3) n.replaceWith(...[...n.textContent].map((c) => { const s = document.createElement("span"); s.className = "ch"; s.textContent = c; return s; }));
        else walk(n);
      });
      walk(line);
    });
    // 出场动画只动里层（芯片、卡片），滚动动画只动外层（slot、card-slot），两套不抢同一个属性
    const slots = () => $$(".stage .slot").filter((c) => c.offsetParent);
    const card = $("#link-card"), cardSlot = $(".card-slot");
    const intro = gsap.timeline({ defaults: { ease: "power3.out" } });
    intro.from($$(".ch", title), { yPercent: 115, duration: 0.8, stagger: 0.035 })
      .from(title, { letterSpacing: "0.01em", duration: 1.1 }, 0)
      .from([".hero-sub", ".hero-actions"], { y: 18, opacity: 0, duration: 0.6, stagger: 0.08 }, 0.35)
      .from(card, { y: 40, opacity: 0, duration: 0.8, ease: "back.out(1.3)" }, 0.5)
      .from(".stage .chip", { y: -30, opacity: 0, scale: 0.85, duration: 0.7, stagger: 0.06, ease: "back.out(1.6)" }, 0.6);

    // 2. 滑动驱动：散落的订阅飞进中间的链接卡片，节点数随之涨到 64
    const countEl = $("[data-hero-count]");
    const total = Number(countEl.dataset.heroCount), counter = { n: 0 };
    const paint = () => {
      const n = Math.round(counter.n);
      countEl.innerHTML = n >= total ? `<b>${total}</b> 个节点` : `已合并 <b>${n}</b> / ${total} 个节点`;
    };
    paint();
    // 量的是外层 slot 的布局位置：减掉它当前的位移，刷新（比如手机地址栏伸缩）时不会拿到半路的位置
    const toCard = (slot, axis) => {
      const a = slot.getBoundingClientRect(), b = cardSlot.getBoundingClientRect();
      const ax = a.left + a.width / 2 - gsap.getProperty(slot, "x"), ay = a.top + a.height / 2 - gsap.getProperty(slot, "y");
      const bx = b.left + b.width / 2, by = b.top + b.height / 2;
      return axis === "x" ? bx - ax : by - ay;
    };
    const tl = gsap.timeline({
      scrollTrigger: { trigger: ".hero", pin: ".hero-pin", start: "top top", end: small ? "+=90%" : "+=130%", scrub: 0.5, anticipatePin: 1, invalidateOnRefresh: true },
    });
    tl.to(".hero-title", { scale: 0.8, y: small ? -10 : -30, transformOrigin: "50% 0%", ease: "none", duration: 1 }, 0)
      .to(".hero-more", { opacity: 0, y: -24, ease: "none", duration: 0.5 }, 0)
      .to(slots(), { x: (i, c) => toCard(c, "x"), y: (i, c) => toCard(c, "y"), scale: 0.3, opacity: 0, ease: "power3.in", duration: 0.55, stagger: 0.07 }, 0.05)
      .to(counter, { n: total, ease: "none", duration: 0.9, onUpdate: paint }, 0.1)
      .to(cardSlot, { scale: small ? 1.04 : 1.12, ease: "power2.inOut", duration: 1 }, 0);

    // 3. 区块按内容出场：列表沿阅读方向依次展开，卡片带重量落下
    ScrollTrigger.batch(".feature-list li", {
      start: "top 88%", once: true,
      onEnter: (els) => gsap.from(els, { x: -24, opacity: 0, duration: 0.6, stagger: 0.07, ease: "power3.out" }),
    });
    gsap.from(".sources-panel li", { scrollTrigger: { trigger: ".sources-panel", start: "top 85%", once: true }, x: -16, opacity: 0, duration: 0.45, stagger: 0.06, ease: "power2.out" });
    $$(".sec-title, .sec-lead, .cta-title").forEach((el) => {
      if (el.closest(".cta-band")) return;
      if (el.closest(".merge-side")) return;
      gsap.from(el, { scrollTrigger: { trigger: el, start: "top 88%", once: true }, y: 28, opacity: 0, duration: 0.7, ease: "power3.out" });
    });
    gsap.from(".merge-side > *", { scrollTrigger: { trigger: ".merge", start: "top 80%", once: true }, y: 28, opacity: 0, duration: 0.7, stagger: 0.08, ease: "power3.out" });
    gsap.from(".dl-card", { scrollTrigger: { trigger: ".dl-grid", start: "top 85%", once: true }, y: 36, opacity: 0, duration: 0.6, stagger: 0.08, ease: "back.out(1.3)" });
    gsap.from(".editor", { scrollTrigger: { trigger: ".editor", start: "top 85%", once: true }, y: 60, opacity: 0, duration: 0.8, ease: "back.out(1.1)" });

    // 同步线先描出来，设备卡片随后落位
    const lines = $$(".sync-lines path");
    lines.forEach((p) => { const len = p.getTotalLength(); p.style.strokeDasharray = len; p.style.strokeDashoffset = len; });
    gsap.timeline({ scrollTrigger: { trigger: ".sync", start: "top 85%", once: true } })
      .to(lines, { strokeDashoffset: 0, duration: 0.6, stagger: 0.08, ease: "power2.out", onComplete: () => lines.forEach((p) => { p.style.strokeDasharray = ""; p.style.strokeDashoffset = ""; }) })
      .from(".device", { y: -24, opacity: 0, duration: 0.55, stagger: 0.08, ease: "back.out(1.6)" }, "-=0.25");

    // 数字从 0 滚到目标值，走势小图从底部长出来
    gsap.timeline({ scrollTrigger: { trigger: ".mon-board", start: "top 80%", once: true } })
      .from(".stat", { y: 30, opacity: 0, duration: 0.55, stagger: 0.07, ease: "back.out(1.4)" })
      .add(() => $$(".stat [data-count]").forEach((el) => {
        const to = Number(el.dataset.count), o = { v: 0 };
        gsap.to(o, { v: to, duration: 0.9, ease: "power2.out", onUpdate: () => { el.textContent = Math.round(o.v); } });
      }), 0.1)
      .from(".nodes", { y: 40, opacity: 0, duration: 0.6, ease: "power3.out" }, 0.15)
      .from(".nodes rect", { scaleY: 0, duration: 0.5, stagger: 0.006, ease: "power2.out" }, 0.4)
      .from("#mail", { x: 60, y: -10, rotation: 4, opacity: 0, duration: 0.7, ease: "power3.out" }, 0.9);

    gsap.timeline({ scrollTrigger: { trigger: ".cta-band", start: "top 85%", once: true } })
      .from(".cta-band", { y: 50, opacity: 0, duration: 0.75, ease: "back.out(1.15)" })
      .from(".cta-main > *:not(.cta-title)", { y: 16, opacity: 0, duration: 0.45, stagger: 0.07, ease: "power2.out" }, 0.25)
      .from(".cta-steps li", { x: 24, opacity: 0, duration: 0.5, stagger: 0.08, ease: "power3.out" }, 0.3);

    // 云端规则：滚动把一条新规则敲进编辑器，哔哩哔哩的去向随之改变；往回滚就删掉
    if (!userEdited) {
      const extra = "\n  - DOMAIN-SUFFIX,bilibili.com,节点选择";
      ScrollTrigger.create({
        trigger: ".editor", start: small ? "top 70%" : "top 60%", end: small ? "bottom 70%" : "bottom 55%", scrub: true,
        onUpdate: (self) => {
          if (userEdited) return self.kill();
          const n = Math.round(self.progress * extra.length);
          const next = baseRules + extra.slice(0, n);
          if (next === src.value) return;
          typing = n > 0 && n < extra.length;
          src.value = next; run();
        },
      });
    }

    return () => { $$(".ch", title).forEach((c) => c.replaceWith(c.textContent)); };
  });
  // 首屏固定会在页面加载后插入滚动距离，带锚点打开时要按新布局重新定位
  addEventListener("load", () => {
    ScrollTrigger.refresh();
    const target = location.hash.length > 1 && document.getElementById(location.hash.slice(1));
    if (target) target.scrollIntoView();
  });
})();
