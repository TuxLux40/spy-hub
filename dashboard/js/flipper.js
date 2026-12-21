/* OPSAT Flipper view: status card and structured remote tools. No live screen. */
(() => {
  "use strict";
  const O = window.OPSAT;
  const { el, api, fmt, confirmDialog, notice, S, views } = O;

  const TOOLS = [
    { id: "subghz", label: "SUB-GHZ", folder: "/ext/subghz", app: "Sub-GHz" },
    { id: "nfc", label: "NFC", folder: "/ext/nfc", app: "NFC" },
    { id: "rfid", label: "RFID", folder: "/ext/lfrfid", app: "RFID" },
    { id: "infrared", label: "INFRARED", folder: "/ext/infrared", app: "Infrared" },
    { id: "badusb", label: "BADUSB", folder: "/ext/badusb", app: "Bad USB", confirm: true },
    { id: "ibutton", label: "IBUTTON", folder: "/ext/ibutton", app: "iButton" },
    { id: "apps", label: "FAP APPS", folder: "/ext/apps", app: null },
  ];

  const lead = (t) => el("p", { class: "panel-lead" }, t);
  const dash = (v) => (v == null || v === "" ? "—" : String(v));
  const fill = (node, ...kids) => node.replaceChildren(...kids.flat(Infinity).filter((k) => k != null && k !== false));

  function proxyState(st) {
    if (!st || st.stale) return { key: "stale", label: "STALE", bullet: "pending" };
    if (st.connected) return { key: "connected", label: "CONNECTED", bullet: "live" };
    return { key: "offline", label: "OFFLINE", bullet: "down" };
  }

  function proxyReady(st) {
    return !!(st && st.connected && !st.stale);
  }

  function storageText(st) {
    if (st?.storage_ext_free_kb == null && st?.storage_ext_total_kb == null) return "—";
    const free = st.storage_ext_free_kb;
    const total = st.storage_ext_total_kb;
    if (free != null && total != null) return `${free} / ${total} KB free`;
    if (free != null) return `${free} KB free`;
    return `${total} KB total`;
  }

  function batteryText(st) {
    if (st?.battery_percent == null) return "—";
    return `${st.battery_percent}%${st.battery_charging ? " · CHARGING" : ""}`;
  }

  function firmwareText(st) {
    const origin = st?.firmware_origin;
    const ver = st?.firmware_version;
    if (!origin && !ver) return "—";
    return [origin, ver].filter(Boolean).join(" ");
  }

  function transportText(st) {
    const t = (st?.transport || "none").toLowerCase();
    if (t === "ble") return "BLE";
    if (t === "usb") return "USB";
    return "NONE";
  }

  async function waitCommand(id, tries = 24) {
    for (let i = 0; i < tries; i++) {
      const cmd = await api(`/flipper/commands/${encodeURIComponent(id)}`);
      if (cmd.status === "done" || cmd.status === "error") return cmd;
      await new Promise((r) => setTimeout(r, 400));
    }
    return api(`/flipper/commands/${encodeURIComponent(id)}`);
  }

  function resultText(cmd) {
    if (!cmd) return "";
    if (cmd.status === "error") return cmd.error || "error";
    if (cmd.result == null) return cmd.status === "done" ? "(empty)" : cmd.status;
    if (typeof cmd.result === "string") return cmd.result;
    try { return JSON.stringify(cmd.result, null, 2); } catch { return String(cmd.result); }
  }

  function listEntries(result) {
    if (!result) return [];
    if (Array.isArray(result)) return result;
    if (Array.isArray(result.entries)) return result.entries;
    if (Array.isArray(result.files)) return result.files;
    if (Array.isArray(result.items)) return result.items;
    return [];
  }

  function entryName(item) {
    if (typeof item === "string") return item;
    return item.name || item.path || item.file || "";
  }

  function entryIsDir(item) {
    if (!item || typeof item === "string") return false;
    const t = String(item.type || item.kind || "").toLowerCase();
    return item.dir === true || item.is_dir === true || t === "dir" || t === "directory";
  }

  function joinPath(base, name) {
    if (!name) return base;
    if (name.startsWith("/")) return name;
    return `${base.replace(/\/$/, "")}/${name}`;
  }

  views.flipper = {
    tabs: [
      { id: "status", label: "STATUS" },
      { id: "tools", label: "TOOLS" },
      { id: "console", label: "CONSOLE" },
    ],
    async render(pc, tab) {
      if (tab === "tools") return renderTools(pc);
      if (tab === "console") return renderConsole(pc);
      return renderStatus(pc);
    },
  };

  async function renderStatus(pc) {
    const st = await api("/flipper/status");
    const cmds = await api("/flipper/commands");
    const state = proxyState(st);
    const ready = proxyReady(st);
    fill(pc,
      lead("FLIPPER · ANDROID PROXY"),
      el("div", { class: "kv" },
        el("h3", {}, "STATUS"),
        el("dl", {},
          el("dt", {}, "Proxy"), el("dd", {}, state.label),
          el("dt", {}, "Transport"), el("dd", {}, transportText(st)),
          el("dt", {}, "Device"), el("dd", {}, dash(st.device_name)),
          el("dt", {}, "Firmware"), el("dd", {}, firmwareText(st)),
          el("dt", {}, "Battery"), el("dd", {}, batteryText(st)),
          el("dt", {}, "Storage /ext"), el("dd", {}, storageText(st)),
          el("dt", {}, "Active app"), el("dd", {}, dash(st.active_app)),
          el("dt", {}, "Lock"), el("dd", {}, st.locked == null ? "—" : (st.locked ? "LOCKED" : "UNLOCKED")),
          el("dt", {}, "Proxy client"), el("dd", {}, dash(st.proxy_client)),
          el("dt", {}, "Updated"), el("dd", {}, st.updated_at ? fmt.time(st.updated_at) : "never"))),
      st.locked ? el("p", { class: "notice notice-err", role: "alert" }, "Flipper is locked. Unlock it on the device, or enable Momentum RPC while locked.") : null,
      !ready ? el("p", { class: "notice", role: "status" }, "Remote tools stay disabled until the OPSAT Android app reports a live Flipper connection.") : null,
      commandLog(cmds));
    scheduleRefresh(pc, "status");
  }

  async function renderTools(pc) {
    const st = await api("/flipper/status");
    const ready = proxyReady(st);
    const state = { tool: TOOLS[0], path: TOOLS[0].folder, listing: [], file: null, output: "" };
    const host = el("div", { class: "flipper-tools" });
    fill(pc,
      lead("FLIPPER · REMOTE TOOLS"),
      !ready ? el("p", { class: "notice", role: "status" }, "Proxy is offline or stale. Connect the Flipper in the OPSAT Android app, then return here.") : null,
      host);
    const draw = () => {
      const chips = el("div", { class: "toolbar flipper-chips" }, TOOLS.map((t) =>
        el("button", {
          class: `btn btn-sm${state.tool.id === t.id ? " btn-ink" : ""}`, type: "button",
          onclick: () => { state.tool = t; state.path = t.folder; state.file = null; state.output = ""; state.listing = []; draw(); loadList(); },
        }, t.label)));
      const files = el("ul", { class: "goal-list flipper-files" },
        state.path !== state.tool.folder
          ? [el("li", { class: "goal clickable", onclick: () => { state.path = parentPath(state.path, state.tool.folder); loadList(); } },
            el("div", { class: "goal-main" }, el("h2", { class: "goal-title" }, "‹ PARENT")))]
          : [],
        ...(state.listing.length ? state.listing.map((item) => {
          const name = entryName(item);
          const dir = entryIsDir(item);
          return el("li", { class: "goal clickable", onclick: () => openEntry(name, dir) },
            el("div", { class: "goal-main" },
              el("div", { class: "goal-top" }, el("span", { class: "kind" }, dir ? "DIR" : "FILE"), el("h2", { class: "goal-title" }, name))));
        }) : [el("li", { class: "goal" }, el("p", { class: "goal-meta" }, ready ? "No files listed yet. Use LIST to browse this folder." : "Listing needs a live proxy."))]));
      const inspect = el("pre", { class: "out flipper-out" }, state.file ? `${state.file.path}\n\n${state.file.body}` : (state.output || "Select a file to inspect it."));
      const actions = el("div", { class: "toolbar" },
        el("button", { class: "btn", type: "button", disabled: !ready, onclick: () => loadList() }, "LIST"),
        el("button", { class: "btn", type: "button", disabled: !ready, onclick: () => launchTool() }, `START ${state.tool.label}`),
        el("button", { class: "btn", type: "button", disabled: !ready || !state.file, onclick: () => launchFile() }, "LAUNCH FILE"),
        el("button", { class: "btn", type: "button", disabled: !ready, onclick: () => runAction("app_exit", {}, "Stop the active Flipper app?") }, "STOP APP"));
      fill(host,
        chips,
        el("p", { class: "goal-meta" }, state.path),
        actions,
        el("div", { class: "lage-cols" },
          el("div", { class: "kv" }, el("h3", {}, "FILES"), files),
          el("div", { class: "kv" }, el("h3", {}, "INSPECT"), inspect)));
    };

    async function loadList() {
      if (!ready) { draw(); return; }
      draw();
      try {
        const queued = await api("/flipper/commands", { method: "POST", body: { action: "storage_list", params: { path: state.path } } });
        const done = await waitCommand(queued.id);
        if (done.status === "error") throw new Error(done.error || "storage_list failed");
        state.listing = listEntries(done.result);
        state.output = "";
      } catch (err) {
        state.listing = [];
        notice(pc, err.message, "err");
      }
      draw();
    }

    async function openEntry(name, dir) {
      const path = joinPath(state.path, name);
      if (dir) { state.path = path; state.file = null; return loadList(); }
      if (!ready) return;
      try {
        const queued = await api("/flipper/commands", { method: "POST", body: { action: "storage_read", params: { path } } });
        const done = await waitCommand(queued.id);
        if (done.status === "error") throw new Error(done.error || "storage_read failed");
        const body = typeof done.result === "string" ? done.result : (done.result?.content ?? resultText(done));
        state.file = { path, body: String(body ?? "") };
      } catch (err) { notice(pc, err.message, "err"); }
      draw();
    }

    async function launchTool() {
      const t = state.tool;
      if (t.confirm && !(await confirmDialog({ title: "START BADUSB", text: "Start BadUSB on the connected Flipper? Only run payloads you intend to type on a machine you control.", ok: "START" }))) return;
      const name = t.app || t.folder;
      await runAction("app_start", { name, args: "" });
    }

    async function launchFile() {
      if (!state.file) return;
      const t = state.tool;
      if (t.confirm && !(await confirmDialog({ title: "LAUNCH BADUSB", text: `Launch ${state.file.path} as BadUSB on the connected Flipper?`, ok: "LAUNCH" }))) return;
      const name = t.id === "apps" ? state.file.path : (t.app || state.file.path);
      const args = t.id === "apps" ? "" : state.file.path;
      await runAction("app_start", { name, args });
    }

    async function runAction(action, params, confirmText) {
      if (confirmText && !(await confirmDialog({ title: "CONFIRM", text: confirmText, ok: "RUN" }))) return;
      try {
        const queued = await api("/flipper/commands", { method: "POST", body: { action, params } });
        const done = await waitCommand(queued.id);
        state.output = resultText(done);
        if (done.status === "error") notice(pc, done.error || "Command failed", "err");
      } catch (err) { notice(pc, err.message, "err"); }
      draw();
    }

    draw();
    if (ready) loadList();
    scheduleRefresh(pc, "tools");
  }

  function parentPath(path, root) {
    const cut = path.replace(/\/+$/, "").split("/").slice(0, -1).join("/") || root;
    return cut.startsWith(root) ? cut : root;
  }

  async function renderConsole(pc) {
    const st = await api("/flipper/status");
    const ready = proxyReady(st);
    const cmds = await api("/flipper/commands");
    const log = el("pre", { class: "out flipper-out", "aria-live": "polite" }, "CLI output appears here.");
    const input = el("input", { type: "text", spellcheck: "false", maxlength: 500, placeholder: "Flipper CLI command", disabled: !ready });
    const append = (line) => { log.textContent = `${log.textContent === "CLI output appears here." ? "" : log.textContent + "\n"}${line}`; log.scrollTop = log.scrollHeight; };

    async function dispatch(action, params, confirmText) {
      if (!ready) return;
      if (confirmText && !(await confirmDialog({ title: action === "reboot" ? "REBOOT FLIPPER" : "CONFIRM", text: confirmText, ok: "RUN" }))) return;
      try {
        const queued = await api("/flipper/commands", { method: "POST", body: { action, params } });
        append(`> ${action}${params.command ? " " + params.command : ""}  [${queued.id.slice(0, 8)}]`);
        const done = await waitCommand(queued.id);
        append(resultText(done) || done.status);
      } catch (err) { notice(pc, err.message, "err"); append(`ERROR ${err.message}`); }
    }

    const form = el("form", { class: "tool-form inline" }, input, el("button", { class: "btn btn-ink", type: "submit", disabled: !ready }, "SEND"));
    form.addEventListener("submit", (e) => {
      e.preventDefault();
      const command = input.value.trim();
      if (!command) return;
      input.value = "";
      dispatch("cli", { command });
    });

    fill(pc,
      lead("FLIPPER · QUICK ACTIONS AND CLI"),
      !ready ? el("p", { class: "notice", role: "status" }, "Quick actions and CLI need a live Android proxy connection.") : null,
      el("div", { class: "toolbar" },
        el("button", { class: "btn", type: "button", disabled: !ready, onclick: () => dispatch("ping", {}) }, "PING"),
        el("button", { class: "btn", type: "button", disabled: !ready, onclick: () => dispatch("app_exit", {}, "Stop the active Flipper app?") }, "STOP ACTIVE APP"),
        el("button", { class: "btn", type: "button", disabled: !ready, onclick: () => dispatch("reboot", {}, "Reboot the connected Flipper Zero?") }, "REBOOT")),
      el("div", { class: "kv" }, el("h3", {}, "CLI"), form, log),
      commandLog(cmds));
    scheduleRefresh(pc, "console");
  }

  function commandLog(cmds) {
    const rows = (cmds || []).map((c) => el("li", { class: "goal" },
      el("div", { class: "goal-main" },
        el("div", { class: "goal-top" },
          el("span", { class: "kind" }, (c.status || "").toUpperCase()),
          el("h2", { class: "goal-title" }, c.action),
          el("span", { class: "led" }, c.id.slice(0, 8))),
        el("p", { class: "goal-meta" }, `${fmt.time(c.created_at)} · ${resultText(c).slice(0, 180) || "—"}`))));
    return el("div", { class: "kv" }, el("h3", {}, "RECENT COMMANDS"),
      rows.length ? el("ul", { class: "goal-list" }, rows) : el("p", { class: "goal-meta" }, "No commands yet."));
  }

  let refreshTimer = null;
  function scheduleRefresh(pc, tab) {
    if (refreshTimer) clearInterval(refreshTimer);
    refreshTimer = setInterval(async () => {
      if (!pc.isConnected || S.view !== "flipper" || S.tab !== tab) {
        clearInterval(refreshTimer);
        refreshTimer = null;
        return;
      }
      if (tab !== "status") return;
      try { await views.flipper.render(pc, tab); } catch { /* keep last paint */ }
    }, 5000);
  }
})();
