// Arranque: enrutador por hash, cabecera, ajustes, avisos y registro del service worker.
import { h, clear, icon, skeleton, emptyState, toast } from "./ui.js";
import { loadIndex, clearCache, settings, saved, readStore, onChange, LoadError } from "./store.js";
import { relTime } from "./filters.js";
import { onDeviceSupported, clearTranslationCache } from "./translate.js";
import { t, tn, LANGS, getLang, setLang, detectLang, applyStatic } from "./i18n.js";
import { homeView } from "./views/home.js";
import { scopeView } from "./views/scope.js";
import { conflictsIndex, conflictView } from "./views/conflicts.js";
import { savedView, sourcesView, searchView } from "./views/misc.js";
import { setTitle } from "./views/common.js";

const root = document.getElementById("main");
let index = null;
let navToken = 0;
let installEvent = null;

// ───────── Ajustes visibles ─────────
function applySettings() {
  const s = settings.get();
  const d = document.documentElement;
  if (s.theme === "auto") delete d.dataset.theme; else d.dataset.theme = s.theme;
  d.dataset.density = s.density;
  const dark = s.theme === "dark" || (s.theme === "auto" && matchMedia("(prefers-color-scheme: dark)").matches);
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content", dark ? "#0D1822" : "#E8EDF0");
  const btn = document.getElementById("theme-btn");
  if (btn) { btn.replaceChildren(icon(dark ? "sun" : "moon")); btn.setAttribute("aria-label", t(dark ? "app.themeToLight" : "app.themeToDark")); }
}

function buildSettings() {
  const dlg = document.getElementById("settings");
  const s = settings.get();
  const seg = (key, label, opts, cur) => h("div", { class: "segmented", role: "group", "aria-label": label },
    opts.map(([v, l]) => { const b = h("button", { type: "button", "aria-pressed": String(v === cur) }, l);
      b.addEventListener("click", () => { settings.set({ [key]: v }); buildSettings(); }); return b; }));
  const check = (key, label) => h("label", { class: "check" },
    h("input", { type: "checkbox", checked: s[key], onchange: (e) => settings.set({ [key]: e.target.checked }) }), h("span", null, label));
  dlg.setAttribute("aria-label", t("set.title"));
  dlg.replaceChildren(
    h("div", { class: "dlg-head" }, h("h2", null, t("set.title")), h("button", { class: "icon-btn", type: "button", "aria-label": t("set.close"), onclick: () => dlg.close() }, icon("close"))),
    h("div", { class: "dlg-body" },
      h("div", { class: "field" }, h("label", { class: "lbl", for: "set-lang" }, t("set.language")), languageSelect("set-lang")),
      h("div", { class: "field" }, h("span", { class: "lbl" }, t("set.theme")), seg("theme", t("set.theme"), [["auto", t("set.themeAuto")], ["light", t("set.themeLight")], ["dark", t("set.themeDark")]], s.theme)),
      h("div", { class: "field" }, h("span", { class: "lbl" }, t("set.density")), seg("density", t("set.density"), [["comfortable", t("set.densityComfortable")], ["compact", t("set.densityCompact")]], s.density)),
      check("images", t("set.images")),
      check("summaries", t("set.summaries")),
      check("hideRead", t("set.hideRead")),
      check("leanBadges", t("set.leanBadges")),
      h("h3", { class: "dlg-sub" }, t("set.translation")),
      check("translate", t("set.translate")),
      h("p", { class: "muted small" }, t("set.translateHelp")),
      check("onlineTranslate", t("set.online")),
      h("p", { class: "muted small" }, onDeviceSupported() ? t("set.deviceYes") : t("set.deviceNo")),
      h("p", { class: "muted small" }, t("set.onlineNote")),
      h("div", { class: "field" }, h("button", { class: "btn", type: "button", onclick: () => { clearTranslationCache(); toast(t("set.clearTrDone")); } }, t("set.clearTr"))),
      h("div", { class: "field" },
        h("button", { class: "btn", type: "button", onclick: () => { readStore.clear(); toast(t("set.clearReadDone")); } }, t("set.clearRead"))),
      installEvent && h("div", { class: "field" }, h("button", { class: "btn primary", type: "button", onclick: async () => { installEvent.prompt(); await installEvent.userChoice; installEvent = null; buildSettings(); } }, t("set.install"))),
      h("p", { class: "muted small" }, t("set.privacy"))));
}

/** Selector de idioma (cabecera y ajustes): cambia el idioma de toda la aplicación y lo recuerda. */
function languageSelect(id) {
  const cur = getLang();
  return h("select", { id, class: "select lang-select", "aria-label": t("app.language"), onchange: (e) => settings.set({ lang: e.target.value }) },
    LANGS.map(([v, l]) => h("option", { value: v, lang: v, selected: v === cur }, l)));
}

function renderHeader() {
  applyStatic();
  const holder = document.getElementById("lang-slot");
  if (holder) holder.replaceChildren(languageSelect("lang-sel"));
  applySettings();
  syncBadge();
}

// ───────── Avisos ─────────
function renderBanners() {
  const box = document.getElementById("banners");
  clear(box);
  const items = [];
  if (!navigator.onLine) items.push(["warn", t("ban.offline")]);
  if (index?.site?.demo) items.push(["demo", t("ban.demo")]);
  if (index) {
    const hours = (Date.now() - Date.parse(index.generated)) / 3600e3;
    if (hours > 8 && !index.site?.demo) items.push(["warn", t("ban.stale", { n: Math.round(hours) })]);
  }
  for (const [kind, msg] of items) box.append(h("div", { class: `banner ${kind}`, role: "status" }, h("div", { class: "wrap" }, icon("alert"), h("span", null, msg))));
  if (window.__newData) {
    box.append(h("div", { class: "banner info", role: "status" }, h("div", { class: "wrap" }, h("span", null, t("ban.new")),
      h("button", { class: "btn small", type: "button", onclick: async () => { window.__newData = false; clearCache(); index = null; await route({ keepScroll: true }); } }, t("ban.refresh")))));
  }
}

function renderFooter() {
  const f = document.getElementById("foot-meta");
  if (!f) return;
  f.textContent = index ? t("foot.meta", { sources: tn("count.sources", index.stats.sources), when: relTime(index.generated) }) : "";
}

// ───────── Rutas ─────────
function showError(e) {
  const isLoad = e instanceof LoadError;
  const noData = isLoad && e.status === 404 && e.message.includes("index.json");
  const notFound = isLoad && e.status === 404 && !noData;
  if (notFound) {
    setTitle(t("err.notFoundTitle"));
    return h("div", { class: "page" }, emptyState(t("err.notFoundH"), t("err.notFoundP"), h("a", { class: "btn", href: "#/" }, t("err.home"))));
  }
  const body = noData ? t("err.noData") : (e instanceof LoadError ? e.message : t("err.unexpected"));
  setTitle(t("err.title"));
  return h("div", { class: "page" }, emptyState(noData ? t("err.noDataH") : t("err.loadH"), body,
    h("button", { class: "btn", type: "button", onclick: () => { clearCache(); route(); } }, t("err.retry"))));
}

/** En pantallas estrechas el menú se desplaza: se centra la pestaña activa para que no quede fuera de la vista. */
function centerActiveNav() {
  const nav = document.querySelector(".nav");
  const cur = nav?.querySelector('[aria-current="page"]');
  if (cur && !cur.hidden && nav.scrollWidth > nav.clientWidth) {
    const left = cur.getBoundingClientRect().left - nav.getBoundingClientRect().left + nav.scrollLeft;
    nav.scrollTo({ left: Math.max(0, left - (nav.clientWidth - cur.offsetWidth) / 2) });
  }
}

function setActiveNav(seg) {
  const key = seg === "pais" ? "" : seg || "";
  for (const a of document.querySelectorAll("[data-nav]")) {
    const on = a.dataset.nav === key;
    if (on) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
  }
  centerActiveNav();
}

/** La pestaña «Destacadas» solo se muestra si los datos publicados incluyen el ranking (top.json). */
function showTopTab() {
  const a = document.querySelector('[data-nav="destacadas"]');
  if (a) { a.hidden = !index?.top; centerActiveNav(); }
}

async function route({ keepScroll = false } = {}) {
  const token = ++navToken;
  const [pathRaw, qs = ""] = location.hash.slice(1).split("?");
  const seg = pathRaw.split("/").filter(Boolean).map((s) => { try { return decodeURIComponent(s); } catch { return s; } });
  const query = new URLSearchParams(qs);
  setActiveNav(seg[0]);
  const prevScroll = window.scrollY;
  root.setAttribute("aria-busy", "true");
  root.replaceChildren(skeleton());
  let view;
  try {
    index ||= await loadIndex();
    renderBanners(); renderFooter(); showTopTab();
    switch (seg[0]) {
      case undefined: view = await homeView(index); break;
      case "pais": view = await scopeView(index, { code: (seg[1] || "").toUpperCase(), query }); break;
      case "destacadas": view = await scopeView(index, { code: "TOP", query }); break;
      case "mundo": view = await scopeView(index, { code: "MUNDO", query }); break;
      case "conflictos": view = conflictsIndex(index); break;
      case "conflicto": view = await conflictView(index, { id: seg[1], query }); break;
      case "guardados": view = savedView(); break;
      case "fuentes": view = await sourcesView(index); break;
      case "buscar": view = await searchView(index, { query }); break;
      default: setTitle(t("err.notFoundTitle")); view = h("div", { class: "page" }, emptyState(t("err.pageMissing"), t("err.addressMissing"), h("a", { class: "btn", href: "#/" }, t("err.home"))));
    }
  } catch (e) {
    view = showError(e);
  }
  if (token !== navToken) return;
  root.replaceChildren(view);
  root.removeAttribute("aria-busy");
  if (keepScroll) window.scrollTo(0, prevScroll);
  else { window.scrollTo(0, 0); root.focus({ preventScroll: true }); }
}

// ───────── Arranque ─────────
const badge = document.getElementById("saved-n");
const syncBadge = () => { if (!badge) return; const n = saved.count(); badge.hidden = n === 0; badge.textContent = String(n); };

async function init() {
  // El idioma se resuelve antes de pintar nada: el elegido, si no el del navegador, si no inglés.
  await setLang(detectLang(settings.get().lang));
  renderHeader();
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", applySettings);

  document.getElementById("theme-btn")?.addEventListener("click", () => {
    const dark = document.documentElement.dataset.theme === "dark" || (!document.documentElement.dataset.theme && matchMedia("(prefers-color-scheme: dark)").matches);
    settings.set({ theme: dark ? "light" : "dark" });
  });
  const dlg = document.getElementById("settings");
  const sbtn = document.getElementById("settings-btn");
  sbtn?.replaceChildren(icon("sliders"));
  sbtn?.addEventListener("click", () => { buildSettings(); dlg.showModal(); });
  dlg?.addEventListener("click", (e) => { if (e.target === dlg) dlg.close(); });

  const gform = document.getElementById("gsearch");
  const gq = document.getElementById("gq");
  gform?.querySelector(".search-wrap")?.prepend(icon("search"));
  gform?.addEventListener("submit", (e) => { e.preventDefault(); const q = gq.value.trim(); location.hash = q ? `#/buscar?q=${encodeURIComponent(q)}` : "#/buscar"; gq.blur(); });

  let prev = settings.get();
  onChange((what) => {
    if (what === "saved") syncBadge();
    if (what === "settings") {
      applySettings();
      const cur = settings.get();
      const langChanged = cur.lang !== prev.lang;
      const changed = ["images", "summaries", "hideRead", "density", "leanBadges", "translate", "onlineTranslate"].some((k) => cur[k] !== prev[k]);
      prev = cur;
      if (langChanged) {
        // cambia toda la interfaz; si hay un diálogo de ajustes abierto, se reconstruye en el idioma nuevo
        setLang(detectLang(cur.lang)).then(() => {
          renderHeader(); renderBanners(); renderFooter();
          if (dlg?.open) buildSettings();
          route({ keepScroll: true });
        });
      } else if (changed) route({ keepScroll: true });
    }
  });

  window.addEventListener("hashchange", () => route());
  window.addEventListener("online", renderBanners);
  window.addEventListener("offline", renderBanners);
  window.addEventListener("beforeinstallprompt", (e) => { e.preventDefault(); installEvent = e; });
  document.addEventListener("keydown", (e) => {
    const el = e.target;
    const typing = el instanceof HTMLElement && (el.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(el.tagName));
    if (e.key === "/" && !typing && !e.metaKey && !e.ctrlKey) { e.preventDefault(); gq.focus(); gq.select(); }
    if (e.key === "Escape") for (const d of document.querySelectorAll("details.dd[open]")) d.open = false;
  });
  // cierra desplegables de filtros al pulsar fuera
  document.addEventListener("click", (e) => { for (const d of document.querySelectorAll("details.dd[open]")) if (!d.contains(e.target)) d.open = false; });

  // ¿hay datos nuevos? (al volver a la pestaña, como mucho cada 10 min)
  let lastCheck = Date.now();
  document.addEventListener("visibilitychange", async () => {
    if (document.visibilityState !== "visible" || Date.now() - lastCheck < 600e3 || !index) return;
    lastCheck = Date.now();
    try { const fresh = await loadIndex({ fresh: true }); if (fresh.generated !== index.generated) { window.__newData = true; renderBanners(); } } catch { /* sin red */ }
  });

  if ("serviceWorker" in navigator && location.protocol.startsWith("http")) navigator.serviceWorker.register("sw.js").catch(() => {});
  route();
}
init();
