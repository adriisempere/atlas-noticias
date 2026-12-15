// Conflictos armados: índice y comparación de bandos.
import { h, icon, filterBar, storyList, emptyState, balanceBar, sideLegend, sideMark, sideClass, kindBadge, leanBadge, autoTranslateLink } from "../ui.js";
import {
  filterArticles, sortArticles, groupClusters, crossSideClusters, facets, parseFilters, plural, relTime, hostOf, KINDS,
} from "../filters.js";
import { loadConflict, readStore, settings } from "../store.js";
import { setTitle, replaceQuery, backLink } from "./common.js";

export function conflictsIndex(index) {
  setTitle("Conflictos");
  return h("div", { class: "page" },
    h("header", { class: "page-head" },
      h("h1", null, "Conflictos armados"),
      h("p", { class: "lede" }, "Cada conflicto reúne titulares de los medios de cada bando y de medios internacionales. La barra muestra cuántas noticias hay de cada lado; el color y la forma identifican al bando.")),
    h("div", { class: "conflict-grid wide" }, index.conflicts.map((c) =>
      h("a", { class: "conflict-card", href: `#/conflicto/${c.id}` },
        h("h2", null, c.name),
        h("p", { class: "muted small" }, `${c.region}, desde ${c.since}`),
        h("p", null, c.summary),
        balanceBar(c.sides), sideLegend(c.sides),
        h("p", { class: "small" }, `${plural(c.count, "noticia", "noticias")}`, c.cross > 0 ? `, ${plural(c.cross, "suceso contado", "sucesos contados")} por ambos bandos` : "")))));
}

export async function conflictView(index, { id, query }) {
  const data = await loadConflict(id);
  const info = index.conflicts.find((c) => c.id === id);
  setTitle(data.name);
  const sides = data.sides;
  const sideMap = new Map(sides.map((s) => [s.id, s]));
  const state = parseFilters(query);
  let mode = query.get("vista") === "cronologia" ? "timeline" : "compare";
  let shown = 0;
  const content = h("div", { class: "conflict-content" });
  const ctxBase = { sources: data.sources, trLang: data.tr_lang };

  const filtered = () => {
    const arts = filterArticles(data.articles, data.sources, { ...state, read: readStore.ids(), hideRead: settings.get().hideRead });
    shown = arts.length;
    return sortArticles(arts, state.sort);
  };

  function crossSection(arts) {
    const list = crossSideClusters(arts, sides);
    if (!list.length) return null;
    const PAGE = 4;
    const wrap = h("section", { class: "cross", "aria-labelledby": "x-h" },
      h("h2", { id: "x-h" }, "Mismo suceso, versiones distintas"),
      h("p", { class: "muted" }, "Noticias de bandos opuestos que parecen referirse al mismo hecho. Compara cómo lo cuenta cada uno."));
    const box = h("div", { class: "cross-list" });
    let n = 0;
    const more = h("button", { class: "btn more", type: "button" });
    const draw = () => {
      for (const c of list.slice(n, n + PAGE)) {
        const cols = [...c.bySide.entries()].map(([sid, items]) => {
          const s = sideMap.get(sid);
          return h("div", { class: `cross-col ${sideClass(s.color)}` },
            h("h3", null, sideMark(s.color), s.label),
            items.slice(0, 2).map((a) => {
              const src = data.sources[a.source] || {};
              return h("p", { class: "cross-story" },
                autoTranslateLink(h("a", { href: a.url, target: "_blank", rel: "noopener noreferrer", onclick: () => readStore.mark(a.id) }, a.title), a),
                h("span", { class: "story-meta" }, h("span", { class: "src" }, src.name || hostOf(a.url)), kindBadge(src.kind), leanBadge(src), h("time", { datetime: a.published }, relTime(a.published))));
            }));
        });
        const item = h("article", { class: "cross-item" }, ...cols);
        item.style.setProperty("--n", String(cols.length));
        box.append(item);
      }
      n += PAGE;
      more.hidden = n >= list.length;
      more.textContent = `Ver más sucesos (${Math.max(0, list.length - n)})`;
    };
    more.addEventListener("click", draw);
    draw();
    wrap.append(box, more);
    return wrap;
  }

  function render() {
    const arts = filtered();
    replaceQuery(state, { vista: mode === "timeline" ? "cronologia" : "" });
    const parts = [];
    const x = crossSection(arts);
    if (x) parts.push(x);
    if (!arts.length) {
      content.replaceChildren(...parts, emptyState("Ningún titular coincide con los filtros", "Quita algún filtro o amplía el periodo."));
      return;
    }
    const visible = sides.filter((s) => !state.side.length || state.side.includes(s.id));
    if (mode === "timeline") {
      parts.push(h("section", { class: "timeline" }, h("h2", null, "Todos los titulares, por relevancia"),
        storyList(state.group ? groupClusters(arts) : arts, { ...ctxBase, sides: sideMap }, { grouped: state.group })));
    } else {
      const cols = visible.map((s) => {
        const mine = arts.filter((a) => a.side === s.id);
        return h("section", { class: `side-col ${sideClass(s.color)}`, "aria-label": s.label },
          h("header", { class: "side-head" },
            h("h2", null, sideMark(s.color), s.label),
            s.note && h("p", { class: "muted small" }, s.note),
            h("p", { class: "small" }, plural(mine.length, "noticia", "noticias"))),
          mine.length ? storyList(state.group ? groupClusters(mine) : mine, ctxBase, { grouped: state.group, pageSize: 10 })
            : emptyState("Sin titulares con estos filtros", ""));
      });
      const grid = h("div", { class: "side-cols" }, cols);
      grid.style.setProperty("--n", String(Math.max(1, visible.length)));
      parts.push(grid);
    }
    content.replaceChildren(...parts);
  }

  filtered();
  const bar = filterBar(state, { facets: facets(data.articles, data.sources), sources: data.sources, total: data.articles.length, shown: () => shown, onChange: render,
    features: { group: true } });
  render();

  const sideChips = h("div", { class: "chips sides", role: "group", "aria-label": "Mostrar bandos" },
    sides.map((s) => {
      const b = h("button", { class: `chip ${sideClass(s.color)}`, type: "button", "aria-pressed": String(state.side.includes(s.id)) }, sideMark(s.color), s.label);
      b.addEventListener("click", () => {
        const set = new Set(state.side); set.has(s.id) ? set.delete(s.id) : set.add(s.id); state.side = [...set];
        b.setAttribute("aria-pressed", String(set.has(s.id)));
        render(); bar.update();
      });
      return b;
    }));

  const modeToggle = h("div", { class: "segmented", role: "group", "aria-label": "Vista" },
    [["compare", "Comparar bandos"], ["timeline", "Cronología"]].map(([v, l]) => {
      const b = h("button", { type: "button", "aria-pressed": String(mode === v) }, l);
      b.addEventListener("click", () => { mode = v; for (const x of b.parentElement.children) x.setAttribute("aria-pressed", String(x === b)); render(); });
      return b;
    }));

  const head = h("header", { class: "page-head" },
    backLink("#/conflictos", "Conflictos"),
    h("h1", null, data.name),
    h("p", { class: "page-meta" }, h("span", null, data.region), h("span", null, `desde ${data.since}`), h("span", null, `actualizado ${relTime(data.generated)}`)),
    h("p", { class: "lede" }, data.summary),
    data.note && h("p", { class: "note" }, icon("alert"), data.note),
    info && balanceBar(info.sides),
    info && h("ul", { class: "side-legend big" }, info.sides.map((s) =>
      h("li", { class: sideClass(s.color) }, sideMark(s.color), h("span", { class: "lbl" }, s.label),
        h("span", { class: "n" }, plural(s.count, "noticia", "noticias")),
        h("span", { class: "muted small" }, `${s.sources_ok} de ${s.sources} medios con datos`)))));

  const foot = h("p", { class: "footnote" },
    "La etiqueta de cada medio (", Object.values(KINDS).slice(0, 5).join(", "), ") indica quién lo financia o controla, no si lo que publica es cierto. ",
    "Los medios estatales suelen reflejar la posición oficial de su gobierno; los independientes y los internacionales ayudan a contrastarla.");

  return h("div", { class: "page conflict" }, head,
    h("div", { class: "conflict-tools" }, sideChips, modeToggle), bar.el, content, foot);
}
