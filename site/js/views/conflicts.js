// Conflictos armados: índice y comparación de bandos.
import { h, icon, filterBar, storyList, emptyState, balanceBar, sideLegend, sideMark, sideClass, kindBadge, leanBadge, autoTranslateLink } from "../ui.js";
import {
  filterArticles, sortArticles, groupClusters, crossSideClusters, facets, parseFilters, relTime, hostOf, KIND_IDS, kindLabel,
} from "../filters.js";
import { loadConflict, readStore, settings, withTranslations } from "../store.js";
import { t, tn, getLang, localizeConflict } from "../i18n.js";
import { setTitle, replaceQuery, backLink } from "./common.js";

export function conflictsIndex(index) {
  setTitle(t("nav.conflicts"));
  return h("div", { class: "page" },
    h("header", { class: "page-head" },
      h("h1", null, t("cx.h1")),
      h("p", { class: "lede" }, t("cx.lede"))),
    h("div", { class: "conflict-grid wide" }, index.conflicts.map(localizeConflict).map((c) =>
      h("a", { class: "conflict-card", href: `#/conflicto/${c.id}` },
        h("h2", null, c.name),
        h("p", { class: "muted small" }, t("conf.regionSince", { region: c.region, since: c.since })),
        h("p", null, c.summary),
        balanceBar(c.sides), sideLegend(c.sides),
        h("p", { class: "small" }, tn("count.news", c.count), c.cross > 0 ? `, ${tn("conf.crossTold", c.cross)}` : "")))));
}

export async function conflictView(index, { id, query }) {
  const raw = await loadConflict(id);
  await withTranslations(raw, `conflicts/${id}`, getLang(), index);
  const data = { ...localizeConflict(raw), articles: raw.articles, sources: raw.sources };
  const info = localizeConflict(index.conflicts.find((c) => c.id === id));
  setTitle(data.name);
  const sides = data.sides;
  const sideMap = new Map(sides.map((s) => [s.id, s]));
  const state = parseFilters(query);
  let mode = query.get("vista") === "cronologia" ? "timeline" : "compare";
  let shown = 0;
  const content = h("div", { class: "conflict-content" });
  const ctxBase = { sources: data.sources };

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
      h("h2", { id: "x-h" }, t("cv.crossH")),
      h("p", { class: "muted" }, t("cv.crossText")));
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
      more.textContent = t("ui.moreEvents", { n: Math.max(0, list.length - n) });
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
      content.replaceChildren(...parts, emptyState(t("scope.empty"), t("cv.emptyHint")));
      return;
    }
    const visible = sides.filter((s) => !state.side.length || state.side.includes(s.id));
    if (mode === "timeline") {
      parts.push(h("section", { class: "timeline" }, h("h2", null, t("cv.timelineH")),
        storyList(state.group ? groupClusters(arts) : arts, { ...ctxBase, sides: sideMap }, { grouped: state.group })));
    } else {
      const cols = visible.map((s) => {
        const mine = arts.filter((a) => a.side === s.id);
        return h("section", { class: `side-col ${sideClass(s.color)}`, "aria-label": s.label },
          h("header", { class: "side-head" },
            h("h2", null, sideMark(s.color), s.label),
            s.note && h("p", { class: "muted small" }, s.note),
            h("p", { class: "small" }, tn("count.news", mine.length))),
          mine.length ? storyList(state.group ? groupClusters(mine) : mine, ctxBase, { grouped: state.group, pageSize: 10 })
            : emptyState(t("cv.noHeadlines"), ""));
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

  const sideChips = h("div", { class: "chips sides", role: "group", "aria-label": t("cv.sidesAria") },
    sides.map((s) => {
      const b = h("button", { class: `chip ${sideClass(s.color)}`, type: "button", "aria-pressed": String(state.side.includes(s.id)) }, sideMark(s.color), s.label);
      b.addEventListener("click", () => {
        const set = new Set(state.side); set.has(s.id) ? set.delete(s.id) : set.add(s.id); state.side = [...set];
        b.setAttribute("aria-pressed", String(set.has(s.id)));
        render(); bar.update();
      });
      return b;
    }));

  const modeToggle = h("div", { class: "segmented", role: "group", "aria-label": t("cv.viewAria") },
    [["compare", t("cv.compare")], ["timeline", t("cv.timeline")]].map(([v, l]) => {
      const b = h("button", { type: "button", "aria-pressed": String(mode === v) }, l);
      b.addEventListener("click", () => { mode = v; for (const x of b.parentElement.children) x.setAttribute("aria-pressed", String(x === b)); render(); });
      return b;
    }));

  const head = h("header", { class: "page-head" },
    backLink("#/conflictos", "Conflictos"),
    h("h1", null, data.name),
    h("p", { class: "page-meta" }, h("span", null, data.region), h("span", null, t("cv.since", { since: data.since })), h("span", null, t("scope.updated", { when: relTime(data.generated) }))),
    h("p", { class: "lede" }, data.summary),
    data.note && h("p", { class: "note" }, icon("alert"), data.note),
    info && balanceBar(info.sides),
    info && h("ul", { class: "side-legend big" }, info.sides.map((s) =>
      h("li", { class: sideClass(s.color) }, sideMark(s.color), h("span", { class: "lbl" }, s.label),
        h("span", { class: "n" }, tn("count.news", s.count)),
        h("span", { class: "muted small" }, t("scope.sourcesOk", { ok: s.sources_ok, total: s.sources }))))));

  const foot = h("p", { class: "footnote" }, t("cv.foot", { kinds: KIND_IDS.slice(0, 5).map(kindLabel).join(", ") }));

  return h("div", { class: "page conflict" }, head,
    h("div", { class: "conflict-tools" }, sideChips, modeToggle), bar.el, content, foot);
}
