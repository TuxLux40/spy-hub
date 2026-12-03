/* OPSAT UI layer: preferences (animations, audio), sound cues, big modals,
   web terminal + help (tldr/man), PWA service worker registration.
   Everything stays on the dashboard's own origin. */
(() => {
  "use strict";
  const O = window.OPSAT;
  const { el, api } = O;
  const KEY = "opsat-ui";
  const DEFAULTS = { scan: true, flicker: true, type: true, sound: false, volume: 0.25 };
  const prefs = (() => { try { return { ...DEFAULTS, ...JSON.parse(localStorage.getItem(KEY) || "{}") }; } catch { return { ...DEFAULTS }; } })();
  const reduced = () => window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

  function save() { try { localStorage.setItem(KEY, JSON.stringify(prefs)); } catch { /* private mode */ } apply(); }
  function apply() {
    const b = document.body;
    b.classList.toggle("fx-scan", !!prefs.scan);
    b.classList.toggle("fx-flicker", !!prefs.flicker && !reduced());
    b.classList.toggle("no-anim", reduced() || prefs.animations === false);
    b.classList.toggle("fx-type", !!prefs.type && !reduced());
  }

  // ---------- audio cues ----------
  // Events: nav, confirm, error, open, close. A file <event>.(ogg|mp3|wav) in
  // /opt/osint/sounds on the node replaces the synthetic placeholder.
  const EVENTS = { nav: [880, 0.04, "square"], confirm: [660, 0.07, "square", 990], error: [180, 0.18, "sawtooth"], open: [520, 0.05, "triangle", 780], close: [780, 0.05, "triangle", 520] };
  let files = {};
  let actx = null;
  const cache = {};
  async function loadSounds() {
    try { const r = await api("/ui"); files = r.sounds || {}; O.uiInfo = r; } catch { files = {}; }
  }
  function synth(ev) {
    const spec = EVENTS[ev]; if (!spec) return;
    actx = actx || new (window.AudioContext || window.webkitAudioContext)();
    const [f, dur, type, f2] = spec;
    const t = actx.currentTime;
    const o = actx.createOscillator(), g = actx.createGain();
    o.type = type; o.frequency.setValueAtTime(f, t);
    if (f2) o.frequency.setValueAtTime(f2, t + dur / 2);
    const v = Math.max(0, Math.min(1, prefs.volume)) * 0.25;
    g.gain.setValueAtTime(v, t); g.gain.exponentialRampToValueAtTime(0.0001, t + dur);
    o.connect(g).connect(actx.destination); o.start(t); o.stop(t + dur + 0.02);
  }
  function sfx(ev) {
    if (!prefs.sound || prefs.volume <= 0) return;
    try {
      const f = files[ev];
      if (f) {
        const a = (cache[f] = cache[f] || new Audio("/sounds/" + encodeURIComponent(f)));
        a.volume = Math.max(0, Math.min(1, prefs.volume)); a.currentTime = 0; a.play().catch(() => synth(ev));
      } else synth(ev);
    } catch { /* audio unavailable */ }
  }

  // ---------- section change: flicker + typewriter ----------
  function typewrite(node) {
    if (!node || node.dataset.typed) return;
    const full = node.textContent; if (!full || full.length > 120) return;
    node.dataset.typed = "1";
    node.setAttribute("aria-label", full);
    node.textContent = "";
    node.classList.add("typing");
    let i = 0;
    const step = () => {
      if (!node.isConnected) return;
      i = Math.min(full.length, i + 2);
      node.textContent = full.slice(0, i);
      if (i < full.length) setTimeout(step, 14); else node.classList.remove("typing");
    };
    step();
  }
  document.addEventListener("opsat:view", () => {
    sfx("nav");
    if (prefs.flicker && !reduced()) {
      const p = document.querySelector(".opsat-panel");
      if (p) { p.classList.remove("crt-flick"); void p.offsetWidth; p.classList.add("crt-flick"); }
    }
    if (prefs.type && !reduced()) {
      document.querySelectorAll("#pc .panel-lead, #pc .kv > h3, #pc .dossier-title").forEach((n, k) => { if (k < 8) typewrite(n); });
    }
  });
  // status line: typed once on first load only; later poll updates replace the text in place
  // (a replay every 15 s made the footer jump)
  const statusObs = new MutationObserver(() => {
    const s = document.getElementById("status-line");
    statusObs.disconnect();
    if (s && prefs.type && !reduced() && !s.dataset.typed) typewrite(s);
  });

  // ---------- big modal ----------
  function modal({ title, body, actions = [], wide = false, onClose = null, cls = "" }) {
    const dlg = el("dialog", { class: `lcd-dialog modal-big ${wide ? "wide" : ""} ${cls}` });
    const close = () => dlg.close();
    dlg.append(...[
      el("div", { class: "modal-head" }, el("h2", {}, title), el("button", { class: "btn btn-sm", type: "button", "aria-label": "Close", onclick: close }, "✕ CLOSE")),
      el("div", { class: "modal-body" }, body),
      actions.length ? el("div", { class: "dialog-actions" }, actions) : null].filter(Boolean));
    dlg.addEventListener("close", () => { sfx("close"); onClose?.(); dlg.remove(); });
    document.body.append(dlg);
    dlg.showModal();
    sfx("open");
    return { dlg, close };
  }

  // ---------- help (tldr / man) ----------
  async function helpBar(tool, target) {
    const sum = el("pre", { class: "out help-tldr" }, "loading tldr …");
    const manBtn = el("button", { class: "btn btn-sm", type: "button", onclick: () => openMan(tool) }, "MAN PAGE");
    const bar = el("div", { class: "help-bar" }, el("div", { class: "help-top" }, el("span", { class: "kind" }, "HELP · " + tool), manBtn), sum);
    target?.append(bar);
    try {
      const r = await api(`/help/${encodeURIComponent(tool)}/tldr`);
      sum.textContent = r.found ? r.text.replace(/^# .*\n/, "").replace(/\{\{(.*?)\}\}/g, "$1").trim() : r.hint;
    } catch (err) { sum.textContent = err.message; }
    return bar;
  }
  async function openMan(tool) {
    const pre = el("pre", { class: "out man-out" }, "loading …");
    modal({ title: `MAN · ${tool}`, body: pre, wide: true });
    try {
      const r = await api(`/help/${encodeURIComponent(tool)}/man`);
      pre.textContent = r.found ? `[${r.source}]\n\n${r.text}` : `No man page and no --help output for ${tool}.`;
    } catch (err) { pre.textContent = err.message; sfx("error"); }
  }
  function openHelp(tool) {
    const body = el("div", {});
    modal({ title: `HELP · ${tool}`, body, wide: true });
    helpBar(tool, body);
  }

  // ---------- web terminal (ttyd) ----------
  function openTerminal(tool) {
    const body = el("div", { class: "term-wrap" });
    // src is set after the dialog is laid out, so ttyd/xterm measures its real size
    const frame = el("iframe", { class: "term-frame", title: `Terminal ${tool || ""}`, referrerpolicy: "no-referrer" });
    const help = el("div", { class: "term-help" });
    body.append(help, frame);
    if (tool) helpBar(tool, help);
    else help.append(el("p", { class: "goal-meta" }, "Free shell as user osintterm (no root). Help: tldr <command>, man <command>."));
    modal({ title: `TERMINAL · ${tool || "SHELL"}`, body, wide: true, cls: "modal-term" });
    requestAnimationFrame(() => requestAnimationFrame(() => { frame.src = `/term/${tool ? "?arg=" + encodeURIComponent(tool) : ""}`; }));
    frame.addEventListener("load", () => setTimeout(() => frame.focus(), 100));
  }

  // ---------- settings panel (Einstellungen > OBERFLÄCHE) ----------
  function settingsPanel() {
    const chk = (k, label, note) => {
      const c = el("input", { type: "checkbox", checked: !!prefs[k], onchange: () => { prefs[k] = c.checked; save(); if (k === "sound" && c.checked) sfx("confirm"); } });
      return el("label", { class: "check" }, c, ` ${label}`, note ? el("span", { class: "goal-meta" }, `  ${note}`) : null);
    };
    const vol = el("input", { type: "range", min: 0, max: 1, step: 0.05, value: prefs.volume, "aria-label": "Volume",
      oninput: () => { prefs.volume = +vol.value; save(); }, onchange: () => sfx("nav") });
    const fileList = Object.keys(EVENTS).map((ev) => el("li", {}, el("span", { class: "mono" }, ev), el("span", { class: "grow" }, files[ev] ? files[ev] : "synthetic (placeholder)"),
      el("button", { class: "btn btn-sm", type: "button", onclick: () => { const was = prefs.sound; prefs.sound = true; sfx(ev); prefs.sound = was; } }, "TEST")));
    return el("div", { class: "info-grid" },
      el("div", { class: "kv" }, el("h3", {}, "ANIMATIONS"),
        chk("scan", "Scanlines", "fine line raster"),
        chk("flicker", "CRT flicker", "briefly on section change"),
        chk("type", "Typewriter", "headings and status line"),
        el("p", { class: "goal-meta" }, reduced() ? "System reports “reduce motion”: flicker and typewriter stay off." : "Follows the system setting “reduce motion”.")),
      el("div", { class: "kv" }, el("h3", {}, "AUDIO"),
        chk("sound", "Sounds on", "default: off"),
        el("label", { class: "field" }, el("span", { class: "field-label" }, "Volume"), vol),
        el("ul", { class: "mini-list" }, fileList),
        el("p", { class: "goal-meta" }, `Own sounds: put files nav/confirm/error/open/close (.ogg, .mp3 or .wav) into ${O.uiInfo?.sounds_dir || "/opt/osint/sounds"} on the node. Not in the repo.`)));
  }

  // ---------- PWA ----------
  function registerSW() {
    if (!("serviceWorker" in navigator) || !window.isSecureContext) return;
    navigator.serviceWorker.register("/sw.js", { scope: "/", updateViaCache: "none" }).catch(() => { /* optional */ });
  }

  apply();
  loadSounds();
  window.addEventListener("load", registerSW);
  const sl = document.getElementById("status-line");
  if (sl) statusObs.observe(sl, { childList: true, characterData: true, subtree: true });
  Object.assign(O, { ui: { prefs, save, apply, sfx, modal, helpBar, openHelp, openMan, openTerminal, settingsPanel, loadSounds } });
})();

/* GHO-33b: text that would be cut with an ellipsis scrolls horizontally instead (wraps when animations are off). */
(() => {
  const SEL = ".goal-title, .phase-desc, .brief-name, .brief-bar, .nav-slot .slot-value, .chunk, .modal-head h2, .seg-tab, .tab";
  let t = null;
  const scan = () => {
    document.querySelectorAll(SEL).forEach((el) => {
      if (el.classList.contains("mq")) return;
      const cs = getComputedStyle(el);
      if (cs.whiteSpace !== "nowrap" && cs.textOverflow !== "ellipsis") return;
      const over = el.scrollWidth - el.clientWidth;
      if (over <= 2) return;
      const inner = document.createElement("span"); inner.className = "mq-in";
      while (el.firstChild) inner.appendChild(el.firstChild);
      el.appendChild(inner); el.classList.add("mq");
      el.style.setProperty("--mq-shift", `-${over + 8}px`);
      el.style.setProperty("--mq-dur", `${Math.max(5, Math.round(over / 25) + 4)}s`);
    });
  };
  const kick = () => { clearTimeout(t); t = setTimeout(scan, 150); };
  new MutationObserver(kick).observe(document.documentElement, { childList: true, subtree: true });
  window.addEventListener("resize", kick);
  kick();
})();
