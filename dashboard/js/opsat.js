/* OPSAT // OSINT-KNOTEN v2 core: helpers, router, assistant line, dialogs.
   Talks only to its own origin (/api/v1). No external requests. */
(() => {
  "use strict";
  const TZ = Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";  // browser time zone
  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
  const O = () => window.OPSAT || {};

  function el(tag, attrs = {}, ...children) {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v == null || v === false) continue;
      if (k === "class") node.className = v;
      else if (k === "dataset") Object.assign(node.dataset, v);
      else if (k === "html") node.innerHTML = v;
      else if (k.startsWith("on") && typeof v === "function") node.addEventListener(k.slice(2), v);
      else if (v === true) node.setAttribute(k, "");
      else node.setAttribute(k, String(v));
    }
    for (const child of children.flat(Infinity)) {
      if (child == null || child === false) continue;
      node.append(child.nodeType ? child : document.createTextNode(String(child)));
    }
    return node;
  }

  async function api(path, opts = {}) {
    const init = { method: opts.method || "GET", headers: { "X-OPSAT": "1" }, cache: "no-store" };
    if (opts.body !== undefined) {
      if (opts.raw) { init.body = opts.body; init.headers["Content-Type"] = "application/octet-stream"; }
      else { init.body = JSON.stringify(opts.body); init.headers["Content-Type"] = "application/json"; }
    }
    const res = await fetch("/api/v1" + path, init);
    if (opts.stream) {
      if (!res.ok) throw new Error(`${res.status} ${await res.text()}`);
      return res;
    }
    const text = await res.text();
    let data = null;
    try { data = text ? JSON.parse(text) : null; } catch { data = text; }
    if (!res.ok) {
      let d = data && data.detail;
      if (Array.isArray(d)) d = d.map((x) => x.msg).join("; ");
      throw new Error(d || `HTTP ${res.status}`);
    }
    return data;
  }

  async function loadJSON(url) {
    const res = await fetch(url, { cache: "no-store" });
    if (!res.ok) throw new Error(`${url} ${res.status}`);
    return res.json();
  }

  const fmt = {
    bytes(n) {
      if (n == null) return "—";
      const u = ["B", "KB", "MB", "GB", "TB"];
      let i = 0;
      while (n >= 1024 && i < u.length - 1) { n /= 1024; i++; }
      return `${n.toFixed(n >= 10 || i === 0 ? 0 : 1)} ${u[i]}`;
    },
    time(iso) {
      if (!iso) return "—";
      const d = new Date(iso);
      if (isNaN(d)) return iso;
      return new Intl.DateTimeFormat("en-GB", { timeZone: TZ, day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" }).format(d);
    },
    dur(s) {
      const d = Math.floor(s / 86400), h = Math.floor((s % 86400) / 3600), m = Math.floor((s % 3600) / 60);
      return d ? `${d}D ${h}H` : `${h}H ${m}M`;
    },
  };

  // ---------- clock ----------
  function tickClock() {
    const now = new Date();
    const date = new Intl.DateTimeFormat("en-GB", { timeZone: TZ, weekday: "short", day: "2-digit", month: "short", year: "numeric" }).format(now);
    const time = new Intl.DateTimeFormat("en-GB", { timeZone: TZ, hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false }).format(now);
    $("#clock-date").textContent = date.replace(/\./g, "").toUpperCase();
    $("#clock-time").textContent = time;
    const zone = $("#clock-zone"); if (zone) zone.textContent = TZ.toUpperCase();
  }

  // ---------- copy ----------
  async function copyText(text, btn) {
    try { await navigator.clipboard.writeText(text); }
    catch {
      const ta = el("textarea"); ta.value = text; document.body.append(ta); ta.select();
      document.execCommand("copy"); ta.remove();
    }
    if (btn) {
      const prev = btn.dataset.label || btn.textContent;
      btn.dataset.label = prev; btn.textContent = "COPIED"; btn.classList.add("is-copied");
      setTimeout(() => { btn.textContent = btn.dataset.label; btn.classList.remove("is-copied"); }, 1200);
    }
    $("#copy-live").textContent = "Copied to clipboard.";
  }
  const copyBtn = (text, label) => el("button", { class: "btn", type: "button", onclick: (e) => copyText(typeof text === "function" ? text() : text, e.currentTarget) }, label || "COPY");

  // ---------- confirm dialog ----------
  function confirmDialog({ title = "CONFIRM", text = "", typeWord = null, ok = "CONFIRM" } = {}) {
    const dlg = $("#confirm");
    $("#confirm-title").textContent = title;
    $("#confirm-text").textContent = text;
    $("#confirm-ok").textContent = ok;
    const wrap = $("#confirm-type-wrap"), input = $("#confirm-type");
    wrap.hidden = !typeWord;
    input.value = "";
    if (typeWord) $("#confirm-type-label").textContent = `Type “${typeWord}” to confirm:`;
    const okBtn = $("#confirm-ok");
    const check = () => { okBtn.disabled = !!typeWord && input.value.trim() !== typeWord; };
    input.oninput = check; check();
    return new Promise((resolve) => {
      dlg.onclose = () => {
        const ok = dlg.returnValue === "ok" && (!typeWord || input.value.trim() === typeWord);
        O().ui?.sfx(ok ? "confirm" : "close");
        resolve(ok);
      };
      dlg.returnValue = "";
      dlg.showModal();
      (typeWord ? input : $("#confirm-cancel")).focus();
    });
  }

  function notice(target, text, kind = "info") {
    const n = el("p", { class: `notice notice-${kind}`, role: kind === "err" ? "alert" : "status" }, text);
    if (kind === "err") O().ui?.sfx("error");
    if (target) { target.querySelector(":scope > .notice")?.remove(); target.prepend(n); }
    return n;
  }

  // ---------- router ----------
  const S = { config: null, overview: null, view: "lage", tab: null, arg: null, chat: [], dossier: null, busy: false };
  const views = {};

  function setHash() {
    const h = [S.view, S.tab, S.arg].filter(Boolean).map(encodeURIComponent).join("/");
    if (location.hash.slice(1) !== h) history.replaceState(null, "", "#" + h);
  }

  function tabCount(id) {
    if (S.view !== "dossiers") return null;
    const n = (S.overview?.vault?.groups || []).find((g) => g.key === id)?.count;
    return n == null ? null : el("span", { class: "tab-count" }, ` ${n}`);
  }
  function renderTabs() {
    const v = views[S.view];
    const tabs = $("#tabs");
    tabs.replaceChildren(...(v.tabs || []).map((t) =>
      el("button", { class: "tab", type: "button", role: "tab", "aria-selected": String(t.id === S.tab),
        onclick: () => go(S.view, t.id) }, t.label, tabCount(t.id))));
    tabs.hidden = !(v.tabs || []).length;
  }

  async function go(view, tab = null, arg = null) {
    if (!views[view]) view = "lage";
    if (view === "arsenal" && tab === "tuis") tab = "tools"; // old links
    const v = views[view];
    S.view = view;
    S.tab = tab && (v.tabs || []).some((t) => t.id === tab) ? tab : (v.tabs?.[0]?.id || null);
    S.arg = arg;
    $$(".nav-slot").forEach((b) => {
      const on = b.dataset.view === view;
      b.classList.toggle("active", on);
      if (on) b.setAttribute("aria-current", "page"); else b.removeAttribute("aria-current");
    });
    renderTabs();
    setHash();
    const pc = $("#pc");
    pc.replaceChildren(el("p", { class: "panel-lead" }, "LOADING …"));
    $("#panel").scrollTop = 0;
    try { await v.render(pc, S.tab, S.arg); }
    catch (err) { pc.replaceChildren(el("p", { class: "err" }, `Error: ${err.message}`)); O().ui?.sfx("error"); }
    document.dispatchEvent(new CustomEvent("opsat:view", { detail: { view, tab: S.tab, arg } }));
  }

  function fromHash() {
    const [view, tab, arg] = (location.hash.slice(1) || "").split("/").map((x) => { try { return decodeURIComponent(x); } catch { return x; } });
    go(view || "lage", tab || null, arg || null);
  }

  // ---------- slot values / footer ----------
  function updateSlots() {
    const o = S.overview;
    if (!o) return;
    const probe = o.probe?.services || {};
    const web = (S.config?.services || []).filter((s) => s.kind === "web");
    const live = web.filter((s) => probe[s.id]?.state === "live").length;
    $("#sv-lage").textContent = `${live}/${web.length}`;
    $("#sv-arsenal").textContent = String((S.config?.arsenal || []).length);
    // Slot = Personen (what the DOSSIERS list opens with); breakdown in the tooltip and on the tabs.
    const g = Object.fromEntries((o.vault?.groups || []).map((x) => [x.key, x.count]));
    const dslot = $("#sv-dossiers");
    dslot.textContent = String(g.personen ?? "--");
    dslot.closest(".nav-slot").title = `${g.personen ?? 0} persons · ${g.organisationen ?? 0} organizations · ${g.leads ?? 0} leads`;
    if (S.view === "dossiers") renderTabs();
    const a = o.assistant || {};
    // tile shows the configured assistant name; provider/state goes into the tooltip
    const aOk = a.provider === "xai" ? (a.xai?.reachable || a.reachable) : a.reachable;
    const aName = (a.name || "OVERWATCH").toUpperCase();
    const aSlot = $("#sv-assistent");
    aSlot.textContent = S.busy ? "THINKING" : (aOk ? aName : "OFF");
    aSlot.classList.toggle("slot-long", aSlot.textContent.length > 6);
    aSlot.closest(".nav-slot").title = `${aName} · ${a.provider === "xai" ? `xAI ${a.active_model || ""}${a.xai?.reachable ? "" : " (fallback: local)"}` : `local ${a.model || ""}`}`;
    const remote = a.provider === "xai";
    const note = $("#selpop-note"); if (note) note.textContent = remote ? "→ xAI" : "";
    const ts = o.tailscale?.backend_state;
    $("#sv-einstellungen").textContent = ts === "Running" ? "SYS" : "TS!";
    api("/flipper/status").then((st) => {
      const slot = $("#sv-flipper");
      if (!slot) return;
      slot.textContent = st.stale ? "STALE" : (st.connected ? "LIVE" : "OFF");
      slot.closest(".nav-slot").title = st.stale ? "Flipper proxy stale or never reported" : (st.connected ? `${st.device_name || "Flipper"} · ${(st.transport || "").toUpperCase()}` : "Flipper proxy offline");
    }).catch(() => {});
    const lageSlot = $('.nav-slot[data-view="lage"]');
    lageSlot.dataset.alert = live < web.length ? "on" : "off";
    const r = o.resources || {};
    const when = new Intl.DateTimeFormat("en-GB", { timeZone: TZ, hour: "2-digit", minute: "2-digit", second: "2-digit" }).format(new Date());
    $("#status-line").textContent = `STATUS ${when}  ·  WEB ${live}/${web.length}  ·  CPU ${r.cpu_percent ?? "—"}%  ·  RAM ${fmt.bytes(r.mem_used)}`;
  }

  // minimal DOM patch: keep nodes whose tag matches, update text/attributes in place,
  // replace only subtrees whose structure changed
  function morph(cur, next) {
    const a = [...cur.childNodes], b = [...next.childNodes];
    for (let i = 0; i < b.length; i++) {
      const o = a[i], n = b[i];
      if (!o) { cur.append(n); continue; }
      if (o.nodeType !== n.nodeType || o.nodeName !== n.nodeName) { cur.replaceChild(n, o); continue; }
      if (o.nodeType === 3) { if (o.nodeValue !== n.nodeValue) o.nodeValue = n.nodeValue; continue; }
      if (o.nodeType !== 1) continue;
      if (o.tagName === "BUTTON" || o.tagName === "A") {
        // handlers are bound per render; swap only if the control itself changed
        if (o.outerHTML !== n.outerHTML) cur.replaceChild(n, o);
        continue;
      }
      for (const { name } of [...o.attributes]) if (!n.hasAttribute(name) && name !== "data-typed" && name !== "aria-label") o.removeAttribute(name);
      for (const { name, value } of [...n.attributes]) if (o.getAttribute(name) !== value) o.setAttribute(name, value);
      if (o.dataset.typed) {
        // a typed heading keeps its text unless the content really changed
        if (o.getAttribute("aria-label") !== n.textContent) { o.textContent = n.textContent; o.setAttribute("aria-label", n.textContent); }
        continue;
      }
      morph(o, n);
    }
    while (cur.childNodes.length > b.length) cur.lastChild.remove();
  }

  async function refreshOverview() {
    if (!hasConfig()) await loadConfig();
    let ov = null, lastErr = null;
    for (let i = 0; i < 2 && !ov; i++) {
      try { ov = await api("/overview"); } catch (err) { lastErr = err; if (i === 0) await new Promise((r) => setTimeout(r, 1500)); }
    }
    if (!ov) {
      // show the error only after two failed polls in a row (each poll already retried once)
      S.pollFails = (S.pollFails || 0) + 1;
      if (S.pollFails >= 2 || !S.overview) $("#status-line").textContent = `STATUS  API ERROR: ${lastErr?.message || "unknown"}`;
      return;
    }
    S.pollFails = 0;
    try {
      S.overview = ov;
      updateSlots();
      if (S.view === "lage" && S.tab === "lage" && !document.querySelector(".lcd-dialog[open]")) {
        // render off-screen, then patch only what changed (no flash, no scroll jump, no layout shift)
        const tmp = document.createElement("div");
        await views.lage.render(tmp, "lage", null, true);
        if (S.view === "lage" && S.tab === "lage") morph($("#pc"), tmp);
      }
    } catch (err) {
      $("#status-line").textContent = `STATUS  API ERROR: ${err.message}`;
    }
  }

  // ---------- assistant ----------
  const GO_WORDS = {
    "übersicht": "lage", uebersicht: "lage", lage: "lage", arsenal: "arsenal", werkzeuge: ["arsenal", "werkzeuge"],
    tuis: ["arsenal", "tools"], history: "history", runs: "history", plattformen: ["arsenal", "tools"], dossiers: "dossiers", personen: ["dossiers", "personen"],
    organisationen: ["dossiers", "organisationen"], leads: ["dossiers", "leads"], graph: ["dossiers", "graph"], assistent: "assistent",
    einstellungen: "einstellungen", tailscale: ["einstellungen", "tailscale"], dienste: ["einstellungen", "dienste"],
    "schlüssel": ["einstellungen", "schluessel"], keys: ["einstellungen", "schluessel"], modell: ["einstellungen", "modell"], system: ["einstellungen", "system"],
    overview: "lage", status: "lage", services: ["lage", "lage"], info: ["lage", "info"], platforms: ["arsenal", "tools"], tools: ["arsenal", "tools"], cli: ["arsenal", "tools"],
    flipper: "flipper", "flipper status": ["flipper", "status"], "flipper tools": ["flipper", "tools"], "flipper console": ["flipper", "console"],
    utilities: ["arsenal", "werkzeuge"], persons: ["dossiers", "personen"], organizations: ["dossiers", "organisationen"], assistant: "assistent", chat: ["assistent", "chat"],
    search: ["assistent", "suche"], help: ["assistent", "hilfe"], settings: "einstellungen", model: ["einstellungen", "modell"], "ai model": ["einstellungen", "modell"],
    interface: ["einstellungen", "oberflaeche"], sound: ["einstellungen", "oberflaeche"], audio: ["einstellungen", "oberflaeche"],
  };

  async function ask({ prompt = "", mode = "chat", selection = null, dossier = undefined, case: kase = undefined }) {
    if (dossier === undefined) dossier = S.dossier;
    if (kase === undefined) kase = S.case || null;
    const label = { chat: "", explain: "EXPLAIN", summarize: "SUMMARIZE", define: "DEFINE" }[mode];
    const q = { role: "user", mode, text: prompt || (selection ? `“${selection.slice(0, 280)}${selection.length > 280 ? "…" : ""}”` : (dossier ? dossier : "")), label };
    const a = { role: "assistant", text: "", pending: true, dossier };
    S.chat.push(q, a);
    S.busy = true; updateSlots();
    go("assistent", "chat");
    try {
      const res = await api("/assistant/ask", { method: "POST", body: { prompt, mode, selection, dossier, case: kase, stream: true }, stream: true });
      const reader = res.body.getReader();
      const dec = new TextDecoder();
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        a.text += dec.decode(value, { stream: true });
        OPSAT.onChat?.();
      }
    } catch (err) {
      a.text += `\n[ERROR] ${err.message}`;
    }
    a.pending = false;
    S.busy = false; updateSlots();
    OPSAT.onChat?.();
    try { sessionStorage.setItem("opsat-chat", JSON.stringify(S.chat.slice(-40))); } catch { /* ignore */ }
  }

  async function runCommand(raw) {
    const text = raw.trim();
    if (!text) return;
    const m = text.match(/^(search|suche|such|s|def|sum|zus|go|geh|gehe|help|hilfe)\b\s*(.*)$/i);
    const cmd = m ? m[1].toLowerCase() : null;
    const rest = m ? m[2].trim() : text;
    if (cmd === "go" || cmd === "geh" || cmd === "gehe") {
      const target = GO_WORDS[rest.toLowerCase()];
      if (target) return Array.isArray(target) ? go(target[0], target[1]) : go(target);
      return ask({ prompt: `Where in the dashboard do I find: ${rest}?` });
    }
    if (cmd === "search" || cmd === "suche" || cmd === "such" || cmd === "s") return go("assistent", "suche", rest);
    if (cmd === "def") return ask({ prompt: rest, mode: "define", dossier: null });
    if (cmd === "sum" || cmd === "zus") return ask({ prompt: rest, mode: "summarize" });
    if (cmd === "help" || cmd === "hilfe") return go("assistent", "hilfe");
    return ask({ prompt: text });
  }

  function openCmd(prefill = "") {
    const box = $("#cmdline");
    box.hidden = false;
    const input = $("#cmd-input");
    input.value = prefill;
    $(".cmd-label").textContent = `${S.overview?.assistant?.name || "OVERWATCH"} >`;
    $("#cmd-ctx").textContent = [S.dossier ? `CONTEXT: ${S.dossier}` : "", S.overview?.assistant?.provider === "xai" ? "GOES TO xAI" : ""].filter(Boolean).join("  ·  ");
    input.focus();
  }
  function closeCmd() { $("#cmdline").hidden = true; }

  function isTyping(e) {
    const t = e.target;
    return t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName));
  }

  function bindAssistantInput() {
    document.addEventListener("keydown", (e) => {
      if (e.key === "/" && !isTyping(e) && !e.ctrlKey && !e.metaKey && !e.altKey && !$("#confirm").open) {
        e.preventDefault(); openCmd();
      } else if (e.key === "Escape" && !$("#cmdline").hidden) {
        closeCmd();
      }
    });
    $("#cmd-form").addEventListener("submit", (e) => {
      e.preventDefault();
      const v = $("#cmd-input").value;
      closeCmd();
      runCommand(v);
    });
    $("#cmd-input").addEventListener("blur", () => setTimeout(closeCmd, 150));
    $("#btn-ask").addEventListener("click", () => openCmd());

    // selection popup
    const pop = $("#selpop");
    let selText = "";
    document.addEventListener("mouseup", (e) => {
      if (pop.contains(e.target)) return;
      setTimeout(() => {
        const sel = window.getSelection();
        const text = sel ? sel.toString().trim() : "";
        const inPanel = sel && sel.rangeCount && $("#panel").contains(sel.getRangeAt(0).commonAncestorContainer);
        if (!text || text.length < 3 || !inPanel || isTyping({ target: document.activeElement })) { pop.hidden = true; return; }
        selText = text.slice(0, 6000);
        const r = sel.getRangeAt(0).getBoundingClientRect();
        pop.hidden = false;
        const w = pop.offsetWidth || 220;
        pop.style.left = `${Math.max(8, Math.min(window.innerWidth - w - 8, r.left + r.width / 2 - w / 2))}px`;
        pop.style.top = `${Math.max(8, r.top - pop.offsetHeight - 8)}px`;
      }, 10);
    });
    document.addEventListener("scroll", () => { pop.hidden = true; }, true);
    pop.addEventListener("click", (e) => {
      const act = e.target.closest("button")?.dataset.act;
      if (!act) return;
      pop.hidden = true;
      window.getSelection()?.removeAllRanges();
      ask({ mode: act, selection: selText });
    });
  }

  // ---------- service catalogue ----------
  // API first (same auth path as all other data), static file as fallback, one retry.
  // A failed load is kept visible (S.configError) instead of silently showing nothing.
  const hasConfig = () => (S.config?.services || []).length > 0;
  async function loadConfig(force = false) {
    if (hasConfig() && !force) return true;
    if (!force) {
      // catalogue embedded by the server into index.html (no extra request needed)
      try {
        const cfg = JSON.parse(document.getElementById("opsat-config")?.textContent || "null");
        if (cfg && Array.isArray(cfg.services) && cfg.services.length) {
          S.config = cfg; S.configError = null; renderHeader(cfg.node || {});
          return true;
        }
      } catch { /* fall through to the network */ }
    }
    let lastErr = null;
    for (let i = 0; i < 2; i++) {
      for (const get of [() => api("/services"), () => loadJSON("/services.json")]) {
        try {
          const cfg = await get();
          if (cfg && Array.isArray(cfg.services) && cfg.services.length) {
            S.config = cfg; S.configError = null; renderHeader(cfg.node || {});
            return true;
          }
          lastErr = new Error("service catalogue is empty");
        } catch (err) { lastErr = err; }
      }
      await new Promise((r) => setTimeout(r, 800));
    }
    if (!hasConfig()) S.config = { node: {}, services: [], arsenal: [] };
    S.configError = lastErr ? lastErr.message : "unknown error";
    return false;
  }

  // ---------- header ----------
  function renderHeader(node) {
    // GHO-33b: real hostname from the server, never a hardcoded name.
    $("#codename").textContent = `OPSAT // ${(node.hostname || "…").toUpperCase()}`;
    api("/overview").then((o) => { if (o && o.hostname) { $("#codename").textContent = `OPSAT // ${o.hostname.toUpperCase()}`; document.title = `OPSAT // ${o.hostname.toUpperCase()}`; } }).catch(() => {});
    $("#classif").textContent = node.classification || "CONFIDENTIAL // TAILNET ONLY";
    $("#subid").textContent = ["NODE " + (node.hostname || "…"), node.ct ? `CT ${node.ct}` : "", node.host || "", (node.distro || "").replace(/ /g, "\u00a0")].filter(Boolean).join("  ·  ");
    $("#foot-node").textContent = [node.hostname, node.tailnet_dns, node.tailnet_ip].filter(Boolean).join("  ·  ");
  }

  async function boot() {
    tickClock(); setInterval(tickClock, 1000);
    try { S.chat = JSON.parse(sessionStorage.getItem("opsat-chat") || "[]").map((m) => ({ ...m, pending: false })); } catch { S.chat = []; }
    $$(".nav-slot").forEach((b) => b.addEventListener("click", () => go(b.dataset.view)));
    $("#btn-refresh").addEventListener("click", async () => { await loadConfig(true); await refreshOverview(); go(S.view, S.tab, S.arg); });
    // installed PWA: coming back to the app re-checks config and state (no reload button there)
    document.addEventListener("visibilitychange", async () => {
      if (document.visibilityState !== "visible") return;
      const had = hasConfig();
      await loadConfig(); await refreshOverview();
      if (!had && hasConfig()) go(S.view, S.tab, S.arg);
    });
    bindAssistantInput();
    await loadConfig();
    await refreshOverview();
    fromHash();
    window.addEventListener("hashchange", () => {
      const cur = [S.view, S.tab, S.arg].filter(Boolean).map(encodeURIComponent).join("/");
      if (location.hash.slice(1) !== cur) fromHash();
    });
    setInterval(refreshOverview, 15000);
  }

  window.OPSAT = { $, $$, el, api, loadJSON, fmt, copyText, copyBtn, confirmDialog, notice, S, views, go, ask, runCommand, openCmd, refreshOverview, loadConfig, hasConfig, boot, TZ };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", () => setTimeout(boot));
  else setTimeout(boot);
})();
