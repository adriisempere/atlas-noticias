// Escala de orientación editorial. Debe coincidir con LEANS y LEAN_BASES de scripts/atlas/config.py
// (un test lo comprueba). Las etiquetas por medio viven en config/leans.toml y llegan en los JSON;
// los nombres que se ven en pantalla están en los diccionarios de js/lang/.

import { t } from "./i18n.js";

export const LEANS = [
  { id: "left" },
  { id: "center-left" },
  { id: "center" },
  { id: "center-right" },
  { id: "right" },
];

export const NONE = "none";
export const LEAN_IDS = LEANS.map((l) => l.id);

export const leanLabel = (id) => t(`lean.${id}`);
export const leanShort = (id) => t(`leanShort.${id}`);

/** De dónde sale cada etiqueta (el texto está en los diccionarios: base.<id> y baseHelp.<id>). */
export const BASES = {
  allsides: {},
  mbfc: {},
  editorial: {},
  estimate: {},
};
export const baseLabel = (id) => t(`base.${id}`);
export const baseHelp = (id) => t(`baseHelp.${id}`);

/** Tres grupos gruesos para comparar un mismo suceso: L (izquierda y centro-izquierda), C, R (centro-derecha y derecha). */
export const GROUPS = [{ id: "L" }, { id: "C" }, { id: "R" }];
export const groupLabel = (id) => t(`grp.${id}`);
const GROUP_OF = { left: "L", "center-left": "L", center: "C", "center-right": "R", right: "R" };
export const leanGroup = (id) => GROUP_OF[id] || null;
export const leanPos = (id) => LEAN_IDS.indexOf(id);
