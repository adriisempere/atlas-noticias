// Mapa de teselas: cada país es una casilla colocada a mano en una cuadrícula de 26×13.
// La intensidad del color indica cuántas noticias se publicaron en las últimas 24 h.

import { h, clear, icon, safeUrl } from "./ui.js";
import { fold, relTime, plural } from "./filters.js";
import { settings } from "./store.js";

const COLS = 26, ROWS = 13;

export function countryFinder(index, { onChange }) {
  const state = { q: "", region: "" };
  const input = h("input", { type: "search", class: "search", placeholder: "Buscar país", "aria-label": "Buscar país", autocomplete: "off", spellcheck: "false" });
  const chips = h("div", { class: "chips", role: "group", "aria-label": "Regiones" });

  const matches = (c) => (!state.q || fold(c.name).includes(fold(state.q)) || c.code.toLowerCase() === state.q.toLowerCase())
    && (!state.region || c.region === state.region);

  const buildChips = () => {
    clear(chips);
    for (const r of ["", ...index.regions]) {
      const b = h("button", { class: "chip", type: "button", "aria-pressed": String(state.region === r) }, r || "Todo el mundo");
      b.addEventListener("click", () => { state.region = r; buildChips(); onChange(state, matches); });
      chips.append(b);
    }
  };
  input.addEventListener("input", () => { state.q = input.value.trim(); onChange(state, matches); });
  input.addEventListener("keydown", (e) => {
    if (e.key !== "Enter") return;
    const first = index.countries.find(matches);
    if (first) location.hash = `#/pais/${first.code}`;
  });
  buildChips();
  const el = h("div", { class: "finder" }, h("label", { class: "search-wrap" }, icon("search"), input), chips);
  return { el, matches, state };
}

export function tileMap(index, finder) {
  const counts = index.countries.map((c) => c.count24h);
  const max = Math.max(1, ...counts);
  // 4 niveles discretos: así el color del texto siempre contrasta con el fondo de la casilla
  const level = (n) => { if (!n) return 0; const r = Math.sqrt(n / max); return r < 0.35 ? 0.16 : r < 0.6 ? 0.32 : r < 0.85 ? 0.5 : 1; };
  const tip = h("div", { class: "tile-tip", role: "tooltip", hidden: true });
  const map = h("div", { class: "tilemap", role: "group", "aria-label": "Mapa de países; el color indica el número de noticias de las últimas 24 horas" });
  const tiles = new Map();

  for (const c of index.countries) {
    if (!c.tile) continue;
    const heat = level(c.count24h);
    const a = h("a", { class: `tile${heat === 1 ? " hot" : ""}${c.sources_ok === 0 ? " dead" : ""}`, href: `#/pais/${c.code}`,
      "aria-label": `${c.name}: ${plural(c.count24h, "noticia", "noticias")} en 24 horas${c.conflicts.length ? ", con conflicto armado" : ""}` },
      h("span", { class: "code" }, c.code), c.conflicts.length > 0 && h("span", { class: "ring", "aria-hidden": "true" }));
    a.style.gridColumn = String(c.tile[0] + 1);
    a.style.gridRow = String(c.tile[1] + 1);
    a.style.setProperty("--h", heat.toFixed(3));
    const show = () => {
      clear(tip).append(
        h("strong", null, c.name),
        h("span", { class: "tip-n" }, plural(c.count24h, "noticia", "noticias") + " en 24 h"),
        c.top && h("span", { class: "tip-top" }, c.top.title),
        c.top && h("span", { class: "tip-src" }, `${c.top.source}, ${relTime(c.top.published)}`));
      tip.hidden = false;
      const left = a.offsetLeft + a.offsetWidth / 2;
      const below = c.tile[1] < ROWS / 2;
      tip.style.left = `${Math.min(Math.max(left, 130), map.clientWidth - 130)}px`;
      tip.style.top = `${below ? a.offsetTop + a.offsetHeight + 8 : a.offsetTop - 8}px`;
      tip.classList.toggle("above", !below);
    };
    a.addEventListener("pointerenter", show);
    a.addEventListener("focus", show);
    a.addEventListener("pointerleave", () => { tip.hidden = true; });
    a.addEventListener("blur", () => { tip.hidden = true; });
    tiles.set(c.code, a);
    map.append(a);
  }
  map.append(tip);

  const legend = h("div", { class: "map-legend", "aria-hidden": "true" },
    h("span", null, "Menos noticias"),
    h("span", { class: "ramp" }, [0, 0.16, 0.32, 0.5, 1].map((v) => { const sw = h("span", { class: "sw" }); sw.style.setProperty("--h", String(v)); return sw; })),
    h("span", null, "Más noticias"),
    h("span", { class: "ring-key" }, h("span", { class: "ring" }), "Conflicto armado"));

  const apply = (matches) => {
    for (const c of index.countries) tiles.get(c.code)?.classList.toggle("dim", !matches(c));
  };
  return { el: h("div", { class: "map-wrap" }, map, legend), apply };
}

export function countryList(index) {
  const root = h("div", { class: "country-list" });
  const rows = new Map();
  for (const region of index.regions) {
    const list = index.countries.filter((c) => c.region === region).sort((a, b) => a.name.localeCompare(b.name, "es"));
    if (!list.length) continue;
    const ul = h("ul", null, list.map((c) => {
      const li = h("li", null, h("a", { href: `#/pais/${c.code}` },
        h("span", { class: "nm" }, c.name),
        c.conflicts.length > 0 && h("span", { class: "ring", title: "Conflicto armado", role: "img", "aria-label": "con conflicto armado" }),
        h("span", { class: "n" }, String(c.count24h))));
      rows.set(c.code, li);
      return li;
    }));
    root.append(h("section", { "data-region": region }, h("h3", null, region), ul));
  }
  const apply = (matches) => {
    for (const c of index.countries) { const li = rows.get(c.code); if (li) li.hidden = !matches(c); }
    for (const s of root.querySelectorAll("section")) s.hidden = ![...s.querySelectorAll("li")].some((li) => !li.hidden);
  };
  return { el: root, apply };
}

export function mapModeToggle(onPick) {
  const cur = settings.get().mapView;
  const mk = (v, label, ic) => {
    const b = h("button", { type: "button", "aria-pressed": String(cur === v || (cur === "auto" && v === "map")), "aria-label": label, title: label }, icon(ic));
    b.addEventListener("click", () => { settings.set({ mapView: v }); onPick(v); for (const x of b.parentElement.children) x.setAttribute("aria-pressed", String(x === b)); });
    return b;
  };
  return h("div", { class: "segmented icons", role: "group", "aria-label": "Vista de países" }, mk("map", "Ver como mapa", "grid"), mk("list", "Ver como lista", "list"));
}

export { safeUrl };
