import test from "node:test";
import assert from "node:assert/strict";
import {
  filterArticles, facets, parseFilters, serializeFilters, activeFilterCount, crossLeanClusters, leanBalance,
} from "../site/js/filters.js";
import { LEANS, LEAN_IDS, NONE, leanGroup, leanPos } from "../site/js/lean.js";

const NOW = Date.parse("2026-12-02T12:00:00Z");
const ago = (h) => new Date(NOW - h * 3600e3).toISOString();
const sources = {
  izq: { name: "Diario Izq", kind: "private", lean: "left", lean_basis: "editorial" },
  cizq: { name: "Diario C-Izq", kind: "private", lean: "center-left", lean_basis: "estimate" },
  cen: { name: "Diario Centro", kind: "private", lean: "center", lean_basis: "allsides" },
  cder: { name: "Diario C-Der", kind: "private", lean: "center-right", lean_basis: "editorial" },
  der: { name: "Diario Der", kind: "private", lean: "right", lean_basis: "allsides" },
  rtv: { name: "Radio Pública", kind: "public" },                      // sin clasificar
};
const art = (id, source, o = {}) => ({ id, title: `t${id}`, source, published: ago(1), category: "politica", lang: "es", score: 50, ...o });
const arts = [
  art("1", "izq", { cluster: "k1", score: 90 }), art("2", "der", { cluster: "k1", score: 80 }), art("3", "cen", { cluster: "k1", score: 70 }),
  art("4", "cizq", { cluster: "k2", score: 60 }), art("5", "cizq", { cluster: "k2", score: 55 }),          // solo un lado
  art("6", "cder", { cluster: "k3", score: 95 }), art("7", "cizq", { cluster: "k3", score: 40 }),
  art("8", "rtv", { cluster: "k4", score: 99 }), art("9", "der", { cluster: "k4", score: 20 }),            // sin clasificar + derecha
  art("10", "rtv"),
];

test("la escala va de izquierda a derecha y cada paso pertenece a un grupo", () => {
  assert.deepEqual(LEAN_IDS, ["left", "center-left", "center", "center-right", "right"]);
  assert.equal(LEANS.length, 5);
  assert.deepEqual(LEAN_IDS.map(leanGroup), ["L", "L", "C", "R", "R"]);
  assert.equal(leanGroup("nada"), null);
  assert.equal(leanGroup(undefined), null);
  assert.equal(leanPos("center"), 2);
});

test("filtra por orientación, incluida «sin clasificar»", () => {
  const ids = (f) => filterArticles(arts, sources, f, NOW).map((a) => a.id);
  assert.deepEqual(ids({ lean: ["left"] }), ["1"]);
  assert.deepEqual(ids({ lean: ["left", "center-left"] }), ["1", "4", "5", "7"]);
  assert.deepEqual(ids({ lean: ["right"] }), ["2", "9"]);
  assert.deepEqual(ids({ lean: [NONE] }), ["8", "10"]);
  assert.deepEqual(ids({ lean: new Set(["center"]) }), ["3"]);
  assert.equal(ids({}).length, arts.length);
});

test("los recuentos de orientación salen en orden de escala y «sin clasificar» al final", () => {
  const f = facets(arts, sources);
  assert.deepEqual(f.lean.map((x) => x.id), ["left", "center-left", "center", "center-right", "right", "none"]);
  assert.deepEqual(f.lean.map((x) => x.count), [1, 3, 1, 1, 2, 2]);
  assert.deepEqual(facets([arts[0]], sources).lean.map((x) => x.id), ["left"]);
  assert.deepEqual(facets([], sources).lean, []);
});

test("un suceso se compara solo si lo cubren medios de izquierda y de derecha", () => {
  const list = crossLeanClusters(arts, sources);
  assert.deepEqual(list.map((c) => c.id), ["k3", "k1"]);                // k3 (95) antes que k1 (90); k2 y k4 no valen
  const k1 = list.find((c) => c.id === "k1");
  assert.deepEqual(k1.byGroup.L.map((a) => a.id), ["1"]);
  assert.deepEqual(k1.byGroup.C.map((a) => a.id), ["3"]);
  assert.deepEqual(k1.byGroup.R.map((a) => a.id), ["2"]);
  const k3 = list.find((c) => c.id === "k3");
  assert.deepEqual(k3.byGroup.C, []);                                    // el centro es opcional
  assert.equal(k3.top, 95);
});

test("sin etiquetas no hay comparación y el reparto cuenta lo no clasificado aparte", () => {
  assert.deepEqual(crossLeanClusters(arts, {}), []);
  assert.deepEqual(crossLeanClusters([art("1", "izq")], sources), []);
  const b = leanBalance(arts, sources);
  assert.equal(b.total, 10);
  assert.equal(b.labelled, 8);
  assert.deepEqual(b.counts, { left: 1, right: 2, center: 1, "center-left": 3, "center-right": 1, none: 2 });
});

test("la orientación viaja en la URL y cuenta como filtro activo", () => {
  const f = parseFilters("lean=left,center-left&q=algo");
  assert.deepEqual(f.lean, ["left", "center-left"]);
  assert.equal(activeFilterCount(f), 3);
  const back = parseFilters(serializeFilters(f));
  assert.deepEqual(back.lean, f.lean);
  assert.equal(serializeFilters({ ...f, lean: [] }).includes("lean"), false);
  assert.deepEqual(parseFilters("").lean, []);
});
