// Los seis diccionarios deben tener las mismas claves, los mismos marcadores {…} y ningún texto vacío.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const SITE = join(dirname(fileURLToPath(import.meta.url)), "..", "site");
const I = await import(join(SITE, "js", "i18n.js"));
const IDS = I.LANG_IDS;
const D = {};
for (const id of IDS) D[id] = (await import(join(SITE, "js", "lang", `${id}.js`))).default;

const flat = (v) => (typeof v === "string" ? [v] : Object.values(v));
const marks = (v) => flat(v).flatMap((s) => [...s.matchAll(/\{(\w+)\}/g)].map((m) => m[1])).sort().join(",");
// Los textos de conflicto y los nombres de país solo existen fuera del español (los datos ya están en español).
const optional = (k) => /^(cf|country)\./.test(k);

test("hay seis idiomas y cada uno tiene diccionario", () => {
  assert.deepEqual(IDS, ["es", "en", "fr", "de", "pt", "it"]);
  for (const id of IDS) assert.ok(Object.keys(D[id]).length > 200, `${id} parece incompleto`);
});

for (const id of IDS.filter((x) => x !== "es")) {
  test(`${id}: mismas claves que es (salvo cf.* y country.*)`, () => {
    const base = Object.keys(D.es).filter((k) => !optional(k));
    const mine = Object.keys(D[id]).filter((k) => !optional(k));
    assert.deepEqual(base.filter((k) => !(k in D[id])), [], `faltan en ${id}`);
    assert.deepEqual(mine.filter((k) => !(k in D.es)), [], `sobran en ${id}`);
  });

  test(`${id}: mismos marcadores {…} y mismo tipo (texto o plural) en cada clave`, () => {
    for (const k of Object.keys(D.es)) {
      if (!(k in D[id])) continue;
      assert.equal(typeof D[id][k], typeof D.es[k], `${id}.${k}: tipo distinto`);
      assert.equal(marks(D[id][k]), marks(D.es[k]), `${id}.${k}: marcadores distintos`);
      if (typeof D.es[k] === "object") assert.deepEqual(Object.keys(D[id][k]).sort(), ["one", "other"], `${id}.${k}: plural incompleto`);
    }
  });

  test(`${id}: sin textos vacíos`, () => {
    for (const [k, v] of Object.entries(D[id])) for (const s of flat(v)) assert.ok(s.trim().length > 0, `${id}.${k} vacío`);
  });
}

test("los textos de conflicto son los mismos en todos los idiomas distintos del español", () => {
  const ref = Object.keys(D.en).filter((k) => k.startsWith("cf.") || k.startsWith("country.")).sort();
  assert.ok(ref.length >= 60, "faltan textos de conflictos");
  for (const id of ["fr", "de", "pt", "it"]) {
    assert.deepEqual(Object.keys(D[id]).filter((k) => k.startsWith("cf.") || k.startsWith("country.")).sort(), ref, id);
  }
});

test("cada conflicto de config/conflicts.toml tiene nombre, resumen y textos de sus bandos traducidos", () => {
  const toml = readFileSync(join(SITE, "..", "config", "conflicts.toml"), "utf8");
  const ids = [...toml.matchAll(/^\[conflicts\.([\w-]+)\]/gm)].map((m) => m[1]);
  assert.ok(ids.length >= 7);
  for (const id of ids) {
    const block = toml.split(new RegExp(`^\\[conflicts\\.${id}\\]`, "m"))[1].split(/^\[conflicts\./m)[0];
    const sideIds = [...block.matchAll(/\{\s*id\s*=\s*"(\w+)"/g)].map((m) => m[1]);
    for (const l of ["en", "fr", "de", "pt", "it"]) {
      for (const k of [`cf.${id}.name`, `cf.${id}.summary`, ...sideIds.flatMap((s) => [`cf.${id}.${s}.label`, `cf.${id}.${s}.note`])]) {
        assert.ok(typeof D[l][k] === "string" && D[l][k], `falta ${l}:${k}`);
      }
      if (/^note\s*=/m.test(block)) assert.ok(D[l][`cf.${id}.note`], `falta ${l}:cf.${id}.note`);
    }
  }
});

test("t() devuelve la clave solo cuando no existe, y los marcadores se sustituyen", async () => {
  await I.setLang("en");
  assert.equal(I.t("no.existe"), "no.existe");
  assert.equal(I.t("time.min", { n: 5 }), "5 min ago");
  assert.equal(I.tn("count.news", 1), "1 story");
  assert.equal(I.tn("count.news", 2), "2 stories");
  await I.setLang("es");
  assert.equal(I.tn("count.news", 1), "1 noticia");
  assert.equal(I.tn("count.news", 15000), "15.000 noticias");
});

test("todos los idiomas pueden activarse y traducen la interfaz", async () => {
  for (const id of IDS) {
    assert.equal(await I.setLang(id), id);
    assert.notEqual(I.t("nav.home"), "nav.home");
    assert.equal(I.getLang(), id);
  }
  await I.setLang("es");
});

test("detectLang: elegido > navegador > inglés", () => {
  assert.equal(I.detectLang("de", ["fr-FR"]), "de");
  assert.equal(I.detectLang("", ["pt-BR", "en"]), "pt");
  assert.equal(I.detectLang("", ["ja-JP", "it-IT"]), "it");
  assert.equal(I.detectLang("", ["ja-JP", "ko"]), "en");
  assert.equal(I.detectLang("xx", ["es-MX"]), "es");
});

test("localizeConflict traduce nombre, resumen y bandos; sin clave conserva el texto original", async () => {
  const c = { id: "sudan", name: "Sudán", summary: "x", region: "África", note: "n", sides: [{ id: "saf", label: "A", note: "B" }, { id: "zzz", label: "Z" }] };
  await I.setLang("en");
  const e = I.localizeConflict(c);
  assert.equal(e.name, "Sudan");
  assert.equal(e.region, "Africa");
  assert.equal(e.sides[0].label, "Army and authorities (SAF)");
  assert.equal(e.sides[1].label, "Z");
  await I.setLang("es");
  assert.equal(I.localizeConflict(c).name, "Sudán");
});

test("countryName: español usa el dato; otros idiomas usan Intl y los casos delicados el diccionario", async () => {
  await I.setLang("es");
  assert.equal(I.countryName("DE", "Alemania"), "Alemania");
  await I.setLang("en");
  assert.equal(I.countryName("DE", "Alemania"), "Germany");
  assert.equal(I.countryName("PS", "Palestina"), "Palestine");
  assert.equal(I.countryName("CD", "RD del Congo"), "DR Congo");
  await I.setLang("de");
  assert.equal(I.countryName("ES", "España"), "Spanien");
  await I.setLang("es");
});
