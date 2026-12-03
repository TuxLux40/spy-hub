/* OPSAT WERKZEUGE: it-tools style helpers for OSINT work.
   Add a tool by appending to TOOLS: fields + run(values) -> result. */
(() => {
  "use strict";
  const { el, api } = window.OPSAT;
  const local = (tool, args) => api("/tools/local", { method: "POST", body: { tool, args } }).then((r) => r.result);

  const TOOLS = [
    {
      id: "kodieren", label: "ENCODE", desc: "Encode and decode Base64, URL or hex.",
      fields: [
        { name: "text", label: "Input", type: "textarea" },
        { name: "codec", label: "Format", type: "select", options: ["base64", "url", "hex"] },
        { name: "direction", label: "Direction", type: "select", options: [["encode", "encode"], ["decode", "decode"]] },
      ],
      run: (v) => local("encode", v),
    },
    {
      id: "hashes", label: "HASHES", desc: "MD5, SHA-1, SHA-256, SHA-512 of a text.",
      fields: [{ name: "text", label: "Text", type: "textarea" }],
      run: (v) => local("hashes", v),
    },
    {
      id: "jwt", label: "JWT", desc: "Decode a JSON Web Token (signature not verified).",
      fields: [{ name: "token", label: "Token", type: "textarea" }],
      run: (v) => local("jwt", v),
    },
    {
      id: "zeit", label: "TIMESTAMP", desc: "Unix epoch (s/ms) ↔ ISO date, UTC and Berlin.",
      fields: [{ name: "value", label: "Epoch or ISO date", type: "text", placeholder: "1764170000 or 2026-11-26T18:00" }],
      run: (v) => local("timestamp", v),
    },
    {
      id: "usernames", label: "USERNAMES", desc: "Username variants from first and last name (umlauts transliterated).",
      fields: [
        { name: "first", label: "First name", type: "text" },
        { name: "last", label: "Last name", type: "text" },
        { name: "extra", label: "Suffixes (e.g. 90, 1990)", type: "text" },
      ],
      run: (v) => local("usernames", v),
    },
    {
      id: "emails", label: "E-MAIL PERM.", desc: "Possible e-mail addresses from names and domains.",
      fields: [
        { name: "first", label: "First name", type: "text" },
        { name: "last", label: "Last name", type: "text" },
        { name: "domains", label: "Domains (comma)", type: "text", placeholder: "gmail.com, web.de, gmx.de" },
      ],
      run: (v) => local("emails", v),
    },
    {
      id: "cidr", label: "IP / CIDR", desc: "Network, mask, broadcast, host range.",
      fields: [{ name: "value", label: "IP/prefix", type: "text", placeholder: "192.168.1.0/24" }],
      run: (v) => local("cidr", v),
    },
    {
      id: "url", label: "URL / DEFANG", desc: "Split a URL and defang it for reports (hxxp, [.]).",
      fields: [{ name: "value", label: "URL", type: "text" }],
      run: (v) => local("url", v),
    },
    {
      id: "regex", label: "REGEX", desc: "Test a regular expression against text in the browser.",
      fields: [
        { name: "pattern", label: "Pattern", type: "text", placeholder: "\\b[\\w.]+@[\\w.]+\\b" },
        { name: "flags", label: "Flags", type: "text", value: "gi" },
        { name: "text", label: "Text", type: "textarea" },
      ],
      run: async (v) => {
        const re = new RegExp(v.pattern, (v.flags || "").replace(/[^dgimsuy]/g, "").includes("g") ? v.flags : (v.flags || "") + "g");
        const out = [];
        for (const m of v.text.matchAll(re)) {
          out.push({ index: m.index, match: m[0], groups: m.slice(1) });
          if (out.length >= 500) break;
        }
        return { hits: out.length, matches: out };
      },
    },
    {
      id: "dns", label: "DNS", desc: "DNS lookup with dig on the node. An IP gives PTR.",
      fields: [
        { name: "name", label: "Name or IP", type: "text", placeholder: "example.com" },
        { name: "type", label: "Type", type: "select", options: ["A", "AAAA", "MX", "TXT", "NS", "CNAME", "SOA", "CAA", "SRV"] },
        { name: "server", label: "Server (optional, IP)", type: "text", placeholder: "1.1.1.1" },
      ],
      run: (v) => api("/tools/dns", { method: "POST", body: { ...v, server: v.server || null } }),
    },
    {
      id: "whois", label: "WHOIS", desc: "Registration data for a domain or IP.",
      fields: [{ name: "query", label: "Domain or IP", type: "text" }],
      run: (v) => api("/tools/whois", { method: "POST", body: v }).then((r) => r.text),
    },
    {
      id: "scrape", label: "SCRAPE", desc: "Fetch a web page as Markdown (Firecrawl, default scraper). Runs via the configured Firecrawl service.",
      fields: [
        { name: "url", label: "URL", type: "text", placeholder: "https://example.com/page" },
        { name: "only_main", label: "Main content only", type: "select", options: [["1", "yes"], ["0", "no, whole page"]] },
      ],
      run: (v) => api("/tools/scrape", { method: "POST", body: { url: (v.url || "").trim(), only_main: v.only_main !== "0" } }),
    },
    {
      id: "exif", label: "EXIF", desc: "Read a file's metadata with exiftool. The file is not stored.",
      fields: [{ name: "file", label: "File", type: "file" }],
      run: async (v, form) => {
        const f = form.querySelector('input[type="file"]').files[0];
        if (!f) throw new Error("No file chosen");
        return api(`/tools/exif?filename=${encodeURIComponent(f.name)}`, { method: "POST", body: await f.arrayBuffer(), raw: true });
      },
    },
  ];

  function field(f) {
    const id = `wz-${f.name}-${Math.random().toString(36).slice(2, 7)}`;
    let input;
    if (f.type === "textarea") input = el("textarea", { id, name: f.name, rows: 4, spellcheck: "false", placeholder: f.placeholder || "" });
    else if (f.type === "select") input = el("select", { id, name: f.name }, f.options.map((o) => Array.isArray(o) ? el("option", { value: o[0] }, o[1]) : el("option", { value: o }, o)));
    else if (f.type === "file") input = el("input", { id, name: f.name, type: "file" });
    else input = el("input", { id, name: f.name, type: "text", spellcheck: "false", placeholder: f.placeholder || "", value: f.value || "" });
    return el("label", { class: "field", for: id }, el("span", { class: "field-label" }, f.label), input);
  }

  function renderResult(out, result) {
    out.replaceChildren();
    if (typeof result === "string") { out.append(el("pre", { class: "out" }, result)); return; }
    if (Array.isArray(result) && result.every((x) => typeof x === "string")) {
      out.append(el("p", { class: "goal-meta" }, `${result.length} entries`),
        el("pre", { class: "out" }, result.join("\n")), window.OPSAT.copyBtn(result.join("\n"), "ALLE KOPIEREN"));
      return;
    }
    if (result && result.answers) {
      out.append(el("p", { class: "goal-meta" }, `${result.query}  ·  ${result.type}  ·  ${result.status}`));
      out.append(el("pre", { class: "out" }, result.answers.length ? result.answers.map((a) => `${a.type.padEnd(6)} ${a.ttl.padStart(6)}  ${a.data}`).join("\n") : "(keine Antwort)"));
      return;
    }
    if (result && typeof result.markdown === "string") {
      out.append(el("p", { class: "goal-meta" }, `${result.title || result.url}  ·  HTTP ${result.status ?? "—"}  ·  ${result.length} Zeichen`),
        window.OPSAT.copyBtn(result.markdown, "COPY MARKDOWN"),
        el("article", { class: "md scrape-md", html: window.OPSAT_MD.render(result.markdown.slice(0, 60000)) }));
      return;
    }
    if (result && result.tags) {
      if (result.gps) out.append(el("p", { class: "notice notice-warn" }, `GPS: ${result.gps.lat}, ${result.gps.lon}`));
      out.append(el("pre", { class: "out" }, Object.entries(result.tags).map(([k, v]) => `${k.padEnd(34)} ${typeof v === "object" ? JSON.stringify(v) : v}`).join("\n")));
      return;
    }
    out.append(el("pre", { class: "out" }, JSON.stringify(result, null, 2)));
  }

  function renderTool(container, tool) {
    const out = el("div", { class: "tool-out" });
    const form = el("form", { class: "tool-form" }, tool.fields.map(field),
      el("div", { class: "form-actions" }, el("button", { class: "btn btn-ink", type: "submit" }, "RUN")));
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const vals = {};
      for (const f of tool.fields) if (f.type !== "file") vals[f.name] = form.elements[f.name].value;
      out.replaceChildren(el("p", { class: "goal-meta" }, "RUNNING …"));
      try { renderResult(out, await tool.run(vals, form)); }
      catch (err) { out.replaceChildren(el("p", { class: "err" }, err.message)); }
    });
    container.replaceChildren(
      el("div", { class: "kv tool" }, el("h3", {}, tool.label), el("p", { class: "goal-sub" }, tool.desc), form, out));
  }

  window.OPSAT.werkzeuge = { TOOLS, renderTool };
})();
