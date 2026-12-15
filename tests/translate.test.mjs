import test, { beforeEach, afterEach } from "node:test";
import assert from "node:assert/strict";
import { translate, needsTranslation, googleLink, errorMessage, cacheKey, capabilities, _resetForTests, ONLINE, LIMITS } from "../site/js/translate.js";
import { settings } from "../site/js/store.js";

const realFetch = globalThis.fetch;
const navDesc = Object.getOwnPropertyDescriptor(globalThis, "navigator");

function stubNavigator(active) {
  Object.defineProperty(globalThis, "navigator", { value: { userActivation: { isActive: active } }, configurable: true, writable: true });
}
function stubTranslator({ availability = "available", calls = { create: 0, translate: 0 }, prefix = "ES:", delay = 0, track } = {}) {
  globalThis.Translator = {
    availability: async () => availability,
    create: async () => { calls.create++; return { translate: async (t) => { calls.translate++; track?.(1); if (delay) await new Promise((r) => setTimeout(r, delay)); track?.(-1); return prefix + t; } }; },
  };
  return calls;
}
function stubFetch(body, { status = 200, calls = [] } = {}) {
  globalThis.fetch = async (url, opts) => { calls.push({ url: String(url), opts }); return { status, ok: status >= 200 && status < 300, json: async () => (typeof body === "function" ? body(url) : body) }; };
  return calls;
}

beforeEach(() => { _resetForTests(); delete globalThis.Translator; settings.set({ onlineTranslate: false, translateTo: "es" }); stubNavigator(false); });
afterEach(() => {
  delete globalThis.Translator;
  globalThis.fetch = realFetch;
  if (navDesc) Object.defineProperty(globalThis, "navigator", navDesc); else delete globalThis.navigator;
});

test("no traduce lo que ya está en el idioma de destino ni textos vacíos", async () => {
  assert.deepEqual(await translate("Hola", "es", "es"), { error: "same" });
  assert.deepEqual(await translate("   ", "en", "es"), { error: "same" });
  assert.deepEqual(await translate("Hello", "", "es"), { error: "same" });
});

test("en el dispositivo: traduce y la segunda vez sale de la caché sin volver a llamar", async () => {
  const calls = stubTranslator();
  const a = await translate("Storm hits the coast", "en", "es");
  assert.deepEqual(a, { text: "ES:Storm hits the coast", via: "device" });
  const b = await translate("Storm hits the coast", "en", "es");
  assert.deepEqual(b, { text: "ES:Storm hits the coast", via: "cache" });
  assert.equal(calls.translate, 1);
  await translate("Another headline", "en", "es");
  assert.equal(calls.create, 1, "el traductor del par en>es se crea una sola vez");
});

test("descargar un modelo exige un gesto del usuario", async () => {
  stubTranslator({ availability: "downloadable" });
  assert.deepEqual(await translate("Hello world", "en", "es"), { error: "gesture" });
  stubNavigator(true);
  const r = await translate("Hello world", "en", "es", { onStatus: () => {} });
  assert.equal(r.via, "device");
});

test("par de idiomas no disponible: sin servicio en línea no traduce y lo explica", async () => {
  stubTranslator({ availability: "unavailable" });
  const calls = stubFetch({});
  const r = await translate("Привет, мир", "ru", "es");
  assert.equal(r.error, "unavailable");
  assert.equal(calls.length, 0, "nunca se llama al servicio en línea si no está activado");
  assert.match(errorMessage(r.error), /idioma/);
});

test("sin API del navegador ni servicio en línea: error claro y ninguna petición de red", async () => {
  const calls = stubFetch({});
  const r = await translate("Bonjour le monde", "fr", "es");
  assert.equal(r.error, "unsupported");
  assert.equal(calls.length, 0);
  assert.deepEqual(capabilities(), { device: false, online: false });
});

test("servicio en línea (si se activa): usa langpair, recorta y cachea", async () => {
  settings.set({ onlineTranslate: true });
  const calls = stubFetch({ responseStatus: 200, responseData: { translatedText: "Tormenta en la costa" } });
  const long = "Storm ".repeat(200);
  const r = await translate("Storm hits the coast", "en", "es");
  assert.deepEqual(r, { text: "Tormenta en la costa", via: "online" });
  const u = new URL(calls[0].url);
  assert.equal(u.origin + u.pathname, ONLINE.endpoint);
  assert.equal(u.searchParams.get("langpair"), "en|es");
  assert.equal(u.searchParams.get("q"), "Storm hits the coast");
  assert.equal(calls[0].opts.credentials, "omit");
  assert.equal(calls[0].opts.referrerPolicy, "no-referrer");
  await translate(long, "en", "es");
  assert.ok(new URL(calls[1].url).searchParams.get("q").length <= ONLINE.maxChars);
  assert.equal((await translate("Storm hits the coast", "en", "es")).via, "cache");
  assert.equal(calls.length, 2);
  await translate("中文标题", "zh", "es");
  assert.equal(new URL(calls[2].url).searchParams.get("langpair"), "zh-CN|es");
});

test("servicio en línea: al agotarse la cuota no se insiste", async () => {
  settings.set({ onlineTranslate: true });
  const calls = stubFetch({ responseStatus: 429, responseData: { translatedText: "MYMEMORY WARNING: YOU USED ALL AVAILABLE FREE TRANSLATIONS FOR TODAY" } });
  assert.equal((await translate("First headline", "en", "es")).error, "quota");
  assert.equal((await translate("Second headline", "en", "es")).error, "quota");
  assert.equal(calls.length, 1, "tras el primer aviso de cuota no se hacen más peticiones");
  assert.match(errorMessage("quota"), /límite/);
});

test("servicio en línea: una respuesta rara o un fallo de red no rompen nada", async () => {
  settings.set({ onlineTranslate: true });
  stubFetch({ responseStatus: 200, responseData: {} });
  assert.equal((await translate("Weird one", "en", "es")).error, "failed");
  _resetForTests();
  globalThis.fetch = async () => { throw new TypeError("Failed to fetch"); };
  assert.equal((await translate("Offline one", "en", "es")).error, "failed");
});

test("la vía del dispositivo gana a la en línea, y esta rescata cuando el dispositivo no puede", async () => {
  settings.set({ onlineTranslate: true });
  stubTranslator({ availability: "unavailable" });
  const calls = stubFetch({ responseStatus: 200, responseData: { translatedText: "Hola" } });
  assert.equal((await translate("Hello", "ar", "es")).via, "online");
  assert.equal(calls.length, 1);
  stubTranslator({ prefix: "D:" });
  assert.equal((await translate("Bye", "en", "es")).text, "D:Bye");
  assert.equal(calls.length, 1);
});

test("las traducciones se ejecutan de una en una", async () => {
  let running = 0, peak = 0;
  stubTranslator({ delay: 5, track: (d) => { running += d; peak = Math.max(peak, running); } });
  const out = await Promise.all(["a b", "c d", "e f", "g h"].map((t) => translate(t, "en", "es")));
  assert.deepEqual(out.map((o) => o.text), ["ES:a b", "ES:c d", "ES:e f", "ES:g h"]);
  assert.equal(peak, 1);
});

test("utilidades", () => {
  assert.equal(needsTranslation({ title: "x", lang: "en" }, "es"), true);
  assert.equal(needsTranslation({ title: "x", lang: "es" }, "es"), false);
  assert.equal(needsTranslation({ title: "x" }, "es"), false);
  assert.equal(needsTranslation({ lang: "en" }, "es"), false);
  assert.equal(googleLink("https://a.test/n?x=1&y=2", "es"), "https://translate.google.com/translate?sl=auto&tl=es&u=https%3A%2F%2Fa.test%2Fn%3Fx%3D1%26y%3D2");
  assert.notEqual(cacheKey("abc", "en", "es"), cacheKey("abd", "en", "es"));
  assert.notEqual(cacheKey("abc", "en", "es"), cacheKey("abc", "fr", "es"));
  for (const c of ["gesture", "quota", "slow", "disabled", "unsupported", "unavailable", "failed", "otro"]) assert.ok(errorMessage(c).length > 10);
});

// ── Robustez: una descarga o una traducción colgadas no deben bloquear la cola ──
const savedLimits = { ...LIMITS };
afterEach(() => Object.assign(LIMITS, savedLimits));

test("si la descarga del modelo no avanza, se da por colgada y la cola sigue libre", async () => {
  LIMITS.downloadIdleMs = 30;
  stubNavigator(true);
  globalThis.Translator = { availability: async () => "downloadable", create: () => new Promise(() => {}) };   // nunca termina
  const t0 = Date.now();
  const r = await translate("Hello world", "en", "es");
  assert.equal(r.error, "slow");
  assert.ok(Date.now() - t0 < 1000);
  assert.match(errorMessage("slow"), /descarga/);
  // la cola no quedó bloqueada: una traducción posterior (otra vía) se atiende
  settings.set({ onlineTranslate: true });
  stubFetch({ responseStatus: 200, responseData: { translatedText: "Hola mundo" } });
  const r2 = await translate("Another one", "fr", "es");
  assert.deepEqual(r2, { text: "Hola mundo", via: "online" });
});

test("el progreso de la descarga reinicia el cronómetro: una descarga lenta pero viva no se corta", async () => {
  LIMITS.downloadIdleMs = 60;
  stubNavigator(true);
  globalThis.Translator = {
    availability: async () => "downloadable",
    create: ({ monitor }) => new Promise((resolve) => {
      const listeners = [];
      monitor({ addEventListener: (_n, fn) => listeners.push(fn) });
      let n = 0;
      const iv = setInterval(() => {
        listeners.forEach((fn) => fn({ loaded: ++n / 5 }));
        if (n === 5) { clearInterval(iv); resolve({ translate: async (t) => "ES:" + t }); }
      }, 30);                                                       // 150 ms en total > 60 ms, pero nunca 60 ms sin progreso
    }),
  };
  assert.deepEqual(await translate("Slow but alive", "en", "es"), { text: "ES:Slow but alive", via: "device" });
});

test("una descarga lenta no descarta el par de idiomas: se puede reintentar", async () => {
  LIMITS.downloadIdleMs = 20;
  stubNavigator(true);
  let ready = false;
  globalThis.Translator = {
    availability: async () => (ready ? "available" : "downloadable"),
    create: () => (ready ? Promise.resolve({ translate: async (t) => "ES:" + t }) : new Promise(() => {})),
  };
  assert.equal((await translate("Retry me", "en", "es")).error, "slow");
  ready = true;
  assert.equal((await translate("Retry me", "en", "es")).via, "device");
});

test("una traducción local que no responde acaba en error y la cola sigue", async () => {
  LIMITS.translateMs = 30;
  globalThis.Translator = { availability: async () => "available", create: async () => ({ translate: () => new Promise(() => {}) }) };
  assert.equal((await translate("Stuck headline", "en", "es")).error, "failed");
  stubTranslator();
  _resetForTests();
  assert.equal((await translate("Fine headline", "en", "es")).text, "ES:Fine headline");
});
