// Guardados, fuentes y búsqueda global.
import { h, icon, filterBar, storyList, emptyState, kindBadge, leanBadge, toast, copyText, skeleton } from "../ui.js";
import { LEANS, BASES, leanLabel, baseLabel, baseHelp } from "../lean.js";
import {
  filterArticles, sortArticles, groupClusters, facets, parseFilters, relTime, fold, KIND_IDS, kindHelp, hostOf, langName,
} from "../filters.js";
import { saved, readStore, settings, loadSources, loadAllCountries, loadWorld, loadConflict, withTranslations } from "../store.js";
import { t, tn, getLang, countryName } from "../i18n.js";
import { setTitle, replaceQuery } from "./common.js";
import { statusText } from "./scope.js";

// ───────── Guardados ─────────
export function savedView() {
  setTitle(t("nav.saved"));
  const items = saved.all();
  const sources = {};
  const arts = items.map((s) => { sources[s.source] = { name: s.sname, kind: s.skind, lean: s.slean || undefined, lean_basis: s.slean_basis || undefined }; return { ...s, score: 0 }; });
  const head = h("header", { class: "page-head" },
    h("h1", null, t("sv.h1")),
    h("p", { class: "lede" }, t("sv.lede")));
  if (!arts.length) {
    return h("div", { class: "page" }, head, emptyState(t("sv.emptyH"), t("sv.emptyP"), h("a", { class: "btn", href: "#/" }, t("err.home"))));
  }
  const box = h("div");
  const draw = () => box.replaceChildren(storyList(arts, { sources }, { grouped: false, pageSize: 40 }));
  draw();
  const tools = h("div", { class: "f-row multi" },
    h("p", { class: "result-count" }, tn("count.savedNews", arts.length)), h("span", { class: "grow" }),
    h("button", { class: "btn ghost", type: "button", onclick: async () => { await copyText(arts.map((a) => `${a.title}\n${a.url}`).join("\n\n")); toast(t("sv.copied")); } }, icon("link"), t("sv.copyAll")),
    h("button", { class: "btn ghost", type: "button", onclick: () => { if (confirm(t("sv.confirm"))) { saved.clear(); location.reload(); } } }, icon("close"), t("sv.removeAll")));
  return h("div", { class: "page" }, head, tools, box);
}

// ───────── Fuentes y método ─────────
const STATUS_ORDER = ["error", "empty", "stale", "fallback", "ok"];
export async function sourcesView(index) {
  const data = await loadSources();
  setTitle(t("src.h1"));
  const sum = data.summary || {};
  let status = "";
  let q = "";
  const listBox = h("div", { class: "src-table", role: "list" });
  const draw = () => {
    const rows = data.sources.filter((s) => (!status || s.status === status) && (!q || fold(`${s.name} ${s.id} ${s.country}`).includes(fold(q))))
      .sort((a, b) => STATUS_ORDER.indexOf(a.status) - STATUS_ORDER.indexOf(b.status) || a.name.localeCompare(b.name, getLang()));
    listBox.replaceChildren(...(rows.length ? rows.map((s) => h("div", { class: `src-row st-${s.status}`, role: "listitem" },
      h("span", { class: "dot", title: statusText(s.status) }),
      h("div", { class: "src-main" },
        h("a", { class: "src", href: s.site, target: "_blank", rel: "noopener noreferrer" }, s.name),
        h("span", { class: "muted small" }, `${/^[A-Za-z]{2}$/.test(s.country || "") ? countryName(s.country, s.country) : s.country}, ${langName(s.lang)}, ${statusText(s.status)}`)),
      h("span", { class: "badges" }, kindBadge(s.kind), leanBadge(s)),
      h("div", { class: "src-used" }, s.used_in.slice(0, 6).map((c) => h("a", { class: "pill", href: c === "WORLD" ? "#/mundo" : (c.length === 2 ? `#/pais/${c}` : `#/conflicto/${c}`) }, c === "WORLD" ? t("nav.world") : c))),
      s.status !== "ok" && s.feeds?.[0]?.error && h("p", { class: "src-err muted small" }, `${s.feeds[0].error} (${hostOf(s.feeds[0].url)})`)))   : [emptyState(t("src.none"), "")]));
  };
  const chips = h("div", { class: "chips", role: "group", "aria-label": t("src.state") },
    [["", t("src.all", { n: data.sources.length })], ...STATUS_ORDER.filter((k) => sum[k]).map((k) => [k, `${statusText(k).split(" (")[0]} (${sum[k]})`])].map(([k, l]) => {
      const b = h("button", { class: "chip", type: "button", "aria-pressed": String(status === k) }, l);
      b.addEventListener("click", () => { status = k; for (const x of b.parentElement.children) x.setAttribute("aria-pressed", String(x === b)); draw(); });
      return b;
    }));
  const input = h("input", { type: "search", class: "search", placeholder: t("src.search"), "aria-label": t("src.search"), oninput: (e) => { q = e.target.value.trim(); draw(); } });
  draw();

  const method = h("section", { class: "prose", "aria-labelledby": "m-h" },
    h("h2", { id: "m-h" }, t("met.how.h")),
    h("p", null, t("met.how.p")),
    h("h3", null, t("met.rel.h")),
    h("p", null, t("met.rel.p")),
    h("h3", null, t("met.conf.h")),
    h("p", null, t("met.conf.p")),
    h("h3", null, t("met.kinds.h")),
    h("dl", { class: "kinds" }, KIND_IDS.filter((k) => k !== "unknown").flatMap((k) => [h("dt", null, kindBadge(k)), h("dd", null, kindHelp(k))])),
    h("p", null, t("met.kinds.p")),
    h("h3", null, t("met.lean.h")),
    h("p", null, t("met.lean.p1")),
    h("p", null, t("met.lean.p2")),
    h("dl", { class: "kinds" }, Object.keys(BASES).flatMap((k) => [h("dt", null, h("span", { class: "kind" }, baseLabel(k))), h("dd", null, baseHelp(k))])),
    h("p", null, t("met.lean.scale", { steps: LEANS.map((l) => leanLabel(l.id).toLowerCase()).join(", ") })),
    h("h3", null, t("met.tr.h")),
    h("p", null, t("met.tr.p")),
    h("ul", null, ["met.tr.li1", "met.tr.li2", "met.tr.li3", "met.tr.li4"].map((k) => h("li", null, t(k)))),
    h("h3", null, t("met.lim.h")),
    h("ul", null, ["met.lim.li1", "met.lim.li2", "met.lim.li3", "met.lim.li4"].map((k) => h("li", null, t(k)))));

  const head = h("header", { class: "page-head" },
    h("h1", null, t("src.h1")),
    h("p", { class: "lede" }, t("src.lede", { sources: tn("count.sources", index.stats.sources), when: relTime(data.generated) })));
  return h("div", { class: "page sources" }, head, h("div", { class: "f-row multi" }, h("label", { class: "search-wrap" }, icon("search"), input), chips), listBox, method);
}

// ───────── Búsqueda global ─────────
let searchCache = null;
export async function searchView(index, { query }) {
  setTitle(t("app.search"));
  const state = parseFilters(query);
  const holder = h("div");
  const head = h("header", { class: "page-head" }, h("h1", null, t("sr.h1")),
    h("p", { class: "lede" }, t("sr.lede")));
  const wrap = h("div", { class: "page" }, head, holder);

  const build = (all, sources) => {
    let shown = 0;
    const box = h("div");
    const compute = () => { const a = sortArticles(filterArticles(all, sources, { ...state, read: readStore.ids(), hideRead: settings.get().hideRead }), state.sort); shown = a.length; return a; };
    const draw = () => {
      const arts = compute(); replaceQuery(state);
      box.replaceChildren(!state.q && !arts.length ? "" : arts.length ? storyList(state.group ? groupClusters(arts) : arts, { sources }, { grouped: state.group })
        : emptyState(t("sr.none"), t("sr.noneHint")));
    };
    compute();
    const bar = filterBar(state, { facets: facets(all, sources), sources, total: all.length, shown: () => shown, onChange: draw, features: { searchPlaceholder: t("sr.placeholder") } });
    draw();
    holder.replaceChildren(bar.el, box);
    bar.el.querySelector("input.search")?.focus({ preventScroll: true });
  };

  if (searchCache && searchCache.lang === getLang()) { build(searchCache.all, searchCache.sources); return wrap; }
  const prog = h("progress", { max: "100", value: "0", "aria-label": t("sr.loadingAria") });
  const label = h("p", { class: "muted" }, t("sr.loading"));
  holder.append(label, prog);
  (async () => {
    const codes = index.countries.map((c) => c.code);
    const total = codes.length + index.conflicts.length + 1;
    let done = 0;
    const tick = () => { prog.value = Math.round((++done / total) * 100); };
    const lang = getLang();
    const withTr = (scope) => (d) => (d ? withTranslations(d, scope, lang, index) : d);
    const [countries, world, confs] = await Promise.all([
      loadAllCountries(codes, tick).then((list) => Promise.all(list.map((d) => withTr(`countries/${d.code}`)(d)))),
      loadWorld().then((w) => { tick(); return w; }).then(withTr("world")).catch(() => null),
      Promise.all(index.conflicts.map((c) => loadConflict(c.id).then((d) => { tick(); return d; }).then(withTr(`conflicts/${c.id}`)).catch(() => null))),
    ]);
    const byId = new Map(); const sources = {};
    for (const d of [...countries, world, ...confs].filter(Boolean)) {
      Object.assign(sources, d.sources);
      for (const a of d.articles) { const prev = byId.get(a.id); if (!prev || (a.side && !prev.side) || a.score > prev.score) byId.set(a.id, a); }
    }
    searchCache = { all: [...byId.values()], sources, lang };
    build(searchCache.all, searchCache.sources);
  })().catch(() => holder.replaceChildren(emptyState(t("sr.failH"), t("sr.failP"))));
  return wrap;
}
