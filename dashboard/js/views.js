/* OPSAT views: ÜBERSICHT, ARSENAL, DOSSIERS, ASSISTENT, EINSTELLUNGEN. */
(() => {
  "use strict";
  const O = window.OPSAT;
  const { el, api, fmt, copyBtn, confirmDialog, notice, S, views, go } = O;
  const MD = window.OPSAT_MD;
  const STATE_LABEL = { live: "LIVE", pending: "PENDING", down: "OFFLINE", local: "LOCAL", unknown: "UNKNOWN", active: "ACTIVE", inactive: "INACTIVE", failed: "FAILED", activating: "STARTING" };

  const lead = (t) => el("p", { class: "panel-lead" }, t);
  const bullet = (st) => el("span", { class: "bullet", "data-state": st, title: STATE_LABEL[st] || st });
  const unitState = (u) => (u.health === "ok" ? "live" : u.health === "failed" ? "down" : u.active === "active" ? "live" : u.active === "failed" ? "down" : u.active === "activating" ? "pending" : "unknown");

  // A public reverse-proxy entry (node.public_entry) is only an entry. Service buttons always
  // point at the node itself (svc.href / public_href). {host} placeholders the server could not
  // resolve (no OPSAT_PUBLIC_HOST, no tailnet name) become the host the browser is using.
  const nodeCfg = () => S.config?.node || {};
  const fillHost = (href) => (href || "").replace(/\{host\}|\{lan_host\}/g, location.hostname || "localhost");
  function serviceHref(svc) {
    if (!svc) return "";
    const host = (location.hostname || "").toLowerCase();
    // OPSAT_LAN_DNS: comma list of LAN names; entries starting with "." match a domain suffix
    const n = nodeCfg();
    const lans = (Array.isArray(n.lan_match) && n.lan_match.length ? n.lan_match : [n.lan_dns || ""]).map((s) => String(s).toLowerCase()).filter(Boolean);
    const onLan = lans.some((l) => (l.startsWith(".") ? host.endsWith(l) : host === l)) || (!host.includes(".") && host !== "localhost");
    if (onLan) return fillHost(svc.lan || svc.href || "");
    return fillHost(svc.href || svc.public_href || svc.lan || "");
  }
  // clickable form of serviceHrefText (opens in a new tab)
  function serviceLink(svc) {
    const href = serviceHref(svc);
    if (!href) return null;
    return el("a", { class: "svc-link", href, target: "_blank", rel: "noopener" }, serviceHrefText(svc));
  }

  // simple monochrome launcher icons (own drawings, currentColor)
  const ICONS = {
    gev: '<circle cx="24" cy="24" r="15"/><ellipse cx="24" cy="24" rx="6.5" ry="15"/><path d="M9 24h30M11.5 16h25M11.5 32h25"/><circle cx="24" cy="24" r="3" fill="currentColor"/>',
    artex: '<circle cx="24" cy="24" r="14"/><circle cx="24" cy="24" r="6"/><path d="M24 4v10M24 34v10M4 24h10M34 24h10"/><circle cx="24" cy="24" r="1.8" fill="currentColor"/>',
    terminal: '<rect x="6" y="9" width="36" height="30" rx="2"/><path d="M6 15h36"/><path d="M12 22l6 5-6 5M21 33h12"/>',
    spider: '<ellipse cx="24" cy="26" rx="6" ry="8"/><circle cx="24" cy="15" r="3.5"/><path d="M18 22l-10-6M18 27H6M18 31l-9 7M30 22l10-6M30 27h12M30 31l9 7"/>',
    store: '<path d="M8 18l3-9h26l3 9"/><path d="M8 18h32v4a5 5 0 0 1-10 0 5 5 0 0 1-10 0 5 5 0 0 1-10 0z"/><path d="M11 26v14h26V26M20 40v-8h8v8"/>',
    api: '<path d="M17 12l-9 12 9 12M31 12l9 12-9 12M27 10l-6 28"/>',
    app: '<rect x="7" y="9" width="34" height="30" rx="2"/><path d="M7 16h34"/><circle cx="11" cy="12.5" r="1" fill="currentColor"/><circle cx="15" cy="12.5" r="1" fill="currentColor"/><path d="M14 24h20M14 30h12"/>',
  };
  function icon(name) {
    const span = el("span", { class: "launch-ico", "aria-hidden": "true" });
    span.innerHTML = `<svg viewBox="0 0 48 48" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="square" stroke-linejoin="miter">${ICONS[name] || ICONS.app}</svg>`;
    return span;
  }

  // ================= GHO-33 building blocks =================
  // HARD RULE: web UIs (GEV, ARTEX, …) live only in the DASHBOARD GRID; ARSENAL lists CLI tools with forms only.
  const DOT = { green: "live", red: "down", grey: "unknown", yellow: "pending" };
  const LIGHT = { green: "USEFUL", yellow: "MAYBE", red: "NOT USEFUL" };

  async function gridRow() {
    let tiles = [];
    try { tiles = (await api("/grid")).tiles || []; } catch { /* grid optional */ }
    const grid = el("nav", { class: "launcher grid", "aria-label": "GRID" }, tiles.map((t) => {
      const href = serviceHref({ href: t.href, public_href: t.href });
      return el("a", { class: "launch grid-tile", href: href || "#", target: "_blank", rel: "noopener", title: `${t.name} · ${t.state}` },
        icon(t.icon in ICONS ? t.icon : "app"), el("span", { class: "launch-name" }, t.name),
        el("span", { class: "launch-st" }, bullet(DOT[t.dot] || "unknown")));
    }));
    if (!tiles.length) grid.append(el("p", { class: "goal-meta" }, "No web UIs registered."));
    // existing shortcuts stay (not a GRID tile: they are not web-UI tools)
    const ui = O.uiInfo || {};
    const sc = el("div", { class: "shortcut-row" },
      el("button", { class: "btn btn-sm", type: "button", onclick: () => O.ui.openTerminal("") , disabled: ui.term?.available === false }, "TERMINAL"),
      el("button", { class: "btn btn-sm", type: "button", onclick: () => go("arsenal", "store") }, "APP STORE"),
      el("a", { class: "btn btn-sm", href: "/api/docs", target: "_blank", rel: "noopener" }, "API DOCS"));
    return el("div", { class: "grid-box" }, el("h3", { class: "phase-h" }, "GRID"), grid, sc);
  }

  /** TARGET field with tool suggestions; pick(tool, target) runs when a suggestion is tapped. */
  function targetBar(pick, { value = "" } = {}) {
    const input = el("input", { type: "text", class: "target-in", spellcheck: "false", autocapitalize: "off", autocomplete: "off", maxlength: 300,
      placeholder: "TARGET · domain, IP, e-mail, username, company", "aria-label": "Target", value });
    const chips = el("div", { class: "chip-row target-sugg", "aria-live": "polite" });
    let timer = null, seq = 0;
    const refresh = async () => {
      const v = input.value.trim(); S.target = v;
      if (!v) { chips.replaceChildren(); return; }
      const my = ++seq;
      try {
        const s = await api(`/suggest?target=${encodeURIComponent(v)}`);
        if (my !== seq) return;
        chips.replaceChildren(el("span", { class: "kind" }, (s.kind || "unknown").toUpperCase()),
          ...(s.tools.length ? s.tools.map((t) => el("button", { class: "chip", type: "button", onclick: () => pick(t.id, v) }, t.name))
            : [el("span", { class: "goal-meta" }, "No tool takes this target.")]));
      } catch { chips.replaceChildren(); }
    };
    input.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(refresh, 250); });
    if (value) refresh();
    return el("div", { class: "kv target-bar" }, el("h3", {}, "TARGET"), input, chips);
  }
  const openTool = (id, target) => { S.prefill = { tool: id, target }; go("arsenal", "tools", id); };

  async function choiceDialog(title, text, choices) {
    return new Promise((resolve) => {
      let val = null;
      const m = O.ui.modal({ title, body: el("p", {}, text), onClose: () => resolve(val),
        actions: choices.map(([v, label, ink]) => el("button", { class: ink ? "btn btn-ink" : "btn", type: "button", onclick: () => { val = v; m.close(); } }, label)) });
    });
  }

  async function pickCase(title) {
    const cs = await api("/cases");
    const sel = el("select", { "aria-label": "Case" }, el("option", { value: "" }, "— choose case —"), cs.map((c) => el("option", { value: c.path }, c.title)));
    return new Promise((resolve) => {
      let val = null;
      const m = O.ui.modal({ title, body: el("div", {}, cs.length ? sel : el("p", { class: "goal-meta" }, "No cases yet. Use NEW CASE FROM RESULT.")),
        onClose: () => resolve(val), actions: [el("button", { class: "btn btn-ink", type: "button", onclick: () => { val = sel.value || null; m.close(); } }, "ASSIGN")] });
    });
  }

  async function newCaseDialog(prefTitle = "") {
    const t = el("input", { type: "text", maxlength: 120, value: prefTitle, spellcheck: "false", "aria-label": "Title" });
    const ty = el("select", { "aria-label": "Type" }, ["person", "organisation", "lead", "other"].map((x) => el("option", { value: x }, x.toUpperCase())));
    const lg = el("select", { "aria-label": "Lage" }, ["aktiv", "ruhend", "geschlossen", "archiviert"].map((x) => el("option", { value: x }, x.toUpperCase())));
    const msg = el("div", {});
    return new Promise((resolve) => {
      let val = null;
      const m = O.ui.modal({ title: "NEW CASE", onClose: () => resolve(val),
        body: el("div", { class: "tool-form" }, el("label", { class: "field" }, el("span", { class: "field-label" }, "TITLE"), t),
          el("label", { class: "field" }, el("span", { class: "field-label" }, "TYPE"), ty),
          el("label", { class: "field" }, el("span", { class: "field-label" }, "LAGE"), lg), msg),
        actions: [el("button", { class: "btn btn-ink", type: "button", onclick: async () => {
          try { val = await api("/cases", { method: "POST", body: { title: t.value.trim(), type: ty.value, lage: lg.value } }); m.close(); }
          catch (err) { notice(msg, err.message, "err"); }
        } }, "CREATE")] });
      t.focus();
    });
  }

  function notifyRun(r) {
    if (localStorage.getItem("opsat-push") === "off" || !("Notification" in window) || Notification.permission !== "granted") return;
    try {
      const line = r.assessment?.line || r.result?.summary || r.state;
      const n = new Notification(`${r.name} · ${r.target}`, { body: String(line).slice(0, 140), tag: r.id });
      n.onclick = () => { window.focus(); go("arsenal", "runs", r.id); };
    } catch { /* notifications optional */ }
  }

  function findingsView(a) {
    const strong = a.findings.filter((f) => f.strength === "strong"), weak = a.findings.filter((f) => f.strength === "weak");
    const cell = (f) => (f.url ? el("a", { href: f.url, target: "_blank", rel: "noopener noreferrer" }, f.title) : f.title);
    const table = (fs) => el("div", { class: "table-wrap" }, el("table", { class: "md-table hits" },
      el("thead", {}, el("tr", {}, el("th", {}, "FINDING"), el("th", {}, "DETAIL"), el("th", {}, "GROUP"))),
      el("tbody", {}, fs.slice(0, 1000).map((f) => el("tr", {}, el("td", {}, cell(f)), el("td", {}, f.detail), el("td", {}, f.section))))));
    const cards = (fs) => el("div", { class: "finding-cards" }, fs.slice(0, 300).map((f) =>
      el("div", { class: `finding-card f-${f.strength}` }, el("span", { class: `f-ico ico-${f.icon}`, "aria-hidden": "true" }, f.icon === "mail" ? "@" : f.icon === "user" ? "◉" : "▣"),
        el("div", { class: "f-main" }, el("strong", {}, cell(f)), f.detail ? el("p", { class: "goal-meta" }, f.detail) : null))));
    const show = a.layout === "table" ? table : cards;
    return [strong.length ? show(strong) : (weak.length ? null : el("p", { class: "goal-meta" }, "No findings.")),
      weak.length ? el("details", { class: "weak-box" }, el("summary", {}, `WEAK FINDINGS · ${weak.length}`), show(weak)) : null];
  }

  function analyzePop(r, anchor) {
    document.querySelectorAll(".analyze-pop").forEach((p) => p.remove());
    const pop = el("div", { class: "analyze-pop", role: "dialog", "aria-label": "ANALYZE" }, el("p", { class: "goal-meta" }, "ANALYZING …"));
    anchor.after(pop);
    const close = el("button", { class: "btn btn-sm", type: "button", onclick: () => pop.remove() }, "✕");
    api(`/runs/${encodeURIComponent(r.id)}/analyze`, { method: "POST", body: { ai: true } }).then((a) => {
      const list = (h, xs) => el("div", {}, el("h4", {}, h), el("ul", { class: "mini-list" }, xs.map((x) => el("li", {}, x))));
      pop.replaceChildren(el("div", { class: "row-between" }, el("h3", {}, `ANALYZE · ${LIGHT[a.usefulness]} · CONFIDENCE ${a.confidence.toUpperCase()}`), close),
        list("FINDINGS", a.plain), list("RISKS / ANOMALIES", a.risks), list("NEXT STEPS", a.next),
        a.suggestions.length ? el("div", { class: "chip-row" }, a.suggestions.map((s) => el("button", { class: "chip", type: "button", onclick: () => openTool(s.tool, s.target) }, `${s.name} › ${s.target}`))) : null,
        a.ai ? el("div", { class: "md ai-note" }, el("h4", {}, "ASSISTANT (UNVERIFIED)"), el("div", { html: MD.render(a.ai) })) : null);
    }).catch((err) => pop.replaceChildren(el("p", { class: "err" }, err.message), close));
  }

  function serviceHrefText(svc) {
    const href = serviceHref(svc);
    if (!href) return "";
    const text = href.replace(/\/$/, "");
    const host = (location.hostname || "").toLowerCase();
    const entry = (nodeCfg().public_entry || "").toLowerCase();
    if (entry && host === entry && href.includes(".ts.net")) {
      return text + "  ·  Tailnet only";
    }
    return text;
  }

  function meter(label, pct, text) {
    const p = Math.max(0, Math.min(100, pct || 0));
    return el("div", { class: "meter" },
      el("div", { class: "meter-top" }, el("span", {}, label), el("span", {}, text)),
      el("div", { class: "meter-bar", role: "meter", "aria-valuenow": Math.round(p), "aria-valuemin": 0, "aria-valuemax": 100 },
        el("i", { style: `width:${p}%` })));
  }

  function jobView(job, onDone) {
    const pre = el("pre", { class: "out job-out" }, "");
    const head = el("p", { class: "goal-meta" }, `${job.label}  ·  RUNNING …`);
    const box = el("div", { class: "kv job" }, el("h3", {}, "JOB " + job.id), head, pre);
    let offset = 0;
    const poll = async () => {
      if (!box.isConnected) return;
      try {
        const j = await api(`/jobs/${job.id}?offset=${offset}`);
        if (j.output) { pre.textContent += j.output; pre.scrollTop = pre.scrollHeight; }
        offset = j.offset;
        if (j.running) { setTimeout(poll, 1500); return; }
        head.textContent = `${j.label}  ·  ${j.rc === 0 ? "DONE" : `ENDED (code ${j.rc})`}`;
        onDone?.(j);
      } catch (err) { head.textContent = `${job.label}  ·  ${err.message}`; }
    };
    setTimeout(poll, 300);
    return box;
  }

  // ================= APP STORE =================
  async function renderStore(pc, cat) {
    pc.replaceChildren(lead("APP STORE · LOADING …"));
    let apps;
    try { apps = await api("/store"); } catch (err) { pc.replaceChildren(lead("APP STORE"), el("p", { class: "goal-meta" }, `ERROR: ${err.message}`)); return; }
    const cats = ["all", ...new Set(apps.map((a) => a.category).filter(Boolean))];
    const sel = cats.includes(cat) ? cat : "all";
    const chips = el("div", { class: "store-cats" }, cats.map((c) =>
      el("button", { class: `btn btn-sm${c === sel ? " btn-ink" : ""}`, type: "button", onclick: () => go("arsenal", "store", c === "all" ? null : c) }, c.toUpperCase())));
    const run = async (a, action) => {
      const ok = await confirmDialog({ title: `${action.toUpperCase()} ${a.title}`, ok: action.toUpperCase(),
        text: action === "install"
          ? `Install ${a.title} (${a.type}) from the curated catalog? Runs as an allowlisted job on the node.${a.kind === "web" ? " Web app: adds a systemd unit and one Tailscale HTTPS port." : ""}`
          : `Remove ${a.title}? Only files installed by the store are removed.` });
      if (!ok) return;
      let job;
      try { job = await api(`/store/${a.id}/${action}`, { method: "POST" }); }
      catch (err) { notice($pc(), err.message, "err"); return; }
      openStoreJob(job, a);
    };
    const openStoreJob = (job, a) => {
      const box = jobView(job, async (j) => {
        O.ui.sfx(j.rc === 0 ? "confirm" : "error");
        await O.loadConfig(true);
        if (S.view === "arsenal" && S.tab === "store") renderStore($pc(), cat);
      });
      O.ui.modal({ title: `APP STORE · ${a.title}`, body: box, wide: true });
    };
    const list = el("ul", { class: "goal-list store-list" }, apps.filter((a) => sel === "all" || a.category === sel).map((a) => {
      const st = a.job ? "pending" : a.installed ? "live" : "unknown";
      const label = a.job ? "RUNNING" : a.source === "store" ? "INSTALLED" : a.source === "system" ? "PRESENT (SYSTEM)" : "AVAILABLE";
      return el("li", { class: "goal" }, bullet(st),
        el("div", { class: "goal-main" },
          el("div", { class: "goal-top" }, el("span", { class: "kind" }, a.kind === "web" ? "WEB APP" : a.type.toUpperCase()), el("h2", { class: "goal-title" }, a.title), el("span", { class: "led" }, label)),
          el("p", { class: "goal-sub" }, a.desc),
          el("p", { class: "goal-meta" }, `${a.category.toUpperCase()}${a.bins.length ? ` · ${a.bins.join(", ")}` : ""}${a.installed_at ? ` · installed ${fmt.time(a.installed_at)}` : ""}`),
          a.example && a.kind !== "web" ? el("div", { class: "cmd" }, el("code", {}, a.example)) : null),
        el("div", { class: "goal-actions" },
          a.job ? el("button", { class: "btn", type: "button", onclick: () => openStoreJob({ id: a.job, label: `STORE ${a.title}` }, a) }, "LOG")
            : !a.installed ? el("button", { class: "btn btn-ink", type: "button", onclick: () => run(a, "install") }, "INSTALL")
            : a.source === "store" ? el("button", { class: "btn", type: "button", onclick: () => run(a, "uninstall") }, "UNINSTALL") : null,
          null));
    }));
    pc.replaceChildren(lead(`APP STORE · ${apps.filter((a) => a.installed).length}/${apps.length} INSTALLED · CURATED LIST ONLY`), chips, list);
  }
  const $pc = () => document.getElementById("pc");

  // ================= ÜBERSICHT =================
  views.lage = {
    tabs: [{ id: "lage", label: "DASHBOARD" }, { id: "info", label: "INFO" }],
    async render(pc, tab, arg, quiet) {
      if (!S.overview && !quiet) await O.refreshOverview();
      const o = S.overview || {};
      if (tab === "info") return renderInfo(pc);
      const r = o.resources || {};
      const ts = o.tailscale || {};
      const a = o.assistant || {};
      const probe = o.probe?.services || {};
      const web = (S.config?.services || []).filter((s) => s.kind === "web");
      const units = o.units || [];

      // alerts only for degraded systems; internal units (status probe, timers, dashboard) count when they are really broken
      const bad = [];
      for (const u of units) if (u.health ? u.health !== "ok" : (u.active === "failed" || (u.type !== "oneshot" && u.active === "inactive" && !/\.timer$/.test(u.unit)))) bad.push([u.unit.replace(/\.(service|timer)$/, ""), STATE_LABEL[u.active] || u.active]);
      for (const sv of web) { const st = probe[sv.id]?.state; if (st === "down") bad.push([sv.title, "DOWN"]); }
      const svcBox = bad.length ? el("div", { class: "kv alert-box" }, el("h3", {}, `ALERTS · ${bad.length}`),
        el("ul", { class: "mini-list" }, bad.map(([n, st]) => el("li", {}, bullet("down"), el("span", {}, n), el("span", { class: "led" }, st))))) : null;

      const memPct = r.mem_total ? (r.mem_used / r.mem_total) * 100 : 0;
      const diskPct = r.disk_total ? (r.disk_used / r.disk_total) * 100 : 0;
      const resBox = el("div", { class: "kv" }, el("h3", {}, "RESOURCES CT"),
        meter("CPU", r.cpu_percent, `${r.cpu_percent ?? "—"}% · LOAD ${(r.load || []).map((x) => x.toFixed(2)).join(" ")}`),
        meter("RAM", memPct, `${fmt.bytes(r.mem_used)} / ${fmt.bytes(r.mem_total)}`),
        meter("DISK", diskPct, `${fmt.bytes(r.disk_used)} / ${fmt.bytes(r.disk_total)}`),
        el("p", { class: "goal-meta" }, `UPTIME ${fmt.dur(r.uptime_s || 0)}  ·  SWAP ${fmt.bytes(r.swap_used)}  ·  ${r.cpus} CORES`));

      const n = o.network || {};
      const tr = n.traffic;
      const rate = (v) => (v == null ? "—" : `${fmt.bytes(v)}/s`);
      // values are built from unbreakable chunks; lines may only wrap between chunks
      const ch = (...parts) => parts.flat().filter((p) => p != null && p !== "").map((p) => el("span", { class: "chunk" }, String(p)));
      const v4 = (i) => (i.addrs || []).filter((a) => !a.includes(":"));
      const v6n = (i) => (i.addrs || []).length - v4(i).length;
      const tsBox = el("div", { class: "kv net-box" }, el("h3", {}, "NETWORK"),
        el("dl", {},
          el("dt", {}, "Host"), el("dd", {}, ch(n.hostname || "—")),
          el("dt", {}, "LAN"), el("dd", {}, (n.interfaces || []).length ? (n.interfaces || []).map((i) => el("div", {}, ch(
            i.name.split("@")[0] + (i.state === "UP" ? "" : ` (${(i.state || "?").toLowerCase()})`), v4(i).length ? v4(i) : ["no IPv4"], v6n(i) ? `+${v6n(i)}×IPv6` : null))) : ch("—")),
          el("dt", {}, "Gateway"), el("dd", {}, ch(n.gateway?.via || "—", n.gateway?.dev ? `(${n.gateway.dev.split("@")[0]})` : null)),
          el("dt", {}, "DNS"), el("dd", {}, ch((n.dns || []).length ? n.dns : ["—"])),
          el("dt", {}, "Egress"), el("dd", {}, ch(n.egress_ip || "—")),
          el("dt", {}, "Traffic"), el("dd", {}, tr ? [el("div", {}, ch(`↓ ${rate(tr.rate?.rx)}`, `↑ ${rate(tr.rate?.tx)}`)), el("div", {}, ch(`Σ↓ ${fmt.bytes(tr.rx_total)}`, `Σ↑ ${fmt.bytes(tr.tx_total)}`))] : ch("—")),
          el("dt", {}, "Tailscale"), el("dd", {}, el("div", {}, ch(ts.backend_state || "—", (ts.ips || [])[0])), el("div", {}, ts.dns_name ? el("a", { class: "chunk svc-link", href: `https://${ts.dns_name}/`, target: "_blank", rel: "noopener" }, ts.dns_name) : ch("—"))),
          el("dt", {}, "Serve"), el("dd", {}, ch((ts.serve || []).map((s) => `${s.kind.toUpperCase()} ${s.port}`).concat((ts.serve || []).length ? [] : ["—"]))),
          el("dt", {}, "Ports"), el("dd", {}, ch(`open ${(n.listen?.public || []).join(", ") || "—"}`, `${(n.listen?.local || []).length} local-only`))));

      const recent = o.vault?.recent || [];
      const vBox = el("div", { class: "kv" }, el("h3", {}, "LATEST DOSSIER CHANGES"),
        recent.length ? el("ul", { class: "mini-list chg-list" }, recent.map((c) =>
          el("li", { class: "chg" },
            el("div", { class: "chg-head" }, el("span", { class: "mono chg-date" }, fmt.time(c.date)),
              c.files[0] && /\.md$/.test(c.files[0]) && /^(Personen|Organisationen|Leads)\//.test(c.files[0])
                ? el("button", { class: "btn btn-sm", type: "button", onclick: () => go("dossiers", groupOf(c.files[0]), c.files[0]) }, "OPEN") : null),
            c.files[0] && /\.md$/.test(c.files[0]) && /^(Personen|Organisationen|Leads)\//.test(c.files[0])
              ? el("a", { class: "chg-title svc-link", lang: "de", title: c.subject, href: `#dossiers/${groupOf(c.files[0])}/${encodeURIComponent(c.files[0])}` }, c.subject)
              : el("p", { class: "chg-title", lang: "de", title: c.subject }, c.subject))))
          : el("p", { class: "goal-meta" }, "No commits found."));

      const loaded = (a.loaded || [])[0];
      const local = !a.reachable ? "Ollama unreachable"
        : `${a.model}${a.model_installed ? "" : " (not pulled!)"}  ·  ${loaded ? `IN RAM ${fmt.bytes(loaded.size)}` : "ASLEEP"}  ·  OLLAMA ${a.version || ""}`;
      const aLine = a.provider === "xai"
        ? `xAI ${a.active_model}${a.xai && !a.xai.reachable ? ` (${a.xai.error || "unreachable"})` : ""}  ·  LOCAL FALLBACK: ${local}`
        : `LOCAL ${local}`;
      const aBox = el("div", { class: "kv assist-line" }, el("h3", {}, `ASSISTANT · ${a.name || "OVERWATCH"}`),
        el("p", { class: "goal-meta" }, aLine),
        el("p", { class: "goal-meta" }, "Key / opens the input. The assistant can explain or summarize selected text."),
        a.provider === "xai" ? el("p", { class: "goal-meta" }, "PRIVACY: questions and selected text go to xAI (api.x.ai). Confidential work: SETTINGS > AI MODEL > LOCAL.") : null);

      // LIVE LOG: last journal lines (warnings+ and OPSAT/tool units, redacted server-side), refreshed every 5 s while on screen
      const logPre = el("pre", { class: "mono live-log", style: "font-size:11px;line-height:1.35;white-space:pre-wrap;word-break:break-word;margin:0;max-height:16em;overflow:auto" }, "…");
      const logBox = el("div", { class: "kv" }, el("h3", {}, "LIVE LOG"), logPre);
      const pullLog = async () => {
        if (!logBox.isConnected) { clearInterval(logTimer); return; }
        try { const d = await api("/syslog?lines=10"); logPre.textContent = d.lines.map((l) => `${l.t} ${l.unit}${l.p <= 4 ? " !" : ""} ${l.msg}`).join("\n") || "No entries."; }
        catch (err) { logPre.textContent = "// " + err.message; }
      };
      const logTimer = setInterval(pullLog, 5000); pullLog();
      const runsBox = el("div", { class: "kv" }, el("h3", {}, "RECENT RUNS"), el("p", { class: "goal-meta" }, "…"));
      api("/runs?limit=6").then((rs) => runsBox.replaceChildren(el("h3", {}, "RECENT RUNS"), rs.length
        ? el("ul", { class: "mini-list" }, rs.map((r) => el("li", {}, bullet(RUN_ST[r.state] || "unknown"), el("a", { class: "svc-link", href: "#arsenal/runs/" + encodeURIComponent(r.id) }, `${r.name} · ${String(r.target || "").slice(0, 24)}`), el("span", { class: "led" }, (r.case ? "CASE · " : r.unsorted ? "UNSORTED · " : "") + (r.state || "").toUpperCase()))))
        : el("p", { class: "goal-meta" }, "No runs yet."))).catch(() => {});

      // two independent columns (no row-aligned gaps); stacks to one column on narrow screens
      pc.replaceChildren(lead("DASHBOARD · OSINT NODE"), await gridRow(), targetBar(openTool, { value: S.target || "" }), el("div", { class: "lage-cols" },
        el("div", { class: "lage-col" }, svcBox, tsBox, aBox),
        el("div", { class: "lage-col" }, resBox, vBox, runsBox, logBox)));
    },
  };
  const groupOf = (path) => ({ Personen: "personen", Organisationen: "organisationen", Leads: "leads" }[path.split("/")[0]] || "personen");

  function renderInfo(pc) {
    const node = S.config?.node || {};
    const ts = S.overview?.tailscale || {};
    pc.replaceChildren(lead("Node, paths, interfaces"), el("div", { class: "info-grid" },
      el("div", { class: "kv" }, el("h3", {}, "NODE"), el("dl", {},
        el("dt", {}, "Hostname"), el("dd", {}, node.hostname), el("dt", {}, "Container"), el("dd", {}, [node.ct ? `CT ${node.ct}` : "", node.host, node.distro].filter(Boolean).join(" · ") || "—"),
        el("dt", {}, "Tailnet"), el("dd", {}, [node.tailnet_dns, node.tailnet_ip].filter(Boolean).join(" · ") || "—"), el("dt", {}, "LAN"), el("dd", {}, node.lan_dns || "—"))),
      el("div", { class: "kv" }, el("h3", {}, "PATHS"), el("dl", {}, Object.entries(node.paths || {}).flatMap(([k, v]) => [el("dt", {}, k), el("dd", {}, el("code", {}, v))]))),
      el("div", { class: "kv" }, el("h3", {}, "API + MCP"), el("dl", {},
        el("dt", {}, "REST-API"), el("dd", {}, el("a", { href: "/api/docs", target: "_blank" }, "/api/docs"), "  ·  /api/v1/openapi.json"),
        el("dt", {}, "MCP (stdio)"), el("dd", {}, el("code", {}, mcpCommand())), el("dd", {}, copyBtn(mcpCommand(), "COPY MCP")))),
      el("div", { class: "kv" }, el("h3", {}, "TAILSCALE SERVE"), el("pre", { class: "out" }, ts.serve_text || (ts.serve || []).map((s) => `${s.kind} ${s.port} → ${s.target}`).join("\n") || "—"))));
  }
  const mcpCommand = () => `tailscale ssh root@${nodeCfg().hostname || "<node>"} /opt/osint/bin/opsat-mcp`;

  // ================= ARSENAL =================
  views.arsenal = {
    // GHO-33b: HISTORY is its own nav entry (after ARSENAL); UTILITIES and APP STORE stay as tabs.
    tabs: [{ id: "tools", label: "TOOLS" }, { id: "werkzeuge", label: "UTILITIES" }, { id: "store", label: "APP STORE" }],
    async render(pc, tab, arg) {
      if (tab === "tools") return renderTools(pc, arg);
      if (tab === "runs") return renderRuns(pc, arg);
      if (tab === "store") return renderStore(pc, arg);
      if (tab === "werkzeuge") return renderWerkzeuge(pc, arg);
      return renderTools(pc, arg);
    },
  };

  views.history = { async render(pc, tab, arg) { return renderRuns(pc, arg); } };

  // ---------- TOOLS: installed CLI tools by OSINT phase (tools/manifest.json) ----------
  // Forms + run history only for GUI-less CLI tools; web UIs get a detail page with OPEN.
  const RUN_ST = { running: "pending", done: "live", failed: "down", timeout: "down", killed: "down" };
  const when = (iso) => (iso ? iso.slice(0, 16).replace("T", " ") : "");
  const clickRow = (onopen, ...kids) => el("li", { class: "goal clickable", tabindex: 0, role: "link", onclick: onopen,
    onkeydown: (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onopen(); } } }, ...kids);
  const linkOrText = (v) => (typeof v === "string" && /^https?:\/\/\S+$/.test(v)
    ? el("a", { href: v, target: "_blank", rel: "noopener noreferrer" }, v) : String(v ?? ""));

  const SVC_LABEL = { running: "RUNNING", stopped: "STOPPED", failed: "FAILED" };
  async function renderTools(pc, arg) {
    if (arg) return renderToolDetail(pc, arg);
    const d = await api("/tools");
    const tools = d.tools.filter((t) => t.kind !== "web");   // HARD RULE: no web UIs in ARSENAL
    // GHO-33b: no TARGET box here (DASHBOARD has it); every entry is a form.
    const parts = [lead(`TOOLS · ${tools.length} FORMS · WEB UIS ARE IN THE DASHBOARD GRID`)];
    for (const ph of d.phases) {
      const items = tools.filter((t) => t.phase === ph.id);
      if (!items.length) continue;
      parts.push(el("h3", { class: "phase-h" }, ph.label.toUpperCase(), el("span", { class: "phase-desc" }, ph.desc)),
        el("ul", { class: "goal-list tools" }, items.map((t) => clickRow(() => openTool(t.id, S.target || ""),
          bullet(t.runnable ? "live" : "local"),
          el("div", { class: "goal-main" },
            el("div", { class: "goal-top" }, el("h2", { class: "goal-title" }, t.name), el("span", { class: "led" }, t.version || "")),
            el("p", { class: "goal-sub clamp2" }, t.desc))))));
    }
    parts.push(el("h3", { class: "phase-h" }, "API + MCP"), el("div", { class: "kv" },
      el("p", { class: "goal-sub" }, "REST /api/v1 (OpenAPI) and MCP server for agents: status, dossiers, graph, tools, assistant."),
      el("div", { class: "cmd" }, el("code", {}, mcpCommand())),
      el("div", { class: "goal-actions" }, el("a", { class: "btn", href: "/api/docs", target: "_blank" }, "API DOCS"), copyBtn(mcpCommand(), "COPY MCP"))));
    pc.replaceChildren(...parts);
  }

  async function renderToolDetail(pc, id) {
    const t = await api(`/tools/${encodeURIComponent(id)}`);
    const back = el("div", { class: "row-between" }, lead(`${(t.phase || "").toUpperCase()} · CLI TOOL`),
      el("button", { class: "btn btn-sm", type: "button", onclick: () => go("arsenal", "tools") }, "‹ ALL TOOLS"));
    const dl = (rows) => el("dl", {}, rows.filter(([, v]) => v).flatMap(([k, v]) => [el("dt", {}, k), el("dd", {}, v)]));
    // One page: description (always visible: what, when, results), COMMANDS (collapsed), inline form, inline run result.
    const info = el("div", { class: "kv tool-detail" }, el("h3", {}, t.name),
      el("p", { class: "goal-sub" }, t.desc),
      t.when ? el("p", { class: "goal-meta rel" }, el("b", {}, "WHEN TO USE · "), t.when) : null,
      t.results ? el("p", { class: "goal-meta rel" }, el("b", {}, "RESULTS · "), t.results) : null,
      dl([["VERSION", t.version || "—"], ["DOCS", t.docs ? el("a", { href: t.docs, target: "_blank", rel: "noopener noreferrer" }, t.docs) : null],
        ["OUTPUT", t.runnable ? (t.parsed ? "Parsed into tables, raw output kept" : "Cleaned raw output") : null],
        ["TIMEOUT", t.runnable ? `${Math.round(t.timeout / 60)} min` : null]]),
      el("details", { class: "cmds" }, el("summary", {}, "COMMANDS"),
        dl([["BINARY", el("code", {}, t.bin)], ["USAGE", t.usage ? el("code", {}, t.usage) : null]]),
        el("div", { class: "goal-actions" }, el("button", { class: "btn", type: "button", onclick: () => O.ui.openHelp(t.bin) }, "HELP"))));
    const parts = [back, info];
    if (t.runnable) parts.push(toolForm(t));
    else parts.push(el("div", { class: "kv" }, el("h3", {}, "NO FORM"), el("p", { class: "goal-sub" }, t.reason)));
    if (t.recent?.length) parts.push(el("h3", { class: "phase-h" }, "RECENT RUNS"), runList(t.recent));
    pc.replaceChildren(...parts);
  }

  function toolForm(t) {
    const msg = el("div", {});
    const fields = t.inputs.map((i) => {
      let input;
      if (i.type === "choice") input = el("select", { name: i.name }, i.options.map((o) => el("option", { value: o.value, selected: o.value === i.default }, o.label)));
      else if (i.type === "file") input = el("input", { type: "file", name: i.name, required: !!i.required });
      else if (i.type === "int") input = el("input", { type: "number", name: i.name, min: i.min, max: i.max, value: i.default ?? "" });
      else input = el("input", { type: i.type === "email" ? "email" : "text", name: i.name, required: !!i.required, maxlength: 200,
        placeholder: i.placeholder || "", spellcheck: "false", autocapitalize: "off", autocomplete: "off" });
      return el("label", { class: "field" }, el("span", { class: "field-label" }, i.label), input);
    });
    const pre = S.prefill && S.prefill.tool === t.id ? S.prefill.target : (S.target || "");
    S.prefill = null;
    const first = fields[0]?.querySelector("input[type=text],input[type=email]");
    if (first && pre) first.value = pre;
    if (first) setTimeout(() => { first.focus(); first.select?.(); }, 0);
    const startBtn = el("button", { class: "btn btn-ink", type: "submit" }, `RUN ${t.name}`);
    const resultHost = el("div", { class: "inline-run" });
    const form = el("form", { class: "tool-form run-form" }, ...fields, el("div", { class: "goal-actions" }, startBtn));
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const body = { inputs: {} };
      for (const i of t.inputs) {
        const f = form.elements[i.name];
        if (i.type === "file") {
          const file = f.files[0];
          if (!file) { notice(msg, "Choose a file.", "warn"); return; }
          if (file.size > 25 * 1024 * 1024) { notice(msg, "File larger than 25 MB.", "warn"); return; }
          const b64 = await new Promise((res, rej) => { const r = new FileReader(); r.onload = () => res(String(r.result).split(",")[1] || ""); r.onerror = rej; r.readAsDataURL(file); });
          body.file = { filename: file.name, data_b64: b64 };
        } else if (f.value !== "") body.inputs[i.name] = i.type === "int" ? Number(f.value) : f.value.trim();
      }
      startBtn.disabled = true;
      try {
        const r = await api(`/tools/${encodeURIComponent(t.id)}/run`, { method: "POST", body }); O.ui.sfx?.("ok");
        msg.replaceChildren();
        const still = () => S.view === "arsenal" && S.tab === "tools" && S.arg === t.id && resultHost.isConnected;
        const done = liveRun(resultHost, r.id, still, { again: false });
        done.then(() => { startBtn.disabled = false; });
      } catch (err) { notice(msg, err.message, "err"); startBtn.disabled = false; }
    });
    return el("div", { class: "kv" }, el("h3", {}, "RUN"),
      el("p", { class: "goal-meta rel" }, t.inputs.some((i) => i.type === "own_host")
        ? "Runs on the node as an unprivileged job. Host, IP or a small network (/24 IPv4, /120 IPv6)."
        : "Runs on the node as an unprivileged job. Public OSINT only: targets you are allowed to research."), msg, form, resultHost);
  }

  function runList(items) {
    return el("ul", { class: "goal-list runs" }, items.map((r) => clickRow(() => go("arsenal", "runs", r.id),
      bullet(RUN_ST[r.state] || "unknown"),
      el("div", { class: "goal-main" },
        el("div", { class: "goal-top" }, el("span", { class: "kind" }, r.name), el("h2", { class: "goal-title" }, r.target), el("span", { class: "led" }, r.state.toUpperCase())),
        el("p", { class: "goal-meta" }, `${when(r.started)}${r.rows ? ` · ${r.rows} rows` : ""}`)))));
  }

  async function renderRuns(pc, arg) {
    if (arg) return renderRun(pc, arg);
    const items = await api("/runs?limit=100");
    pc.replaceChildren(lead(`RUN HISTORY · ${items.length} · EVERY RUN IS KEPT ON THE NODE`),
      items.length ? runList(items) : el("p", { class: "goal-meta rel" }, "No runs yet. Open a tool under TOOLS and press START."));
  }

  async function renderRun(pc, rid) {
    const head = el("div", { class: "row-between" }, lead("RUN"),
      el("div", { class: "goal-actions" }, el("button", { class: "btn btn-sm", type: "button", onclick: () => go("history") }, "‹ HISTORY")));
    const host = el("div", {});
    pc.replaceChildren(head, host);
    liveRun(host, rid, () => S.view === "arsenal" && S.tab === "runs" && S.arg === rid && pc.isConnected, { head });
  }

  /** Live run view (state, parsed tables, raw output) inside [host]; used on the run page and inline under a tool's form. Resolves when finished. */
  function liveRun(host, rid, still, { head = null, again = true } = {}) {
    const title = el("div", { class: "kv" });
    const out = el("pre", { class: "out job-out" });
    const raw = el("details", { class: "raw-out" }, el("summary", {}, "RAW OUTPUT"), out);
    const resHost = el("div", {});
    host.replaceChildren(title, resHost, raw);
    let first = true, first0 = null;
    return new Promise((resolve) => {
      const tick = async () => {
        if (!still()) return resolve();
        let r;
        try { r = await api(`/runs/${encodeURIComponent(rid)}`); }
        catch (err) { if (first) { host.replaceChildren(el("p", { class: "err" }, err.message)); return resolve(); } setTimeout(tick, 3000); return; }
        first = false;
        if (first0 === null) first0 = !r.running;   // already finished when opened: no push
        title.replaceChildren(el("h3", {}, `${r.name} · ${r.target}`),
          el("dl", {}, [["STATE", el("span", {}, bullet(RUN_ST[r.state] || "unknown"), " ", r.state.toUpperCase() + (r.rc != null && r.state !== "done" ? ` (code ${r.rc})` : ""))],
            ["STARTED", when(r.started)], ["COMMAND", el("code", {}, (r.command || []).join("  →  "))]].flatMap(([k, v]) => [el("dt", {}, k), el("dd", {}, v)])),
          again ? el("div", { class: "goal-actions" }, el("button", { class: "btn btn-sm", type: "button", onclick: () => go("arsenal", "tools", r.tool) }, "RUN AGAIN")) : null);
        const atEnd = out.scrollHeight - out.scrollTop - out.clientHeight < 40;
        out.textContent = r.output || (r.running ? "waiting for output …" : "(no output)");
        if (atEnd) out.scrollTop = out.scrollHeight;
        if (r.running) { raw.open = true; setTimeout(tick, 1500); return; }
        showResult(r, resHost);
        raw.open = false;   // raw output stays collapsible, results first
        if (!first0) notifyRun(r);
        O.ui.sfx?.(r.state === "done" ? "ok" : "error");
        resolve();
      };
      tick();
    });
  }

  function showResult(r, host) {
    const res = r.result || {};
    const a = r.assessment || { usefulness: "yellow", confidence: "low", line: res.summary || "", layout: "table", findings: [], strong: 0, weak: 0 };
    const light = el("div", { class: `traffic t-${a.usefulness}`, role: "status" },
      el("span", { class: "t-lamp", "aria-hidden": "true" }), el("strong", {}, LIGHT[a.usefulness] || a.usefulness.toUpperCase()),
      el("span", { class: "led" }, `CONFIDENCE ${a.confidence.toUpperCase()}`), el("span", { class: "t-line" }, a.line));
    const msg = el("div", {});
    const caseLine = el("span", { class: "goal-meta" }, r.case ? `CASE ${r.case.replace(/^Cases\//, "").replace(/\.md$/, "")}` : (r.unsorted ? "UNSORTED" : "NO CASE YET"));
    const analyzeBtn = el("button", { class: "btn btn-ink", type: "button", onclick: () => analyzePop(r, actions) }, "ANALYZE");
    const assign = el("button", { class: "btn", type: "button", onclick: async () => {
      const c = await pickCase("ASSIGN TO CASE"); if (!c) return;
      try { await api(`/runs/${encodeURIComponent(r.id)}/assign`, { method: "POST", body: { case: c } }); r.case = c; r.unsorted = false; showResult(r, host); notice(msg, "Assigned.", "ok"); }
      catch (err) { notice(msg, err.message, "err"); }
    } }, "ASSIGN TO CASE");
    const newCase = el("button", { class: "btn", type: "button", onclick: async () => {
      const c = await newCaseDialog(r.target || ""); if (!c) return;
      try { await api(`/runs/${encodeURIComponent(r.id)}/assign`, { method: "POST", body: { case: c.path } }); r.case = c.path; r.unsorted = false; showResult(r, host); notice(msg, `Case ${c.title} created.`, "ok"); }
      catch (err) { notice(msg, err.message, "err"); }
    } }, "NEW CASE FROM RESULT");
    const closeBtn = el("button", { class: "btn", type: "button", onclick: async () => {
      if (!r.case && !r.unsorted) {
        const v = await choiceDialog("CLOSE RESULT", "This run belongs to no case. Assign it, keep it as UNSORTED, or discard it?",
          [["assign", "ASSIGN", true], ["keep", "KEEP UNSORTED"], ["discard", "DISCARD"]]);
        if (!v) return;
        try {
          if (v === "assign") { const c = await pickCase("ASSIGN TO CASE"); if (!c) return; await api(`/runs/${encodeURIComponent(r.id)}/assign`, { method: "POST", body: { case: c } }); }
          if (v === "keep") await api(`/runs/${encodeURIComponent(r.id)}/assign`, { method: "POST", body: { case: null } });
          if (v === "discard") await api(`/runs/${encodeURIComponent(r.id)}/discard`, { method: "POST" });
        } catch (err) { notice(msg, err.message, "err"); return; }
      }
      go("arsenal", "tools");
    } }, "CLOSE");
    const actions = el("div", { class: "goal-actions result-actions" }, analyzeBtn, assign, newCase, closeBtn, caseLine);
    // existing: append the result to a dossier
    const pick = el("select", { "aria-label": "Dossier" }, el("option", { value: "" }, "loading …"));
    const G = { personen: "PERSONS", organisationen: "ORGANIZATIONS", leads: "LEADS" };
    api("/dossiers/all").then((all) => pick.replaceChildren(el("option", { value: "" }, "— choose dossier —"),
      ...Object.keys(G).map((g) => el("optgroup", { label: G[g] }, all.filter((d) => d.group === g).map((d) => el("option", { value: d.path }, d.title))))))
      .catch((err) => pick.replaceChildren(el("option", { value: "" }, err.message)));
    const save = el("button", { class: "btn btn-sm", type: "button", onclick: async () => {
      if (!pick.value) { notice(msg, "Choose a dossier.", "warn"); return; }
      if (!(await confirmDialog({ title: "SAVE TO DOSSIER", text: `Append this ${r.name} result to ${pick.value} (git commit in the vault)?`, ok: "SAVE" }))) return;
      try {
        const s = await api(`/runs/${encodeURIComponent(r.id)}/save`, { method: "POST", body: { path: pick.value } });
        msg.replaceChildren(notice(null, `Saved to ${s.path} · commit ${s.commit}`, "ok"),
          el("button", { class: "btn btn-sm", type: "button", onclick: () => go("dossiers", groupOf(s.path), s.path) }, "OPEN DOSSIER"));
      } catch (err) { notice(msg, err.message, "err"); }
    } }, "SAVE TO DOSSIER");
    host.replaceChildren(el("div", { class: "kv result-box" }, el("h3", {}, "RESULT"), light, actions, msg, ...findingsView(a),
      el("details", { class: "save-more" }, el("summary", {}, "SAVE TO DOSSIER"), el("div", { class: "save-row" }, pick, save))));
  }

  function renderWerkzeuge(pc, arg) {
    const W = O.werkzeuge;
    const cur = W.TOOLS.find((t) => t.id === arg) || W.TOOLS[0];
    const host = el("div", { class: "tool-host" });
    const picker = el("div", { class: "chip-row", role: "tablist" }, W.TOOLS.map((t) =>
      el("button", { class: "chip", type: "button", "aria-selected": String(t.id === cur.id), onclick: () => go("arsenal", "werkzeuge", t.id) }, t.label)));
    W.renderTool(host, cur);
    pc.replaceChildren(lead("Utilities · DNS, whois, EXIF and scrape run on the node, the rest in the browser"), picker, host);
  }

  // ================= DOSSIERS =================
  views.dossiers = {
    tabs: [{ id: "cases", label: "CASES" }, { id: "personen", label: "PERSONS" }, { id: "organisationen", label: "ORGANIZATIONS" }, { id: "leads", label: "LEADS" }, { id: "graph", label: "GRAPH" }],
    async render(pc, tab, arg) {
      if (tab !== "cases") S.case = null;
      if (tab === "cases") { S.dossier = null; return renderCases(pc, arg); }
      if (tab === "graph") { S.dossier = null; return O.graph.render(pc, arg); }
      if (arg === "neu") return renderNew(pc, tab);
      if (arg && arg.startsWith("edit:")) return renderEdit(pc, tab, arg.slice(5));
      if (arg) return renderDossier(pc, tab, arg);
      S.dossier = null;
      const [items, ents] = await Promise.all([api(`/dossiers?group=${tab}`), api(`/cases/entities?group=${tab}`).catch(() => [])]);
      const caseOf = Object.fromEntries(ents.map((e) => [e.path, e.case]));
      const list = el("ul", { class: "goal-list" });
      for (const d of items) {
        const lage = d.lage || d.status;
        const st = lage === "aktiv" ? "live" : lage === "geschlossen" ? "down" : "pending";
        list.append(el("li", { class: "goal clickable", tabindex: 0, onclick: () => go("dossiers", tab, d.path), onkeydown: (e) => { if (e.key === "Enter") go("dossiers", tab, d.path); } },
          bullet(st),
          el("div", { class: "goal-main" },
            el("div", { class: "goal-top" }, el("span", { class: "kind" }, d.codename || "—"), el("h2", { class: "goal-title" }, d.title), el("span", { class: "led" }, (d.confidence || "").toUpperCase())),
            el("p", { class: "goal-meta" }, `${caseOf[d.path] ? "CASE " + caseName(caseOf[d.path]) : "NO CASE"}  ·  ${d.path}  ·  ${fmt.time(d.mtime)}  ·  ${lage || "—"}${d.review ? "  ·  " + d.review.toUpperCase() : ""}`))));
      }
      pc.replaceChildren(
        el("div", { class: "row-between" }, lead(`${({ personen: "PERSONS", organisationen: "ORGANIZATIONS", leads: "LEADS" })[tab] || tab.toUpperCase()} · ${items.length} DOSSIERS`),
          el("button", { class: "btn btn-ink", type: "button", onclick: () => go("dossiers", tab, "neu") }, "+ NEW")),
        items.length ? list : el("p", { class: "goal-meta rel" }, "No dossiers in this group yet."));
    },
  };

  // ---------- CASES (GHO-33) ----------
  const caseName = (p) => (p || "").replace(/^Cases\//, "").replace(/\.md$/, "");
  const caseNoteBody = (content) => {
    const m = (content || "").match(/^---\n[\s\S]*?\n---\n?/);
    return m ? content.slice(m[0].length) : (content || "");
  };
  async function renderCases(pc, arg) {
    if (arg) return renderCase(pc, arg.split("|")[0], arg.split("|")[1] || "overview");
    const [cs, un] = await Promise.all([api("/cases"), api("/cases/runs?unsorted=true")]);
    const LG = { aktiv: "live", ruhend: "pending", geschlossen: "down", archiviert: "local" };
    pc.replaceChildren(
      el("div", { class: "row-between" }, lead(`CASES · ${cs.length}`),
        el("button", { class: "btn btn-ink", type: "button", onclick: async () => { const c = await newCaseDialog(); if (c) go("dossiers", "cases", c.path); } }, "+ NEW CASE")),
      cs.length ? el("ul", { class: "goal-list" }, cs.map((c) => clickRow(() => go("dossiers", "cases", c.path), bullet(LG[c.lage] || "unknown"),
        el("div", { class: "goal-main" }, el("div", { class: "goal-top" }, el("span", { class: "kind" }, c.type.toUpperCase()), el("h2", { class: "goal-title" }, c.title), el("span", { class: "led" }, c.lage.toUpperCase())),
          el("p", { class: "goal-meta" }, `${c.status.toUpperCase()} · ${fmt.time(c.mtime)}`)))))
        : el("p", { class: "goal-meta rel" }, "No cases yet. Create one, or use NEW CASE FROM RESULT after a run."),
      el("h3", { class: "phase-h" }, `UNSORTED · ${un.length} RUNS KEPT WITHOUT A CASE`), un.length ? runList(un) : el("p", { class: "goal-meta" }, "None."),
      el("h3", { class: "phase-h" }, "ENTITY TYPES"), el("div", { class: "chip-row" },
        ["personen", "organisationen", "leads"].map((g) => el("button", { class: "chip", type: "button", onclick: () => go("dossiers", g) }, { personen: "PERSONS", organisationen: "ORGANIZATIONS", leads: "LEADS" }[g]))));
  }

  async function renderCase(pc, path, tab) {
    const c = (await api("/cases")).find((x) => x.path === path);
    if (!c) { pc.replaceChildren(el("p", { class: "err" }, "Case not found."), el("button", { class: "btn", type: "button", onclick: () => go("dossiers", "cases") }, "‹ CASES")); return; }
    S.case = path;
    const TABS = [["overview", "OVERVIEW"], ["entities", "ENTITIES"], ["graph", "GRAPH"], ["runs", "TOOL RUNS"]];
    const bar = el("div", { class: "chip-row case-tabs", role: "tablist" }, TABS.map(([id, l]) =>
      el("button", { class: "chip", type: "button", role: "tab", "aria-selected": String(id === tab), onclick: () => go("dossiers", "cases", `${path}|${id}`) }, l)));
    const head = el("div", { class: "row-between" }, lead(`CASE · ${c.title}`), el("div", { class: "goal-actions" },
      el("button", { class: "btn btn-ink", type: "button", onclick: () => { S.case = path; O.ask({ prompt: `Give me the state of case ${c.title}: open questions and next steps.`, case: path, dossier: null }); } }, "ASSISTANT"),
      el("button", { class: "btn btn-sm", type: "button", onclick: () => go("dossiers", "cases") }, "‹ CASES")));
    const body = el("div", {});
    pc.replaceChildren(head, bar, body);
    const msg = el("div", {});
    if (tab === "overview") {
      let note = null;
      try { note = await api(`/dossiers/read?path=${encodeURIComponent(path)}`); }
      catch (err) { note = { error: err.message }; }
      let etag = note.etag || null;
      const title = el("input", { type: "text", value: c.title, maxlength: 120, "aria-label": "Title" });
      const lage = el("select", { "aria-label": "Lage" }, ["aktiv", "ruhend", "geschlossen", "archiviert"].map((x) => el("option", { value: x, selected: x === c.lage ? "" : null }, x.toUpperCase())));
      const status = el("select", { "aria-label": "Status" }, ["draft", "reviewed"].map((x) => el("option", { value: x, selected: x === c.status ? "" : null }, x.toUpperCase())));
      const preview = el("article", { class: "md case-body", tabindex: 0, "aria-label": "Overview and notes" });
      const ta = el("textarea", { class: "editor case-body-edit", spellcheck: "false", hidden: true, "aria-label": "Overview and notes markdown" });
      ta.value = caseNoteBody(note.content || "");
      let bodyDirty = false;
      const paint = () => { preview.innerHTML = MD.render(ta.value); };
      paint();
      ta.addEventListener("input", () => { bodyDirty = true; paint(); });
      preview.addEventListener("click", async (e) => {
        const a = e.target.closest("a.wikilink");
        if (!a) return;
        e.preventDefault();
        const hit = await resolveWiki(a.dataset.wiki);
        if (hit && /^(Personen|Organisationen|Leads)\//.test(hit.path)) go("dossiers", groupOf(hit.path), hit.path);
        else if (hit) notice(preview, `${hit.path}: ${hit.snippet}`);
        else notice(preview, `“${a.dataset.wiki}” is not a dossier in the vault (yet).`, "warn");
      });
      const editBtn = el("button", { class: "btn btn-sm", type: "button", onclick: () => {
        ta.hidden = !ta.hidden;
        editBtn.textContent = ta.hidden ? "EDIT NOTES" : "HIDE EDITOR";
        if (!ta.hidden) ta.focus();
      } }, "EDIT NOTES");
      const save = el("button", { class: "btn btn-ink", type: "button", onclick: async () => {
        const payload = { path, title: title.value.trim(), lage: lage.value, status: status.value };
        if (bodyDirty) { payload.body = ta.value; payload.etag = etag; }
        try {
          const r = await api("/cases", { method: "PUT", body: payload });
          if (r.etag) etag = r.etag;
          if (r.status && [...status.options].some((o) => o.value === r.status)) status.value = r.status;
          if (typeof r.body === "string") { ta.value = r.body; bodyDirty = false; paint(); }
          notice(msg, "Saved (git commit).", "ok");
        } catch (err) { notice(msg, err.message, "err"); }
      } }, "SAVE");
      const recent = (S.overview?.vault?.recent || []).filter((r) => (r.files || []).includes(path)).slice(0, 8);
      body.replaceChildren(el("div", { class: "kv tool-form" }, el("h3", {}, "OVERVIEW"),
        el("label", { class: "field" }, el("span", { class: "field-label" }, "TITLE"), title),
        el("label", { class: "field" }, el("span", { class: "field-label" }, "LAGE"), lage),
        el("label", { class: "field" }, el("span", { class: "field-label" }, "STATUS"), status),
        el("p", { class: "goal-meta" }, `TYPE ${c.type.toUpperCase()} · ${c.path}`), el("div", { class: "goal-actions" }, save), msg),
        el("div", { class: "kv case-notes" }, el("h3", {}, "NOTES"),
          note.error ? el("p", { class: "err" }, note.error) : preview,
          note.error ? null : el("div", { class: "goal-actions" }, editBtn),
          note.error ? null : ta),
        el("div", { class: "kv" }, el("h3", {}, "RECENT CHANGES"), recent.length ? el("ul", { class: "mini-list" }, recent.map((r) => el("li", {}, el("span", { class: "mono" }, fmt.time(r.date)), el("span", {}, r.subject))))
          : el("p", { class: "goal-meta" }, `Last change ${fmt.time(c.mtime)}.`)));
    } else if (tab === "entities") {
      const es = await api(`/cases/entities?case=${encodeURIComponent(path)}`);
      const all = await api("/cases/entities");
      const addSel = el("select", { "aria-label": "Entity" }, el("option", { value: "" }, "— add entity —"), all.filter((e) => e.case !== path).map((e) => el("option", { value: e.path }, `${e.title} (${e.type})`)));
      const add = el("button", { class: "btn", type: "button", onclick: async () => {
        if (!addSel.value) return;
        try { await api("/cases/entities/assign", { method: "POST", body: { path: addSel.value, case: path } }); go("dossiers", "cases", `${path}|entities`); } catch (err) { notice(msg, err.message, "err"); }
      } }, "ADD");
      body.replaceChildren(es.length ? el("ul", { class: "goal-list" }, es.map((e) => clickRow(() => go("dossiers", e.group, e.path), bullet("live"),
        el("div", { class: "goal-main" }, el("div", { class: "goal-top" }, el("span", { class: "kind" }, e.type.toUpperCase()), el("h2", { class: "goal-title" }, e.title)), el("p", { class: "goal-meta" }, e.path)))))
        : el("p", { class: "goal-meta rel" }, "No entities in this case yet."), el("div", { class: "save-row" }, addSel, add), msg);
    } else if (tab === "graph") {
      await O.graph.render(body, null, { case: path });
    } else {
      const rs = await api(`/cases/runs?case=${encodeURIComponent(path)}`);
      body.replaceChildren(rs.length ? runList(rs) : el("p", { class: "goal-meta rel" }, "No tool runs in this case. Run a tool and press ASSIGN TO CASE."));
    }
  }

  // PROPOSE lines from the assistant become confirm buttons (the user confirms each one)
  function proposals(text) {
    const out = [];
    for (const m of (text || "").matchAll(/^\s*PROPOSE:\s*(set_lage|set_status|set_title|assign_entity|assign_run)\s*\|\s*([^|\n]+?)\s*\|\s*([^\n]*?)\s*$/gm)) {
      const [, action, target, value] = m;
      const b = el("button", { class: "btn btn-sm", type: "button", onclick: async () => {
        if (!(await confirmDialog({ title: "APPLY PROPOSAL", text: `${action} · ${target} → ${value || "none"}`, ok: "APPLY" }))) return;
        try { await api("/assistant/apply", { method: "POST", body: { action, target, value: value || null } }); b.disabled = true; b.textContent = "APPLIED"; }
        catch (err) { b.textContent = "FAILED: " + err.message; }
      } }, `CONFIRM: ${action} ${caseName(target)} → ${caseName(value) || "none"}`);
      out.push(b);
    }
    return out.length ? el("div", { class: "goal-actions proposals" }, out) : null;
  }

  async function resolveWiki(name) {
    const hits = await api(`/dossiers/search?q=${encodeURIComponent(name)}&limit=10`);
    return hits.find((h) => h.name.toLowerCase() === name.toLowerCase()) || null;
  }

  // Briefing layout: DOSSIER frame · portrait + section bars (left) · section text
  // and section media (right). Stacks on narrow screens.
  const IMG_RE = /!\[\[([^\]|]+\.(?:png|jpe?g|gif|webp))(?:\|[^\]]*)?\]\]|!\[[^\]]*\]\(([^)\s]+\.(?:png|jpe?g|gif|webp))\)/gi;
  const imagesIn = (text) => [...(text || "").matchAll(IMG_RE)].map((m) => m[1] || decodeURIComponent(m[2]));
  const imgTag = (name, cls) => el("img", { class: cls, alt: name, loading: "lazy", src: "/api/v1/media?path=" + encodeURIComponent("Medien/" + name.split("/").pop()) });

  function splitSections(content) {
    let fm = "", body = content || "";
    const m = body.match(/^---\n[\s\S]*?\n---\n?/);
    if (m) { fm = m[0]; body = body.slice(m[0].length); }
    const parts = body.split(/^(?=## )/m);
    const out = [];
    const intro = parts[0].startsWith("## ") ? "" : parts.shift();
    out.push({ id: "overview", title: "OVERVIEW", md: fm + intro });
    for (const p of parts) {
      const nl = p.indexOf("\n");
      const title = (nl < 0 ? p : p.slice(0, nl)).replace(/^##\s+/, "").trim();
      out.push({ id: "s" + out.length, title: title.toUpperCase(), md: nl < 0 ? "" : p.slice(nl + 1) });
    }
    return out;
  }

  async function renderDossier(pc, tab, path) {
    const d = await api(`/dossiers/read?path=${encodeURIComponent(path)}`);
    S.dossier = path;
    const sections = splitSections(d.content);
    const all = imagesIn(d.content);
    const fmPortrait = (d.content.match(/^(?:portrait|bild|image):\s*["']?([^"'\n]+\.(?:png|jpe?g|gif|webp))/mi) || [])[1];
    const portrait = fmPortrait || all.find((n) => /face|portrait|gesicht/i.test(n)) || all[0];
    const title = (d.content.match(/^# (.+)$/m) || [])[1] || d.name || path;
    const codename = (d.content.match(/^codename:\s*(.+)$/m) || [])[1];

    const text = el("article", { class: "md brief-text", tabindex: 0 });
    const media = el("div", { class: "brief-media" });
    const bars = el("div", { class: "brief-sections", role: "tablist", "aria-label": "Sections" });
    text.addEventListener("click", async (e) => {
      const a = e.target.closest("a.wikilink");
      if (!a) return;
      e.preventDefault();
      const hit = await resolveWiki(a.dataset.wiki);
      if (hit && /^(Personen|Organisationen|Leads)\//.test(hit.path)) go("dossiers", groupOf(hit.path), hit.path);
      else if (hit) notice(text, `${hit.path}: ${hit.snippet}`);
      else notice(text, `“${a.dataset.wiki}” is not a dossier in the vault (yet).`, "warn");
    });
    function show(i) {
      const sec = sections[i];
      bars.querySelectorAll(".brief-bar[role=tab]").forEach((b, k) => b.setAttribute("aria-selected", String(k === i)));
      text.innerHTML = MD.render(sec.md);
      text.scrollTop = 0;
      const imgs = imagesIn(sec.md);
      media.replaceChildren(el("div", { class: "brief-media-head" }, el("span", {}, `MEDIA · ${sec.title}`), el("span", {}, imgs.length ? `${imgs.length}` : "—")),
        imgs.length ? el("div", { class: "brief-media-grid" }, imgs.slice(0, 4).map((n) => el("a", { href: "/api/v1/media?path=" + encodeURIComponent("Medien/" + n.split("/").pop()), target: "_blank", rel: "noopener" }, imgTag(n, "brief-img"))))
          : el("div", { class: "brief-ph" }, el("span", {}, "NO MEDIA FOR THIS SECTION"),
            el("button", { class: "btn btn-sm", type: "button", onclick: () => go("dossiers", "graph", d.name) }, "SHOW IN GRAPH")));
      document.dispatchEvent(new CustomEvent("opsat:section"));
    }
    sections.forEach((sec, i) => bars.append(el("button", { class: "brief-bar", type: "button", role: "tab", onclick: () => show(i) }, sec.title)));
    const act = (label, fn, cls = "") => el("button", { class: `brief-bar brief-act ${cls}`, type: "button", onclick: fn }, label);
    bars.append(el("div", { class: "brief-sep", "aria-hidden": "true" }),
      act("EDIT", () => go("dossiers", tab, "edit:" + path)),
      act("SUMMARIZE", () => O.ask({ mode: "summarize", dossier: path })),
      act("EXPORT .MD", () => {
        const a = el("a", { href: URL.createObjectURL(new Blob([d.content], { type: "text/markdown" })), download: path.split("/").pop() });
        document.body.append(a); a.click(); setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 500);
      }),
      act("DELETE", async () => {
        if (!(await confirmDialog({ title: "DELETE DOSSIER", text: `Delete ${path}? This is a git commit in the vault and can be restored there.`, typeWord: "DELETE", ok: "DELETE" }))) return;
        try { await api("/dossiers/delete", { method: "POST", body: { path, confirm: "LÖSCHEN" } }); go("dossiers", tab); }
        catch (err) { notice(pc, err.message, "err"); }
      }),
      act("◀ CLOSE", () => go("dossiers", tab), "brief-close"));

    const portraitBox = el("div", { class: "brief-portrait" + (portrait ? "" : " empty") },
      portrait ? imgTag(portrait, "brief-portrait-img") : el("div", { class: "brief-ph" }, el("span", { class: "brief-ph-mark", "aria-hidden": "true" }, "?"), el("span", {}, "NO PHOTO")));
    const frame = el("section", { class: "brief" },
      el("header", { class: "brief-title" }, el("span", { class: "brief-tag" }, "DOSSIER"),
        el("span", { class: "brief-name dossier-title" }, codename ? `${codename.trim()} · ${title}` : title),
        el("span", { class: "brief-meta" }, `${path} · modified ${fmt.time(d.mtime)}`)),
      el("div", { class: "brief-grid" },
        el("div", { class: "brief-left" }, portraitBox, bars),
        el("div", { class: "brief-right" }, text, media)));
    pc.replaceChildren(frame);
    show(0);
  }

  async function renderEdit(pc, tab, path) {
    const d = await api(`/dossiers/read?path=${encodeURIComponent(path)}`);
    S.dossier = path;
    const ta = el("textarea", { class: "editor", spellcheck: "false", "aria-label": "Markdown" });
    ta.value = d.content;
    const msg = el("input", { type: "text", class: "msg", placeholder: `Commit message (optional)`, maxlength: 200 });
    const preview = el("article", { class: "md preview", hidden: true });
    let dirty = false;
    ta.addEventListener("input", () => { dirty = true; });
    ta.addEventListener("keydown", (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key === "s") { e.preventDefault(); save(); }
      if (e.key === "Tab") { e.preventDefault(); const s = ta.selectionStart; ta.setRangeText("  ", s, ta.selectionEnd, "end"); }
    });
    async function save() {
      if (!(await confirmDialog({ title: "SAVE", text: `Save ${path} and commit to the vault?`, ok: "SAVE" }))) return;
      try {
        const r = await api("/dossiers", { method: "PUT", body: { path, content: ta.value, etag: d.etag, message: msg.value || null } });
        dirty = false;
        go("dossiers", tab, path).then(() => notice($("#pc"), r.changed ? `Saved · commit ${r.commit}` : "No change.", "ok"));
      } catch (err) { notice(pc, err.message, "err"); }
    }
    const $ = O.$;
    const bar = el("div", { class: "toolbar" },
      el("button", { class: "btn", type: "button", onclick: async () => { if (!dirty || await confirmDialog({ title: "DISCARD", text: "Discard unsaved changes?", ok: "DISCARD" })) go("dossiers", tab, path); } }, "CANCEL"),
      el("button", { class: "btn", type: "button", onclick: (e) => {
        preview.hidden = !preview.hidden; ta.hidden = !preview.hidden;
        if (!preview.hidden) preview.innerHTML = MD.render(ta.value);
        e.currentTarget.textContent = preview.hidden ? "PREVIEW" : "EDITOR";
      } }, "PREVIEW"),
      el("button", { class: "btn btn-ink", type: "button", onclick: save }, "SAVE"));
    pc.replaceChildren(bar, el("p", { class: "goal-meta rel" }, `EDIT · ${path} · Ctrl+S saves · relations: relations in frontmatter`), el("div", { class: "kv md-box" }, ta, preview), msg);
    ta.focus();
  }

  async function renderNew(pc, tab) {
    const t = await api("/dossiers/templates");
    const title = el("input", { type: "text", spellcheck: "false", placeholder: "Title / file name", maxlength: 120 });
    const tpl = el("select", {}, t.templates.map((n) => el("option", { value: n, selected: n === t.defaults[tab] }, n.replace(/\.md$/, ""))));
    const form = el("form", { class: "tool-form" },
      el("label", { class: "field" }, el("span", { class: "field-label" }, "Title"), title),
      el("label", { class: "field" }, el("span", { class: "field-label" }, "Template"), tpl),
      el("div", { class: "form-actions" },
        el("button", { class: "btn", type: "button", onclick: () => go("dossiers", tab) }, "CANCEL"),
        el("button", { class: "btn btn-ink", type: "submit" }, "CREATE")));
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      if (!(await confirmDialog({ title: "NEW DOSSIER", text: `Create “${title.value}” in ${tab.toUpperCase()} (git commit)?`, ok: "CREATE" }))) return;
      try { const r = await api("/dossiers", { method: "POST", body: { group: tab, title: title.value, template: tpl.value } }); go("dossiers", tab, "edit:" + r.path); }
      catch (err) { notice(pc, err.message, "err"); }
    });
    pc.replaceChildren(lead(`NEW DOSSIER · ${tab.toUpperCase()}`), el("div", { class: "kv tool" }, form));
    title.focus();
  }

  // ================= ASSISTENT =================
  views.assistent = {
    tabs: [{ id: "chat", label: "CHAT" }, { id: "suche", label: "SEARCH" }, { id: "hilfe", label: "HELP" }],
    async render(pc, tab, arg) {
      O.onChat = null;
      if (tab === "suche") return renderSearch(pc, arg);
      if (tab === "hilfe") return renderHelp(pc);
      const log = el("div", { class: "chat", "aria-live": "polite" });
      const draw = () => {
        log.replaceChildren(...(S.chat.length ? S.chat.map((m) => el("div", { class: `msg msg-${m.role}` },
          el("span", { class: "msg-who" }, m.role === "user" ? `YOU${m.label ? " · " + m.label : ""}` : `${S.overview?.assistant?.name || "OVERWATCH"}${m.pending ? " · THINKING …" : ""}`),
          m.role === "assistant" ? el("div", { class: "md", html: MD.render(m.text || "…") }) : el("p", {}, m.text),
          m.role === "assistant" && !m.pending ? proposals(m.text) : null)) :
          [el("p", { class: "goal-meta" }, "No questions yet. Press / or type below.")]));
        log.scrollTop = log.scrollHeight;
        pc.parentElement.scrollTop = pc.parentElement.scrollHeight;
      };
      O.onChat = () => { if (S.view === "assistent" && S.tab === "chat") draw(); };
      const input = el("input", { type: "text", spellcheck: "false", placeholder: "Ask · search … · def … · sum · go …", maxlength: 4000 });
      const form = el("form", { class: "tool-form inline chat-input" }, input, el("button", { class: "btn btn-ink", type: "submit" }, "SEND"));
      form.addEventListener("submit", (e) => { e.preventDefault(); const v = input.value; input.value = ""; O.runCommand(v); });
      const a = S.overview?.assistant || {};
      pc.replaceChildren(
        el("div", { class: "row-between" }, lead(a.provider === "xai" ? `${a.name || "OVERWATCH"} · GROK ${a.active_model || "—"} VIA xAI · CONTENT GOES TO api.x.ai · FALLBACK ${a.model || "—"}` : `${a.name || "OVERWATCH"} · MODEL ${a.model || "—"} · LOCAL ON CPU`),
          el("button", { class: "btn btn-sm", type: "button", onclick: () => { S.chat = []; sessionStorage.removeItem("opsat-chat"); draw(); } }, "CLEAR")),
        S.case ? el("p", { class: "goal-meta rel" }, `Case context: ${caseName(S.case)} (read only; changes are proposals you confirm)`) : (S.dossier ? el("p", { class: "goal-meta rel" }, `Context: ${S.dossier}`) : null), log, form);
      draw();
      input.focus();
    },
  };

  async function renderSearch(pc, q) {
    const input = el("input", { type: "search", spellcheck: "false", placeholder: "Search term", value: q || "" });
    const form = el("form", { class: "tool-form inline" }, input, el("button", { class: "btn btn-ink", type: "submit" }, "SEARCH"));
    form.addEventListener("submit", (e) => { e.preventDefault(); go("assistent", "suche", input.value.trim()); });
    const out = el("div", {});
    pc.replaceChildren(lead("FULL-TEXT SEARCH · DOSSIERS AND ARSENAL"), form, out);
    if (!q || q.length < 2) return;
    const r = await api(`/search?q=${encodeURIComponent(q)}`);
    const list = el("ul", { class: "goal-list" });
    for (const h of r.dossiers) {
      const open = /^(Personen|Organisationen|Leads)\//.test(h.path) ? () => go("dossiers", groupOf(h.path), h.path) : null;
      list.append(el("li", { class: "goal" + (open ? " clickable" : ""), onclick: open },
        bullet("local"), el("div", { class: "goal-main" }, el("div", { class: "goal-top" }, el("span", { class: "kind" }, h.folder), el("h2", { class: "goal-title" }, h.name)), el("p", { class: "goal-meta" }, h.snippet))));
    }
    for (const t of r.arsenal) {
      list.append(el("li", { class: "goal" }, bullet("local"), el("div", { class: "goal-main" }, el("div", { class: "goal-top" }, el("span", { class: "kind" }, "ARSENAL"), el("h2", { class: "goal-title" }, t.name)), el("p", { class: "goal-sub" }, t.desc), t.example ? el("div", { class: "cmd" }, el("code", {}, t.example)) : null), t.example ? el("div", { class: "goal-actions" }, copyBtn(t.example)) : null));
    }
    out.replaceChildren(el("p", { class: "goal-meta rel" }, `${r.dossiers.length + r.arsenal.length} hits for “${q}”`), list);
  }

  function renderHelp(pc) {
    const rows = [
      ["/", "Open the input line (anywhere, except while typing)"], ["Esc", "Close the input line"],
      ["Select text", "EXPLAIN or SUMMARIZE"], ["search <term>", "Full-text search in dossiers and arsenal"],
      ["def <term>", "Short definition"], ["sum", "Summarize the open dossier"], ["go <section>", "e.g. go graph, go keys, go utilities"],
      ["Ctrl+S", "Save in the dossier editor"],
    ];
    pc.replaceChildren(lead("USAGE"), el("div", { class: "kv" }, el("dl", { class: "keys" }, rows.flatMap(([k, v]) => [el("dt", {}, el("kbd", {}, k)), el("dd", {}, v)]))),
      el("p", { class: "goal-meta rel" }, "The assistant knows the dashboard and searches the vault, but can be wrong. Check its answers."));
  }

  // ================= EINSTELLUNGEN =================
  views.einstellungen = {
    tabs: [{ id: "tailscale", label: "TAILSCALE" }, { id: "dienste", label: "SERVICES" }, { id: "schluessel", label: "KEYS" }, { id: "modell", label: "AI" }, { id: "push", label: "NOTIFICATIONS" }, { id: "grid", label: "GRID" }, { id: "oberflaeche", label: "DISPLAY" }, { id: "system", label: "SYSTEM" }],
    async render(pc, tab) {
      return ({ tailscale: setTailscale, dienste: setUnits, schluessel: setKeys, modell: setModel, push: setPush, grid: setGrid, oberflaeche: setInterface, system: setSystem }[tab] || setTailscale)(pc);
    },
  };

  async function setTailscale(pc) {
    const ts = await api("/settings/tailscale");
    const mins = el("select", { "aria-label": "Duration" }, [2, 5, 10, 30].map((m) => el("option", { value: m, selected: m === 5 }, `${m} MIN`)));
    const downBtn = el("button", { class: "btn", type: "button", onclick: async () => {
      const ok = await confirmDialog({ title: "DISCONNECT TAILSCALE", text: `The node leaves the Tailnet for ${mins.value} minutes. This dashboard, GEV, ARTEX and Tailscale SSH are NOT reachable during that time (only via LAN/Proxmox console). It reconnects automatically afterwards.`, typeWord: "DISCONNECT", ok: "DISCONNECT" });
      if (!ok) return;
      try { const r = await api("/settings/tailscale/down", { method: "POST", body: { minutes: +mins.value, confirm: "DISCONNECT" } }); notice(pc, `Disconnecting in ${r.down_in_s}s, back in ${r.back_in_min} min.`, "warn"); }
      catch (err) { notice(pc, err.message, "err"); }
    } }, "DISCONNECT TEMPORARILY");
    pc.replaceChildren(lead("TAILSCALE · READ ONLY, EXCEPT DISCONNECT WITH AUTO-RETURN"), el("div", { class: "info-grid" },
      el("div", { class: "kv" }, el("h3", {}, "STATUS"), el("dl", {},
        el("dt", {}, "State"), el("dd", {}, ts.backend_state || ts.error || "—"),
        el("dt", {}, "Name"), el("dd", {}, ts.dns_name || "—"), el("dt", {}, "IPs"), el("dd", {}, (ts.ips || []).join("  ·  ")),
        el("dt", {}, "Tailnet"), el("dd", {}, `${ts.tailnet || "—"}  ·  MagicDNS ${ts.magic_dns ? "on" : "off"}`),
        el("dt", {}, "Version"), el("dd", {}, ts.version || "—"),
        ts.autoup_pending ? el("dd", { class: "notice-warn" }, "Auto-reconnect scheduled") : null)),
      el("div", { class: "kv" }, el("h3", {}, "SERVE"), el("pre", { class: "out" }, ts.serve_text || "—"),
        el("p", { class: "goal-meta" }, "Serve changes only via console. Never “tailscale serve reset”.")),
      el("div", { class: "kv span2" }, el("h3", {}, "CONNECTION"),
        el("p", { class: "goal-sub" }, "Disconnecting cuts access via the Tailnet. A systemd timer restores the connection after the chosen time."),
        el("div", { class: "toolbar" }, mins, downBtn))));
  }

  async function setUnits(pc) {
    const units = await api("/settings/units");
    const list = el("ul", { class: "goal-list" });
    for (const u of units) {
      const act = (action) => async () => {
        const ok = await confirmDialog({ title: `${action.toUpperCase()} · ${u.unit}`, text: u.self ? "The dashboard restarts and is gone for a few seconds." : `Really ${action} ${u.unit}?`, ok: action.toUpperCase() });
        if (!ok) return;
        try { const r = await api("/settings/units", { method: "POST", body: { unit: u.unit, action } }); notice(pc, `${u.unit}: ${action} ${r.ok ? "OK" : "ERROR " + r.detail}`, r.ok ? "ok" : "err"); setTimeout(() => setUnits(pc), u.self ? 4000 : 800); }
        catch (err) { notice(pc, err.message, "err"); }
      };
      list.append(el("li", { class: "goal" }, bullet(unitState(u)),
        el("div", { class: "goal-main" },
          el("div", { class: "goal-top" }, el("span", { class: "kind" }, u.enabled || ""), el("h2", { class: "goal-title" }, u.unit), el("span", { class: "led" }, `${u.active}/${u.sub}`)),
          el("p", { class: "goal-meta" }, `${u.description}${u.memory ? "  ·  RAM " + fmt.bytes(u.memory) : ""}`)),
        el("div", { class: "goal-actions" },
          el("button", { class: "btn btn-sm", type: "button", onclick: act("start") }, "START"),
          u.self ? null : el("button", { class: "btn btn-sm", type: "button", onclick: act("stop") }, "STOP"),
          el("button", { class: "btn btn-sm", type: "button", onclick: act("restart") }, "RESTART"))));
    }
    pc.replaceChildren(lead("SERVICES · ALLOWLISTED UNITS ONLY"), list);
  }

  async function setKeys(pc) {
    const stores = await api("/settings/keys");
    const boxes = stores.map((s) => {
      const rows = s.items.map((k) => {
        const btn = el("button", { class: "btn btn-sm", type: "button", onclick: () => keyForm(s, k.name) }, k.set ? "REPLACE" : "SET");
        return el("li", {}, bullet(k.set ? "live" : "unknown"), el("span", { class: "mono" }, k.name), el("span", { class: "grow mono" }, k.set ? `${k.masked}  (${k.length})` : "— empty —"), btn);
      });
      const add = s.kind === "env" ? el("button", { class: "btn btn-sm", type: "button", onclick: () => keyForm(s, "") }, "+ VARIABLE") : null;
      return el("div", { class: "kv span2" }, el("h3", {}, `${s.label} · ${s.file}`), el("p", { class: "goal-meta" }, s.note || ""),
        el("ul", { class: "mini-list" }, rows), add);
    });
    const formHost = el("div", {});
    function keyForm(store, name) {
      const nameIn = el("input", { type: "text", value: name, readonly: !!name, spellcheck: "false", placeholder: "VARIABLE_NAME" });
      const val = el("input", { type: "password", autocomplete: "new-password", spellcheck: "false", placeholder: "New value (never shown again)" });
      const restart = el("input", { type: "checkbox", checked: !!store.restart });
      const f = el("form", { class: "tool-form" },
        el("label", { class: "field" }, el("span", { class: "field-label" }, "Name"), nameIn),
        el("label", { class: "field" }, el("span", { class: "field-label" }, "Value"), val),
        store.restart ? el("label", { class: "check" }, restart, ` restart ${store.restart} afterwards`) : null,
        el("div", { class: "form-actions" }, el("button", { class: "btn", type: "button", onclick: () => formHost.replaceChildren() }, "CANCEL"), el("button", { class: "btn btn-ink", type: "submit" }, "SAVE")));
      f.addEventListener("submit", async (e) => {
        e.preventDefault();
        if (!(await confirmDialog({ title: "SET KEY", text: `Overwrite ${nameIn.value} in ${store.label}?`, ok: "SET" }))) return;
        try {
          const r = await api("/settings/keys", { method: "PUT", body: { store: store.id, name: nameIn.value.trim(), value: val.value, restart: restart.checked } });
          val.value = "";
          setKeys(pc).then(() => notice(pc, `${r.name} set: ${r.masked}`, "ok"));
        } catch (err) { notice(formHost, err.message, "err"); }
      });
      formHost.replaceChildren(el("div", { class: "kv tool" }, el("h3", {}, `${store.label} · ${name || "NEW"}`), f));
      (name ? val : nameIn).focus();
    }
    const artexBox = el("div", {});
    pc.replaceChildren(lead("API KEYS · VALUES ARE NEVER SHOWN IN CLEAR TEXT"), artexBox, formHost, el("div", { class: "info-grid" }, boxes));
    artexSetup(artexBox);
  }

  // ARTEX first-run token: only while ARTEX reports initialized:false.
  async function artexSetup(host) {
    let info;
    try { info = await api("/settings/artex-setup"); } catch { return; }
    if (!info.visible) { host.replaceChildren(); return; }
    let token = "";
    let shown = false;
    const val = el("span", { class: "grow mono artex-token" }, "••••••••••••••••");
    const mask = (t) => (t.length > 8 ? t.slice(0, 4) + "•".repeat(Math.max(4, t.length - 8)) + t.slice(-4) : "••••••••");
    const toggle = el("button", { class: "btn btn-sm", type: "button" }, "SHOW");
    const copy = el("button", { class: "btn btn-sm", type: "button" }, "COPY");
    const fetchToken = async () => {
      if (token) return token;
      const r = await api("/settings/artex-setup/token");
      token = r.token || "";
      return token;
    };
    toggle.addEventListener("click", async () => {
      try {
        await fetchToken();
        shown = !shown;
        val.textContent = shown ? token : mask(token);
        toggle.textContent = shown ? "HIDE" : "REVEAL";
        copy.hidden = false;
      } catch (err) { notice(host, err.message, "err"); }
    });
    copy.addEventListener("click", async (e) => {
      try { O.copyText(await fetchToken(), e.currentTarget); } catch (err) { notice(host, err.message, "err"); }
    });
    host.replaceChildren(el("div", { class: "kv span2 artex-setup" }, el("h3", {}, "ARTEX SETUP TOKEN"),
      el("p", { class: "goal-meta" }, "One-time token for the ARTEX first-run setup. Disappears as soon as ARTEX is initialized."),
      el("ul", { class: "mini-list" }, el("li", {}, bullet("pending"), el("span", { class: "mono" }, "TOKEN"), val, toggle, copy)),
      el("p", { class: "goal-meta" }, "Setup: ", el("a", { href: info.setup_url, target: "_blank", rel: "noopener" }, info.setup_url), "  ·  Tailnet only")));
  }

  async function setModel(pc) {
    const [m, as] = await Promise.all([api("/settings/models"), api("/settings/assistant")]);
    const save = async (body, msg) => {
      try { await api("/settings/assistant", { method: "PUT", body }); await O.refreshOverview(); await setModel(pc); notice(pc, msg, "ok"); }
      catch (err) { notice(pc, err.message, "err"); }
    };
    const provBtn = (id, label, text) => el("button", { class: as.provider === id ? "btn btn-ink" : "btn", type: "button", "aria-pressed": String(as.provider === id),
      onclick: async () => { if (as.provider !== id && await confirmDialog({ title: "PROVIDER", text, ok: "SWITCH" })) save({ provider: id }, `Provider: ${label}`); } }, label);
    const xm = el("select", {}, [...new Set([as.xai_model, ...(as.xai.models || [])])].map((id) => el("option", { value: id, selected: id === as.xai_model ? "" : null }, id)));
    xm.addEventListener("change", () => save({ xai_model: xm.value }, `xAI model: ${xm.value}`));
    const sp = el("textarea", { class: "editor prompt-edit", rows: 13, spellcheck: "false", maxlength: 4000 });
    sp.value = as.system_prompt;
    const spForm = el("form", { class: "tool-form" }, sp, el("div", { class: "form-actions" },
      el("button", { class: "btn", type: "button", onclick: async () => { if (await confirmDialog({ title: "SYSTEM PROMPT", text: "Reset to the default system prompt?", ok: "RESET" })) save({ reset_prompt: true }, "System prompt: default"); } }, "DEFAULT"),
      el("button", { class: "btn btn-ink", type: "submit" }, "SAVE")));
    spForm.addEventListener("submit", async (e) => { e.preventDefault(); if (await confirmDialog({ title: "SYSTEM PROMPT", text: "Save the system prompt for both providers?", ok: "SAVE" })) save({ system_prompt: sp.value }, "System prompt saved"); });
    const nameIn = el("input", { type: "text", spellcheck: "false", maxlength: 32, value: as.name || "", placeholder: as.default_name || "OVERWATCH", "aria-label": "Assistant name" });
    const nameForm = el("form", { class: "tool-form inline" }, nameIn, el("button", { class: "btn btn-ink", type: "submit" }, "SAVE NAME"));
    nameForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const n = nameIn.value.trim();
      if (await confirmDialog({ title: "ASSISTANT NAME", text: `Call the assistant “${(n || as.default_name).toUpperCase()}”? Used in the UI and in the system prompt ({name}).`, ok: "SAVE" })) save({ name: n }, `Name: ${(n || as.default_name).toUpperCase()}`);
    });
    const nameBox = el("div", { class: "kv tool" }, el("h3", {}, `ASSISTANT NAME · ${as.name}`),
      el("p", { class: "goal-meta" }, `Placeholder until decided: ${as.default_name}. Empty = default.`), nameForm);
    const x = as.xai || {};
    const provBox = el("div", { class: "kv tool" }, el("h3", {}, "PROVIDER"),
      el("div", { class: "toolbar" },
        provBtn("xai", "REMOTE · xAI GROK", "Switch to xAI (Grok)? Questions, selected text and dossier context then go to api.x.ai."),
        provBtn("ollama", "LOCAL · OLLAMA", "Switch to the local model? Everything stays on opsat; answers are slower and weaker.")),
      el("p", { class: "goal-meta" }, as.privacy),
      el("div", { class: "field" }, el("span", { class: "field-label" }, "GROK MODEL (xAI)"), xm),
      el("p", { class: "goal-meta" }, `xAI: ${x.key_set ? "key set" : "NO key"} · ${x.reachable ? "reachable" : (x.error || "unreachable")} · ${x.base}. Errors fall back to ${as.local_model} (local).`));
    const spBox = el("div", { class: "kv tool" }, el("h3", {}, `SYSTEM PROMPT · ${as.system_prompt_custom ? "CUSTOM" : "DEFAULT"} · APPLIES TO BOTH PROVIDERS · {name} = ASSISTANT NAME`), spForm);
    const ap = el("textarea", { class: "editor prompt-edit", rows: 5, spellcheck: "false", maxlength: 2000 });
    ap.value = as.analyze_prompt || "";
    const apForm = el("form", { class: "tool-form" }, ap, el("div", { class: "form-actions" },
      el("button", { class: "btn", type: "button", onclick: () => save({ analyze_prompt: "" }, "ANALYZE prompt: default") }, "DEFAULT"),
      el("button", { class: "btn btn-ink", type: "submit" }, "SAVE")));
    apForm.addEventListener("submit", (e) => { e.preventDefault(); save({ analyze_prompt: ap.value }, "ANALYZE prompt saved"); });
    const lang = el("select", { "aria-label": "Answer language" }, (as.languages || ["English"]).map((l) => el("option", { value: l, selected: l === as.answer_language ? "" : null }, l.toUpperCase())));
    lang.addEventListener("change", () => save({ answer_language: lang.value }, `Answer language: ${lang.value}`));
    const apBox = el("div", { class: "kv tool" }, el("h3", {}, "ANALYZE PROMPT · USED BY THE ANALYZE BUTTON"), apForm,
      el("div", { class: "field" }, el("span", { class: "field-label" }, "ANSWER LANGUAGE"), lang));
    const out = el("div", {});
    const installed = el("ul", { class: "goal-list" }, (m.installed || []).map((x) => {
      const isCur = x.name === m.model;
      const loaded = (m.loaded || []).find((l) => l.name === x.name);
      return el("li", { class: "goal" }, bullet(isCur ? "live" : "local"),
        el("div", { class: "goal-main" }, el("div", { class: "goal-top" }, el("span", { class: "kind" }, isCur ? "ACTIVE" : "INSTALLED"), el("h2", { class: "goal-title" }, x.name), el("span", { class: "led" }, loaded ? "IN RAM" : "")),
          el("p", { class: "goal-meta" }, `${fmt.bytes(x.size)}  ·  ${x.params || ""}  ·  ${x.quant || ""}`)),
        el("div", { class: "goal-actions" },
          isCur ? null : el("button", { class: "btn btn-sm", type: "button", onclick: async () => { if (await confirmDialog({ title: "SELECT MODEL", text: `Use ${x.name} as the local model (fallback or provider LOCAL)?`, ok: "SELECT" })) { await api("/settings/models/select", { method: "POST", body: { model: x.name } }); await O.refreshOverview(); setModel(pc); } } }, "SELECT"),
          isCur ? null : el("button", { class: "btn btn-sm", type: "button", onclick: async () => { if (await confirmDialog({ title: "DELETE MODEL", text: `Delete ${x.name} from disk?`, ok: "DELETE" })) { try { await api("/settings/models/delete", { method: "POST", body: { model: x.name } }); setModel(pc); } catch (err) { notice(pc, err.message, "err"); } } } }, "DELETE")));
    }));
    const name = el("input", { type: "text", spellcheck: "false", placeholder: "e.g. qwen2.5:0.5b", list: "model-sugg" });
    const dl = el("datalist", { id: "model-sugg" }, (m.suggested || []).map((s) => el("option", { value: s.name }, `${s.size} · ${s.note}`)));
    const pull = el("form", { class: "tool-form inline" }, name, dl, el("button", { class: "btn btn-ink", type: "submit" }, "PULL"));
    pull.addEventListener("submit", async (e) => {
      e.preventDefault();
      if (!(await confirmDialog({ title: "PULL MODEL", text: `Pull ${name.value} from the Ollama library? Note: 4 GB RAM in the CT, models above ~2 GB get tight.`, ok: "PULL" }))) return;
      try { out.replaceChildren(jobView(await api("/settings/models/pull", { method: "POST", body: { model: name.value.trim() } }), () => setTimeout(() => setModel(pc), 800))); }
      catch (err) { notice(pc, err.message, "err"); }
    });
    pc.replaceChildren(lead(`AI MODEL · ACTIVE: ${as.provider === "xai" ? `xAI ${as.xai_model}` : `LOCAL ${as.local_model}`}`), nameBox, provBox, spBox, apBox,
      el("h3", { class: "section-h" }, `LOCAL · OLLAMA ${m.version || "OFFLINE"} · 127.0.0.1:11434 · FALLBACK`), installed,
      el("div", { class: "kv tool" }, el("h3", {}, "PULL MODEL"),
        el("ul", { class: "mini-list" }, (m.suggested || []).map((s) => el("li", {}, el("span", { class: "mono" }, s.name), el("span", {}, s.size), el("span", { class: "grow" }, s.note)))), pull, out));
  }

  function setPush(pc) {
    const on = localStorage.getItem("opsat-push") !== "off";
    const perm = "Notification" in window ? Notification.permission : "unsupported";
    const c = el("input", { type: "checkbox", checked: on, onchange: async () => {
      localStorage.setItem("opsat-push", c.checked ? "on" : "off");
      if (c.checked && "Notification" in window && Notification.permission === "default") await Notification.requestPermission();
      setPush(pc);
    } });
    pc.replaceChildren(lead("NOTIFICATIONS · THIS BROWSER"), el("div", { class: "kv" }, el("h3", {}, "RUN FINISHED"),
      el("label", { class: "check" }, c, " Notify when a tool run finishes (tool, target, one result line; click opens the run)"),
      el("p", { class: "goal-meta" }, `Browser permission: ${perm.toUpperCase()}. The Android app has its own switch.`)));
  }

  async function setGrid(pc) {
    const { tiles } = await api("/grid");
    pc.replaceChildren(lead("GRID · WEB UIS ON THE DASHBOARD"), el("div", { class: "kv" }, el("h3", {}, `TILES · ${tiles.length}`),
      el("ul", { class: "mini-list" }, tiles.map((t) => el("li", {}, bullet(DOT[t.dot] || "unknown"), el("span", {}, t.name), el("span", { class: "led" }, t.state.toUpperCase())))),
      el("p", { class: "goal-meta" }, "In the browser every tile opens in a new tab. In-app vs browser and tile order are set in the Android app (SETTINGS › GRID). Services always run; there is no start/stop.")));
  }

  async function setInterface(pc) {
    await O.ui.loadSounds();
    pc.replaceChildren(lead("INTERFACE · APPLIES TO THIS DEVICE (BROWSER STORAGE)"), O.ui.settingsPanel());
  }

  async function setSystem(pc) {
    const jobs = await api("/jobs");
    const out = el("div", {});
    const run = (kind, label, text) => el("button", { class: "btn", type: "button", onclick: async () => {
      if (!(await confirmDialog({ title: label, text, ok: "START" }))) return;
      try { out.replaceChildren(jobView(await api("/settings/update", { method: "POST", body: { kind } }))); }
      catch (err) { notice(pc, err.message, "err"); }
    } }, label);
    const hist = el("ul", { class: "mini-list" }, jobs.map((j) => el("li", {}, bullet(j.running ? "pending" : j.rc === 0 ? "live" : "down"),
      el("span", { class: "mono" }, fmt.time(j.started)), el("span", { class: "grow" }, j.label),
      el("button", { class: "btn btn-sm", type: "button", onclick: () => out.replaceChildren(jobView(j)) }, "LOG"))));
    pc.replaceChildren(lead("SYSTEM · UPDATES RUN AS SYSTEMD JOBS"),
      el("div", { class: "toolbar" },
        run("apt", "APT UPGRADE", "Run apt-get update and upgrade? Services may restart briefly."),
        run("pipx", "PIPX UPGRADE", "Upgrade all pipx tools (incl. shodan)?"),
        run("nuclei-templates", "NUCLEI TEMPLATES", "Update the Nuclei templates under /opt/osint/nuclei-templates?")),
      out, el("div", { class: "kv" }, el("h3", {}, "LATEST JOBS"), jobs.length ? hist : el("p", { class: "goal-meta" }, "None yet.")));
  }
})();
