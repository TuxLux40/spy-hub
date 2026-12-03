/* OPSAT Markdown renderer: small, escape-first, Obsidian-flavoured.
   Supports frontmatter, headings, lists, tasks, tables, callouts, code,
   links, [[wikilinks]] and ![[embeds]] from Medien/. No raw HTML. */
(() => {
  "use strict";
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const IMG = /\.(png|jpe?g|gif|webp|svg)$/i;

  function mediaUrl(name) {
    const file = name.split("/").pop();
    return "/api/v1/media?path=" + encodeURIComponent("Medien/" + file);
  }

  function inline(text, ctx) {
    let s = esc(text);
    const codes = [];
    s = s.replace(/`([^`]+)`/g, (_, c) => { codes.push(c); return `\u0000${codes.length - 1}\u0000`; });
    // embeds ![[file|alt]]
    s = s.replace(/!\[\[([^\]|]+)(?:\|([^\]]*))?\]\]/g, (_, target, alt) => {
      if (IMG.test(target)) return `<img class="md-img" src="${mediaUrl(target)}" alt="${alt || target}" loading="lazy">`;
      return `<a href="#" class="wikilink" data-wiki="${target}">${target}</a>`;
    });
    // images ![alt](src)
    s = s.replace(/!\[([^\]]*)\]\(([^)\s]+)\)/g, (_, alt, src) => {
      if (/^https?:/i.test(src)) return `<a href="${src}" target="_blank" rel="noopener noreferrer">[Image: ${alt || "external"}]</a>`;
      return IMG.test(src) ? `<img class="md-img" src="${mediaUrl(decodeURIComponent(src))}" alt="${alt}" loading="lazy">` : alt;
    });
    // wikilinks [[target|alias]]
    s = s.replace(/\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|([^\]]*))?\]\]/g, (_, target, alias) =>
      `<a href="#" class="wikilink" data-wiki="${target}">${alias || target}</a>`);
    // links [txt](url)
    s = s.replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (_, txt, url) => {
      if (/^https?:\/\//i.test(url.replace(/&amp;/g, "&"))) return `<a href="${url}" target="_blank" rel="noopener noreferrer">${txt}</a>`;
      return `<a href="#" class="wikilink" data-wiki="${decodeURIComponent(url).replace(/\.md$/, "")}">${txt}</a>`;
    });
    // bare urls
    s = s.replace(/(^|[\s(])(https?:\/\/[^\s<)]+)/g, (_, pre, url) => `${pre}<a href="${url}" target="_blank" rel="noopener noreferrer">${url}</a>`);
    s = s.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
      .replace(/(^|[^*])\*([^*\s][^*]*)\*/g, "$1<em>$2</em>")
      .replace(/(^|\W)_([^_\s][^_]*)_(?=\W|$)/g, "$1<em>$2</em>")
      .replace(/~~([^~]+)~~/g, "<del>$1</del>")
      .replace(/==([^=]+)==/g, "<mark>$1</mark>")
      .replace(/(^|\s)#([A-Za-zÄÖÜäöü0-9_\/-]+)/g, '$1<span class="md-tag">#$2</span>');
    s = s.replace(/\u0000(\d+)\u0000/g, (_, i) => `<code>${codes[+i]}</code>`);
    return s;
  }

  function frontmatter(src) {
    if (!src.startsWith("---\n")) return [null, src];
    const end = src.indexOf("\n---", 4);
    if (end < 0) return [null, src];
    return [src.slice(4, end), src.slice(end + 4).replace(/^\n+/, "")];
  }

  function fmTable(block) {
    const rows = [];
    let key = null;
    for (const line of block.split("\n")) {
      const m = line.match(/^([^\s:#][^:]*):\s*(.*)$/);
      if (m) { key = m[1]; rows.push([key, m[2]]); }
      else if (key && /^\s*-\s+/.test(line)) {
        const last = rows[rows.length - 1];
        last[1] = (last[1] ? last[1] + ", " : "") + line.replace(/^\s*-\s+/, "");
      }
    }
    return `<dl class="md-fm">${rows.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v.replace(/^["']|["']$/g, "")) || "—"}</dd>`).join("")}</dl>`;
  }

  function table(lines, ctx) {
    const cells = (l) => l.trim().replace(/^\||\|$/g, "").replace(/\\\|/g, "\u0001").split("|").map((c) => c.trim().replace(/\u0001/g, "|"));
    const head = cells(lines[0]);
    const body = lines.slice(2).map(cells);
    return `<div class="md-tablewrap"><table class="md-table"><thead><tr>${head.map((h) => `<th>${inline(h, ctx)}</th>`).join("")}</tr></thead><tbody>${
      body.map((r) => `<tr>${r.map((c) => `<td>${inline(c, ctx)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
  }

  function blocks(src, ctx) {
    const lines = src.replace(/\r/g, "").split("\n");
    const out = [];
    let i = 0;
    while (i < lines.length) {
      const line = lines[i];
      if (/^\s*$/.test(line)) { i++; continue; }
      const fence = line.match(/^(```|~~~)\s*([\w-]*)/);
      if (fence) {
        const buf = [];
        i++;
        while (i < lines.length && !lines[i].startsWith(fence[1])) buf.push(lines[i++]);
        i++;
        out.push(`<pre class="md-code" data-lang="${esc(fence[2])}"><code>${esc(buf.join("\n"))}</code></pre>`);
        continue;
      }
      const h = line.match(/^(#{1,6})\s+(.*)$/);
      if (h) { out.push(`<h${h[1].length} class="md-h">${inline(h[2], ctx)}</h${h[1].length}>`); i++; continue; }
      if (/^\s*([-*_])\s*\1\s*\1[\s\1]*$/.test(line)) { out.push("<hr>"); i++; continue; }
      if (/^>/.test(line)) {
        const buf = [];
        while (i < lines.length && /^>/.test(lines[i])) buf.push(lines[i++].replace(/^>\s?/, ""));
        const call = buf[0].match(/^\[!(\w+)\][+-]?\s*(.*)$/);
        if (call) {
          out.push(`<div class="md-callout" data-type="${esc(call[1].toLowerCase())}"><div class="md-callout-title">${inline(call[2] || call[1].toUpperCase(), ctx)}</div>${blocks(buf.slice(1).join("\n"), ctx)}</div>`);
        } else {
          out.push(`<blockquote>${blocks(buf.join("\n"), ctx)}</blockquote>`);
        }
        continue;
      }
      if (/^\s*\|/.test(line) && i + 1 < lines.length && /^\s*\|?\s*:?-{2,}/.test(lines[i + 1])) {
        const buf = [];
        while (i < lines.length && /^\s*\|/.test(lines[i])) buf.push(lines[i++]);
        out.push(table(buf, ctx));
        continue;
      }
      if (/^\s*([-*+]|\d+[.)])\s+/.test(line)) {
        const ordered = /^\s*\d/.test(line);
        const items = [];
        while (i < lines.length && (/^\s*([-*+]|\d+[.)])\s+/.test(lines[i]) || (/^\s{2,}\S/.test(lines[i]) && items.length))) {
          const l = lines[i++];
          const m = l.match(/^(\s*)([-*+]|\d+[.)])\s+(.*)$/);
          if (m) items.push({ depth: Math.floor(m[1].replace(/\t/g, "  ").length / 2), text: m[3] });
          else items[items.length - 1].text += " " + l.trim();
        }
        const tag = ordered ? "ol" : "ul";
        out.push(`<${tag} class="md-list">${items.map((it) => {
          const task = it.text.match(/^\[([ xX])\]\s*(.*)$/);
          const body = task ? `<span class="md-check" data-on="${task[1] !== " "}"></span>${inline(task[2], ctx)}` : inline(it.text, ctx);
          return `<li style="margin-left:${it.depth * 18}px">${body}</li>`;
        }).join("")}</${tag}>`);
        continue;
      }
      const buf = [];
      while (i < lines.length && lines[i].trim() && !/^(#{1,6}\s|>|```|~~~|\s*([-*+]|\d+[.)])\s+|\s*\|)/.test(lines[i])) buf.push(lines[i++]);
      if (!buf.length) { buf.push(lines[i++]); }
      out.push(`<p>${buf.map((l) => inline(l, ctx)).join("<br>")}</p>`);
    }
    return out.join("\n");
  }

  function render(src, ctx = {}) {
    const [fm, body] = frontmatter(src || "");
    return (fm ? fmTable(fm) : "") + blocks(body, ctx);
  }

  window.OPSAT_MD = { render, esc };
})();
