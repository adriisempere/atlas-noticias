// Preferencias, guardados y leídos (localStorage) + carga de datos JSON.
import { t } from "./i18n.js";
import { applyTr } from "./filters.js";

const LS = (() => {
  try { const k = "__atlas"; localStorage.setItem(k, "1"); localStorage.removeItem(k); return localStorage; } catch { return null; }
})();
const mem = new Map();

function read(key, fallback) {
  try {
    const raw = LS ? LS.getItem(key) : mem.get(key);
    return raw ? JSON.parse(raw) : fallback;
  } catch { return fallback; }
}
function write(key, value) {
  try {
    const raw = JSON.stringify(value);
    if (LS) LS.setItem(key, raw); else mem.set(key, raw);
  } catch { /* cuota llena o modo privado: se ignora */ }
}

const listeners = new Set();
export const onChange = (fn) => { listeners.add(fn); return () => listeners.delete(fn); };
const emit = (what) => listeners.forEach((fn) => { try { fn(what); } catch { /* */ } });

// ── Ajustes ──
// lang vacío = usar el idioma del navegador (si es uno de los seis) o inglés.
const DEFAULTS = { theme: "auto", density: "comfortable", images: true, summaries: true, hideRead: false, group: true, mapView: "auto", leanBadges: true,
  lang: "", translate: true, onlineTranslate: false };
let current = { ...DEFAULTS, ...read("atlas:settings", {}) };
export const settings = {
  get: () => current,
  set(patch) {
    current = { ...current, ...patch };
    write("atlas:settings", current);
    emit("settings");
  },
};

// ── Guardados (se guarda una copia mínima para que sigan visibles aunque salgan de portada) ──
const MAX_SAVED = 400;
let savedList = read("atlas:saved", []);
export const saved = {
  has: (id) => savedList.some((s) => s.id === id),
  all: () => savedList.slice(),
  count: () => savedList.length,
  toggle(snapshot) {
    if (saved.has(snapshot.id)) savedList = savedList.filter((s) => s.id !== snapshot.id);
    else savedList = [{ ...snapshot, savedAt: Date.now() }, ...savedList].slice(0, MAX_SAVED);
    write("atlas:saved", savedList);
    emit("saved");
    return saved.has(snapshot.id);
  },
  clear() { savedList = []; write("atlas:saved", savedList); emit("saved"); },
};

// ── Traducciones guardadas (caché de titulares traducidos; la gestiona translate.js) ──
export const trStorage = { read: () => read("atlas:tr", {}), write: (v) => write("atlas:tr", v) };

// ── Leídos ──
const MAX_READ = 2000;
let readMap = read("atlas:read", {});
export const readStore = {
  has: (id) => id in readMap,
  ids: () => new Set(Object.keys(readMap)),
  mark(id) {
    if (id in readMap) return;
    readMap[id] = Date.now();
    const keys = Object.keys(readMap);
    if (keys.length > MAX_READ) {
      keys.sort((a, b) => readMap[a] - readMap[b]).slice(0, keys.length - MAX_READ).forEach((k) => delete readMap[k]);
    }
    write("atlas:read", readMap);
  },
  clear() { readMap = {}; write("atlas:read", readMap); emit("read"); },
};

// ── Datos ──
export class LoadError extends Error {
  constructor(message, status) { super(message); this.status = status; }
}

const cache = new Map();
export function getJSON(path, { fresh = false } = {}) {
  if (!fresh && cache.has(path)) return cache.get(path);
  const p = fetch(path, { cache: "no-cache" })
    .then(async (r) => {
      if (!r.ok) throw new LoadError(t("err.load", { path, status: r.status }), r.status);
      try { return await r.json(); } catch { throw new LoadError(t("err.json", { path }), 0); }
    })
    .catch((e) => {
      cache.delete(path);
      throw e instanceof LoadError ? e : new LoadError(t("err.network"), 0);
    });
  cache.set(path, p);
  return p;
}
export const clearCache = () => cache.clear();
export const loadIndex = (opts) => getJSON("data/index.json", opts);
export const loadCountry = (code) => getJSON(`data/countries/${encodeURIComponent(code)}.json`);
export const loadWorld = () => getJSON("data/world.json");
export const loadTop = () => getJSON("data/top.json");
export const loadConflict = (id) => getJSON(`data/conflicts/${encodeURIComponent(id)}.json`);
export const loadSources = () => getJSON("data/sources.json");

// ── Traducciones del servidor: data/tr/<idioma>/<ámbito>.json (ámbito = countries/ES, world, top, conflicts/<id>) ──
/** Anota las noticias de `data` con su traducción al idioma `lang`, si el índice dice que existe. Nunca falla. */
export async function withTranslations(data, scope, lang, index) {
  if (!data?.articles) return data;
  if (!index?.tr?.langs?.includes(lang)) { applyTr(data.articles, null, lang); return data; }
  const shard = await getJSON(`data/tr/${lang}/${scope}.json`).catch(() => null);
  applyTr(data.articles, shard?.items || null, lang);
  return data;
}

/** Traducciones incluidas en el propio índice (titulares de la portada): a.tr = {idioma: [título, resumen]}. */
export function applyInlineTr(arts, lang) {
  for (const a of arts) {
    const e = a.tr?.[lang];
    if (e && a.lang !== lang) { a.trTitle = e[0] || ""; a.trSummary = e[1] || ""; a.trLang = lang; }
    else { delete a.trTitle; delete a.trSummary; delete a.trLang; }
  }
}

/** Carga todos los países con concurrencia limitada (para la búsqueda global). */
export async function loadAllCountries(codes, onProgress, limit = 6) {
  const out = [];
  let i = 0, done = 0;
  async function worker() {
    while (i < codes.length) {
      const code = codes[i++];
      try { out.push(await loadCountry(code)); } catch { /* un país que falla no rompe la búsqueda */ }
      onProgress?.(++done, codes.length);
    }
  }
  await Promise.all(Array.from({ length: Math.min(limit, codes.length) }, worker));
  return out;
}
