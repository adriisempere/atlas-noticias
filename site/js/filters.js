// Lógica pura (sin DOM) de filtrado, orden, agrupación y formato. Se prueba con `node --test`.

import { LEAN_IDS, NONE, leanGroup } from "./lean.js";
import { t, tn, getLang, langName as i18nLangName, fmtDate } from "./i18n.js";

export const CATEGORIES = ["politica", "economia", "internacional", "sociedad", "deportes", "tecnologia", "ciencia", "salud", "cultura", "opinion", "general"];
/** Nombre de una sección en el idioma actual; si el id no es conocido devuelve `fallback` (o el propio id). */
export const categoryLabel = (id, fallback) => (CATEGORIES.includes(id) ? t(`cat.${id}`) : (fallback ?? id));

export const KIND_IDS = ["private", "public", "state", "agency", "independent", "unknown"];
export const kindLabel = (id) => t(`kind.${KIND_IDS.includes(id) ? id : "unknown"}`);
export const kindHelp = (id) => t(`kindHelp.${KIND_IDS.includes(id) ? id : "unknown"}`);

/** Ventanas de tiempo (horas; 0 = todo). */
export const WINDOWS = [0, 6, 24, 72, 168];
export const windowLabel = (h) => t(`win.${h || "all"}`);

export const langName = i18nLangName;

export const DEFAULT_FILTERS = Object.freeze({
  q: "", cat: [], src: [], kind: [], lang: [], side: [], lean: [], hours: 0, sort: "relevance", group: true, img: false,
});

export function fold(s) {
  return String(s ?? "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "");
}

/** Normaliza un objeto de filtros (con arrays) a Sets listos para filterArticles. */
export function toSets(f) {
  const set = (v) => (v instanceof Set ? v : new Set(v || []));
  return { ...f, cat: set(f.cat), src: set(f.src), kind: set(f.kind), lang: set(f.lang), side: set(f.side), lean: set(f.lean) };
}

export function filterArticles(arts, sources, filters = {}, now = Date.now()) {
  const f = toSets(filters);
  const terms = f.q ? fold(f.q).split(/\s+/).filter(Boolean) : [];
  const cutoff = f.hours ? now - f.hours * 3600e3 : 0;
  const read = filters.read;
  return arts.filter((a) => {
    if (cutoff && Date.parse(a.published) < cutoff) return false;
    if (f.cat.size && !f.cat.has(a.category)) return false;
    if (f.src.size && !f.src.has(a.source)) return false;
    const s = sources[a.source] || {};
    if (f.kind.size && !f.kind.has(s.kind || "unknown")) return false;
    if (f.lean.size && !f.lean.has(s.lean || NONE)) return false;
    if (f.lang.size && !f.lang.has(a.lang)) return false;
    if (f.side.size && !f.side.has(a.side)) return false;
    if (f.img && !a.image) return false;
    if (f.hideRead && read && read.has(a.id)) return false;
    if (terms.length) {
      const hay = fold(`${a.title} ${a.summary || ""} ${a.trTitle || ""} ${a.trSummary || ""} ${s.name || ""}`);
      if (!terms.every((t) => hay.includes(t))) return false;
    }
    return true;
  });
}

export function sortArticles(arts, mode = "relevance") {
  const out = arts.slice();
  if (mode === "recent") out.sort((a, b) => Date.parse(b.published) - Date.parse(a.published));
  else out.sort((a, b) => b.score - a.score);
  return out;
}

/** Agrupa noticias del mismo suceso. El grupo aparece donde estaba su primer miembro. */
export function groupClusters(arts, { preferLang = "" } = {}) {
  const byCluster = new Map();
  const out = [];
  for (const a of arts) {
    if (!a.cluster) { out.push({ lead: a, members: [a], sources: 1 }); continue; }
    let g = byCluster.get(a.cluster);
    if (!g) { g = { lead: a, members: [] }; byCluster.set(a.cluster, g); out.push(g); }
    g.members.push(a);
  }
  for (const g of out) {
    g.members.sort((x, y) => y.score - x.score);
    g.lead = g.members[0];
    if (preferLang && g.lead.lang !== preferLang) {            // si el suceso también lo cuenta un medio en tu idioma (y casi igual de arriba), encabeza ese
      const own = g.members.find((m) => m.lang === preferLang);
      if (own && own.score >= 0.6 * g.lead.score) g.lead = own;
    }
    g.sources = new Set(g.members.map((m) => m.source)).size;
  }
  return out;
}

/** Sucesos que cuentan al menos dos bandos distintos (sin contar los neutrales). */
export function crossSideClusters(arts, sides) {
  const neutral = new Set(sides.filter((s) => s.neutral).map((s) => s.id));
  const map = new Map();
  for (const a of arts) {
    if (!a.cluster || !a.side || neutral.has(a.side)) continue;
    let c = map.get(a.cluster);
    if (!c) { c = { id: a.cluster, bySide: new Map(), top: 0 }; map.set(a.cluster, c); }
    if (!c.bySide.has(a.side)) c.bySide.set(a.side, []);
    c.bySide.get(a.side).push(a);
    c.top = Math.max(c.top, a.score);
  }
  const out = [...map.values()].filter((c) => c.bySide.size >= 2);
  for (const c of out) for (const list of c.bySide.values()) list.sort((x, y) => y.score - x.score);
  out.sort((x, y) => y.top - x.top);
  return out;
}

/**
 * Sucesos que cubren a la vez medios de izquierda/centro-izquierda y de centro-derecha/derecha.
 * Devuelve [{id, byGroup: {L, C, R}, top}] con las noticias ordenadas por relevancia; el centro es opcional.
 */
export function crossLeanClusters(arts, sources) {
  const map = new Map();
  for (const a of arts) {
    if (!a.cluster) continue;
    const g = leanGroup((sources[a.source] || {}).lean);
    if (!g) continue;
    let c = map.get(a.cluster);
    if (!c) { c = { id: a.cluster, byGroup: { L: [], C: [], R: [] }, top: 0 }; map.set(a.cluster, c); }
    c.byGroup[g].push(a);
    c.top = Math.max(c.top, a.score);
  }
  const out = [...map.values()].filter((c) => c.byGroup.L.length && c.byGroup.R.length);
  for (const c of out) for (const g of ["L", "C", "R"]) c.byGroup[g].sort((x, y) => y.score - x.score);
  out.sort((x, y) => y.top - x.top);
  return out;
}

/** Reparto de titulares por orientación del medio: {counts: {id: n}, total, labelled}. */
export function leanBalance(arts, sources) {
  const counts = {};
  let labelled = 0;
  for (const a of arts) {
    const id = (sources[a.source] || {}).lean || NONE;
    counts[id] = (counts[id] || 0) + 1;
    if (id !== NONE) labelled++;
  }
  return { counts, total: arts.length, labelled };
}

/** Recuentos para los desplegables de filtro: [{id, count}] ordenados de más a menos. */
export function facets(arts, sources) {
  const count = (keyFn) => {
    const m = new Map();
    for (const a of arts) { const k = keyFn(a); if (k) m.set(k, (m.get(k) || 0) + 1); }
    return [...m].map(([id, n]) => ({ id, count: n })).sort((x, y) => y.count - x.count || String(x.id).localeCompare(String(y.id)));
  };
  const leanCounts = new Map();
  for (const a of arts) { const k = (sources[a.source] || {}).lean || NONE; leanCounts.set(k, (leanCounts.get(k) || 0) + 1); }
  return {
    lean: [...LEAN_IDS, NONE].filter((id) => leanCounts.has(id)).map((id) => ({ id, count: leanCounts.get(id) })),
    cat: count((a) => a.category),
    src: count((a) => a.source),
    kind: count((a) => (sources[a.source] || {}).kind || "unknown"),
    lang: count((a) => a.lang),
    side: count((a) => a.side),
  };
}

export function activeFilterCount(f) {
  const n = (v) => (v instanceof Set ? v.size : (v || []).length);
  return n(f.cat) + n(f.src) + n(f.kind) + n(f.lang) + n(f.side) + n(f.lean) + (f.hours ? 1 : 0) + (f.img ? 1 : 0) + (f.q ? 1 : 0);
}

// ── Estado de filtros <-> parte de consulta de la URL (para compartir una vista filtrada) ──
const LISTS = ["cat", "src", "kind", "lang", "side", "lean"];

export function parseFilters(search) {
  const p = search instanceof URLSearchParams ? search : new URLSearchParams(search || "");
  const f = { ...DEFAULT_FILTERS };
  f.q = (p.get("q") || "").slice(0, 120);
  for (const k of LISTS) f[k] = (p.get(k) || "").split(",").map((x) => x.trim()).filter(Boolean).slice(0, 40);
  const h = Number(p.get("h"));
  f.hours = WINDOWS.includes(h) ? h : 0;
  f.sort = p.get("sort") === "recent" ? "recent" : "relevance";
  f.group = p.get("group") !== "0";
  f.img = p.get("img") === "1";
  return f;
}

export function serializeFilters(f) {
  const p = new URLSearchParams();
  if (f.q) p.set("q", f.q);
  for (const k of LISTS) { const v = [...(f[k] || [])]; if (v.length) p.set(k, v.join(",")); }
  if (f.hours) p.set("h", String(f.hours));
  if (f.sort !== "relevance") p.set("sort", f.sort);
  if (f.group === false) p.set("group", "0");
  if (f.img) p.set("img", "1");
  return p.toString();
}

// ── Formato (todo en el idioma actual de la interfaz) ──
export function relTime(iso, now = Date.now()) {
  const ts = Date.parse(iso);
  if (Number.isNaN(ts)) return "";
  const m = Math.round((now - ts) / 60000);
  if (m < 1) return t("time.now");
  if (m < 60) return t("time.min", { n: m });
  const h = Math.round(m / 60);
  if (h < 24) return t("time.hour", { n: h });
  const d = Math.round(h / 24);
  if (d < 2) return t("time.yesterday");
  if (d < 8) return t("time.days", { n: d });
  return fmtDate(ts, { day: "numeric", month: "short" });
}

export function absTime(iso) {
  const ts = Date.parse(iso);
  if (Number.isNaN(ts)) return "";
  return new Intl.DateTimeFormat(getLang(), { dateStyle: "medium", timeStyle: "short" }).format(ts);
}

/** «5 noticias»: `key` es una clave de plural (count.news, count.headlines…). */
export const count = (key, n) => tn(key, n);

/** Traducciones del servidor ya cargadas: se copian a cada noticia (trTitle, trSummary, trLang). */
export function applyTr(arts, items, lang) {
  for (const a of arts) {
    const e = items && items[a.id];
    if (e && a.lang !== lang && (e[0] || e[1])) { a.trTitle = e[0] || ""; a.trSummary = e[1] || ""; a.trLang = lang; }
    else { delete a.trTitle; delete a.trSummary; delete a.trLang; }
  }
}
/** Título y resumen que se muestran (traducidos si hay traducción en el idioma actual y el ajuste está activo). */
export const shownTitle = (a, lang, on = true) => (on && a.trLang === lang && a.trTitle ? a.trTitle : a.title);
export const shownSummary = (a, lang, on = true) => (on && a.trLang === lang && a.trSummary ? a.trSummary : a.summary);

export function hostOf(url) {
  try { return new URL(url).hostname.replace(/^www\./, ""); } catch { return ""; }
}
