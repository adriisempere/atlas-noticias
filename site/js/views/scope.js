// Vista de un país o de «Mundo»: filtros + lista de titulares agrupados por suceso.
import { h, icon, filterBar, storyList, emptyState, kindBadge, leanBadge, leanPanorama, leanCrossSection } from "../ui.js";
import { filterArticles, sortArticles, groupClusters, facets, parseFilters, relTime } from "../filters.js";
import { loadCountry, loadWorld, loadTop, readStore, settings, withTranslations } from "../store.js";
import { t, tn, getLang, countryName, regionName, localizeConflict } from "../i18n.js";
import { setTitle, replaceQuery } from "./common.js";

export async function scopeView(index, { code, query }) {
  const isWorld = code === "MUNDO", isTop = code === "TOP";
  const data = isTop ? await loadTop() : isWorld ? await loadWorld() : await loadCountry(code);
  await withTranslations(data, isTop ? "top" : isWorld ? "world" : `countries/${code}`, getLang(), index);
  const info = isWorld || isTop ? null : index.countries.find((c) => c.code === code);
  const name = isTop ? t("nav.top") : isWorld ? t("nav.world") : countryName(code, data.name);
  setTitle(name);

  const state = parseFilters(query);
  let shown = 0;
  const ctx = { sources: data.sources };
  const box = h("div", { class: "list-box" });
  const leanBox = h("div", { class: "lean-box" });     // panorama editorial + comparación por orientación
  let crossOpen = false;

  const compute = () => {
    let arts = filterArticles(data.articles, data.sources, { ...state, read: readStore.ids(), hideRead: settings.get().hideRead });
    arts = sortArticles(arts, state.sort);
    shown = arts.length;
    return arts;
  };
  const renderList = () => {
    const arts = compute();
    replaceQuery(state);
    const pan = leanPanorama(arts, data.sources);
    const cross = leanCrossSection(arts, data.sources);
    if (cross) { cross.open = crossOpen; cross.addEventListener("toggle", () => { crossOpen = cross.open; }); }
    leanBox.replaceChildren(...[pan, cross].filter(Boolean));
    box.replaceChildren(arts.length
      ? storyList(state.group ? groupClusters(arts, isTop ? { preferLang: getLang() } : {}) : arts, ctx, { grouped: state.group })
      : emptyState(t("scope.empty"), t("scope.emptyHint")));
  };
  compute();
  const bar = filterBar(state, { facets: facets(data.articles, data.sources), sources: data.sources, total: data.articles.length, shown: () => shown, onChange: renderList });
  renderList();

  const srcList = Object.entries(data.sources).sort((a, b) => b[1].n - a[1].n);
  const related = info ? info.conflicts.map((id) => index.conflicts.find((c) => c.id === id)).filter(Boolean).map(localizeConflict) : [];
  const topStats = isTop ? {
    events: groupClusters(data.articles).length,
    outlets: srcList.length,
    countries: new Set(srcList.map(([, s]) => s.country).filter(Boolean)).size } : null;
  const head = h("header", { class: "page-head" },
    h("h1", null, name),
    isTop && h("p", { class: "lede" }, t("scope.top")),
    h("p", { class: "page-meta" },
      isTop ? tn("count.events", topStats.events) : isWorld ? t("scope.world") : regionName(data.region),
      isTop ? h("span", null, tn("count.sources", topStats.outlets)) : h("span", null, tn("count.news", data.articles.length)),
      isTop ? h("span", null, tn("count.countries", topStats.countries))
        : h("span", null, t("scope.sourcesOk", { ok: info ? info.sources_ok : srcList.length, total: info ? info.sources : srcList.length })),
      h("span", null, t("scope.updated", { when: relTime(data.generated) }))),
    isTop && h("p", { class: "muted small" }, t("scope.topHow")),
    related.length > 0 && h("p", { class: "related" }, t(related.length === 1 ? "scope.related1" : "scope.relatedN"),
      related.map((c) => h("a", { class: "pill", href: `#/conflicto/${c.id}` }, c.name))),
    h("details", { class: "src-details" },
      h("summary", null, t("scope.viewSources", { n: srcList.length }), icon("chevron")),
      h("ul", { class: "src-grid" }, srcList.map(([id, s]) =>
        h("li", { class: `st-${s.status || "ok"}` },
          h("span", { class: "dot", title: statusText(s.status) }),
          h("a", { href: s.site || "#", target: "_blank", rel: "noopener noreferrer" }, s.name),
          kindBadge(s.kind), leanBadge(s), h("span", { class: "n" }, String(s.n)))))));
  return h("div", { class: "page scope" }, head, bar.el, leanBox, box);
}

export const statusText = (s) => t(`status.${["ok", "fallback", "stale", "empty", "error"].includes(s) ? s : "ok"}`);
