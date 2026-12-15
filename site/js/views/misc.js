// Guardados, fuentes y búsqueda global.
import { h, icon, filterBar, storyList, emptyState, kindBadge, leanBadge, toast, copyText, skeleton } from "../ui.js";
import { LEANS, BASES } from "../lean.js";
import {
  filterArticles, sortArticles, groupClusters, facets, parseFilters, plural, relTime, fold, KINDS, KIND_HELP, hostOf,
} from "../filters.js";
import { saved, readStore, settings, loadSources, loadAllCountries, loadWorld, loadConflict } from "../store.js";
import { setTitle, replaceQuery } from "./common.js";
import { statusText } from "./scope.js";

// ───────── Guardados ─────────
export function savedView() {
  setTitle("Guardados");
  const items = saved.all();
  const sources = {};
  const arts = items.map((s) => { sources[s.source] = { name: s.sname, kind: s.skind, lean: s.slean || undefined, lean_basis: s.slean_basis || undefined }; return { ...s, score: 0 }; });
  const head = h("header", { class: "page-head" },
    h("h1", null, "Guardados"),
    h("p", { class: "lede" }, "Se guardan solo en este navegador. Si borras los datos del sitio, desaparecen."));
  if (!arts.length) {
    return h("div", { class: "page" }, head, emptyState("Aún no has guardado ninguna noticia", "Pulsa el icono del marcador en cualquier titular para guardarlo aquí.", h("a", { class: "btn", href: "#/" }, "Ir a la portada")));
  }
  const box = h("div");
  const draw = () => box.replaceChildren(storyList(arts, { sources }, { grouped: false, pageSize: 40 }));
  draw();
  const tools = h("div", { class: "f-row multi" },
    h("p", { class: "result-count" }, plural(arts.length, "noticia guardada", "noticias guardadas")), h("span", { class: "grow" }),
    h("button", { class: "btn ghost", type: "button", onclick: async () => { await copyText(arts.map((a) => `${a.title}\n${a.url}`).join("\n\n")); toast("Titulares y enlaces copiados"); } }, icon("link"), "Copiar todo"),
    h("button", { class: "btn ghost", type: "button", onclick: () => { if (confirm("¿Quitar todas las noticias guardadas?")) { saved.clear(); location.reload(); } } }, icon("close"), "Quitar todo"));
  return h("div", { class: "page" }, head, tools, box);
}

// ───────── Fuentes y método ─────────
const STATUS_ORDER = ["error", "empty", "stale", "fallback", "ok"];
export async function sourcesView(index) {
  const data = await loadSources();
  setTitle("Fuentes y método");
  const sum = data.summary || {};
  let status = "";
  let q = "";
  const listBox = h("div", { class: "src-table", role: "list" });
  const draw = () => {
    const rows = data.sources.filter((s) => (!status || s.status === status) && (!q || fold(`${s.name} ${s.id} ${s.country}`).includes(fold(q))))
      .sort((a, b) => STATUS_ORDER.indexOf(a.status) - STATUS_ORDER.indexOf(b.status) || a.name.localeCompare(b.name, "es"));
    listBox.replaceChildren(...(rows.length ? rows.map((s) => h("div", { class: `src-row st-${s.status}`, role: "listitem" },
      h("span", { class: "dot", title: statusText(s.status) }),
      h("div", { class: "src-main" },
        h("a", { class: "src", href: s.site, target: "_blank", rel: "noopener noreferrer" }, s.name),
        h("span", { class: "muted small" }, `${s.country}, ${s.lang}, ${statusText(s.status)}`)),
      h("span", { class: "badges" }, kindBadge(s.kind), leanBadge(s)),
      h("div", { class: "src-used" }, s.used_in.slice(0, 6).map((c) => h("a", { class: "pill", href: c === "WORLD" ? "#/mundo" : (c.length === 2 ? `#/pais/${c}` : `#/conflicto/${c}`) }, c === "WORLD" ? "Mundo" : c))),
      s.status !== "ok" && s.feeds?.[0]?.error && h("p", { class: "src-err muted small" }, `${s.feeds[0].error} (${hostOf(s.feeds[0].url)})`))) : [emptyState("Ningún medio coincide", "")]));
  };
  const chips = h("div", { class: "chips", role: "group", "aria-label": "Estado" },
    [["", `Todos (${data.sources.length})`], ...STATUS_ORDER.filter((k) => sum[k]).map((k) => [k, `${statusText(k).split(" (")[0]} (${sum[k]})`])].map(([k, l]) => {
      const b = h("button", { class: "chip", type: "button", "aria-pressed": String(status === k) }, l);
      b.addEventListener("click", () => { status = k; for (const x of b.parentElement.children) x.setAttribute("aria-pressed", String(x === b)); draw(); });
      return b;
    }));
  const input = h("input", { type: "search", class: "search", placeholder: "Buscar medio", "aria-label": "Buscar medio", oninput: (e) => { q = e.target.value.trim(); draw(); } });
  draw();

  const method = h("section", { class: "prose", "aria-labelledby": "m-h" },
    h("h2", { id: "m-h" }, "Cómo funciona"),
    h("p", null, "Cada pocos minutos, un proceso automático descarga los canales públicos (RSS y Atom) de los medios, quita duplicados y agrupa los titulares que cuentan el mismo hecho. Atlas no reescribe nada: cada titular enlaza a la web de su medio y los titulares se muestran en su idioma original, con la opción de traducirlos."),
    h("h3", null, "Relevancia"),
    h("p", null, "Una noticia sube cuando la cuentan muchos medios distintos, cuando el medio la coloca arriba de su portada y cuando es reciente. Pierde la mitad del peso por recencia cada 18 horas. No hay valoración editorial."),
    h("h3", null, "Conflictos y bandos"),
    h("p", null, "Para cada guerra se eligen medios de cada bando y medios internacionales, y se filtran por palabras clave del conflicto. Los bandos se asignan por el medio, no por el contenido: un medio ruso se muestra en el lado ruso aunque publique algo neutral. Si un lado tiene pocas noticias, se completa con búsquedas por medio en Google News."),
    h("h3", null, "Tipos de medio"),
    h("dl", { class: "kinds" }, Object.entries(KINDS).filter(([k]) => k !== "unknown").flatMap(([k, l]) => [h("dt", null, kindBadge(k)), h("dd", null, KIND_HELP[k])])),
    h("p", null, "La etiqueta describe propiedad y financiación. No juzga la calidad ni la veracidad de lo que publica cada medio."),
    h("h3", null, "Orientación editorial"),
    h("p", null, "Muchos medios llevan una etiqueta de orientación (izquierda, centro-izquierda, centro, centro-derecha o derecha). Sirve para filtrar y para comparar cómo cubren lo mismo medios de distinta sensibilidad. Es una etiqueta orientativa sobre la línea editorial habitual: no mide veracidad ni calidad, y «centro» no significa «neutral» ni «mejor»."),
    h("p", null, "Cada etiqueta se entiende dentro del contexto político de su país: un medio de centro en Estados Unidos puede ser de derechas en Europa, y al revés. No se etiquetan los medios estatales, porque donde no hay pluralismo político izquierda y derecha no describen nada, ni las agencias y servicios públicos salvo que haya una valoración externa publicada."),
    h("dl", { class: "kinds" }, Object.entries(BASES).flatMap(([k, b]) => [h("dt", null, h("span", { class: "kind" }, b.label)), h("dd", null, b.help)])),
    h("p", null, `La escala tiene cinco pasos: ${LEANS.map((l) => l.label.toLowerCase()).join(", ")}. Las etiquetas de «estimación» son las más discutibles; todas están en el fichero config/leans.toml y se corrigen editando una línea. Una sección de opinión de un medio puede quedar más lejos del centro que su sección de noticias; la etiqueta describe el medio en conjunto.`),
    h("h3", null, "Traducción"),
    h("p", null, "Cada titular de otro idioma tiene un botón «Traducir» y la barra de filtros un interruptor «Traducir titulares». El titular original se muestra siempre debajo del traducido. Hay tres vías, de más a menos privada:"),
    h("ul", null,
      h("li", null, h("strong", null, "Ya traducido en los datos."), " Si quien despliega Atlas configura una clave de DeepL o un servidor LibreTranslate, los titulares más relevantes llegan ya traducidos."),
      h("li", null, h("strong", null, "En tu dispositivo."), " Chrome y Edge de escritorio incluyen un traductor local: el titular no sale de tu equipo. En móvil y en Firefox o Safari no está disponible."),
      h("li", null, h("strong", null, "En línea (opcional)."), " Si lo activas en Ajustes, el titular se envía a MyMemory, un servicio de terceros con un límite diario gratuito."),
      h("li", null, "Si ninguna vía está disponible, cada titular ofrece abrir la noticia traducida con Google Traductor.")),
    h("h3", null, "Límites"),
    h("ul", null,
      h("li", null, "Algunos medios cambian o cierran sus canales RSS sin avisar; el estado de cada uno aparece arriba."),
      h("li", null, "Cuando un canal falla se usa una copia reciente o Google News; esos enlaces pasan por Google antes de abrir la web del medio."),
      h("li", null, "Los titulares están en el idioma original del medio. La traducción es automática: sirve para entender de qué va una noticia, no para citarla, y puede cometer errores de matiz."),
      h("li", null, "Algunas webs de medios estatales o de países en guerra pueden no abrirse desde ciertas redes.")));

  const head = h("header", { class: "page-head" },
    h("h1", null, "Fuentes y método"),
    h("p", { class: "lede" }, `${index.stats.sources} medios consultados. Última actualización ${relTime(data.generated)}. Si un medio aparece sin datos, su canal RSS ha cambiado: se corrige en config/sources.toml.`));
  return h("div", { class: "page sources" }, head, h("div", { class: "f-row multi" }, h("label", { class: "search-wrap" }, icon("search"), input), chips), listBox, method);
}

// ───────── Búsqueda global ─────────
let searchCache = null;
export async function searchView(index, { query }) {
  setTitle("Buscar");
  const state = parseFilters(query);
  const holder = h("div");
  const head = h("header", { class: "page-head" }, h("h1", null, "Buscar en todos los países"),
    h("p", { class: "lede" }, "Busca en los titulares y resúmenes de todos los países, del mundo y de los conflictos. La primera búsqueda descarga los datos de todos los países."));
  const wrap = h("div", { class: "page" }, head, holder);

  const build = (all, sources) => {
    let shown = 0;
    const box = h("div");
    const compute = () => { const a = sortArticles(filterArticles(all, sources, { ...state, read: readStore.ids(), hideRead: settings.get().hideRead }), state.sort); shown = a.length; return a; };
    const draw = () => {
      const arts = compute(); replaceQuery(state);
      box.replaceChildren(!state.q && !arts.length ? "" : arts.length ? storyList(state.group ? groupClusters(arts) : arts, { sources }, { grouped: state.group })
        : emptyState("Sin resultados", "Prueba con menos palabras o sin filtros."));
    };
    compute();
    const bar = filterBar(state, { facets: facets(all, sources), sources, total: all.length, shown: () => shown, onChange: draw, features: { searchPlaceholder: "Escribe qué buscas" } });
    draw();
    holder.replaceChildren(bar.el, box);
    bar.el.querySelector("input.search")?.focus({ preventScroll: true });
  };

  if (searchCache) { build(searchCache.all, searchCache.sources); return wrap; }
  const prog = h("progress", { max: "100", value: "0", "aria-label": "Cargando datos" });
  const label = h("p", { class: "muted" }, "Cargando datos de todos los países…");
  holder.append(label, prog);
  (async () => {
    const codes = index.countries.map((c) => c.code);
    const total = codes.length + index.conflicts.length + 1;
    let done = 0;
    const tick = () => { prog.value = Math.round((++done / total) * 100); };
    const [countries, world, confs] = await Promise.all([
      loadAllCountries(codes, tick),
      loadWorld().then((w) => { tick(); return w; }).catch(() => null),
      Promise.all(index.conflicts.map((c) => loadConflict(c.id).then((d) => { tick(); return d; }).catch(() => null))),
    ]);
    const byId = new Map(); const sources = {};
    for (const d of [...countries, world, ...confs].filter(Boolean)) {
      Object.assign(sources, d.sources);
      for (const a of d.articles) { const prev = byId.get(a.id); if (!prev || (a.side && !prev.side) || a.score > prev.score) byId.set(a.id, a); }
    }
    searchCache = { all: [...byId.values()], sources };
    build(searchCache.all, searchCache.sources);
  })().catch(() => holder.replaceChildren(emptyState("No se pudieron cargar los datos", "Comprueba la conexión e inténtalo de nuevo.")));
  return wrap;
}
