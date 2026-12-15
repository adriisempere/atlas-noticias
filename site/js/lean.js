// Escala de orientación editorial. Debe coincidir con LEANS y LEAN_BASES de scripts/atlas/config.py
// (un test lo comprueba). Las etiquetas por medio viven en config/leans.toml y llegan en los JSON.

export const LEANS = [
  { id: "left", label: "Izquierda", short: "Izq." },
  { id: "center-left", label: "Centro-izquierda", short: "C-izq." },
  { id: "center", label: "Centro", short: "Centro" },
  { id: "center-right", label: "Centro-derecha", short: "C-der." },
  { id: "right", label: "Derecha", short: "Der." },
];

export const NONE = "none";
export const LEAN_IDS = LEANS.map((l) => l.id);
export const LEAN_LABEL = { ...Object.fromEntries(LEANS.map((l) => [l.id, l.label])), [NONE]: "Sin clasificar" };

/** De dónde sale cada etiqueta. */
export const BASES = {
  allsides: { label: "AllSides", help: "Coincide con la valoración publicada por AllSides (panel de revisores de las tres sensibilidades)." },
  mbfc: { label: "Media Bias/Fact Check", help: "Coincide con la valoración publicada por Media Bias/Fact Check." },
  editorial: { label: "Línea editorial", help: "Línea editorial descrita en estudios de prensa o fuentes enciclopédicas." },
  estimate: { label: "Estimación", help: "Estimación propia a partir de la línea editorial conocida. Es la de menor confianza." },
};

/** Tres grupos gruesos para comparar un mismo suceso: L (izquierda y centro-izquierda), C, R (centro-derecha y derecha). */
export const GROUPS = [
  { id: "L", label: "Izquierda y centro-izquierda" },
  { id: "C", label: "Centro" },
  { id: "R", label: "Centro-derecha y derecha" },
];
const GROUP_OF = { left: "L", "center-left": "L", center: "C", "center-right": "R", right: "R" };
export const leanGroup = (id) => GROUP_OF[id] || null;
export const leanPos = (id) => LEAN_IDS.indexOf(id);
