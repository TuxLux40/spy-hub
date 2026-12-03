/* OPSAT knowledge graph: vanilla canvas force layout in LCD ink.
   Shapes per type, typed edges with labels, filter, zoom/pan, drag. */
(() => {
  "use strict";
  const O = window.OPSAT;
  const { el, api, go } = O;
  const INK = "#0b1500", LCD = "#d3e1ad", PLATE = "#eef6d8", LIGHT = "#bccd93";
  const PX = "12.8px 'Cnc Red Alert', 'Pixelify Sans', monospace"; // native pixel size: crisp
  const TYPE_LABEL = { person: "PERSON", organisation: "ORGANIZATION", lead: "LEAD", quelle: "SOURCE", medien: "MEDIA", datei: "FILE", offen: "OPEN" };
  const GROUP = { Personen: "personen", Organisationen: "organisationen", Leads: "leads" };

  function shape(ctx, type, x, y, r) {
    ctx.beginPath();
    switch (type) {
      case "organisation": ctx.rect(x - r, y - r, 2 * r, 2 * r); break;
      case "lead": ctx.moveTo(x, y - r * 1.25); ctx.lineTo(x + r * 1.25, y); ctx.lineTo(x, y + r * 1.25); ctx.lineTo(x - r * 1.25, y); ctx.closePath(); break;
      case "quelle": ctx.moveTo(x, y - r * 1.2); ctx.lineTo(x + r * 1.1, y + r * 0.9); ctx.lineTo(x - r * 1.1, y + r * 0.9); ctx.closePath(); break;
      case "medien": case "datei": ctx.rect(x - r * 0.8, y - r * 0.8, r * 1.6, r * 1.6); break;
      default: ctx.arc(x, y, r, 0, Math.PI * 2);
    }
  }
  const filled = (t) => t === "person" || t === "organisation" || t === "lead";

  async function render(pc, focusId, opts = {}) {
    // GHO-33: pick a case first, then its graph (the full vault graph stays reachable as ALL)
    let kase = opts.case || null, picker = null;
    if (!opts.case) {
      const cs = await api("/cases").catch(() => []);
      // arg: "case:<path>", "all", or an old node id to focus (opens the full graph as before)
      const want = !focusId ? null : focusId.startsWith("case:") ? focusId.slice(5) : "all";
      picker = el("select", { "aria-label": "Case", onchange: () => O.go("dossiers", "graph", picker.value === "all" ? "all" : picker.value ? "case:" + picker.value : null) },
        el("option", { value: "" }, "— pick a case —"), cs.map((c) => el("option", { value: c.path, selected: c.path === want ? "" : null }, c.title)),
        el("option", { value: "all", selected: want === "all" ? "" : null }, "ALL ENTITIES (VAULT)"));
      if (!want) { pc.replaceChildren(el("div", { class: "kv" }, el("h3", {}, "GRAPH · PICK A CASE"), picker,
        el("p", { class: "goal-meta" }, cs.length ? "The graph shows one case at a time." : "No cases yet. Create one under DOSSIERS › CASES."))); return; }
      if (want !== "all") kase = want;
      if (focusId === "all" || focusId.startsWith("case:")) focusId = null;
    }
    const g = kase ? await api(`/cases/graph?case=${encodeURIComponent(kase)}`) : await api("/graph");
    if (!g.types) g.types = [...new Set(g.nodes.map((n) => n.type))];
    const hidden = new Set(["datei"]);
    const canvas = el("canvas", { class: "graph-canvas", "aria-label": "Knowledge graph" });
    const info = el("div", { class: "graph-info" }, "Click a node to open its dossier. Drag to move, wheel to zoom.");
    const search = el("input", { type: "search", placeholder: "Search nodes …", spellcheck: "false", "aria-label": "Search nodes" });
    const chips = el("div", { class: "chip-row" }, g.types.map((t) => {
      const b = el("button", { class: "chip", type: "button", "aria-pressed": String(!hidden.has(t)), onclick: () => {
        if (hidden.has(t)) hidden.delete(t); else hidden.add(t);
        b.setAttribute("aria-pressed", String(!hidden.has(t))); glyph(b.querySelector(".chip-glyph")); kick(0.5);
      } }, el("canvas", { class: "chip-glyph", width: 14, height: 14, "data-type": t }), " ", TYPE_LABEL[t] || t.toUpperCase());
      return b;
    }), el("button", { class: "chip", type: "button", onclick: () => { view = { x: 0, y: 0, k: 1 }; fit(); } }, "ZENTRIEREN"));
    pc.replaceChildren(...[picker ? el("div", { class: "save-row" }, picker) : null, el("div", { class: "row-between graph-bar" }, chips, search), el("div", { class: "graph-wrap" }, canvas), info].filter(Boolean));
    function glyph(c) {
      const x = c.getContext("2d"), on = c.parentElement.getAttribute("aria-pressed") === "true";
      x.clearRect(0, 0, 14, 14); x.fillStyle = on ? LCD : INK; x.strokeStyle = on ? LCD : INK; x.lineWidth = 1.5;
      shape(x, c.dataset.type, 7, 7, 4.5); filled(c.dataset.type) ? x.fill() : x.stroke();
    }
    chips.querySelectorAll(".chip-glyph").forEach(glyph);

    const nodes = g.nodes.map((n, i) => ({ ...n, x: Math.cos(i * 2.4) * (60 + i * 6), y: Math.sin(i * 2.4) * (60 + i * 6), vx: 0, vy: 0, r: 6 + Math.min(10, Math.sqrt(n.degree || 0) * 2) }));
    const byId = new Map(nodes.map((n) => [n.id, n]));
    const edges = g.edges.map((e) => ({ ...e, s: byId.get(e.source), t: byId.get(e.target) })).filter((e) => e.s && e.t);
    let view = { x: 0, y: 0, k: 1 }, alpha = 1, raf = null, hover = null, drag = null, selected = focusId ? byId.get(focusId) : null;
    const ctx = canvas.getContext("2d");
    const visible = (n) => !hidden.has(n.type);

    function size() {
      const r = canvas.parentElement.getBoundingClientRect();
      const dpr = window.devicePixelRatio || 1;
      canvas.width = Math.max(200, r.width) * dpr; canvas.height = Math.max(240, r.height) * dpr;
      canvas.style.width = `${Math.max(200, r.width)}px`; canvas.style.height = `${Math.max(240, r.height)}px`;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }
    function tick() {
      const vis = nodes.filter(visible);
      for (let i = 0; i < vis.length; i++) {
        const a = vis[i];
        for (let j = i + 1; j < vis.length; j++) {
          const b = vis[j];
          let dx = b.x - a.x, dy = b.y - a.y, d2 = dx * dx + dy * dy || 0.01;
          if (d2 > 160000) continue;
          const f = (900 * alpha) / d2, d = Math.sqrt(d2);
          dx /= d; dy /= d;
          a.vx -= dx * f * d; a.vy -= dy * f * d; b.vx += dx * f * d; b.vy += dy * f * d;
        }
      }
      for (const e of edges) {
        if (!visible(e.s) || !visible(e.t)) continue;
        const dx = e.t.x - e.s.x, dy = e.t.y - e.s.y, d = Math.sqrt(dx * dx + dy * dy) || 1;
        const want = e.typed ? 110 : 80;
        const f = ((d - want) / d) * 0.06 * alpha;
        e.s.vx += dx * f; e.s.vy += dy * f; e.t.vx -= dx * f; e.t.vy -= dy * f;
      }
      for (const n of vis) {
        n.vx -= n.x * 0.004 * alpha; n.vy -= n.y * 0.004 * alpha;
        if (n === drag?.node) { n.vx = n.vy = 0; continue; }
        n.vx *= 0.6; n.vy *= 0.6;
        n.x += Math.max(-30, Math.min(30, n.vx)); n.y += Math.max(-30, Math.min(30, n.vy));
      }
      alpha *= 0.985;
    }
    const W = () => canvas.width / (window.devicePixelRatio || 1), H = () => canvas.height / (window.devicePixelRatio || 1);
    const toScreen = (n) => [W() / 2 + (n.x + view.x) * view.k, H() / 2 + (n.y + view.y) * view.k];
    const toWorld = (sx, sy) => [(sx - W() / 2) / view.k - view.x, (sy - H() / 2) / view.k - view.y];

    function draw() {
      ctx.clearRect(0, 0, W(), H());
      ctx.lineCap = "round";
      const near = new Set();
      const focus = hover || selected;
      if (focus) { near.add(focus); edges.forEach((e) => { if (e.s === focus) near.add(e.t); if (e.t === focus) near.add(e.s); }); }
      ctx.font = PX;
      for (const e of edges) {
        if (!visible(e.s) || !visible(e.t)) continue;
        const [x1, y1] = toScreen(e.s), [x2, y2] = toScreen(e.t);
        const dim = focus && !(near.has(e.s) && near.has(e.t) && (e.s === focus || e.t === focus));
        ctx.strokeStyle = dim ? "rgba(11,21,0,0.22)" : INK;
        ctx.lineWidth = e.typed ? 2.5 : 1.2;
        ctx.setLineDash(e.typed ? [] : [4, 4]);
        ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke();
        if (e.typed && !dim) {
          const ang = Math.atan2(y2 - y1, x2 - x1), r = e.t.r * view.k + 3;
          const ax = x2 - Math.cos(ang) * r, ay = y2 - Math.sin(ang) * r;
          ctx.setLineDash([]); ctx.fillStyle = INK; ctx.beginPath();
          ctx.moveTo(ax, ay); ctx.lineTo(ax - 9 * Math.cos(ang - 0.4), ay - 9 * Math.sin(ang - 0.4)); ctx.lineTo(ax - 9 * Math.cos(ang + 0.4), ay - 9 * Math.sin(ang + 0.4)); ctx.fill();
          const label = e.type.replace(/_/g, " ").toUpperCase();
          const mx = Math.round((x1 + x2) / 2), my = Math.round((y1 + y2) / 2), w = Math.ceil(ctx.measureText(label).width) + 10;
          ctx.fillStyle = INK; ctx.fillRect(mx - w / 2, my - 9, w, 18);
          ctx.fillStyle = PLATE; ctx.textAlign = "center"; ctx.textBaseline = "middle"; ctx.fillText(label, mx, my + 1);
        }
      }
      ctx.setLineDash([]);
      for (const n of nodes) {
        if (!visible(n)) continue;
        const [x, y] = toScreen(n), r = n.r * Math.max(0.6, Math.min(1.6, view.k));
        const dim = focus && !near.has(n);
        ctx.globalAlpha = dim ? 0.3 : 1;
        if (n === selected || n === hover) { ctx.fillStyle = LIGHT; shape(ctx, n.type, x, y, r + 5); ctx.fill(); }
        ctx.lineWidth = 2.5; ctx.strokeStyle = INK; ctx.fillStyle = filled(n.type) ? INK : LCD;
        if (n.type === "offen") ctx.setLineDash([3, 3]);
        shape(ctx, n.type, x, y, r); ctx.fill(); ctx.stroke(); ctx.setLineDash([]);
        ctx.globalAlpha = 1;
        if (!dim && (view.k > 0.55 || n.degree > 4 || n === hover || n === selected)) {
          ctx.font = PX; ctx.textAlign = "left"; ctx.textBaseline = "middle";
          const t = n.id.length > 28 ? n.id.slice(0, 27) + "…" : n.id;
          const lx = Math.round(x + r + 6), ly = Math.round(y), tw = Math.ceil(ctx.measureText(t).width);
          ctx.fillStyle = PLATE; ctx.fillRect(lx - 3, ly - 9, tw + 6, 18);
          ctx.fillStyle = INK; ctx.fillText(t, lx, ly + 1);
        }
      }
    }
    function loop() {
      if (!canvas.isConnected) { window.removeEventListener("resize", onResize); return; }
      if (alpha > 0.02) tick();
      draw();
      raf = alpha > 0.02 || drag ? requestAnimationFrame(loop) : null;
    }
    const kick = (a = 0.3) => { alpha = Math.max(alpha, a); if (!raf) raf = requestAnimationFrame(loop); };
    function fit() {
      const vis = nodes.filter(visible);
      if (!vis.length) return;
      const xs = vis.map((n) => n.x), ys = vis.map((n) => n.y);
      const w = Math.max(...xs) - Math.min(...xs) + 120, h = Math.max(...ys) - Math.min(...ys) + 80;
      view.k = Math.max(0.3, Math.min(1.6, Math.min(W() / w, H() / h)));
      view.x = -(Math.max(...xs) + Math.min(...xs)) / 2; view.y = -(Math.max(...ys) + Math.min(...ys)) / 2;
      kick(0.01);
    }
    function pick(sx, sy) {
      const [wx, wy] = toWorld(sx, sy);
      let best = null, bd = Infinity;
      for (const n of nodes) {
        if (!visible(n)) continue;
        const d = Math.hypot(n.x - wx, n.y - wy);
        if (d < (n.r + 6) / Math.min(1, view.k) && d < bd) { best = n; bd = d; }
      }
      return best;
    }
    function describe(n) {
      if (!n) { info.textContent = "Click a node to open its dossier. Drag to move, wheel to zoom."; return; }
      const rels = edges.filter((e) => e.s === n || e.t === n).map((e) => e.s === n ? `→ ${e.typed ? e.type.toUpperCase() : "LINK"} ${e.t.id}` : `← ${e.typed ? e.type.toUpperCase() : "LINK"} ${e.s.id}`);
      const sugg = el("div", { class: "chip-row" });
      info.replaceChildren(el("div", { class: "node-pop" }, el("strong", {}, `${TYPE_LABEL[n.type] || n.type} · ${n.label}`),
        n.codename ? ` · ${n.codename}` : "", n.status ? ` · ${n.status}` : "",
        el("span", { class: "graph-rels" }, rels.slice(0, 12).join("   ")),
        n.path && GROUP[n.path.split("/")[0]] ? el("button", { class: "btn btn-sm", type: "button", onclick: () => go("dossiers", GROUP[n.path.split("/")[0]], n.path) }, "OPEN DOSSIER") : null, sugg));
      const tgt = n.codename && /[.@]/.test(n.codename) ? n.codename : n.label;
      api(`/suggest?target=${encodeURIComponent(tgt)}`).then((x) => sugg.replaceChildren(...x.tools.slice(0, 6).map((t) =>
        el("button", { class: "chip", type: "button", onclick: () => { O.S.prefill = { tool: t.id, target: tgt }; go("arsenal", "tools", t.id); } }, `${t.name} › ${tgt}`)))).catch(() => {});
    }
    const pos = (e) => { const r = canvas.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
    canvas.addEventListener("pointerdown", (e) => {
      const [sx, sy] = pos(e); const n = pick(sx, sy);
      canvas.setPointerCapture(e.pointerId);
      drag = { node: n, sx, sy, vx: view.x, vy: view.y, moved: false };
      kick(0.05);
    });
    canvas.addEventListener("pointermove", (e) => {
      const [sx, sy] = pos(e);
      if (drag) {
        if (Math.hypot(sx - drag.sx, sy - drag.sy) > 4) drag.moved = true;
        if (drag.node) { const [wx, wy] = toWorld(sx, sy); drag.node.x = wx; drag.node.y = wy; kick(0.1); }
        else { view.x = drag.vx + (sx - drag.sx) / view.k; view.y = drag.vy + (sy - drag.sy) / view.k; kick(0.01); }
        return;
      }
      const n = pick(sx, sy);
      if (n !== hover) { hover = n; canvas.style.cursor = n ? "pointer" : "grab"; describe(n || selected); kick(0.01); }
    });
    canvas.addEventListener("pointerup", () => {
      if (drag && !drag.moved && drag.node) {
        const n = drag.node;
        if (selected === n && n.path && GROUP[n.path.split("/")[0]]) { go("dossiers", GROUP[n.path.split("/")[0]], n.path); drag = null; return; }
        selected = n; describe(n);
      } else if (drag && !drag.moved && !drag.node) { selected = null; describe(null); }
      drag = null; kick(0.01);
    });
    canvas.addEventListener("dblclick", (e) => {
      const n = pick(...pos(e));
      if (n?.path && GROUP[n.path.split("/")[0]]) go("dossiers", GROUP[n.path.split("/")[0]], n.path);
    });
    canvas.addEventListener("wheel", (e) => {
      e.preventDefault();
      const [sx, sy] = pos(e), [wx, wy] = toWorld(sx, sy);
      view.k = Math.max(0.2, Math.min(4, view.k * (e.deltaY < 0 ? 1.12 : 1 / 1.12)));
      const [nx, ny] = toWorld(sx, sy); view.x += nx - wx; view.y += ny - wy;
      kick(0.01);
    }, { passive: false });
    search.addEventListener("input", () => {
      const q = search.value.trim().toLowerCase();
      const n = q && nodes.find((x) => visible(x) && (x.id.toLowerCase().includes(q) || x.label.toLowerCase().includes(q) || (x.codename || "").toLowerCase().includes(q)));
      selected = n || null; describe(selected);
      if (n) { view.x = -n.x; view.y = -n.y; }
      kick(0.01);
    });
    const onResize = () => { size(); kick(0.01); };
    window.addEventListener("resize", onResize);
    size();
    for (let i = 0; i < 260; i++) tick();
    alpha = 0.1;
    fit();
    if (selected) { describe(selected); view.x = -selected.x; view.y = -selected.y; view.k = Math.max(view.k, 1); }
    kick(0.05);
  }

  O.graph = { render };
})();
