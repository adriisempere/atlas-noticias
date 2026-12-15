import { h, clear, articleRow, balanceBar, sideLegend, icon } from "../ui.js";
import { plural, relTime } from "../filters.js";
import { settings } from "../store.js";
import { countryFinder, tileMap, countryList, mapModeToggle } from "../map.js";
import { setTitle, sourcesFromArticles } from "./common.js";

export function homeView(index) {
  setTitle("");
  const st = index.stats;
  const map = tileMap(index);
  const list = countryList(index);
  const finder = countryFinder(index, { onChange: (_s, matches) => { map.apply(matches); list.apply(matches); } });
  const countries = h("div", { class: `countries view-${settings.get().mapView}` }, map.el, list.el);

  const hero = h("section", { class: "hero", "aria-labelledby": "hero-h" },
    h("div", { class: "hero-text" },
      h("h1", { id: "hero-h" }, `Noticias de ${st.countries} países y las dos versiones de cada conflicto`),
      h("p", { class: "lede" }, `${plural(st.sources, "medio", "medios")} y ${plural(st.articles, "titular", "titulares")}, actualizados ${relTime(index.generated)}. En las guerras se recogen los medios de cada bando, con su tipo de propiedad a la vista.`)),
    h("div", { class: "hero-tools" }, finder.el, mapModeToggle((v) => { countries.className = `countries view-${v}`; })),
    countries);

  const wtop = index.world_top || [];
  const wsources = sourcesFromArticles(wtop);
  const world = h("section", { class: "block world", "aria-labelledby": "w-h" },
    h("div", { class: "block-head" }, h("h2", { id: "w-h" }, "Titulares del mundo"), h("a", { class: "more-link", href: "#/mundo" }, "Ver todo el mundo")),
    wtop.length
      ? h("div", { class: "story-list" }, wtop.slice(0, 8).map((a) => articleRow(a, { sources: wsources, compact: true })))
      : h("p", { class: "muted" }, "Todavía no hay titulares internacionales."));

  const conflicts = h("section", { class: "block conflicts", "aria-labelledby": "c-h" },
    h("div", { class: "block-head" }, h("h2", { id: "c-h" }, "Conflictos armados, contados por los dos lados"), h("a", { class: "more-link", href: "#/conflictos" }, "Ver todos")),
    h("div", { class: "conflict-grid" }, index.conflicts.map((c) => {
      const real = c.sides.filter((s) => !s.neutral);
      return h("a", { class: "conflict-card", href: `#/conflicto/${c.id}` },
        h("h3", null, c.name),
        h("p", { class: "muted small" }, `${c.region}, desde ${c.since}`),
        balanceBar(c.sides),
        sideLegend(c.sides),
        h("p", { class: "small" }, c.cross > 0
          ? `${plural(c.cross, "suceso", "sucesos")} con versiones de ${real.length > 2 ? "varios bandos" : "los dos bandos"}`
          : "Aún sin sucesos contados por ambos lados"));
    })));

  return h("div", { class: "page home" }, hero, h("div", { class: "home-cols" }, world, conflicts));
}
