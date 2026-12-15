// Idioma de la interfaz: diccionarios, plurales, formato y nombres localizados (Intl). Sin dependencias.
// El español es el idioma base: siempre está cargado y es el respaldo de cualquier clave que falte en otro idioma.
// Los demás diccionarios (js/lang/<id>.js) se cargan bajo demanda y el service worker los guarda para uso sin conexión.

import es from "./lang/es.js";

/** Idiomas disponibles: [id, nombre en su propio idioma]. */
export const LANGS = [["es", "Español"], ["en", "English"], ["fr", "Français"], ["de", "Deutsch"], ["pt", "Português"], ["it", "Italiano"]];
export const LANG_IDS = LANGS.map(([id]) => id);
export const isSupported = (id) => LANG_IDS.includes(id);

const dicts = { es };
let current = "es";
let dict = es;
let rules = new Intl.PluralRules("es");
const listeners = new Set();
export const onLangChange = (fn) => { listeners.add(fn); return () => listeners.delete(fn); };

export const getLang = () => current;

/** Idioma a usar: el elegido por la persona; si no hay, el del navegador; si no es uno de los seis, inglés. */
export function detectLang(preferred, navLangs) {
  if (isSupported(preferred)) return preferred;
  const list = navLangs || globalThis.navigator?.languages || [globalThis.navigator?.language];
  for (const l of list || []) {
    const base = String(l || "").toLowerCase().split("-")[0];
    if (isSupported(base)) return base;
  }
  return "en";
}

export async function loadLang(id) {
  const l = isSupported(id) ? id : "en";
  if (!dicts[l]) dicts[l] = (await import(`./lang/${l}.js`)).default;
  return l;
}

export async function setLang(id) {
  const l = await loadLang(id);
  current = l;
  dict = dicts[l];
  rules = new Intl.PluralRules(l);
  dnCache.clear();
  if (typeof document !== "undefined") document.documentElement.lang = l;
  listeners.forEach((fn) => { try { fn(l); } catch { /* */ } });
  return l;
}

const num = (n) => Number(n).toLocaleString(current);
const fmt = (s, params) => (params ? s.replace(/\{(\w+)\}/g, (m, k) => (k in params ? String(params[k]) : m)) : s);
const lookup = (key) => dict[key] ?? es[key];

/** Texto de la interfaz. Si la clave no existe devuelve la propia clave (un test lo detecta). */
export function t(key, params) {
  const v = lookup(key);
  if (typeof v !== "string") return key;
  return fmt(v, params);
}

/** Texto con plural: la clave apunta a {one, other}. `{n}` se sustituye por el número ya formateado. */
export function tn(key, n, params) {
  const v = lookup(key);
  if (v == null) return key;
  const s = typeof v === "string" ? v : (v[rules.select(n)] ?? v.other);
  return fmt(s, { n: num(n), ...params });
}

/** ¿Existe la clave en el idioma actual? (los textos opcionales caen al dato original, que está en español). */
export const has = (key) => typeof dict[key] === "string";
/** Texto opcional: el del idioma actual o, si no hay, `fallback`. */
export const tOr = (key, fallback, params) => (has(key) ? t(key, params) : fallback);

// ───────── Nombres localizados con Intl ─────────
const dnCache = new Map();
function displayNames(type) {
  const k = `${current}:${type}`;
  if (!dnCache.has(k)) {
    let v = null;
    try { v = new Intl.DisplayNames([current], { type }); } catch { /* navegador sin soporte */ }
    dnCache.set(k, v);
  }
  return dnCache.get(k);
}

/** Nombre del país. En español se usa el de los datos; en otros idiomas, el diccionario (casos delicados) o Intl. */
export function countryName(code, fallback) {
  const c = String(code || "").toUpperCase();
  if (current === "es") return fallback || c;
  if (has(`country.${c}`)) return t(`country.${c}`);
  try { return displayNames("region")?.of(c) || fallback || c; } catch { return fallback || c; }
}

export function langName(code) {
  const c = String(code || "").toLowerCase();
  if (has(`lang.${c}`)) return t(`lang.${c}`);
  try {
    const n = displayNames("language")?.of(c);
    return n ? n.charAt(0).toLocaleUpperCase(current) + n.slice(1) : c.toUpperCase();
  } catch { return c.toUpperCase(); }
}

/** Región del mapa («Europa»…): los datos usan el nombre en español como identificador. */
export const regionName = (name) => tOr(`region.${name}`, name);

// ───────── Formato ─────────
export const fmtNumber = (n) => num(n);
export const fmtDate = (t0, opts = { day: "numeric", month: "short" }) => new Intl.DateTimeFormat(current, opts).format(t0);

/**
 * Conflicto con sus textos en el idioma actual. Los datos (config/conflicts.toml) están en español: para otros idiomas se usan
 * las claves cf.<conflicto>.name|summary|note y cf.<conflicto>.<bando>.label|note; lo que no tenga clave se queda en español.
 */
export function localizeConflict(c) {
  if (!c) return c;
  const out = { ...c, name: tOr(`cf.${c.id}.name`, c.name), summary: tOr(`cf.${c.id}.summary`, c.summary), region: regionName(c.region) };
  if (c.note) out.note = tOr(`cf.${c.id}.note`, c.note);
  if (c.sides) {
    out.sides = c.sides.map((s) => ({ ...s, label: tOr(`cf.${c.id}.${s.id}.label`, s.label), ...(s.note ? { note: tOr(`cf.${c.id}.${s.id}.note`, s.note) } : {}) }));
  }
  return out;
}

/** Aplica el idioma al HTML estático: data-i18n (texto) y data-i18n-attr="atributo:clave;otro:clave". */
export function applyStatic(root = document) {
  for (const el of root.querySelectorAll("[data-i18n]")) el.textContent = t(el.dataset.i18n);
  for (const el of root.querySelectorAll("[data-i18n-attr]")) {
    for (const pair of el.dataset.i18nAttr.split(";")) {
      const [attr, key] = pair.split(":").map((s) => s.trim());
      if (attr && key) el.setAttribute(attr, t(key));
    }
  }
  const desc = document.querySelector('meta[name="description"]');
  desc?.setAttribute("content", t("app.description"));
}

export const _dicts = dicts;
