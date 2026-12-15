// Vista de un país o de «Mundo»: filtros + lista de titulares agrupados por suceso.
import { h, icon, filterBar, storyList, emptyState, kindBadge, leanBadge, leanPanorama, leanCrossSection } from "../ui.js";
import { filterArticles, sortArticles, groupClusters, facets, parseFilters, plural, relTime } from "../filters.js";
import { loadCountry, loadWorld, readStore, settings } from "../store.js";
import { setTitle, replaceQuery } from "./common.js";

export async function scopeView(index, { code, query }) {
  const isWorld = code === "MUNDO";
  const data = isWorld ? await loadWorld() : await loadCountry(code);
  const info = isWorld ? null : index.countries.find((c) => c.code === code);
  setTitle(data.name);

  const state = parseFilters(query);
  let shown = 0;
  const ctx = { sources: data.sources, trLang: data.tr_lang };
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
      ? storyList(state.group ? groupClusters(arts) : arts, ctx, { grouped: state.group })
      : emptyState("Ningún titular coincide con los filtros", "Quita algún filtro o amplía el periodo para ver más noticias."));
  };
  compute();
  const bar = filterBar(state, { facets: facets(data.articles, data.sources), sources: data.sources, total: data.articles.length, shown: () => shown, onChange: renderList });
  renderList();

  const srcList = Object.entries(data.sources).sort((a, b) => b[1].n - a[1].n);
  const related = info ? info.conflicts.map((id) => index.conflicts.find((c) => c.id === id)).filter(Boolean) : [];
  const head = h("header", { class: "page-head" },
    h("h1", null, data.name),
    h("p", { class: "page-meta" },
      isWorld ? "Medios internacionales y agencias" : data.region,
      h("span", null, plural(data.articles.length, "noticia", "noticias")),
      h("span", null, `${info ? info.sources_ok : srcList.length} de ${info ? info.sources : srcList.length} medios con datos`),
      h("span", null, `actualizado ${relTime(data.generated)}`)),
    related.length > 0 && h("p", { class: "related" }, related.length === 1 ? "Conflicto relacionado: " : "Conflictos relacionados: ",
      related.map((c) => h("a", { class: "pill", href: `#/conflicto/${c.id}` }, c.name))),
    h("details", { class: "src-details" },
      h("summary", null, `Ver los ${srcList.length} medios de esta vista`, icon("chevron")),
      h("ul", { class: "src-grid" }, srcList.map(([id, s]) =>
        h("li", { class: `st-${s.status || "ok"}` },
          h("span", { class: "dot", title: statusText(s.status) }),
          h("a", { href: s.site || "#", target: "_blank", rel: "noopener noreferrer" }, s.name),
          kindBadge(s.kind), leanBadge(s), h("span", { class: "n" }, String(s.n)))))));
  return h("div", { class: "page scope" }, head, bar.el, leanBox, box);
}

export const statusText = (s) => ({ ok: "Funciona", fallback: "Vía Google News (el feed directo falla)", stale: "Datos guardados (el feed falla ahora)", empty: "Sin elementos", error: "Sin datos" }[s] || "Funciona");
