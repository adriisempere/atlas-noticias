// El service worker precachea la interfaz: si falta un módulo JS/CSS en FILES, la app no arranca sin conexión.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join, relative, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const SITE = join(dirname(fileURLToPath(import.meta.url)), "..", "site");

function walk(dir) {
  return readdirSync(dir).flatMap((n) => {
    const p = join(dir, n);
    return statSync(p).isDirectory() ? walk(p) : [p];
  });
}

const sw = readFileSync(join(SITE, "sw.js"), "utf8");
const block = sw.match(/const FILES = \[([\s\S]*?)\];/);
const listed = new Set([...block[1].matchAll(/"([^"]+)"/g)].map((m) => m[1]));

test("todos los .js y .css de site/ están en la lista de precaché", () => {
  const shell = walk(SITE).map((p) => relative(SITE, p).split("\\").join("/"))
    .filter((p) => /^(js|css)\//.test(p));
  assert.ok(shell.length >= 10, "se esperaban al menos 10 archivos de interfaz");
  const missing = shell.filter((p) => !listed.has(p));
  assert.deepEqual(missing, [], `faltan en sw.js FILES: ${missing.join(", ")}`);
});

test("todo lo que lista el service worker existe", () => {
  for (const f of listed) {
    if (f === "./") continue;
    assert.doesNotThrow(() => statSync(join(SITE, f)), `sw.js lista un archivo que no existe: ${f}`);
  }
});

test("los datos (data/) no se precachean: van por red primero", () => {
  assert.ok(![...listed].some((f) => f.startsWith("data/")));
});
