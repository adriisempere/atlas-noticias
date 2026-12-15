// Componentes de interfaz sin dependencias. NUNCA se usa innerHTML con datos: todo va por textContent.

import {
  categoryLabel, kindLabel, kindHelp, WINDOWS, windowLabel, langName, relTime, absTime, hostOf,
  activeFilterCount, serializeFilters, crossLeanClusters, leanBalance,
} from "./filters.js";
import { LEANS, LEAN_IDS, NONE, BASES, GROUPS, leanLabel, leanShort, baseLabel, groupLabel } from "./lean.js";
import { translate, needsTranslation, googleLink, errorMessage, viaLabel } from "./translate.js";
import { saved, readStore, settings } from "./store.js";
import { t, tn, getLang, fmtNumber } from "./i18n.js";

// ───────── DOM ─────────
const BOOL = new Set(["hidden", "disabled", "open", "required", "checked", "selected", "readonly"]);
export function h(tag, props, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k === "class") el.className = v;
    else if (k === "dataset") Object.assign(el.dataset, v);
    else if (k.startsWith("on") && typeof v === "function") el.addEventListener(k.slice(2).toLowerCase(), v);
    else if (k === "value") el.value = v;
    else if (BOOL.has(k)) { if (v) el.setAttribute(k, ""); }
    else el.setAttribute(k, v === true ? "" : String(v));
  }
  append(el, kids);
  return el;
}
export function append(el, kids) {
  for (const k of kids.flat(Infinity)) {
    if (k == null || k === false) continue;
    el.append(k instanceof Node ? k : document.createTextNode(String(k)));
  }
  return el;
}
export const clear = (el) => { while (el.firstChild) el.removeChild(el.firstChild); return el; };
export const safeUrl = (u) => (/^https?:\/\//i.test(u || "") ? u : "#");

const SVG = "http://www.w3.org/2000/svg";
const ICONS = {
  search: "M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM20 20l-4-4",
  bookmark: "M7 4h10v16l-5-4-5 4z",
  close: "M6 6l12 12M18 6 6 18",
  external: "M14 4h6v6M20 4l-9 9M18 14v5H5V6h5",
  sun: "M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM12 2v2M12 20v2M4 12H2M22 12h-2M5 5l1.5 1.5M17.5 17.5 19 19M5 19l1.5-1.5M17.5 6.5 19 5",
  moon: "M20 14.5A8 8 0 0 1 9.5 4 8 8 0 1 0 20 14.5z",
  sliders: "M4 7h9M17 7h3M4 17h3M11 17h9M15 5v4M9 15v4",
  chevron: "M6 9l6 6 6-6",
  check: "M5 12l5 5 9-10",
  globe: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM3 12h18M12 3c3.5 3.2 3.5 14.8 0 18M12 3c-3.5 3.2-3.5 14.8 0 18",
  grid: "M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h6v6h-6z",
  list: "M8 6h12M8 12h12M8 18h12M4 6h.01M4 12h.01M4 18h.01",
  alert: "M12 4 3 20h18zM12 10v4M12 17h.01",
  link: "M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1",
  swap: "M7 7h11l-3-3M17 17H6l3 3",
  translate: "M4 5h9M8.5 3v2M6 5c.6 3.2 3 6 6 7.2M12 5c-.6 3.2-3 6-6 7.2M13 21l4-9 4 9M14.4 18h5.2",
};
export function icon(name, cls = "") {
  const s = document.createElementNS(SVG, "svg");
  s.setAttribute("viewBox", "0 0 24 24");
  s.setAttribute("class", `ic ${cls}`.trim());
  s.setAttribute("aria-hidden", "true");
  const p = document.createElementNS(SVG, "path");
  p.setAttribute("d", ICONS[name] || "");
  s.append(p);
  return s;
}

let toastTimer;
export function toast(msg) {
  const box = document.getElementById("toasts");
  if (!box) return;
  clear(box).append(h("div", { class: "toast" }, msg));
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => clear(box), 3200);
}

export async function copyText(text) {
  try { await navigator.clipboard.writeText(text); return true; } catch {
    const t = h("textarea", { value: text, class: "sr-only", "aria-hidden": "true", tabindex: "-1" });
    document.body.append(t); t.select();
    let ok = false; try { ok = document.execCommand("copy"); } catch { /* */ }
    t.remove(); return ok;
  }
}

// ───────── Etiquetas ─────────
export const sideClass = (color) => `side-${color || "n"}`;

export const kindBadge = (kind) =>
  h("span", { class: `kind kind-${kind || "unknown"}`, title: kindHelp(kind) }, kindLabel(kind));

export const sideMark = (color) => h("span", { class: `mark ${sideClass(color)}`, "aria-hidden": "true" });

export function balanceBar(sides) {
  const total = sides.reduce((n, s) => n + s.count, 0) || 1;
  const label = sides.map((s) => `${s.label}: ${tn("count.news", s.count)}`).join(". ");
  const bar = h("div", { class: "balance", role: "img", "aria-label": label },
    sides.map((s) => {
      const seg = h("span", { class: `seg ${sideClass(s.color)}${s.neutral ? " neutral" : ""}` });
      seg.style.flexGrow = String(Math.max(s.count, total * 0.02));
      return seg;
    }));
  return bar;
}

export function sideLegend(sides) {
  return h("ul", { class: "side-legend" },
    sides.map((s) => h("li", null, sideMark(s.color), h("span", { class: "lbl" }, s.label), h("span", { class: "n" }, String(s.count)))));
}

/** Orientación editorial del medio: 5 puntos con el activo relleno + texto (no depende del color). */
export function leanBadge(src) {
  if (!src || !src.lean || !settings.get().leanBadges) return null;
  const pos = LEANS.findIndex((l) => l.id === src.lean);
  if (pos < 0) return null;
  const l = LEANS[pos];
  const hasBase = src.lean_basis in BASES;
  const title = t(hasBase ? "ui.leanTitleBase" : "ui.leanTitle", { lean: leanLabel(l.id), base: hasBase ? baseLabel(src.lean_basis) : "" });
  return h("span", { class: `lean lean-${l.id}`, title },
    h("span", { class: "pos", "aria-hidden": "true" }, LEANS.map((_, i) => h("i", { class: i === pos ? "on" : "" }))),
    h("span", { class: "lbl", "aria-hidden": "true" }, leanShort(l.id)),
    h("span", { class: "sr-only" }, t("ui.leanSr", { lean: leanLabel(l.id) })));
}

/** Barra con el reparto de titulares por orientación. Devuelve null si no hay al menos dos orientaciones distintas. */
export function leanPanorama(arts, sources) {
  const b = leanBalance(arts, sources);
  const present = [...LEAN_IDS, NONE].filter((id) => b.counts[id]);
  if (present.filter((id) => id !== NONE).length < 2) return null;
  const label = present.map((id) => `${leanLabel(id)}: ${tn("count.headlines", b.counts[id])}`).join(". ");
  const bar = h("div", { class: "balance lean-bar", role: "img", "aria-label": label },
    present.map((id) => { const seg = h("span", { class: `seg lean-${id}` }); seg.style.flexGrow = String(Math.max(b.counts[id], b.total * 0.02)); return seg; }));
  const legend = h("ul", { class: "side-legend" },
    present.map((id) => h("li", null, h("span", { class: `swatch lean-${id}`, "aria-hidden": "true" }), h("span", { class: "lbl" }, leanLabel(id)), h("span", { class: "n" }, String(b.counts[id])))));
  return h("section", { class: "panorama", "aria-labelledby": "pan-h" },
    h("h2", { id: "pan-h" }, t("pan.title")),
    h("p", { class: "muted" }, t("pan.text", { n: fmtNumber(b.total) })),
    bar, legend);
}

/** «Mismo suceso, distintas orientaciones»: columnas izquierda / centro / derecha. Devuelve null si no hay sucesos. */
export function leanCrossSection(arts, sources) {
  const list = crossLeanClusters(arts, sources);
  if (!list.length) return null;
  const PAGE = 3;
  let n = 0;
  const box = h("div", { class: "cross-list" });
  const more = h("button", { class: "btn more", type: "button" });
  const draw = () => {
    for (const c of list.slice(n, n + PAGE)) {
      const groups = GROUPS.filter((g) => c.byGroup[g.id].length);
      const cols = groups.map((g) => h("div", { class: `cross-col grp-${g.id}` },
        h("h3", null, h("span", { class: `swatch grp-${g.id}`, "aria-hidden": "true" }), groupLabel(g.id)),
        c.byGroup[g.id].slice(0, 2).map((a) => {
          const src = sources[a.source] || {};
          return h("p", { class: "cross-story" },
            autoTranslateLink(h("a", { href: safeUrl(a.url), target: "_blank", rel: "noopener noreferrer", onclick: () => readStore.mark(a.id) }, a.title), a),
            h("span", { class: "story-meta" }, h("span", { class: "src" }, src.name || hostOf(a.url)), leanBadge(src),
              h("time", { datetime: a.published, title: absTime(a.published) }, relTime(a.published))));
        })));
      const item = h("article", { class: "cross-item" }, ...cols);
      item.style.setProperty("--n", String(cols.length));
      box.append(item);
    }
    n += PAGE;
    more.hidden = n >= list.length;
    more.textContent = t("ui.moreEvents", { n: Math.max(0, list.length - n) });
  };
  more.addEventListener("click", draw);
  draw();
  return h("details", { class: "cross lean-cross" },
    h("summary", null, h("h2", null, t("cross.leanTitle")), h("span", { class: "pill" }, String(list.length)), icon("chevron")),
    h("p", { class: "muted" }, t("cross.leanText")),
    box, more);
}

// ───────── Noticias ─────────
function snapshot(a, src) {
  return { id: a.id, title: a.title, url: a.url, source: a.source, sname: src.name || hostOf(a.url), skind: src.kind || "unknown",
    slean: src.lean || "", slean_basis: src.lean_basis || "",
    published: a.published, category: a.category, lang: a.lang, image: a.image || "", summary: a.summary || "",
    ...(a.trTitle ? { trTitle: a.trTitle, trSummary: a.trSummary || "", trLang: a.trLang } : {}) };
}

function saveButton(a, src) {
  const btn = h("button", { class: "icon-btn save", type: "button", "aria-pressed": String(saved.has(a.id)), "aria-label": t("ui.saveAria"), title: t("ui.saveTitle") }, icon("bookmark"));
  btn.addEventListener("click", () => {
    const on = saved.toggle(snapshot(a, src));
    btn.setAttribute("aria-pressed", String(on));
    toast(on ? t("ui.saved") : t("ui.unsaved"));
  });
  return btn;
}

function meta(a, src, ctx) {
  const side = ctx.sides?.get(a.side);
  const bits = [
    side && h("span", { class: `side-tag ${sideClass(side.color)}` }, sideMark(side.color), side.label),
    h("span", { class: "src" }, src.name || hostOf(a.url)),
    h("span", null, kindBadge(src.kind)),
    leanBadge(src),
    h("time", { datetime: a.published, title: absTime(a.published) }, a.nodate ? t("time.today") : relTime(a.published)),
    ctx.showCategory !== false && h("span", { class: "cat" }, categoryLabel(a.category, t("cat.general"))),
    a.via === "gnews" && h("span", { class: "via", title: t("ui.viaTitle") }, t("ui.via")),
  ];
  return h("p", { class: "story-meta" }, bits);
}

// ── Traducción de titulares y resúmenes ──
// Orden de preferencia: 1) traducción que ya viene en los datos (a.trTitle/a.trSummary, ver store.js),
// 2) traducción al vuelo en el dispositivo o en línea (translate.js, solo el titular). El original se ve siempre.
let io = null;
function whenVisible(el, fn) {
  if (typeof IntersectionObserver === "undefined") { fn(); return; }
  io ||= new IntersectionObserver((entries) => {
    for (const e of entries) if (e.isIntersecting) { io.unobserve(e.target); e.target._whenVisible?.(); }
  }, { rootMargin: "300px 0px" });
  el._whenVisible = fn;
  io.observe(el);
}

const hasServerTr = (a, lang) => !!(a.trTitle && a.trLang === lang);

/** Traduce un enlace suelto (secciones de comparación) cuando el ajuste «traducir» está activo. Devuelve el mismo enlace. */
export function autoTranslateLink(link, a) {
  const s = settings.get();
  const lang = getLang();
  if (a.lang) link.setAttribute("lang", a.lang);
  if (!s.translate || !needsTranslation(a, lang)) return link;
  const apply = (text) => { link.textContent = text; link.setAttribute("lang", lang); link.title = t("tr.originalTitle", { text: a.title }); };
  if (hasServerTr(a, lang)) { apply(a.trTitle); return link; }
  whenVisible(link, async () => { const r = await translate(a.title, a.lang, lang); if (r.text) apply(r.text); });
  return link;
}

function attachTranslation(row, titleEl, link, sumEl, a, tgt) {
  const original = a.title;
  const btn = h("button", { class: "tr-link", type: "button", "aria-pressed": "false" }, icon("translate"), h("span", null, t("tr.button")));
  row.querySelector(".story-meta")?.append(btn);
  let origEl = null, helpEl = null;
  const setBtn = (on) => {
    btn.setAttribute("aria-pressed", String(on));
    btn.lastChild.textContent = on ? t("tr.original") : t("tr.button");
  };
  const show = (title, summary, via) => {
    helpEl?.remove(); helpEl = null;
    link.textContent = title; link.setAttribute("lang", tgt);
    if (sumEl && summary) sumEl.textContent = summary;
    if (!origEl) origEl = h("p", { class: "story-orig" },
      h("span", { class: "tr-tag", title: t("tr.tagTitle", { via: viaLabel(via) }).trim() }, t("tr.tag")), " ",
      h("span", { lang: a.lang }, original));
    if (!origEl.isConnected) titleEl.after(origEl);
    row.classList.add("translated");
    setBtn(true);
  };
  const hide = () => {
    link.textContent = original; link.setAttribute("lang", a.lang);
    if (sumEl) sumEl.textContent = a.summary || "";
    origEl?.remove(); helpEl?.remove(); helpEl = null;
    row.classList.remove("translated");
    setBtn(false);
  };
  const help = (code) => {
    helpEl?.remove();
    const needsSettings = ["disabled", "unsupported", "quota", "slow"].includes(code);
    helpEl = h("p", { class: "tr-help", role: "status" }, errorMessage(code), " ",
      h("a", { href: googleLink(a.url, tgt), target: "_blank", rel: "noopener noreferrer" }, t("tr.google")),
      needsSettings && [" · ", h("button", { class: "tr-link", type: "button", onclick: () => document.getElementById("settings-btn")?.click() }, t("tr.settings"))]);
    (origEl?.isConnected ? origEl : titleEl).after(helpEl);
  };
  const run = async (manual) => {
    if (hasServerTr(a, tgt)) { show(a.trTitle, a.trSummary, "server"); return; }
    btn.setAttribute("aria-busy", "true");
    const r = await translate(original, a.lang, tgt, { onStatus: manual ? toast : undefined });
    btn.removeAttribute("aria-busy");
    if (r.text) show(r.text, "", r.via);
    else if (manual) help(r.error);               // en modo automático se deja el original, sin avisos
  };
  btn.addEventListener("click", () => { if (row.classList.contains("translated")) hide(); else run(true); });
  if (settings.get().translate) {
    if (hasServerTr(a, tgt)) show(a.trTitle, a.trSummary, "server");
    else whenVisible(row, () => run(false));
  }
}

export function articleRow(a, ctx) {
  const src = ctx.sources[a.source] || {};
  const s = settings.get();
  const side = ctx.sides?.get(a.side);
  const link = h("a", { href: safeUrl(a.url), target: "_blank", rel: "noopener noreferrer", lang: a.lang }, a.title);
  const titleEl = h("h3", { class: "story-title" }, link);
  const sumEl = s.summaries && a.summary && !ctx.compact ? h("p", { class: "story-sum" }, a.summary) : null;
  const row = h("article", { class: `story${readStore.has(a.id) ? " read" : ""}${side ? ` has-side ${sideClass(side.color)}` : ""}`, dataset: { id: a.id } },
    h("div", { class: "story-body" }, titleEl, meta(a, src, ctx), sumEl),
    s.images && a.image && !ctx.compact && h("a", { class: "story-thumb", href: safeUrl(a.url), target: "_blank", rel: "noopener noreferrer", tabindex: "-1", "aria-hidden": "true" },
      h("img", { src: a.image, alt: "", loading: "lazy", decoding: "async", referrerpolicy: "no-referrer", width: "160", height: "100",
        onerror: (e) => e.target.closest(".story-thumb")?.remove() })),
    h("div", { class: "story-actions" }, saveButton(a, src)));
  const mark = () => { readStore.mark(a.id); row.classList.add("read"); };
  link.addEventListener("click", mark);
  link.addEventListener("auxclick", mark);
  const lang = getLang();
  if (needsTranslation(a, lang)) attachTranslation(row, titleEl, link, sumEl, a, lang);
  return row;
}

/** Un suceso contado por varios medios: titular principal + versiones desplegables. */
export function clusterRow(g, ctx) {
  const row = articleRow(g.lead, ctx);
  if (g.sources < 2) return row;
  row.classList.add("has-cluster");
  const rest = g.members.filter((m) => m !== g.lead);
  const lang = getLang();
  const auto = settings.get().translate;
  const list = h("ul", { class: "versions", hidden: true },
    rest.map((m) => {
      const src = ctx.sources[m.source] || {};
      const side = ctx.sides?.get(m.side);
      const useTr = auto && hasServerTr(m, lang);
      return h("li", { class: side ? sideClass(side.color) : "" },
        side && sideMark(side.color),
        h("span", { class: "srcline" }, h("span", { class: "src" }, src.name || hostOf(m.url)), leanBadge(src)),
        h("a", { href: safeUrl(m.url), target: "_blank", rel: "noopener noreferrer", lang: useTr ? lang : m.lang, title: useTr ? t("tr.originalTitle", { text: m.title }) : null,
          onclick: () => readStore.mark(m.id) }, useTr ? m.trTitle : m.title),
        h("time", { datetime: m.published, title: absTime(m.published) }, relTime(m.published)));
    }));
  const names = [...new Set(g.members.map((m) => (ctx.sources[m.source] || {}).name).filter(Boolean))];
  const preview = names.length > 3 ? t("ui.andMore", { names: names.slice(0, 2).join(", "), n: names.length - 2 }) : names.join(", ");
  const nCountries = new Set(g.members.map((m) => (ctx.sources[m.source] || {}).country).filter(Boolean)).size;
  const btn = h("button", { class: "versions-toggle", type: "button", "aria-expanded": "false" },
    h("strong", null, tn("count.sources", g.sources) + (nCountries > 1 ? ` · ${tn("count.countries", nCountries)}` : "")), h("span", { class: "preview" }, preview), icon("chevron"));
  let translated = false;
  btn.addEventListener("click", () => {
    const open = btn.getAttribute("aria-expanded") !== "true";
    btn.setAttribute("aria-expanded", String(open));
    list.hidden = !open;
    if (open && !translated && auto) {
      translated = true;
      rest.forEach(async (m, i) => {
        if (!needsTranslation(m, lang) || hasServerTr(m, lang)) return;
        const r = await translate(m.title, m.lang, lang);
        const a = list.querySelectorAll("li a")[i];
        if (r.text && a) { a.textContent = r.text; a.setAttribute("lang", lang); a.title = t("tr.originalTitle", { text: m.title }); }
      });
    }
  });
  row.append(btn, list);
  return row;
}

/** Lista con «Mostrar más». Devuelve un nodo; `groups` son grupos de groupClusters o noticias sueltas. */
export function storyList(items, ctx, { pageSize = 30, grouped = true } = {}) {
  const wrap = h("div", { class: "stories" });
  const list = h("div", { class: "story-list" });
  let shown = 0;
  const more = h("button", { class: "btn more", type: "button" });
  const renderMore = () => {
    const slice = items.slice(shown, shown + pageSize);
    list.append(...slice.map((g) => (grouped ? clusterRow(g, ctx) : articleRow(g, ctx))));
    shown += slice.length;
    more.hidden = shown >= items.length;
    more.textContent = t("ui.showMore", { n: items.length - shown });
  };
  more.addEventListener("click", renderMore);
  renderMore();
  wrap.append(list, more);
  return wrap;
}

export function emptyState(title, body, action) {
  return h("div", { class: "empty" }, h("h3", null, title), body && h("p", null, body), action);
}

export function skeleton(n = 6) {
  return h("div", { class: "skeleton", "aria-hidden": "true" },
    Array.from({ length: n }, () => h("div", { class: "sk-row" }, h("span", { class: "sk-line w80" }), h("span", { class: "sk-line w40" }))));
}

// ───────── Filtros ─────────
function chip(label, active, onClick, extra) {
  const b = h("button", { class: "chip", type: "button", "aria-pressed": String(!!active) }, label, extra);
  b.addEventListener("click", onClick);
  return b;
}

function toggleIn(arr, v) {
  const s = new Set(arr);
  if (s.has(v)) s.delete(v); else s.add(v);
  return [...s];
}

function dropdown({ label, items, selected, onToggle, searchable }) {
  const n = selected.length;
  const panel = h("div", { class: "dd-panel" });
  const d = h("details", { class: "dd" },
    h("summary", { class: `btn${n ? " on" : ""}` }, label, n > 0 && h("span", { class: "count" }, String(n)), icon("chevron")),
    panel);
  const render = (q = "") => {
    const ql = q.toLowerCase();
    const rows = items.filter((it) => !ql || it.label.toLowerCase().includes(ql)).map((it) => {
      const cb = h("input", { type: "checkbox", checked: selected.includes(it.id) });
      cb.addEventListener("change", () => onToggle(it.id));
      return h("label", { class: "dd-item" }, cb, h("span", { class: "dd-name" }, it.label), h("span", { class: "n" }, String(it.count)));
    });
    const list = panel.querySelector(".dd-list") || panel.appendChild(h("div", { class: "dd-list" }));
    clear(list).append(...rows);
    if (!rows.length) list.append(h("p", { class: "muted pad" }, t("f.noResults")));
  };
  if (searchable) {
    const inp = h("input", { type: "search", class: "dd-search", placeholder: t("f.searchDd"), "aria-label": t("f.searchIn", { label }) });
    inp.addEventListener("input", () => render(inp.value));
    panel.append(inp);
  }
  render();
  return d;
}

function segmented(label, options, value, onPick) {
  return h("div", { class: "segmented", role: "group", "aria-label": label },
    options.map(([v, text]) => {
      const b = h("button", { type: "button", "aria-pressed": String(v === value) }, text);
      b.addEventListener("click", () => onPick(v));
      return b;
    }));
}

/**
 * Barra de filtros. `state` es un objeto de filtros con arrays; se modifica aquí y se avisa con onChange().
 * opts: { facets, sources, sides, total, shown() , onChange, features }
 */
export function filterBar(state, opts) {
  const { facets, sources, features = {} } = opts;
  const root = h("form", { class: "filters", role: "search", onsubmit: (e) => e.preventDefault() });
  const countEl = h("p", { class: "result-count", "aria-live": "polite" });
  const update = () => {
    const n = opts.shown();
    countEl.textContent = n === opts.total ? tn("count.news", opts.total) : t("f.shownOf", { n: fmtNumber(n), total: tn("count.news", opts.total) });
  };
  const changed = () => { opts.onChange(); update(); };
  const set = (patch, rebuild = true) => { Object.assign(state, patch); if (rebuild) build(); changed(); };

  function build() {
    clear(root);
    const input = h("input", { type: "search", class: "search", name: "q", value: state.q, placeholder: features.searchPlaceholder || t("f.filter"), "aria-label": t("f.filter"), autocomplete: "off", spellcheck: "false" });
    let timer;
    input.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(() => { state.q = input.value.trim(); changed(); syncClear(); }, 160); });
    const clearBtn = h("button", { type: "button", class: "btn ghost", hidden: true, onclick: () => {
      Object.assign(state, { q: "", cat: [], src: [], kind: [], lang: [], side: [], lean: [], hours: 0, img: false }); build(); changed(); } },
      icon("close"), t("f.clear"));
    const syncClear = () => { clearBtn.hidden = activeFilterCount(state) === 0; };

    const top = h("div", { class: "f-row" },
      h("label", { class: "search-wrap" }, icon("search"), input),
      features.hours !== false && segmented(t("f.period"), WINDOWS.map((v) => [v, windowLabel(v)]), state.hours, (v) => set({ hours: v })),
      features.sort !== false && segmented(t("f.order"), [["relevance", t("f.relevance")], ["recent", t("f.recent")]], state.sort, (v) => set({ sort: v })));

    const cats = facets.cat.length > 1 && features.cat !== false && h("div", { class: "chips", role: "group", "aria-label": t("f.sections") },
      facets.cat.map((c) => chip(categoryLabel(c.id), state.cat.includes(c.id), () => set({ cat: toggleIn(state.cat, c.id) }), h("span", { class: "n" }, String(c.count)))));

    const dds = [];
    if (features.src !== false && facets.src.length > 1)
      dds.push(dropdown({ label: t("f.sources"), searchable: facets.src.length > 8, selected: state.src, onToggle: (id) => set({ src: toggleIn(state.src, id) }, false),
        items: facets.src.map((s) => ({ id: s.id, count: s.count, label: (sources[s.id] || {}).name || s.id })) }));
    if (features.kind !== false && facets.kind.length > 1)
      dds.push(dropdown({ label: t("f.kind"), selected: state.kind, onToggle: (id) => set({ kind: toggleIn(state.kind, id) }, false),
        items: facets.kind.map((s) => ({ id: s.id, count: s.count, label: kindLabel(s.id) })) }));
    if (features.lean !== false && facets.lean && facets.lean.some((l) => l.id !== NONE) && facets.lean.length > 1)
      dds.push(dropdown({ label: t("f.lean"), selected: state.lean, onToggle: (id) => set({ lean: toggleIn(state.lean, id) }, false),
        items: facets.lean.map((s) => ({ id: s.id, count: s.count, label: leanLabel(s.id) })) }));
    if (features.lang !== false && facets.lang.length > 1)
      dds.push(dropdown({ label: t("f.language"), selected: state.lang, onToggle: (id) => set({ lang: toggleIn(state.lang, id) }, false),
        items: facets.lang.map((s) => ({ id: s.id, count: s.count, label: langName(s.id) })) }));

    const toggles = [];
    if (features.group !== false) toggles.push(chip(t("f.group"), state.group, () => set({ group: !state.group })));
    if (features.img !== false) toggles.push(chip(t("f.images"), state.img, () => set({ img: !state.img })));
    if (features.translate !== false && facets.lang.some((l) => l.id !== getLang()))
      toggles.push(chip(t("f.translate"), settings.get().translate, () => { settings.set({ translate: !settings.get().translate }); build(); changed(); }));
    toggles.push(chip(t("f.hideRead"), settings.get().hideRead, () => { settings.set({ hideRead: !settings.get().hideRead }); build(); changed(); }));

    const bottom = h("div", { class: "f-row multi" }, dds, h("span", { class: "grow" }), toggles);
    const foot = h("div", { class: "f-foot" }, countEl, clearBtn,
      features.share !== false && h("button", { type: "button", class: "btn ghost", onclick: async () => {
        const qs = serializeFilters(state);
        const base = location.href.split("?")[0];
        await copyText(qs ? `${base}?${qs}` : base);
        toast(t("f.linkCopied"));
      } }, icon("link"), t("f.copyLink")));
    root.append(top, cats || "", bottom, foot);
    syncClear();
    update();
  }
  build();
  return { el: root, update };
}
