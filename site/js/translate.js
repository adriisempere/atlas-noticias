// Traducción de titulares. Tres vías, de más a menos privada:
//   1. «server»  : traducción ya incluida en los datos (la hace el pipeline si hay clave; ver scripts/atlas/translate.py).
//   2. «device»  : API Translator del navegador (Chrome 138+ y Edge de escritorio). Se hace en el propio equipo: nada sale de él.
//   3. «online»  : servicio MyMemory, SOLO si la persona lo activa en Ajustes (se envían los titulares a un tercero).
// Si ninguna funciona, la interfaz ofrece abrir la noticia traducida con Google Traductor (un enlace, sin enviar nada antes de pulsar).
// Este módulo no toca el DOM; se prueba con `node --test`.

import { settings, trStorage } from "./store.js";

export const TARGETS = [["es", "Español"], ["en", "Inglés"], ["fr", "Francés"], ["de", "Alemán"], ["pt", "Portugués"], ["it", "Italiano"]];

export const ONLINE = {
  endpoint: "https://api.mymemory.translated.net/get",
  maxChars: 450,                 // el servicio admite 500 bytes por consulta
  name: "MyMemory",
};

// Códigos que MyMemory espera cuando difieren de los nuestros.
const MM_CODE = { zh: "zh-CN", he: "he", no: "nb", fil: "tl" };

// ───────── Caché (memoria + localStorage vía store.js) ─────────
const MAX_CACHE = 1500;
const mem = new Map();
let loaded = false;
let persistTimer = 0;

function load() {
  if (loaded) return;
  loaded = true;
  try { for (const [k, v] of Object.entries(trStorage.read() || {})) mem.set(k, v); } catch { /* */ }
}
function remember(key, value) {
  load();
  mem.delete(key);
  mem.set(key, value);
  while (mem.size > MAX_CACHE) mem.delete(mem.keys().next().value);
  clearTimeout(persistTimer);
  persistTimer = setTimeout(() => { try { trStorage.write(Object.fromEntries(mem)); } catch { /* */ } }, 600);
}
export function clearTranslationCache() { mem.clear(); loaded = true; try { trStorage.write({}); } catch { /* */ } }

function hash(s) {                               // FNV-1a de 32 bits: claves cortas para localStorage
  let h = 0x811c9dc5;
  for (let i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 0x01000193); }
  return (h >>> 0).toString(36);
}
export const cacheKey = (text, from, to) => `${from}>${to}:${hash(text)}:${text.length}`;

// ───────── Capacidades ─────────
export const onDeviceSupported = () => "Translator" in globalThis;
const hasGesture = () => !!globalThis.navigator?.userActivation?.isActive;

export function capabilities() {
  return { device: onDeviceSupported(), online: !!settings.get().onlineTranslate };
}

export function googleLink(url, to) {
  return `https://translate.google.com/translate?sl=auto&tl=${encodeURIComponent(to)}&u=${encodeURIComponent(url)}`;
}

// ───────── Vía 2: en el dispositivo ─────────
const devices = new Map();                       // "en>es" -> Translator | null (no disponible)

// Tiempos máximos: sin ellos, una descarga de modelo colgada (sin conexión, disco lleno…) bloquearía la cola entera.
export const LIMITS = { downloadIdleMs: 45000, translateMs: 20000 };

function withTimeout(promise, ms) {
  return new Promise((resolve, reject) => {
    const t = setTimeout(() => reject(new Error("timeout")), ms);
    promise.then((v) => { clearTimeout(t); resolve(v); }, (e) => { clearTimeout(t); reject(e); });
  });
}

/** Crea el traductor y vigila la descarga: se da por colgada si pasa `idleMs` sin que avance. */
function createTranslator(opts, idleMs, onProgress) {
  return new Promise((resolve, reject) => {
    let timer = 0;
    const arm = () => { clearTimeout(timer); timer = setTimeout(() => reject(new Error("timeout")), idleMs); };
    const monitor = (m) => {
      try { m.addEventListener("downloadprogress", (e) => { arm(); onProgress?.(e.loaded); }); } catch { /* */ }
    };
    arm();
    Promise.resolve().then(() => globalThis.Translator.create({ ...opts, monitor }))
      .then((v) => { clearTimeout(timer); resolve(v); }, (e) => { clearTimeout(timer); reject(e); });
  });
}

async function viaDevice(text, from, to, onStatus) {
  if (!onDeviceSupported()) return { error: "unsupported" };
  const key = `${from}>${to}`;
  let tr = devices.get(key);
  if (tr === undefined) {
    let avail = "unavailable";
    try { avail = await globalThis.Translator.availability({ sourceLanguage: from, targetLanguage: to }); } catch { /* */ }
    if (avail === "unavailable") { devices.set(key, null); return { error: "unavailable" }; }
    // Para descargar el modelo de un par de idiomas el navegador exige un gesto del usuario.
    if (avail !== "available" && !hasGesture()) return { error: "gesture" };
    try {
      if (avail !== "available") onStatus?.("Descargando el modelo de idioma (solo la primera vez)…");
      tr = await createTranslator({ sourceLanguage: from, targetLanguage: to }, LIMITS.downloadIdleMs);
    } catch (e) {
      if (e?.message === "timeout") return { error: "slow" };          // puede acabar de descargarse luego: no se descarta el par
      devices.set(key, null);
      return { error: "unavailable" };
    }
    devices.set(key, tr);
  }
  if (!tr) return { error: "unavailable" };
  try {
    const out = await withTimeout(Promise.resolve(tr.translate(text)), LIMITS.translateMs);
    return out ? { text: String(out) } : { error: "failed" };
  } catch { return { error: "failed" }; }
}

// ───────── Vía 3: servicio en línea (opt-in) ─────────
let onlineBlockedUntil = 0;
const QUOTA_RE = /MYMEMORY WARNING|USED ALL AVAILABLE|QUERY LENGTH LIMIT|INVALID LANGUAGE/i;

async function viaOnline(text, from, to) {
  if (!settings.get().onlineTranslate) return { error: "disabled" };
  if (Date.now() < onlineBlockedUntil) return { error: "quota" };
  const lp = `${MM_CODE[from] || from}|${MM_CODE[to] || to}`;
  const url = `${ONLINE.endpoint}?q=${encodeURIComponent(text.slice(0, ONLINE.maxChars))}&langpair=${encodeURIComponent(lp)}`;
  try {
    const r = await fetch(url, { credentials: "omit", referrerPolicy: "no-referrer" });
    let j = null;
    try { j = await r.json(); } catch { /* */ }
    const t = j?.responseData?.translatedText;
    if (r.status === 429 || Number(j?.responseStatus) === 429 || (typeof t === "string" && QUOTA_RE.test(t))) {
      onlineBlockedUntil = Date.now() + 3600e3;          // límite diario: no insistir durante una hora
      return { error: "quota" };
    }
    if (r.ok && Number(j?.responseStatus) === 200 && typeof t === "string" && t.trim()) return { text: t };
    return { error: "failed" };
  } catch {
    onlineBlockedUntil = Date.now() + 60e3;              // red caída o bloqueada: probar de nuevo en un minuto
    return { error: "failed" };
  }
}
export const _resetForTests = () => { devices.clear(); onlineBlockedUntil = 0; mem.clear(); loaded = true; };

// ───────── Cola: las traducciones se hacen de una en una ─────────
let tail = Promise.resolve();
const enqueue = (fn) => { const p = tail.then(fn, fn); tail = p.catch(() => {}); return p; };

/**
 * Traduce un titular. Devuelve {text, via: "cache"|"device"|"online"} o {error}.
 * error: "same" (ya está en ese idioma) · "gesture" (hace falta pulsar para descargar el modelo) ·
 *        "unsupported" · "unavailable" · "slow" (la descarga del modelo no avanza) · "disabled" (vía en línea desactivada) · "quota" · "failed".
 */
export async function translate(text, from, to, { onStatus } = {}) {
  text = String(text || "").trim();
  if (!text || !from || !to || from === to) return { error: "same" };
  const key = cacheKey(text, from, to);
  load();
  if (mem.has(key)) return { text: mem.get(key), via: "cache" };
  return enqueue(async () => {
    if (mem.has(key)) return { text: mem.get(key), via: "cache" };
    const d = await viaDevice(text, from, to, onStatus);
    if (d.text) { remember(key, d.text); return { text: d.text, via: "device" }; }
    const o = await viaOnline(text, from, to);
    if (o.text) { remember(key, o.text); return { text: o.text, via: "online" }; }
    // Devuelve el error más útil para la persona: pedir un gesto > cuota > no disponible.
    const order = ["gesture", "quota", "slow", "failed", "unavailable", "unsupported", "disabled"];
    const errs = [d.error, o.error];
    return { error: order.find((e) => errs.includes(e)) || "failed" };
  });
}

/** ¿Hay que ofrecer traducción para este titular? */
export const needsTranslation = (a, target) => !!(a && a.title && a.lang && target && a.lang !== target);

export const VIA_LABEL = { server: "en el servidor", device: "en tu dispositivo", online: `con ${ONLINE.name}`, cache: "guardada en este navegador" };

export function errorMessage(code) {
  switch (code) {
    case "gesture": return "Pulsa el botón de traducir de este titular para descargar el modelo de idioma (se hace una sola vez).";
    case "quota": return "Se agotó el límite diario del servicio de traducción en línea.";
    case "slow": return "La descarga del modelo de idioma no avanza. Prueba de nuevo más tarde o usa otra vía.";
    case "disabled":
    case "unsupported": return "Este navegador no puede traducir en el dispositivo y la traducción en línea está desactivada.";
    case "unavailable": return "El navegador no tiene traducción disponible para este idioma.";
    default: return "No se pudo traducir este titular.";
  }
}
