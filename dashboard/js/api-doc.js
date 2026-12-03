/* Minimal offline OpenAPI viewer for /api/v1 (no CDN). */
(async () => {
  "use strict";
  const spec = await (await fetch("/api/v1/openapi.json", { cache: "no-store" })).json();
  const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  document.getElementById("t").textContent = `${spec.info.title} · v${spec.info.version}`;
  document.getElementById("d").textContent = spec.info.description || "";
  const schemas = spec.components?.schemas || {};
  const ref = (s) => (s && s.$ref ? schemas[s.$ref.split("/").pop()] : s);
  const schemaText = (s) => {
    s = ref(s);
    if (!s) return "";
    if (s.properties) return Object.entries(s.properties).map(([k, v]) => {
      v = ref(v) || {};
      const t = v.type || (v.enum ? "enum" : (v.anyOf || []).map((x) => x.type || (x.enum ? x.enum.join("|") : "")).filter(Boolean).join("|")) || (v.const ?? "");
      return `${k}${(s.required || []).includes(k) ? "*" : ""}: ${t}${v.enum ? " " + v.enum.join("|") : ""}${v.description ? "  — " + v.description : ""}`;
    }).join("\n");
    return JSON.stringify(s);
  };
  const byTag = {};
  for (const [path, ops] of Object.entries(spec.paths)) {
    for (const [method, op] of Object.entries(ops)) {
      (byTag[(op.tags || ["other"])[0]] ||= []).push({ path, method, op });
    }
  }
  const html = Object.entries(byTag).map(([tag, ops]) => `<h2>${esc(tag.toUpperCase())}</h2>` + ops.map(({ path, method, op }) => {
    const params = (op.parameters || []).map((p) => `${p.name}${p.required ? "*" : ""} (${p.in}): ${esc(ref(p.schema)?.type || "")}${p.description ? " — " + esc(p.description) : ""}`).join("\n");
    const body = op.requestBody?.content?.["application/json"]?.schema;
    return `<details><summary><span class="m">${method.toUpperCase()}</span><span class="p">${esc(path)}</span><span class="s">${esc(op.summary || "")}</span></summary><div>
      ${params ? `<p>Parameter</p><pre>${esc(params)}</pre>` : ""}
      ${body ? `<p>Body (JSON)</p><pre>${esc(schemaText(body))}</pre>` : ""}
      ${!params && !body ? "<p>No parameters.</p>" : ""}</div></details>`;
  }).join("")).join("");
  document.getElementById("list").innerHTML = html;
})();
