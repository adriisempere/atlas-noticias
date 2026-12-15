import test from "node:test";
import assert from "node:assert/strict";
import {
  fold, filterArticles, sortArticles, groupClusters, crossSideClusters, facets, parseFilters, serializeFilters,
  relTime, activeFilterCount, DEFAULT_FILTERS, hostOf,
} from "../site/js/filters.js";

const NOW = Date.parse("2026-12-02T12:00:00Z");
const ago = (h) => new Date(NOW - h * 3600e3).toISOString();
const sources = {
  a: { name: "Diario Ñandú", kind: "private" },
  b: { name: "Radio Pública", kind: "public" },
  c: { name: "Agencia Estatal", kind: "state" },
};
const arts = [
  { id: "1", title: "Tormenta en el sur", summary: "Inundaciones", source: "a", published: ago(1), category: "sociedad", lang: "es", score: 90, cluster: "k1", image: "https://x/y.jpg" },
  { id: "2", title: "Fuerte tormenta inunda el sur", source: "b", published: ago(3), category: "sociedad", lang: "es", score: 80, cluster: "k1" },
  { id: "3", title: "El BCE mantiene los tipos", source: "c", published: ago(30), category: "economia", lang: "es", score: 60 },
  { id: "4", title: "Football final tonight", source: "a", published: ago(100), category: "deportes", lang: "en", score: 40 },
];

test("fold quita tildes y mayúsculas", () => {
  assert.equal(fold("ÁRBOL Ñandú Çà"), "arbol nandu ca");
});

test("filtra por texto sin acentos, también por nombre del medio", () => {
  assert.deepEqual(filterArticles(arts, sources, { q: "bce tipos" }, NOW).map((a) => a.id), ["3"]);
  assert.deepEqual(filterArticles(arts, sources, { q: "nandu" }, NOW).map((a) => a.id), ["1", "4"]);
  assert.deepEqual(filterArticles(arts, sources, { q: "inundaciones sur" }, NOW).map((a) => a.id), ["1"]);
});

test("filtra por categoría, medio, tipo, idioma, ventana e imagen", () => {
  const ids = (f) => filterArticles(arts, sources, f, NOW).map((a) => a.id);
  assert.deepEqual(ids({ cat: ["economia"] }), ["3"]);
  assert.deepEqual(ids({ src: new Set(["b"]) }), ["2"]);
  assert.deepEqual(ids({ kind: ["state", "public"] }), ["2", "3"]);
  assert.deepEqual(ids({ lang: ["en"] }), ["4"]);
  assert.deepEqual(ids({ hours: 24 }), ["1", "2"]);
  assert.deepEqual(ids({ img: true }), ["1"]);
  assert.deepEqual(ids({ cat: ["sociedad"], hours: 2 }), ["1"]);
});

test("oculta leídas solo si se pide", () => {
  const read = new Set(["1"]);
  assert.equal(filterArticles(arts, sources, { read }, NOW).length, 4);
  assert.equal(filterArticles(arts, sources, { read, hideRead: true }, NOW).length, 3);
});

test("ordena por relevancia o por fecha sin mutar la entrada", () => {
  const shuffled = [arts[3], arts[0], arts[2], arts[1]];
  assert.deepEqual(sortArticles(shuffled, "relevance").map((a) => a.id), ["1", "2", "3", "4"]);
  assert.deepEqual(sortArticles(shuffled, "recent").map((a) => a.id), ["1", "2", "3", "4"]);
  assert.equal(shuffled[0].id, "4");
});

test("agrupa sucesos y cuenta medios distintos", () => {
  const g = groupClusters(arts);
  assert.equal(g.length, 3);
  assert.equal(g[0].sources, 2);
  assert.equal(g[0].lead.id, "1");
  assert.equal(g[1].sources, 1);
  const solo = groupClusters(filterArticles(arts, sources, { src: ["b"] }, NOW));
  assert.equal(solo[0].sources, 1);              // al filtrar, el grupo se reduce a un medio
});

test("al agrupar, el titular principal puede preferir el idioma de la persona", () => {
  const list = [
    { id: "1", cluster: "k", score: 100, source: "a", lang: "en" },
    { id: "2", cluster: "k", score: 70, source: "b", lang: "es" },
    { id: "3", cluster: "j", score: 90, source: "c", lang: "en" },
    { id: "4", cluster: "j", score: 20, source: "d", lang: "es" },
  ];
  const [k, j] = groupClusters(list, { preferLang: "es" });
  assert.equal(k.lead.id, "2");                   // casi igual de arriba y en su idioma: encabeza ese
  assert.equal(j.lead.id, "3");                   // el de su idioma está muy por debajo: se mantiene el principal
  assert.equal(groupClusters(list)[0].lead.id, "1");
  assert.deepEqual(k.members.map((m) => m.id), ["1", "2"]);
});

test("sucesos con versiones de dos bandos", () => {
  const sides = [{ id: "ua" }, { id: "ru" }, { id: "intl", neutral: true }];
  const list = [
    { id: "1", cluster: "k", side: "ua", score: 50, source: "a" },
    { id: "2", cluster: "k", side: "ru", score: 70, source: "b" },
    { id: "3", cluster: "k", side: "intl", score: 90, source: "c" },
    { id: "4", cluster: "z", side: "ua", score: 99, source: "a" },
    { id: "5", cluster: "z", side: "intl", score: 99, source: "c" },
    { id: "6", side: "ua", score: 10, source: "a" },
  ];
  const cross = crossSideClusters(list, sides);
  assert.equal(cross.length, 1);
  assert.deepEqual([...cross[0].bySide.keys()].sort(), ["ru", "ua"]);
  assert.equal(cross[0].bySide.has("intl"), false);
});

test("facetas con recuento", () => {
  const f = facets(arts, sources);
  assert.deepEqual(f.cat[0], { id: "sociedad", count: 2 });
  assert.deepEqual(f.kind.map((x) => x.id).sort(), ["private", "public", "state"]);
});

test("filtros <-> URL ida y vuelta, y valores no válidos se ignoran", () => {
  const f = { ...DEFAULT_FILTERS, q: "gaza", cat: ["politica", "economia"], hours: 24, sort: "recent", group: false, img: true };
  const s = serializeFilters(f);
  const back = parseFilters(s);
  assert.deepEqual(back, f);
  assert.equal(serializeFilters(DEFAULT_FILTERS), "");
  assert.equal(parseFilters("h=999&sort=x").hours, 0);
  assert.equal(parseFilters("h=999&sort=x").sort, "relevance");
  assert.equal(activeFilterCount(f), 5);
});

test("tiempo relativo en español", () => {
  assert.equal(relTime(ago(0), NOW), "ahora");
  assert.equal(relTime(new Date(NOW - 5 * 60e3).toISOString(), NOW), "hace 5 min");
  assert.equal(relTime(ago(3), NOW), "hace 3 h");
  assert.equal(relTime(ago(30), NOW), "ayer");
  assert.equal(relTime(ago(24 * 4), NOW), "hace 4 días");
  assert.equal(relTime("basura", NOW), "");
});

test("hostOf", () => {
  assert.equal(hostOf("https://www.example.com/a?b=1"), "example.com");
  assert.equal(hostOf("no es url"), "");
});
