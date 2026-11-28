// Shared by every page of the Dabir viewer.

export const $ = (s, root = document) => root.querySelector(s);
export const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
// A colour of common.css by name, as a var() reference: it is resolved where it is used, so a box on
// the (always white) page gets the light value while the legend beside it follows the theme.
export const css = (v) => `var(${v})`;
export const num = (v, d = 2) => v == null ? "—" : (Number.isInteger(v) ? v : v.toFixed(d));
export const params = new URLSearchParams(location.search);

// Show invisible characters as code points so ZWNJ, PUA and control codes are visible.
export function readable(t) {
  if (t == null || t === "") return '<span class="muted">—</span>';
  return [...t].map((ch) => {
    const cp = ch.codePointAt(0);
    const odd = cp < 0x20 || (cp >= 0x200b && cp <= 0x200f) || (cp >= 0xe000 && cp <= 0xf8ff) || cp === 0xfffd || cp === 0x20;
    return odd ? `<span class="muted" title="${ch === " " ? "space" : ""}">‹U+${cp.toString(16).toUpperCase().padStart(4, "0")}›</span>` : esc(ch);
  }).join("");
}
export const cps = (t) => t ? [...t].map((c) => "U+" + c.codePointAt(0).toString(16).toUpperCase().padStart(4, "0")).join(" ") : "";

export function status(msg, err = false) {
  const el = $("#status");
  if (el) { el.textContent = msg; el.className = err ? "err" : "muted"; }
}

export async function api(path, opts) {
  const res = await fetch(path, opts);
  const body = await res.json().catch(() => ({ error: `HTTP ${res.status}` }));
  if (!res.ok) throw new Error(body.error || `HTTP ${res.status}`);
  return body;
}

// Links between the pages carry the document id in the query string.
export const pageUrl = (doc, page = 0, seq = null) => `/pages?doc=${doc}&page=${page + 1}${seq != null ? `&seq=${seq}` : ""}`;
export const docUrl = (doc) => `/doc?doc=${doc}`;
export const fontUrl = (doc, font = null) => `/fonts?doc=${doc}${font != null ? `&font=${font}` : ""}`;

// The top bar: brand, the site's own pages, then the document and its page switcher. `active` is
// "home", "bank", "manual", "doc", "pages" or "fonts".
export function header(doc, active) {
  const el = $("#nav");
  const on = (name) => (active === name ? "on" : "");
  el.innerHTML = `<a class="brand" href="/"><img src="/static/favicon.svg" alt="">Dabir</a>
    <nav class="pages site">
      <a href="/" class="${on("home")}">Read a PDF</a>
      <a href="/bank" class="${on("bank")}">Bank</a>
      <a href="/manual" class="${on("manual")}">Documentation</a>
    </nav>` + (doc ? `
    <span class="docname" title="${esc(doc.name)}">${esc(doc.name)}</span>
    <nav class="pages">
      <a href="${docUrl(doc.id)}" class="${on("doc")}">Overview</a>
      <a href="${pageUrl(doc.id)}" class="${on("pages")}">Pages</a>
      <a href="${fontUrl(doc.id)}" class="${on("fonts")}">Fonts</a>
    </nav>` : "");
}

// What a bank glyph stands for, from its origins: the characters, and the letter forms named.
export const originChars = (origins) => [...new Set((origins || []).map((o) => o.chars))];
export const originForms = (origins) => [...new Set((origins || []).map((o) => o.form).filter(Boolean))];

// The document named in ?doc=, or null (with a message pointing back home) when the server no
// longer has it.
export async function currentDoc() {
  const id = params.get("doc");
  if (!id) { location.replace("/"); return null; }
  try {
    return await api(`/api/docs/${id}`);
  } catch (e) {
    document.querySelector("main").innerHTML = `<div class="empty">${esc(e.message)}.<br><br><a href="/">Upload it again</a></div>`;
    return null;
  }
}

// Status of a font's identification, as a colored pill.
const FONT_STATUS = {
  identified: "--good", partial: "--warn", unidentified: "--bad", "no outlines": "--muted",
  "not embedded": "--muted", "not read": "--bad",
};
export const fontStatus = (s) => s ? `<span class="pill" style="color:var(${FONT_STATUS[s] || "--muted"})">${esc(s)}</span>` : "";

// Font triage's verdict on a font's ToUnicode map (triage.py), as a colored pill.
const VERDICT = { sound: "--good", broken: "--bad", suspect: "--warn", unchecked: "--muted", "no map": "--muted" };
// The words shown for a verdict: what it is about (the font's ToUnicode map) and what it says.
export const verdictLabel = (v) => (v === "no map" ? "no ToUnicode" : `ToUnicode ${v}`);
export const verdict = (v) => v ? `<span class="pill" style="color:var(${VERDICT[v] || "--muted"})">${esc(verdictLabel(v))}</span>` : "";
// One map entry's check against the bank, as a word in its colour.
const ENTRY = { agrees: "--good", variant: "--good", wrong: "--bad", unchecked: "--muted", empty: "--muted", blank: "--muted", "no glyph": "--muted" };
export const entryColor = (c) => `var(${ENTRY[c] || "--muted"})`;

// How a glyph's character was decided (chars.py), as a colored pill.
const CHAR_STATUS = {
  shape: "--good", manual: "--good", proposed: "--warn", "glyph-name": "--accent", tounicode: "--accent",
  unverified: "--bad", blank: "--muted",
};
export const charStatus = (s) => s ? `<span class="pill" style="color:var(${CHAR_STATUS[s] || "--muted"})">${esc(s)}</span>` : "";
export const charColor = (s) => `var(${CHAR_STATUS[s] || "--muted"})`;
// The colour of a value in each of the maps above, for bars and legends.
const CHECK = { agrees: "--good", variant: "--good", wrong: "--bad", differs: "--warn", missing: "--muted" };
export const colorOf = (kind, v) => `var(${({ font: FONT_STATUS, verdict: VERDICT, char: CHAR_STATUS, check: CHECK }[kind] || {})[v] || "--muted"})`;
