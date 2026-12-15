(() => {
  "use strict";
  const $ = (s) => document.querySelector(s),
    all = (s) => Array.from(document.querySelectorAll(s)),
    icon = (k) => '<svg class="ico" aria-hidden="true"><use href="#i-' + k + '"/></svg>';
  // 旧书签（/#nodes 之类）是控制台的页面，直接带过去
  const APP_ROUTES = ["nodes", "sub", "sources", "users", "settings", "events"];
  const hash = location.hash.slice(1);
  if (APP_ROUTES.includes(hash)) {
    location.replace("/app#" + hash);
    return;
  }

  const stage = $("#phs"),
    view = $("#view"),
    film = $("#film"),
    scenes = all(".scene"),
    screens = all(".screen"),
    mq = matchMedia("(prefers-reduced-motion: reduce)"),
    names = ["巨幕聚合", "立体爆炸", "云端规则", "遥测告警", "光潮客户端", "下载开始"],
    nav = all(".topbar nav a").map((el) => el.textContent),
    starts = [0, 1600, 3700, 5200, 6500, 8400],
    land = [1370, 3390, 4970, 6260, 7340, 8600],
    pages = [6830, 7340, 8040],
    tone = ["green", "blue", "purple", "blue", "green", "purple"];
  const num = (n) => String(n).padStart(2, "0"),
    put = (e, v) => {
      if (e.textContent !== String(v)) e.textContent = v;
    },
    clamp = (x) => Math.min(1, Math.max(0, x)),
    part = (x, a, b) => clamp((x - a) / (b - a)),
    ease = (x) => x * x * (3 - 2 * x),
    seg = (x, a, b) => ease(part(x, a, b)),
    move = (e, x = 0, y = 0, s = 1, r = 0) =>
      (e.style.transform = "translate3d(" + x + "px," + y + "px,0) scale(" + s + ") rotate(" + r + "deg)"),
    alpha = (e, v) => (e.style.opacity = v),
    make = (q, html) => $(q).insertAdjacentHTML("beforeend", html);
  names.forEach((n, i) => {
    const a = ' data-go="' + i + '"';
    make(".segments", '<button aria-label="跳至' + n + '" title="' + n + '" data-act="' + i + '"><i></i></button>');

    make(".compact select", "<option value=" + i + ">" + num(i + 1) + " · " + nav[i] + "</option>");
    make(".dots", "<button" + a + ' aria-label="' + n + '" title="' + n + '"></button>');
  });
  const sources = [
    ["cloud", "机场 A", "42 节点"],
    ["box", "节点 A", "VLESS · Reality"],
    ["bolt", "节点 B", "Hysteria 2"],
    ["network", "机场 B", "18 节点"],
    ["layers", "节点 C", "TUIC"],
    ["home", "节点 D", "住宅前置中转"],
  ];
  sources.forEach(([ic, txt, sub], i) => {
    make(
      "#sources",
      '<div class="source glass"><div class="tile ' +
        tone[i] +
        '">' +
        icon(ic) +
        "</div><div>" +
        txt +
        "<small>" +
        sub +
        "</small>" +
        "</div></div>",
    );
  });
  ["机场订阅", "全协议自建", "正则去假节点", "改名保留", "拖动排序", "链式前置中转"].forEach((v, i) =>
    make(".badges", '<div class="badge">' + icon(["cloud", "box", "filter", "edit", "sort", "route"][i]) + v + "</div>"),
  );
  [
    ["android", "Babel Host", "Android"],
    ["apple", "Babel Host", "macOS"],
    ["windows", "Windows", "Mihomo Party"],
  ].forEach(([ic, a, b], i) => {
    make(
      ".devices",
      '<div class="device glass"><div class="tile muted">' +
        icon(ic) +
        "</div><div><b>" +
        a +
        " <span>· " +
        b +
        "</span></b><small>等待同步</small></div></div>",
    );
    const x = 150 + 300 * i,
      d = "M450 0 C450 50 " + x + " 36 " + x + " 85";
    make(
      ".pulses",
      '<path d="' +
        d +
        '" fill="none" stroke="var(--phs-edge)" stroke-width="1.5"/><path class="pulse" d="' +
        d +
        '" fill="none" stroke="var(--phs-green)" pathLength="100" stroke-linecap="round" stroke-width="2.6" stroke-dasharray="17 120"/>',
    );
  });
  const barData = [];
  [68, 104, 312, 86].forEach((base, i) => {
    let bars = "";
    for (let j = 0; j < 30; j++) {
      const fail = i === 2 && j > 26,
        ms = fail
          ? 0
          : Math.round(
              (i === 2 && j < 17 ? 105 : base) *
                (0.63 + 0.25 * Math.sin(j * 0.48 + i) + 0.24 * Math.sin(j * 1.88 + i * 3) + 0.38),
            );
      const val = fail ? "超时" : ms + " ms",
        h = fail ? 99 : Math.min(98, 16 + ms * 0.24);
      bars +=
        '<i class="' +
        (fail || ms > 230 ? "orange" : ms > 120 ? "blue" : "green") +
        '" style="height:' +
        h +
        '%" data-info="节点 ' +
        String.fromCharCode(65 + i) +
        " · 第 " +
        (j + 1) +
        " 次 · " +
        val +
        '"></i>';
      barData.push((j + i * 1.65) / 35);
    }
    make(
      ".nodes",
      '<div class="nodeRow"><span>节点 ' +
        String.fromCharCode(65 + i) +
        '</span><div class="bars">' +
        bars +
        '</div><code class="' +
        (i === 2 ? "orange" : "green") +
        '">' +
        (i === 2 ? "超时" : base + " ms") +
        "</code></div>",
    );
    make(
      ".options",
      '<button class="' +
        (i === 0 ? "chosen" : "") +
        '">节点 ' +
        String.fromCharCode(65 + i) +
        '<small class="' +
        (i === 2 ? "orange" : "green") +
        '">' +
        base +
        " ms</small></button>",
    );
  });
  const cards = all(".source"),
    tracks = $("#tracks"),
    hero = $(".hero"),
    hint = $(".hint"),
    core = $("#core"),
    count = $(".count b"),
    feature = $(".feature"),
    sync = $(".sync"),
    badges = all(".badge"),
    tide = $(".sky .tide"),
    barEls = all(".bars i"),
    kpi = all(".kpis b"),
    mail = $(".mail"),
    ruleTitle = scenes[2].querySelector(".center"),
    editor = $(".editor"),
    edit = $("#edit"),
    devices = all(".device"),
    pulses = all(".pulse"),
    match = $(".match"),
    ring = $(".ring"),
    power = $(".power"),
    phonePages = all(".page"),
    slider = $(".dock i"),
    pageBtns = all("[data-page]"),
    goBtns = all("nav [data-go],.dots button"),
    dots = $(".dots i"),
    rest = $(".finish"),
    tip = $("#tip");
  let w = 0,
    mobile = false,
    narrow = false,
    paths = [],
    max = 0,
    coreH = 0,
    height = 0,
    raf = 0,
    last = 0,
    pos = 0,
    active = -1,
    edited = false,
    replay = null,
    lastMatch = "",
    domain = "video.example.com",
    reduced = mq.matches,
    toastTimer;
  const rule = "- DOMAIN-SUFFIX,video.example.com,节点选择";
  const model = $("#model"),
    platform = $("#stage3d"),
    range = $("#spread"),
    shadow = $("#footprint");
  const layers = [
    [
      "光潮交互壳层",
      "Tidal UI",
      "光潮",
      "var(--phs-green)",
      "从连接状态看当前出口和上下行速率，再用底栏切换节点与隐私页。",
      "↓ 8.26　↑ 1.42 MB/s",
      "查看连接总览",
      pages[0],
    ],
    [
      "多分组策略层",
      "Cloud Groups",
      "分组",
      "var(--phs-blue)",
      "影音服务交给节点选择，静态住宅经前置节点中转。打开分组，比较各节点延迟。",
      "节点 A · 68 ms",
      "查看分组测速",
      pages[1],
    ],
    [
      "云端聚合覆写层",
      "SubHub Engine",
      "覆写",
      "var(--phs-purple)",
      "SubHub 合并订阅与自建节点。编辑 override.yaml，三端更新订阅后应用新规则。",
      "6 个来源 · 3 台设备",
      "试写云端规则",
      land[2],
    ],
    [
      "核心与防护层",
      "Mihomo Core",
      "防护",
      "var(--slate)",
      "Mihomo 测量延迟。客户端显示 DNS 和 IPv6 防泄露状态，桌面隧道使用严格路由。",
      "4 个节点 · 120 次测速",
      "查看延迟与告警",
      land[3],
    ],
    [
      "全栈拆解",
      "Overview",
      "",
      "var(--phs-green)",
      "从云端合并订阅，到设备按规则分流。选择一层查看细节，或拖动滑块拆开模型。",
      "4 个层级 · 3 个平台",
      "体验光潮界面",
      pages[0],
    ],
  ];
  const repeat = (n, fn) => Array.from({ length: n }, (_, i) => fn(i)).join("");
  const glyph = (name, x, y, w = 21, stroke = "var(--ink)") =>
    '<use href="#i-' +
    name +
    '" x="' +
    x +
    '" y="' +
    y +
    '" width="' +
    w +
    '" height="' +
    w +
    '" fill="none" stroke="' +
    stroke +
    '" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>';
  const txt = (x, y, t, c = "") => '<text x="' + x + '" y="' + y + '" class="' + c + '">' + t + "</text>";
  const pad = (x, y, w, h, r = 12, fill = "var(--tile)") =>
    '<rect x="' +
    x +
    '" y="' +
    y +
    '" width="' +
    w +
    '" height="' +
    h +
    '" rx="' +
    r +
    '" fill="' +
    fill +
    '" stroke="var(--ink)" stroke-opacity=".26"/>';
  const pinholes = [
    [24, 24],
    [376, 24],
    [24, 186],
    [376, 186],
  ];
  // 四个 SVG 共用 400 × 210 的层板坐标系，按 L4 到 L1 排列。
  const diagrams = [
    '<defs><linearGradient id="lens"><stop stop-color="#159481"/><stop offset=".31" stop-color="#9ff4e6"/><stop offset=".58" stop-color="#30c4ad"/><stop offset="1" stop-color="#3369bb"/></linearGradient></defs>' +
      '<g transform="translate(104 103)"><circle r="79" class="fine" stroke-dasharray="2 4"/><circle r="70" fill="url(#ringglaze)" stroke="url(#lens)" stroke-width="5"/><circle r="61" fill="none" stroke="url(#lens)" stroke-width="12" opacity=".26"/><path fill="url(#lens)" d="M-68 0A68 68 0 0 1 68 0A68 50 0 0 0-68 0M-68 0A68 68 0 0 0 68 0A68 50 0 0 1-68 0"/><circle r="51" fill="none" stroke="url(#lens)" stroke-width="3" stroke-dasharray="80 5 39 6"/>' +
      glyph("power", -25, -25, 50) +
      "</g>" +
      txt(206, 49, "↓ 8.26", "technical") +
      txt(294, 49, "↑ 1.42", "technical") +
      '<g transform="translate(202 62) scale(.74 1.22)"><path class="fine" d="M0 0H220M0 27H220M0 54H220" stroke-dasharray="4 4"/>' +
      $(".rates svg").innerHTML +
      "</g>" +
      pad(200, 139, 165, 38, 19) +
      pad(204, 143, 55, 30, 15, "#86dec964") +
      glyph("power", 221, 147, 22) +
      glyph("globe", 274, 147, 22) +
      glyph("user", 328, 147, 22),
    repeat(4, (i) => {
      const x = 36 + (i % 2) * 169,
        y = 28 + Math.floor(i / 2) * 82;
      return (
        pad(x, y, 159, 74) +
        glyph(["bolt", "network", "video", "home"][i], x + 11, y + 10, 22) +
        txt(x + 40, y + 27, ["自动选择", "节点选择", "影音服务", "静态住宅"][i]) +
        '<circle cx="' +
        (x + 20) +
        '" cy="' +
        (y + 51) +
        '" r="5" fill="' +
        ["#0ca385", "#3689f4", "#e06e49", "#0ca385"][i] +
        '"/>' +
        txt(x + 32, y + 56, ["节点 A · 68 ms", "节点 B · 104 ms", "节点 C · 312 ms", "前置中转 · 节点 D"][i])
      );
    }),
    repeat(3, (i) => {
      const h = 47 + 58 * i;
      return (
        '<path d="M86 ' +
        h +
        "C121 " +
        h +
        " 111 105 146 105M263 105C303 105 287 " +
        h +
        " 326 " +
        h +
        '" fill="none" stroke="var(--ink)" stroke-width="2"/>' +
        pad(33, h - 20, 58, 40) +
        glyph(["cloud", "box", "network"][i], 50, h - 12, 24) +
        pad(314, h - 20, 52, 40) +
        glyph(["android", "windows", "apple"][i], 328, h - 12, 24)
      );
    }) +
      pad(138, 46, 130, 118, 18) +
      txt(151, 76, "override.yaml", "technical") +
      repeat(
        4,
        (i) =>
          '<path d="M154 ' +
          (92 + i * 14) +
          'h96" class="fine"/><path d="M154 ' +
          (92 + i * 14) +
          "h" +
          [63, 37, 80, 49][i] +
          '" stroke="var(--ink)" stroke-width="5" stroke-linecap="round"/>',
      ) +
      glyph("filter", 225, 108, 27),
    txt(40, 55, "MIHOMO", "technical") +
      txt(121, 55, "68 ms", "technical") +
      repeat(30, (i) => {
        const h = 19 + Math.round((53 * (1 + 0.58 * Math.sin(i * 1.3) + 0.4 * Math.sin(i * 0.59))) / 2);
        return (
          '<rect x="' +
          (40 + i * 5) +
          '" y="' +
          (136 - h) +
          '" width="3.4" height="' +
          h +
          '" rx="1.7" fill="' +
          (i === 18 ? "#ffb190" : i % 4 ? "#77e5c5" : "#99caff") +
          '"/>'
        );
      }) +
      '<path class="fine" d="M40 145H190M40 104H190M205 38V171"/>' +
      glyph("shield", 222, 42, 55, "#81f1cb") +
      glyph("shield", 298, 42, 55, "#88c6ff") +
      txt(236, 119, "DNS") +
      txt(308, 119, "IPv6") +
      pad(222, 136, 133, 39, 17) +
      glyph("route", 234, 144, 22) +
      txt(262, 162, "严格路由") +
      txt(40, 171, "30 SAMPLES", "technical"),
  ];
  diagrams.forEach((svg, i) => {
    const [label, en, short, color] = layers[i],
      id = "L" + (4 - i),
      thick = i === 3 ? 19 : 11;
    const attrs =
      ' data-layer="' +
      id +
      '" aria-label="' +
      id +
      " " +
      label +
      '" aria-pressed="false" style="--ink:' +
      color +
      ";--thick:" +
      thick +
      'px"';
    const slices = repeat(
      thick,
      (j) =>
        '<div class="slice ' +
        (j === 2 || j === thick - 2 ? "specular" : "") +
        '" style="transform:translateZ(-' +
        (j + 1) +
        'px)"></div>',
    );
    const holes = pinholes
      .map(
        ([x, y]) =>
          '<g transform="translate(' +
          x +
          " " +
          y +
          ')"><circle r="7" fill="none" stroke="var(--ink)" stroke-opacity=".47"/><circle r="4" fill="var(--ink)"/><circle r="2" fill="#d5fffb"/></g>',
      )
      .join("");
    make(
      "#model",
      '<div class="mount"><div class="plate ' +
        (i === 3 ? "base" : "") +
        '" role="button" tabindex="0"' +
        attrs +
        '><div class="belly"></div>' +
        slices +
        '<div class="wall front"></div><div class="wall side"></div><div class="face"><svg viewBox="0 0 400 210" aria-hidden="true"><rect x="10" y="10" width="380" height="190" rx="25" class="fine"/>' +
        holes +
        svg +
        "</svg></div></div></div>",
    );
    make("#leaders", '<div style="--ink:' + color + '">' + id + "<i></i></div>");
    make(
      "#layerKeys",
      '<button class="key"' +
        attrs +
        '><span class="mono">' +
        id +
        '</span><b data-short="' +
        short +
        '">' +
        label +
        "</b><small>" +
        en +
        "</small>" +
        icon("next") +
        "</button>",
    );
  });
  pinholes.forEach(([x, y], i) =>
    make("#model", '<i class="rod" style="left:' + (x - 1) + "px;top:" + y + "px;--lag:" + -i * 0.73 + 's"></i>'),
  );
  const mounts = all(".mount"),
    plates = all(".plate"),
    rods = all(".rod"),
    keys = all(".key"),
    labels = all("#leaders div");
  let spread = -1,
    manual = null,
    chosen = -1,
    hover = -1,
    shown = -2,
    scale = 1,
    ax = 0,
    az = 0,
    dx = 0,
    dz = 0,
    tilting = 0,
    dragging = false;
  function sizeStack() {
    scale = Math.min(0.967, (platform.clientWidth - 5) / 550, (platform.clientHeight - 9) / 530);
    if (platform.clientWidth < 410) scale = Math.min(scale, 0.65, (platform.clientWidth - 8) / 540);
    tiltModel();
    spread = -1;
    if (manual !== null) setSpread(manual, true);
  }
  function tiltModel() {
    model.style.transform =
      "scale3d(" + scale + "," + scale + "," + scale + ") rotateX(" + (65 + ax) + "deg) rotateZ(" + (-26 + az) + "deg)";
  }
  let tiltTime = 0;
  function tiltFrame(now) {
    const damping = 1 - Math.exp(-Math.min(85, now - tiltTime) / 105);
    tiltTime = now;
    ax += (dx - ax) * damping;
    az += (dz - az) * damping;
    if (Math.abs(dx - ax) + Math.abs(dz - az) < 0.025) {
      ax = dx;
      az = dz;
      tilting = 0;
    } else tilting = requestAnimationFrame(tiltFrame);
    tiltModel();
  }
  function tilt(x, z) {
    dx = x;
    dz = z;
    if (!tilting) {
      tiltTime = performance.now();
      tilting = requestAnimationFrame(tiltFrame);
    }
  }
  platform.onpointermove = (e) => {
    if (reduced || e.pointerType !== "mouse" || !matchMedia("(hover:hover) and (pointer:fine)").matches) return;
    const b = platform.getBoundingClientRect();
    tilt(8 * ((e.clientY - b.top) / b.height - 0.5), 10 * (e.clientX / b.width - 0.5));
  };
  platform.onpointerleave = () => {
    if (!reduced) tilt(0, 0);
  };
  function detail(i) {
    if (i === shown) return;
    shown = i;
    const [name, , , , description, metric, action, target] = layers[i < 0 ? 4 : i];
    put($("#partName"), i < 0 ? name : "L" + (4 - i) + " · " + name);
    put($("#partText"), description);
    put($("#metric"), metric);
    put($("#drill span"), action);
    $("#drill").onclick = () => go(target);
    $("#exploded").dataset.focus = i < 0 ? "all" : "L" + (4 - i);
    plates.forEach((el, j) => {
      el.classList.toggle("focused", i === j);
      el.classList.toggle("dim", i !== -1 && i !== j);
      el.classList.toggle("above", j < i);
      el.classList.toggle("below", j > i);
      [el, keys[j]].forEach((t) => t.setAttribute("aria-pressed", i === j));
    });
  }
  function setSpread(v, instant) {
    if (spread === v) return;
    spread = v;
    model.classList.toggle("instant", instant);
    const gap = 12 + 112 * v,
      pct = Math.round(100 * v);
    range.value = pct;
    put($("#percent"), pct + "%");
    $("#fold").setAttribute("aria-pressed", pct === 0);
    $("#unfold").setAttribute("aria-pressed", pct === 100);
    mounts.forEach((el, i) => {
      const z = (1.5 - i) * gap;
      el.style.transform = "translateZ(" + z + "px)";
      labels[i].style.transitionDuration = instant ? "0s" : "";
      labels[i].style.transform = "translateY(calc(-50% + " + (-z * 0.906 + 36) * scale + "px))";
      alpha(labels[i], seg(v, 0.2, 0.68));
    });
    rods.forEach(
      (el) => (el.style.transform = "translateZ(" + gap * 1.5 + "px) rotateZ(26deg) rotateX(-90deg) scaleY(" + gap * 0.03 + ")"),
    );
    shadow.style.transitionDuration = instant ? "0s" : "";
    shadow.style.transform =
      "translateY(" + (gap * 1.36 + 47) * scale + "px) scale(" + scale * (0.94 + v * 0.33) + ") rotate(-10deg)";
  }
  function drawStack(y) {
    const level = reduced ? 1 : seg(y, 1870, 2390);
    const scan = reduced || y < 2390 || y >= 3090 ? -1 : Math.floor((y - 2390) / 175);
    if (manual === null) setSpread(level, true);
    detail(hover >= 0 ? hover : chosen >= 0 ? chosen : manual === null ? scan : -1);
  }
  function resetStack() {
    manual = null;
    hover = chosen = -1;
    dragging = false;
    if (tilting) cancelAnimationFrame(tilting);
    tilting = dx = dz = ax = az = 0;
    tiltModel();
  }
  function resumeStack() {
    if (manual !== null) {
      const target =
        spread === 1 ? Math.min(3580, Math.max(3190, pos)) : 1870 + 520 * (0.5 - Math.sin(Math.asin(1 - 2 * spread) / 3));
      seek(target);
      clock = timeAt(target);
    }
    resetStack();
  }
  function adjust(v, snap = false) {
    takeOver();
    manual = v;
    hover = chosen = -1;
    setSpread(v, snap);
    detail(-1);
  }
  $("#fold").onclick = () => adjust(0);
  $("#unfold").onclick = $("#overview").onclick = () => adjust(1);
  range.onpointerdown = () => {
    takeOver();
    dragging = true;
    manual = spread;
    chosen = hover = -1;
    detail(-1);
  };
  range.oninput = () => adjust(+range.value / 100, true);
  range.onchange =
    range.onpointercancel =
    range.onpointerup =
      () => {
        dragging = false;
      };
  function inspect(i) {
    takeOver();
    if (manual === null) manual = spread;
    hover = -1;
    chosen = i;
    if (spread < 1) {
      manual = 1;
      setSpread(1, false);
    }
    detail(chosen);
  }
  [plates, keys].forEach((group) =>
    group.forEach((b, i) => {
      b.onclick = () => inspect(i);
      b.onpointermove = (e) => {
        if (e.pointerType !== "mouse" || dragging || e.buttons || hover === i || !(e.movementX || e.movementY)) return;
        if (mode === "playing" || chosen >= 0) return;
        hover = i;
        detail(i);
      };
      b.onpointerleave = () => {
        if (hover === i) {
          hover = -1;
          drawStack(pos);
        }
      };
      if (group === plates)
        b.onkeydown = (e) => {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            e.stopPropagation();
            inspect(i);
          }
        };
    }),
  );
  function releaseStack() {
    if (active !== 1 || dragging) return;
    hover = -1;
    if (manual !== null) resumeStack();
  }
  // 前五幕在两条导航之间居中，最后一幕按下载列表和更新说明的实际高度延长滚动距离。
  function measure() {
    sizeStack();
    w = view.clientWidth;
    mobile = matchMedia("(max-width:740px)").matches;
    narrow = w <= 900;
    const composition = $(".composition");
    height = composition.offsetHeight;
    for (const screen of screens.slice(0, 5)) {
      const content = screen.firstElementChild;
      const fit = Math.min(1, screen.clientHeight / content.offsetHeight);
      content.style.scale = fit;
    }

    const W = Math.min(w, 1430),
      cx = w / 2;
    const coords = mobile
      ? [
          [0.24, 0.075, -6],
          [0.7, 0.12, 5],
          [0.17, 0.665, -6],
          [0.8, 0.67, 7],
          [0.23, 0.778, 6],
          [0.76, 0.785, -5],
        ]
      : narrow
        ? [
            [0.214, 0.11, -7],
            [0.13, 0.345, 5],
            [0.206, 0.76, -6],
            [0.788, 0.12, 6],
            [0.86, 0.35, -5],
            [0.775, 0.78, 6],
          ]
        : [
            [0.216, 0.16, -7],
            [0.137, 0.45, 5],
            [0.225, 0.76, -7],
            [0.783, 0.15, 7],
            [0.846, 0.45, -5],
            [0.768, 0.76, 6],
          ];
    tracks.innerHTML = "";
    paths = coords.map(([u, y, angle], i) => {
      const half = cards[i].offsetWidth / 2 + (mobile ? 11 : 18);
      const x = Math.max(half, Math.min(w - half, cx + (u - 0.5) * W)),
        sg = x < cx ? -1 : 1;
      y *= height;
      const color = "var(--phs-" + tone[i] + ")";
      make(
        "#tracks",
        '<path fill="none" stroke="' +
          color +
          '" stroke-opacity=".28" stroke-width="1.1"/><path fill="none" stroke="' +
          color +
          '" stroke-width="2" pathLength="100" stroke-linecap="round" stroke-dasharray="5 102"/><circle r="2.2" fill="' +
          color +
          '"/>',
      );
      return {
        x,
        y,
        angle,
        sg,
        line: tracks.children[3 * i],
        ray: tracks.children[3 * i + 1],
        dot: tracks.children[3 * i + 2],
        cw: cards[i].offsetWidth,
        ch: cards[i].offsetHeight,
      };
    });
    core.style.width = narrow && !mobile ? "42%" : "";
    coreH = core.offsetHeight;
    max = 8600 + Math.max(0, rest.offsetHeight - screens[5].clientHeight);
    film.style.setProperty("--distance", max + "px");
    rebuildTimeline();
    if (mode === "playing" || mode === "ended") seek(atTime(clock));
    else pos = Math.min(window.scrollY, max);
    render(pos);
    updateTour();
  }
  function drawHero(p) {
    const small = reduced,
      collapse = small ? +(p > 0.22) : seg(p, 0.08, 0.34),
      join = small ? +(p > 0.4) : seg(p, 0.1, 0.58),
      split = small ? +(p > 0.65) : seg(p, 0.58, 0.77),
      reveal = small ? +(p > 0.22) : seg(p, 0.15, 0.48);
    move(hero, 0, -115 * collapse, 1 - 0.21 * collapse);
    alpha(hero, 1 - collapse);
    hero.inert = collapse > 0.75;
    alpha(hint, 1 - seg(p, 0.02, 0.13));
    hint.inert = p > 0.12;
    const tx = w / 2,
      ty = height * (0.902 * (1 - join) + 0.5 * join);
    tracks.style.maskImage =
      mobile && p < 0.33 ? "linear-gradient(#000 17%,rgba(0,0,0," + (0.06 + 0.94 * collapse) + ") 27% 54%,#000 68%)" : "none";
    paths.forEach(({ x, y, angle, sg, line, ray, dot, cw, ch }, i) => {
      const t = small ? join : seg(p, 0.08 + i * 0.014, 0.495 + i * 0.017),
        k = 1 - t;
      const ax = x - sg * (mobile ? 18 : 28),
        ay = y + (ty - y) * 0.63,
        bx = tx + sg * Math.min(195, w * 0.18),
        by = ty - (ty - y) * 0.04;
      const d = "M" + x + " " + y + " C" + ax + " " + ay + " " + bx + " " + by + " " + tx + " " + ty;
      line.setAttribute("d", d);
      ray.setAttribute("d", d);
      ray.style.strokeDashoffset = -(18 + i * 9 + join * 58) % 105;
      const cubic = (a, b, c, d, u) => a * (1 - u) ** 3 + 3 * b * (1 - u) ** 2 * u + 3 * c * (1 - u) * u * u + d * u ** 3;
      const q = 0.22 + i * 0.087;
      dot.setAttribute("cx", cubic(x, ax, bx, tx, q));
      dot.setAttribute("cy", cubic(y, ay, by, ty, q));
      move(cards[i], cubic(x, ax, bx, tx, t) - cw / 2, cubic(y, ay, by, ty, t) - ch / 2, 1 - 0.63 * t, angle * k);
      alpha(cards[i], 1 - seg(t, 0.65, 0.98));
    });
    alpha(tracks, 1 - seg(p, 0.38, 0.58));
    const offset = mobile ? 0 : Math.min(w * 0.225, 252),
      centerY = ty - (mobile ? height * 0.24 : 0) * split + coreH * 0.18 * (1 - reveal);
    core.style.transform =
      "translate3d(calc(-50% - " + offset * split + "px)," + (centerY - coreH / 2) + "px,0) scale(" + (0.6 + 0.4 * reveal) + ")";
    alpha(core, 1);
    core.inert = reveal < 0.65;
    core.style.clipPath = reveal === 1 ? "none" : "inset(0 0 " + 61 * (1 - reveal) + "% 0 round 28px)";
    core.querySelector(".count").style.opacity = reveal;
    core.querySelector(".copy").style.opacity = reveal;
    put(count, Math.round(8 + 56 * part(p, 0.14, 0.58)));
    const ok = p >= 0.575;
    core.classList.toggle("ready", ok);
    put(sync, ok ? "自动同步已就绪" : "正在汇聚");
    alpha(feature, split);
    move(feature, small ? 0 : Math.min(38, w * 0.032) * (1 - split), 0);
    badges.forEach((el, i) => {
      const v = small ? split : seg(p, 0.615 + i * 0.027, 0.716 + i * 0.027);
      alpha(el, v);
      move(el, Math.min(26, w * 0.023) * (1 - v), 9 * (1 - v));
    });
  }
  function judge() {
    const lines = edit.value.trim().split(/\n/);
    let test = null;
    for (const line of lines) {
      const m = line.match(/^\s*-?\s*(DOMAIN(?:-SUFFIX)?)\s*,\s*([^,\s]+)\s*,\s*([^,\r\n]+?)\s*$/i);
      if (
        m &&
        (edited || edit.value === rule) &&
        (domain === m[2] || (m[1].toUpperCase() === "DOMAIN-SUFFIX" && domain.endsWith("." + m[2])))
      ) {
        test = m;
        break;
      }
    }
    const key = test ? test[0] : "DIRECT";
    if (key === lastMatch) return;
    put(match.querySelector("code"), test ? test[1] + "," + test[2] : "RULE-SET,cn");
    put(match.querySelector("span"), test ? test[3] : "DIRECT");
    match.classList.toggle("hit", !!test);
    if (lastMatch && !reduced && active === 2)
      match.animate(
        [
          { transform: "perspective(540px) rotateX(-30deg) scale(.94)", opacity: 0.5 },
          { transform: "perspective(540px) rotateX(5deg) scale(1.025)", boxShadow: "0 0 26px #85c6ff45", offset: 0.68 },
          { transform: "none" },
        ],
        { duration: 400, easing: "ease-out" },
      );
    lastMatch = key;
  }
  function drawRules(p, time) {
    const title = reduced ? 1 : seg(p, 0, 0.145),
      open = reduced ? 1 : seg(p, 0.02, 0.18);
    alpha(ruleTitle, 0.3 + 0.7 * title);
    move(editor, 0, 0, 0.93 + 0.07 * open);
    alpha(editor, 0.25 + 0.75 * open);
    if (!edited) {
      const value = rule.slice(0, reduced ? (p < 0.46 ? 0 : rule.length) : Math.floor(rule.length * part(p, 0.18, 0.62)));
      if (edit.value !== value) edit.value = value;
    }
    judge();
    const v = replay === null ? part(p, 0.62, 0.888) : clamp((time - replay) / 1250);
    pulses.forEach((el, i) => {
      const t = part(v, i * 0.19, 0.6 + i * 0.19);
      el.style.strokeDashoffset = 17 - 117 * t;
      alpha(el, t === 0 || t === 1 || reduced ? 0 : 1);
      const done = t >= 0.99;
      devices[i].classList.toggle("done", done);
      put(devices[i].querySelector("small"), done ? "已更新 · 14 条规则" : t > 0 ? "同步中…" : "等待同步");
    });
  }
  function drawStats(p) {
    kpi.forEach((el, i) => put(el, Math.round([64, 61, 3, 132][i] * (reduced ? 1 : seg(p, 0.02 + i * 0.03, 0.4 + i * 0.025)))));
    const v = reduced ? 1 : seg(p, 0.26, 0.6);
    alpha(mail, v);
    move(mail, Math.min(85, w * 0.057) * (1 - v), 12 * (1 - v), 0.97 + 0.03 * v, 2.3 * v);
    barEls.forEach((el, i) => {
      const v = reduced ? 1 : seg(p, 0.15 + barData[i] * 0.52, 0.3 + barData[i] * 0.52);
      el.style.transform = "scaleY(" + v + ")";
    });
  }
  function drawPhone(p) {
    const rate = part(p, 0, 0.28);
    if (!reduced) {
      const graphs = all(".rates path");
      graphs.forEach((el, i) => (el.style.transform = "translateX(" + -rate * (12 + i * 4) + "px) scaleX(1.08)"));
      const speeds = all(".rates b");
      put(speeds[0], (7.8 + 0.61 * Math.sin(rate * 8)).toFixed(2) + " MB/s");
      put(speeds[1], (1.35 + 0.24 * Math.cos(rate * 9)).toFixed(2) + " MB/s");
    }
    const page = p < 0.34 ? 0 : p < 0.67 ? 1 : 2,
      slide = reduced ? page : seg(p, 0.285, 0.395) + seg(p, 0.615, 0.725);
    phonePages.forEach((el, i) => {
      const d = i - slide;
      el.inert = i !== page;
      alpha(el, 1 - seg(Math.abs(d), 0.12, 0.89));
      move(el, 58 * d, 10 * Math.abs(d), 1 - 0.042 * Math.abs(d));
    });
    slider.style.transform = "translate3d(" + slide * 100 + "%,0,0)";
    pageBtns.forEach((el) => {
      const on = +el.dataset.page === page;
      el.classList.toggle("on", on);
      el.setAttribute("aria-pressed", on);
    });
    ring.style.transform = "rotate(" + (reduced ? 0 : part(p, 0, 0.28) * 245) + "deg)";
    alpha(ring, 0.47 + 0.53 * seg(p, 0, 0.16));
    power.classList.toggle("green", p > 0.065);
    put(power.querySelector("strong"), p > 0.065 ? "已保护" : "正在连接");
    $(".phone").dataset.page = page + 1;
  }

  const tour = $("#tour"),
    toggle = $("#toggle"),
    prev = $("#prev"),
    next = $("#next"),
    segments = all(".segments button"),
    fills = all(".segments i");
  const cuts = [0, 5800, 13800, 20100, 24400, 31300, 38000],
    entry = [0, 6650, 14700, 21000, 25200, 32400];
  let mode = "idle",
    clock = 0,
    origin = 0,
    track = [],
    jump = null,
    expected = 0,
    fade = [],
    lastPaint = -1;
  // 每对数值表示播放时间（毫秒）和对应的文档滚动位置（像素）。
  function rebuildTimeline() {
    track = [
      [0, 0],
      [1900, 560],
      [2020, 700],
      [2910, 700],
      [3040, 840],
      [4480, 1120],
      [4600, 1370],
      [5680, 1370],
      [5800, 1600],
      [6650, 1800],
      [7000, 1870],
      [8450, 2390],
      [11750, 3090],
      [12000, 3190],
      [13550, 3580],
      [13800, 3700],
      [14700, 3900],
      [16600, 4260],
      [16700, 4360],
      [17500, 4360],
      [17600, 4460],
      [18900, 4690],
      [19000, 4970],
      [19980, 4970],
      [20100, 5200],
      [21000, 5400],
      [22800, 6000],
      [22920, 6260],
      [24280, 6260],
      [24400, 6500],
      [25200, 6700],
      [25320, 6830],
      [26500, 6830],
      [26620, 6960],
      [27400, 7150],
      [27520, 7340],
      [28700, 7340],
      [28820, 7530],
      [29600, 7730],
      [29720, 8040],
      [31180, 8040],
      [31300, 8400],
      [32400, 8600],
      [34000, 8600],
      [35800, max],
      [38000, max],
    ];
  }
  function atTime(t) {
    for (let i = 1; i < track.length; i++) {
      const [end, b] = track[i],
        [start, a] = track[i - 1];
      if (t <= end) {
        const u = part(t, start, end);
        return a + (b - a) * (start === 34000 ? ease(u) : u);
      }
    }
    return max;
  }
  function timeAt(y) {
    for (let i = 1; i < track.length; i++) {
      const [end, b] = track[i],
        [start, a] = track[i - 1];
      if (y <= b && a !== b) {
        let u = part(y, a, b);
        if (start === 34000) u = 0.5 - Math.sin(Math.asin(1 - 2 * u) / 3);
        return start + (end - start) * u;
      }
    }
    return cuts[6];
  }
  // 滚动区间内保留停顿，方便查看合拢的模型和切换后的客户端页面。
  function progress(y, i) {
    switch (i) {
      case 0:
        return 0.58 * part(y, 0, 560) + 0.28 * part(y, 840, 1120);
      case 1:
        return part(y, 1600, 3700);
      case 2:
        return 0.18 * part(y, 3700, 3900) + 0.44 * part(y, 3900, 4260) + 0.28 * part(y, 4460, 4690);
      case 3:
        return 0.82 * part(y, 5400, 6000);
      case 4:
        return 0.285 * part(y, 6500, 6700) + 0.11 * part(y, 6960, 7150) + 0.22 * part(y, 7150, 7530) + 0.11 * part(y, 7530, 7730);
      default:
        return part(y, 8400, 8600);
    }
  }
  function render(y, time = performance.now()) {
    let idx = 0;
    for (let i = 1; i < 6; i++) if (y >= starts[i] + 100) idx = i;
    if (active !== idx) {
      if (active === 1) resetStack();
      active = idx;
      goBtns.forEach((el) => {
        const on = +el.dataset.go === idx;
        el.classList.toggle("on", on);
        if (on) el.setAttribute("aria-current", "step");
        else el.removeAttribute("aria-current");
      });
      $(".compact select").value = idx;
      put($("#now"), num(idx + 1));
      tip.style.visibility = "hidden";
    }
    dots.style.transform = "scaleY(" + clamp(y / 8600) + ")";
    const bgFade = seg(y, 110, 560) - seg(y, 6500, 6700) + seg(y, 8400, 8600);
    move(tide, 0, reduced ? 0 : bgFade * 42);
    alpha(tide, (stage.classList.contains("dark") ? 1 : 0.68) * (1 - 0.68 * bgFade));
    scenes.forEach((scene, i) => {
      const enter = i ? seg(y, starts[i], starts[i] + 200) : 1,
        exit = i === 5 ? 0 : seg(y, starts[i + 1], starts[i + 1] + 200),
        a = reduced ? +(i === idx) : enter * (1 - exit);
      scene.inert = i !== idx;
      scene.classList.toggle("live", i === idx);
      if (!a) {
        scene.style.visibility = "hidden";
        alpha(scene, 0);
        return;
      }
      scene.style.visibility = "visible";
      alpha(scene, a);
      const p = progress(y, i);
      scene.dataset.progress = p.toFixed(4);
      const scroll = i === 5 ? Math.max(0, y - 8600) : 0;
      if (i === 5) scene.classList.toggle("scrolled", scroll > 4);
      move(screens[i], 0, -scroll, 1 - (reduced ? 0 : 0.038 * exit));
      if (i === 0) drawHero(p);
      else if (i === 1) drawStack(y);
      else if (i === 2) drawRules(p, time);
      else if (i === 3) drawStats(p);
      else if (i === 4) drawPhone(p);
    });
  }
  function setMode(value) {
    mode = value;
    tour.dataset.state = mode;
    tour.inert = mode === "idle";
    const playing = mode === "playing",
      ended = mode === "ended";
    const action = playing ? "暂停" : ended ? "重播" : "继续";
    toggle.querySelector("use").setAttribute("href", "#i-" + (playing ? "pause" : ended ? "redo" : "play"));
    put(toggle.querySelector("span"), action);
    toggle.title = action + "演示";
    updateTour();
  }
  function updateTour() {
    if (mode === "idle") return;
    const ended = mode === "ended";
    put($("#tourIndex"), num(active + 1) + " / 06");
    put($("#tourName"), ended ? "演示结束" : names[active]);
    prev.disabled = active === 0;
    next.disabled = active === 5;
    fills.forEach((bar, i) => {
      const scale = part(clock, cuts[i], cuts[i + 1]);
      bar.style.transform = "scaleX(" + scale + ")";
      if (i === active) segments[i].setAttribute("aria-current", "step");
      else segments[i].removeAttribute("aria-current");
    });
  }
  function seek(y) {
    pos = Math.min(max, Math.max(0, y));
    window.scrollTo(0, pos);
    expected = window.scrollY;
  }
  function cancelFade() {
    fade.forEach((a) => a.cancel());
    fade = [];
  }
  function cutTo(y) {
    cancelFade();
    const before = active;
    seek(y);
    render(pos);
    updateTour();
    if (reduced || before === active) return;
    fade = [
      scenes[before].animate(
        [
          { visibility: "visible", opacity: 1 },
          { visibility: "visible", opacity: 0 },
        ],
        { duration: 210, easing: "ease-out" },
      ),
      scenes[active].animate([{ opacity: 0 }, { opacity: 1 }], { duration: 355, easing: "cubic-bezier(.23,1,.32,1)" }),
    ];
  }
  function takeOver() {
    jump = null;
    cancelFade();
    if (mode === "playing" || mode === "ended") setMode("paused");
  }
  function go(y) {
    if (y === land[1]) resetStack();
    takeOver();
    replay = null;
    if (mode === "paused") clock = timeAt(y);
    const dest = starts.findLastIndex((s) => y >= s);
    if (dest !== active || reduced || Math.abs(y - pos) < 2 || dest === 1) {
      cutTo(y);
      return;
    }
    jump = { from: pos, to: y, time: performance.now(), duration: Math.min(580, 240 + Math.abs(y - pos) * 0.3) };
    schedule();
  }
  function play() {
    jump = null;
    replay = null;
    edited = false;
    domain = "video.example.com";
    all(".chips button").forEach((el) => el.classList.toggle("on", el.textContent === domain));
    clock = 0;
    cutTo(0);
    resume();
    toggle.focus({ preventScroll: true });
  }
  function resume() {
    if (active === 1) resumeStack();
    if (window.scrollY !== expected) {
      seek(window.scrollY);
      clock = timeAt(pos);
    }
    jump = null;
    origin = performance.now() - clock;
    setMode("playing");
    schedule();
  }
  function chapter(i) {
    if (i < 0 || i > 5) return;
    resetStack();
    jump = null;
    replay = null;
    clock = mode === "playing" ? entry[i] : timeAt(land[i]);
    if (mode === "ended") setMode("paused");
    cutTo(mode === "playing" ? atTime(clock) : land[i]);
    origin = performance.now() - clock;
    schedule();
  }
  function frame(now) {
    raf = 0;
    const dt = Math.min(64, now - last || 16);
    last = now;
    if (mode === "playing") {
      clock = Math.min(cuts[6], Math.max(clock, now - origin));
      const y = atTime(clock);
      if (pos !== y) seek(y);
      if (clock >= cuts[6]) setMode("ended");
    } else if (jump) {
      const fraction = part(now, jump.time, jump.time + jump.duration);
      seek(jump.from + (jump.to - jump.from) * ease(fraction));
      if (fraction === 1) jump = null;
      if (mode === "paused") clock = timeAt(pos);
    } else if (window.scrollY !== expected || Math.abs(window.scrollY - pos) > 0.99) {
      const delta = window.scrollY - pos;
      pos += delta * (reduced ? 1 : 1 - Math.exp(-dt / 65));
      if (Math.abs(window.scrollY - pos) < 0.24) {
        pos = window.scrollY;
        expected = pos;
      }
      if (mode === "paused") clock = timeAt(pos);
    }
    const syncing = replay !== null && active === 2 && now - replay < 1400;
    if (lastPaint !== pos || syncing || mode !== "playing") {
      render(pos, now);
      lastPaint = pos;
    }
    updateTour();
    if (mode === "playing" || jump || window.scrollY !== expected || syncing) schedule();
  }
  function schedule() {
    if (!raf) raf = requestAnimationFrame(frame);
  }

  function toast(msg) {
    const box = $("#toast");
    put(box, msg);
    box.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => box.classList.remove("show"), 2450);
  }
  window.addEventListener(
    "scroll",
    () => {
      if (window.scrollY === expected) return;
      takeOver();
      replay = null;
      tip.style.visibility = "hidden";
      schedule();
    },
    { passive: true },
  );
  function onGesture(e) {
    if (e.ctrlKey) return;
    takeOver();
    if (e.type === "touchmove" ? e.target !== range : e.deltaY) releaseStack();
  }
  window.addEventListener("wheel", onGesture, { passive: true });
  window.addEventListener("touchmove", onGesture, { passive: true });
  rest.addEventListener("focusin", (e) => {
    if (active !== 5 || !e.target.matches(":focus-visible")) return;
    const bounds = scenes[5].getBoundingClientRect();
    const item = e.target.getBoundingClientRect();
    const delta = Math.min(0, item.top - bounds.top - 6) || Math.max(0, item.bottom - bounds.bottom + 6);
    if (delta) {
      takeOver();
      cutTo(Math.max(land[5], pos + delta));
    }
  });
  window.addEventListener(
    "pointerdown",
    (e) => {
      if (!tour.contains(e.target) && e.target.closest("a,button,textarea,.editor")) takeOver();
    },
    { passive: true },
  );
  edit.addEventListener("focus", takeOver);
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) takeOver();
  });
  document.addEventListener("keydown", (e) => {
    if ($("dialog").open || e.target.matches("textarea,input,select") || e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.key === "Escape" && mode !== "idle") {
      e.preventDefault();
      $("#exit").click();
      return;
    }
    if (e.code === "Space" && mode !== "idle" && !e.target.closest("button,[role=button]")) {
      e.preventDefault();
      toggle.click();
      return;
    }
    if (["PageDown", "PageUp", "ArrowDown", "ArrowUp", "End", "Home", " "].includes(e.key)) {
      takeOver();
      releaseStack();
    }
  });
  $("#play").onclick = $("#replay").onclick = play;
  prev.onclick = () => chapter(active - 1);
  next.onclick = () => chapter(active + 1);
  segments.forEach((el, i) => (el.onclick = () => chapter(i)));
  toggle.onclick = () => {
    if (mode === "ended") play();
    else if (mode === "playing") takeOver();
    else resume();
  };
  $("#exit").onclick = () => {
    takeOver();
    setMode("idle");
    view.focus({ preventScroll: true });
  };
  const theme = $("#theme");
  function applyTheme(dark) {
    stage.classList.toggle("dark", dark);
    theme.setAttribute("aria-pressed", String(dark));
    theme.title = dark ? "切换浅色模式" : "切换深色模式";
  }
  try {
    applyTheme(localStorage.getItem("bh_theme") === "dark");
  } catch {
    applyTheme(false);
  }
  theme.onclick = () => {
    const dark = !stage.classList.contains("dark");
    stage.classList.add("switching");
    applyTheme(dark);
    render(pos);
    void stage.offsetWidth;
    stage.classList.remove("switching");
    try {
      localStorage.setItem("bh_theme", dark ? "dark" : "light");
    } catch {}
  };
  const anchors = all(".anchor");
  anchors.forEach((el, i) => (el.style.top = (i === 0 ? 0 : land[i]) + "px"));
  function navigate(i) {
    const id = anchors[i].id;
    history.replaceState(null, "", "#" + id);
    go(i === 0 ? 0 : land[i]);
  }
  all("[data-go]").forEach(
    (el) =>
      (el.onclick = (e) => {
        if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
        e.preventDefault();
        navigate(+el.dataset.go);
      }),
  );
  $(".compact select").onchange = (e) => navigate(+e.target.value);
  hint.onclick = () => go(+hint.dataset.scroll);
  pageBtns.forEach((el) => (el.onclick = () => go(pages[+el.dataset.page])));

  edit.oninput = () => {
    takeOver();
    edited = true;
    replay = performance.now();
    judge();
    schedule();
  };
  $(".chips").onclick = (e) => {
    if (e.target.tagName === "BUTTON") {
      domain = e.target.textContent;
      all(".chips button").forEach((el) => el.classList.toggle("on", el === e.target));
      judge();
    }
  };
  $("#reset").onclick = () => {
    edited = false;
    replay = null;
    $(".chips button").click();
    schedule();
  };
  $("#save").onclick = () => {
    if (!edited) {
      edit.value = rule;
      edited = true;
    }
    judge();
    replay = performance.now();
    schedule();
    toast("演示规则已保存，正在同步到 3 台设备");
  };
  $(".nodes").addEventListener("pointermove", (e) => {
    const el = e.target.closest("[data-info]");
    if (!el) {
      tip.style.visibility = "hidden";
      return;
    }
    put(tip, el.getAttribute("data-info"));
    tip.style.left = Math.max(95, Math.min(w - 95, e.clientX)) + "px";
    tip.style.top = e.clientY - 8 + "px";
    tip.style.visibility = "visible";
  });
  $(".nodes").onpointerleave = () => (tip.style.visibility = "hidden");
  all(".options button").forEach(
    (el, i) =>
      (el.onclick = () => {
        all(".options button").forEach((b) => b.classList.toggle("chosen", b === el));
        put($(".city b"), "节点 " + String.fromCharCode(65 + i));
        toast("已选择节点 " + String.fromCharCode(65 + i));
      }),
  );
  $("#speed").onclick = () => {
    all(".options small").forEach((el, i) => put(el, Math.round([68, 104, 312, 86][i] * (0.85 + Math.random() * 0.3)) + " ms"));
    toast("已刷新 4 个节点的示例延迟");
  };
  // ---------- 登录状态与注册入口 ----------
  fetch("/api/me", { credentials: "same-origin" })
    .then((r) => (r.ok ? r.json() : null))
    .then((me) => {
      if (!me) return;
      all("[data-login]").forEach((a) => {
        a.textContent = "进入控制台";
      });
      all(".auth [data-register]").forEach((a) => a.remove());
      $(".auth [data-login]").classList.add("btn", "primary", "sm");
    })
    .catch(() => {});

  const dlg = $("#register-dlg");
  all("[data-register]").forEach((a) =>
    a.addEventListener("click", (e) => {
      if (!dlg.showModal) return location.assign("/app#register");
      e.preventDefault();
      takeOver();
      dlg.showModal();
    }),
  );

  $(".lc-copy").addEventListener("click", () => toast("登录后在「我的订阅」里复制你自己的链接"));

  // ---------- 客户端下载：按 /api/client/version 的 manifest 填按钮 ----------
  const ARCH = {
    arm64: "ARM64",
    "arm64-v8a": "ARM64",
    armv7: "ARMv7",
    "armeabi-v7a": "ARMv7",
    x86_64: "x86_64",
    x64: "64 位",
    amd64: "64 位",
    universal: "通用版",
    apple: "Apple 芯片",
    intel: "Intel",
    setup: "安装版",
    portable: "便携版",
    zip: "压缩包",
  };
  const OS_PREFIX = { android: ["android"], windows: ["windows", "win"], macos: ["macos", "mac", "darwin"] };
  const OS_NAME = { android: "Android", windows: "Windows", macos: "macOS" };
  const PREFER = ["arm64", "arm64-v8a", "setup", "universal", "amd64", "x64", "x86_64", "portable", "zip"];
  const rank = (k) => {
    const i = PREFER.indexOf(k.slice(k.indexOf("-") + 1));
    return i < 0 ? PREFER.length : i;
  };
  fetch("/api/client/version", { credentials: "same-origin" })
    .then((r) => (r.ok ? r.json() : null))
    .then((v) => {
      if (!v || !v.version || !v.files) return;
      all("[data-version]").forEach((el) => {
        put(el, "v" + v.version);
        el.hidden = false;
      });
      $("#dl-version").textContent = `最新版本 v${v.version}`;
      if (v.notes) {
        const n = $("#dl-notes");
        n.textContent = `更新内容：${v.notes}`;
        n.hidden = false;
      }
      const keys = Object.keys(v.files).filter(
        (k) => typeof v.files[k] === "string" && /^(?:https?:\/\/|\/(?!\/))/i.test(v.files[k]),
      );
      all(".dl-card").forEach((card) => {
        const os = card.dataset.os;
        const mine = keys
          .filter((k) => OS_PREFIX[os].some((p) => k === p || k.startsWith(p + "-")))
          .sort((a, b) => rank(a) - rank(b));
        if (!mine.length) return;
        const multi = mine.length > 1;
        card.querySelector(".dl-actions").replaceChildren(
          ...mine.map((k, i) => {
            const a = document.createElement("a");
            const suffix = k.slice(k.indexOf("-") + 1);
            a.className = "btn" + (i === 0 ? " primary" : "");
            a.href = v.files[k];
            const label =
              (os === "macos" && { arm64: "Apple 芯片", amd64: "Intel", x64: "Intel", x86_64: "Intel" }[suffix]) ||
              ARCH[suffix] ||
              suffix;
            a.textContent = multi && k.includes("-") ? `下载 ${label}` : `下载 ${OS_NAME[os]} 版`;
            return a;
          }),
        );
      });
    })
    .catch(() => {});

  dlg.addEventListener("close", () => {
    if (location.hash === "#register") history.replaceState(null, "", location.pathname + location.search);
  });
  const cmd = $("#xattr-cmd");
  $("[data-copy=xattr]").onclick = async () => {
    try {
      await navigator.clipboard.writeText(cmd.textContent);
      toast("已复制 macOS 命令");
    } catch {
      cmd.hidden = false;
      const selection = window.getSelection();
      selection.selectAllChildren(cmd);
      toast("请选择并复制命令");
    }
  };
  function openHash() {
    const name = location.hash.slice(1);
    if (APP_ROUTES.includes(name)) {
      location.replace("/app#" + name);
      return;
    }
    if (dlg.open && name !== "register") dlg.close();
    const i = anchors.findIndex((el) => el.id === name);
    if (i >= 0) cutTo(i === 0 ? 0 : land[i]);
    if (name === "register" && dlg.showModal && !dlg.open) {
      takeOver();
      dlg.showModal();
    }
  }
  window.addEventListener("hashchange", () => {
    takeOver();
    openHash();
  });
  mq.addEventListener("change", () => {
    reduced = mq.matches;
    resetStack();
    schedule();
  });
  const observer = new ResizeObserver(measure);
  observer.observe(screens[0]);
  for (const screen of screens.slice(1, 5)) observer.observe(screen.firstElementChild);
  observer.observe(rest);
  document.fonts.ready.then(measure);
  measure();
  openHash();
})();
