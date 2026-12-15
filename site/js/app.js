// Arranque: enrutador por hash, cabecera, ajustes, avisos y registro del service worker.
import { h, clear, icon, skeleton, emptyState, toast } from "./ui.js";
import { loadIndex, clearCache, settings, saved, readStore, onChange, LoadError } from "./store.js";
import { relTime } from "./filters.js";
import { TARGETS, onDeviceSupported, clearTranslationCache } from "./translate.js";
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
  if (btn) { btn.replaceChildren(icon(dark ? "sun" : "moon")); btn.setAttribute("aria-label", dark ? "Cambiar a tema claro" : "Cambiar a tema oscuro"); }
}

function buildSettings() {
  const dlg = document.getElementById("settings");
  const s = settings.get();
  const seg = (name, opts, cur) => h("div", { class: "segmented", role: "group", "aria-label": name },
    opts.map(([v, l]) => { const b = h("button", { type: "button", "aria-pressed": String(v === cur) }, l);
      b.addEventListener("click", () => { settings.set({ [name === "Tema" ? "theme" : "density"]: v }); buildSettings(); }); return b; }));
  const check = (key, label) => h("label", { class: "check" },
    h("input", { type: "checkbox", checked: s[key], onchange: (e) => settings.set({ [key]: e.target.checked }) }), h("span", null, label));
  dlg.replaceChildren(
    h("div", { class: "dlg-head" }, h("h2", null, "Ajustes"), h("button", { class: "icon-btn", type: "button", "aria-label": "Cerrar", onclick: () => dlg.close() }, icon("close"))),
    h("div", { class: "dlg-body" },
      h("div", { class: "field" }, h("span", { class: "lbl" }, "Tema"), seg("Tema", [["auto", "Sistema"], ["light", "Claro"], ["dark", "Oscuro"]], s.theme)),
      h("div", { class: "field" }, h("span", { class: "lbl" }, "Densidad"), seg("Densidad", [["comfortable", "Cómoda"], ["compact", "Compacta"]], s.density)),
      check("images", "Mostrar imágenes de las noticias"),
      check("summaries", "Mostrar resúmenes"),
      check("hideRead", "Ocultar noticias ya leídas"),
      check("leanBadges", "Mostrar la orientación editorial de cada medio"),
      h("h3", { class: "dlg-sub" }, "Traducción"),
      h("div", { class: "field" }, h("label", { class: "lbl", for: "tr-to" }, "Traducir los titulares a"),
        h("select", { id: "tr-to", class: "select", onchange: (e) => settings.set({ translateTo: e.target.value }) },
          TARGETS.map(([v, l]) => h("option", { value: v, selected: v === s.translateTo }, l)))),
      check("translate", "Traducir los titulares automáticamente al verlos"),
      check("onlineTranslate", "Permitir traducción en línea (MyMemory)"),
      h("p", { class: "muted small" }, onDeviceSupported()
        ? "Tu navegador puede traducir en el propio dispositivo: no se envía nada a ningún servidor. Se descarga un modelo de idioma la primera vez."
        : "Este navegador no incluye traducción en el dispositivo (solo Chrome y Edge de escritorio). Puedes activar la traducción en línea o abrir cada noticia con Google Traductor."),
      h("p", { class: "muted small" }, "La traducción en línea envía el titular que traduces a MyMemory, un servicio de terceros con un límite gratuito diario. Está desactivada por defecto."),
      h("div", { class: "field" }, h("button", { class: "btn", type: "button", onclick: () => { clearTranslationCache(); toast("Traducciones guardadas borradas"); } }, "Borrar traducciones guardadas")),
      h("div", { class: "field" },
        h("button", { class: "btn", type: "button", onclick: () => { readStore.clear(); toast("Historial de leídas borrado"); } }, "Borrar historial de leídas")),
      installEvent && h("div", { class: "field" }, h("button", { class: "btn primary", type: "button", onclick: async () => { installEvent.prompt(); await installEvent.userChoice; installEvent = null; buildSettings(); } }, "Instalar Atlas como app")),
      h("p", { class: "muted small" }, "Tus ajustes, guardados y leídas se almacenan solo en este navegador. Atlas no usa cuentas ni cookies de seguimiento.")));
}

// ───────── Avisos ─────────
function renderBanners() {
  const box = document.getElementById("banners");
  clear(box);
  const items = [];
  if (!navigator.onLine) items.push(["warn", "Sin conexión: se muestran los últimos datos descargados."]);
  if (index?.site?.demo) items.push(["demo", "Datos de ejemplo: titulares inventados y enlaces que no llevan a noticias reales."]);
  if (index) {
    const hours = (Date.now() - Date.parse(index.generated)) / 3600e3;
    if (hours > 8 && !index.site?.demo) items.push(["warn", `Los datos tienen ${Math.round(hours)} horas. La actualización automática puede haber fallado: revisa la pestaña Actions del repositorio.`]);
  }
  for (const [kind, msg] of items) box.append(h("div", { class: `banner ${kind}`, role: "status" }, h("div", { class: "wrap" }, icon("alert"), h("span", null, msg))));
  if (window.__newData) {
    box.append(h("div", { class: "banner info", role: "status" }, h("div", { class: "wrap" }, h("span", null, "Hay noticias nuevas."),
      h("button", { class: "btn small", type: "button", onclick: async () => { window.__newData = false; clearCache(); index = null; await route({ keepScroll: true }); } }, "Actualizar"))));
  }
}

function renderFooter() {
  const f = document.getElementById("foot-meta");
  if (!f) return;
  f.textContent = index ? `Datos de ${index.stats.sources} medios, actualizados ${relTime(index.generated)}.` : "";
}

// ───────── Rutas ─────────
function showError(e) {
  const isLoad = e instanceof LoadError;
  const noData = isLoad && e.status === 404 && e.message.includes("index.json");
  const notFound = isLoad && e.status === 404 && !noData;
  if (notFound) {
    setTitle("No encontrada");
    return h("div", { class: "page" }, emptyState("No hemos encontrado esa página", "El país o el conflicto que buscas no existe en los datos actuales.", h("a", { class: "btn", href: "#/" }, "Ir a la portada")));
  }
  const body = noData
    ? "Aún no se ha generado ningún dato. Si acabas de desplegar Atlas, lanza el flujo «Actualizar noticias» en la pestaña Actions de GitHub. En local, ejecuta python scripts/fetch_news.py --demo para ver datos de ejemplo."
    : (e instanceof LoadError ? e.message : "Ha ocurrido un error inesperado al mostrar esta página.");
  setTitle("Error");
  return h("div", { class: "page" }, emptyState(noData ? "Todavía no hay datos" : "No se pudo cargar la página", body,
    h("button", { class: "btn", type: "button", onclick: () => { clearCache(); route(); } }, "Reintentar")));
}

function setActiveNav(seg) {
  const key = seg === "pais" ? "" : seg || "";
  for (const a of document.querySelectorAll("[data-nav]")) {
    const on = a.dataset.nav === key;
    if (on) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
  }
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
    renderBanners(); renderFooter();
    switch (seg[0]) {
      case undefined: view = homeView(index); break;
      case "pais": view = await scopeView(index, { code: (seg[1] || "").toUpperCase(), query }); break;
      case "mundo": view = await scopeView(index, { code: "MUNDO", query }); break;
      case "conflictos": view = conflictsIndex(index); break;
      case "conflicto": view = await conflictView(index, { id: seg[1], query }); break;
      case "guardados": view = savedView(); break;
      case "fuentes": view = await sourcesView(index); break;
      case "buscar": view = await searchView(index, { query }); break;
      default: setTitle("No encontrada"); view = h("div", { class: "page" }, emptyState("Página no encontrada", "La dirección no existe.", h("a", { class: "btn", href: "#/" }, "Ir a la portada")));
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
function init() {
  applySettings();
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

  const badge = document.getElementById("saved-n");
  const syncBadge = () => { const n = saved.count(); badge.hidden = n === 0; badge.textContent = String(n); };
  syncBadge();
  let prev = settings.get();
  onChange((what) => {
    if (what === "saved") syncBadge();
    if (what === "settings") {
      applySettings();
      const cur = settings.get();
      const changed = ["images", "summaries", "hideRead", "density", "leanBadges", "translate", "translateTo", "onlineTranslate"].some((k) => cur[k] !== prev[k]);
      prev = cur;
      if (changed) route({ keepScroll: true });
    }
  });

  window.addEventListener("hashchange", () => route());
  window.addEventListener("online", renderBanners);
  window.addEventListener("offline", renderBanners);
  window.addEventListener("beforeinstallprompt", (e) => { e.preventDefault(); installEvent = e; });
  document.addEventListener("keydown", (e) => {
    const t = e.target;
    const typing = t instanceof HTMLElement && (t.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(t.tagName));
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
