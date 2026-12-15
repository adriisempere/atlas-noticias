import { h, clear, articleRow, balanceBar, sideLegend, icon } from "../ui.js";
import { relTime } from "../filters.js";
import { settings, applyInlineTr } from "../store.js";
import { t, tn, getLang, localizeConflict } from "../i18n.js";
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
      h("h1", { id: "hero-h" }, t("home.h1", { n: st.countries })),
      h("p", { class: "lede" }, t("home.lede", { sources: tn("count.sources", st.sources), headlines: tn("count.headlines", st.articles), when: relTime(index.generated) }))),
    h("div", { class: "hero-tools" }, finder.el, mapModeToggle((v) => { countries.className = `countries view-${v}`; })),
    countries);

  const wtop = index.world_top || [];
  applyInlineTr(wtop, getLang());
  const wsources = sourcesFromArticles(wtop);
  const world = h("section", { class: "block world", "aria-labelledby": "w-h" },
    h("div", { class: "block-head" }, h("h2", { id: "w-h" }, t("home.world")), h("a", { class: "more-link", href: "#/mundo" }, t("home.worldAll"))),
    wtop.length
      ? h("div", { class: "story-list" }, wtop.slice(0, 8).map((a) => articleRow(a, { sources: wsources, compact: true })))
      : h("p", { class: "muted" }, t("home.worldNone")));

  const conflicts = h("section", { class: "block conflicts", "aria-labelledby": "c-h" },
    h("div", { class: "block-head" }, h("h2", { id: "c-h" }, t("home.conflicts")), h("a", { class: "more-link", href: "#/conflictos" }, t("home.conflictsAll"))),
    h("div", { class: "conflict-grid" }, index.conflicts.map(localizeConflict).map((c) => {
      const real = c.sides.filter((s) => !s.neutral);
      return h("a", { class: "conflict-card", href: `#/conflicto/${c.id}` },
        h("h3", null, c.name),
        h("p", { class: "muted small" }, t("conf.regionSince", { region: c.region, since: c.since })),
        balanceBar(c.sides),
        sideLegend(c.sides),
        h("p", { class: "small" }, c.cross > 0
          ? tn(real.length > 2 ? "conf.crossMany" : "conf.crossBoth", c.cross)
          : t("conf.crossNone")));
    })));

  return h("div", { class: "page home" }, hero, h("div", { class: "home-cols" }, world, conflicts));
}
