// Utilidades compartidas por las vistas.
import { h, icon } from "../ui.js";
import { serializeFilters, relTime } from "../filters.js";

export const TITLE = "Atlas";
export const setTitle = (t) => { document.title = t ? `${t} · ${TITLE}` : `${TITLE}: noticias de cada país y las dos versiones de cada conflicto`; };

/** Actualiza la parte de consulta de la URL sin recargar ni añadir al historial. */
export function replaceQuery(state, extra = {}) {
  const p = new URLSearchParams(serializeFilters(state));
  for (const [k, v] of Object.entries(extra)) if (v) p.set(k, v);
  const base = location.hash.split("?")[0] || "#/";
  const qs = p.toString();
  history.replaceState(null, "", qs ? `${base}?${qs}` : base);
}

export function sourcesFromArticles(list) {
  const m = {};
  for (const a of list) if (a.source_name) m[a.source] = { name: a.source_name, kind: a.source_kind };
  return m;
}

export function pageHead({ title, kicker, meta, lede }) {
  return h("header", { class: "page-head" },
    kicker,
    h("h1", null, title),
    meta && h("p", { class: "page-meta" }, meta),
    lede && h("p", { class: "lede" }, lede));
}

export function backLink(href, label) {
  return h("a", { class: "back", href }, icon("chevron", "rot"), label);
}

export const ago = (iso) => relTime(iso);
