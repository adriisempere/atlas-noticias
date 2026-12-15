# Atlas · noticias de cada país y las dos versiones de cada conflicto

Aplicación web (PWA instalable) que reúne los titulares más relevantes de **65 países** y, en cada
**conflicto armado**, los de los medios de **ambos bandos** más medios internacionales, para poder compararlos.
Se despliega gratis en **GitHub Pages** y se actualiza sola cada ~30 minutos con **GitHub Actions**.

> Guía de despliegue paso a paso: **[DEPLOY.md](DEPLOY.md)**

## Qué hace

- **Mapa de países** (casillas) coloreado por actividad de las últimas 24 h, buscador de país y filtro por región; en móvil, lista por regiones.
- **Páginas de país y «Mundo»**: titulares ordenados por relevancia o por fecha, agrupados por suceso («6 medios lo cuentan», con las 6 versiones desplegables).
- **«Destacadas»**: los sucesos más importantes de todos los países a la vez. Se parte de lo mejor de cada país y de la portada mundial, se agrupa por suceso entre países y se puntúa por cuántos medios y cuántos países distintos lo cuentan, lo arriba que lo ponen y lo reciente que es (sin criterio editorial). Cada suceso indica «12 medios · 7 países». Se genera en `scripts/atlas/top.py` y se ajusta en `[content]` de `settings.toml` (`top_*`). Limitación: el agrupamiento compara palabras, no significados; un mismo suceso contado en idiomas distintos solo se une si los titulares comparten nombres o cifras.
- **Filtros**: texto (sin distinguir tildes), sección, medio, tipo de medio (privado, público, estatal, agencia, independiente), idioma, periodo (6 h – 7 días), solo con imagen, ocultar leídas. El estado de los filtros va en la URL: se puede compartir una vista filtrada.
- **Conflictos** (Ucrania–Rusia, Gaza–Israel, Líbano–Israel, Irán–EE. UU.–Israel, Sudán, RDC–M23, Myanmar):
  barra de equilibrio entre bandos, columnas por bando, cronología, y la sección **«Mismo suceso, versiones distintas»** que alinea cómo lo cuenta cada lado.
- **Orientación editorial (izquierda ↔ derecha)** en todos los países, no solo en los conflictos: cada medio lleva una etiqueta orientativa
  (izquierda · centro-izquierda · centro · centro-derecha · derecha) con su base (AllSides, Media Bias/Fact Check, línea editorial o estimación propia),
  un filtro «Orientación», un **panorama** del reparto de los titulares y la sección **«Mismo suceso, distintas orientaciones»**, que pone lado a lado cómo lo cuentan medios de izquierda y de derecha.
- **Traducción de titulares**: botón «Traducir» en cada titular de otro idioma, interruptor «Traducir titulares», idioma de destino a elegir y el original siempre visible debajo.
- **Búsqueda global** en todos los países, **guardados** y **leídas** (en el navegador), **panel de fuentes** con el estado de cada feed y explicación del método.
- Tema claro/oscuro, densidad, imágenes y resúmenes opcionales; **funciona sin conexión** (service worker); accesible por teclado (`/` enfoca la búsqueda).

## Cómo funciona

```
config/*.toml ──► scripts/fetch_news.py ──► site/data/*.json ──► site/ (HTML + JS + CSS estáticos)
   medios, países,     descarga RSS/Atom, limpia,        un JSON por país,       GitHub Pages
   conflictos          agrupa por suceso, puntúa         conflicto y «mundo»
```

1. **Descarga** (solo biblioteca estándar de Python 3.12): ~390 URL en paralelo (335 feeds de medios y 55 ediciones de Google News), con límites por servidor, reintentos, tamaño máximo y caché de la última copia buena.
   Si un feed falla se usa la copia guardada; si tampoco existe, una búsqueda `site:dominio` en Google News; y si falla todo, el medio se marca «sin datos» en el panel de fuentes.
2. **Normalización**: fechas de cualquier formato, imágenes, resumen limpio, categoría (por sección del feed, ruta de la URL, etiquetas o palabras del titular), deduplicado.
3. **Agrupación por suceso**: similitud TF-IDF entre titulares (y resúmenes), con las cifras («2,15», «6.4», «2-1») como señal fuerte. Prioriza no unir sucesos distintos antes que unir todos los iguales.
4. **Relevancia**: sube con el número de medios distintos que cuentan lo mismo, con la posición en la portada del medio y con la recencia (vida media de 18 h). No hay criterio editorial.
5. **Conflictos**: cada medio pertenece a un bando; se filtran sus noticias por palabras clave del conflicto y, si un bando tiene pocas, se completa con búsquedas por medio.
6. **Orientación**: `config/leans.toml` asigna a cada medio una etiqueta de la escala de 5 niveles y su base. El proceso la valida (los medios estatales no se pueden etiquetar) y la exporta en `sources.json`; la web la muestra y permite filtrar y comparar. No se calcula por contenido ni cambia la relevancia.
7. **Traducción** (paso aparte, `scripts/translate_news.py`): con un modelo abierto (M2M100 418M, licencia MIT, ejecutado en la CPU de GitHub Actions: sin cuentas, claves ni cuotas) se traducen los titulares y resúmenes más relevantes de cada país, conflicto y portada a los seis idiomas de la interfaz (es, en, fr, de, pt, it). Va por orden de relevancia (titulares primero, luego resúmenes), con un tiempo máximo por ejecución y una caché, así que cada texto se traduce una sola vez y lo que falta llega en las siguientes actualizaciones. Si el modelo no está disponible o algo falla, se publican igualmente las noticias y las traducciones ya hechas. Lo que no llega traducido del servidor lo traduce la web bajo demanda (ver abajo).

## Probar en local

```bash
python scripts/fetch_news.py --demo          # datos de EJEMPLO, sin red (titulares inventados)
python -m http.server -d site 8000           # abre http://localhost:8000
python scripts/fetch_news.py -v              # datos reales (necesita internet)
python scripts/fetch_news.py --only ES UA ucrania-rusia WORLD -v   # solo algunos ámbitos
python scripts/fetch_news.py --check-config  # valida config/*.toml
```

Requisitos: Python ≥ 3.11 (para `tomllib`). No hay dependencias que instalar.

## Personalizar (todo está en `config/`)

**Añadir un medio** (`sources.toml`):

```toml
elpais = { name = "El País", country = "ES", lang = "es", kind = "private", site = "https://elpais.com", feeds = ["https://feeds.elpais.com/mrss-s/pages/ep/site/elpais.com/portada"] }
# ¡Una sola línea! TOML no admite saltos de línea dentro de { ... }
# kind: private | public | state | agency | independent
# feeds también admite { url = "...", category = "deportes" } para fijar la sección de un feed
# gnews = false  → no usar Google News como respaldo (útil si dos entradas comparten dominio)
```

**Añadir un país** (`countries.toml`): `XX = { name, region, lang, tile = [columna, fila], sources = [...] }` con `tile` libre en la cuadrícula de 26×13 (no puede repetirse).

**Añadir un conflicto** (`conflicts.toml`): nombre, resumen neutral, `keywords` (y opcionalmente `require`, `exclude`, `query`), la lista de `sides` y qué medios pertenecen a cada bando. Cada bando necesita al menos un medio propio.
La validación (`--check-config`) avisa de referencias rotas, casillas repetidas, medios sin usar y bandos sin medios.

**Orientación de un medio** (`leans.toml`): una línea por medio, `id = ["center-left", "editorial"]` (escala `left`, `center-left`, `center`, `center-right`, `right`; base `allsides`, `mbfc`, `editorial` o `estimate`).
Para cambiar una etiqueta, edítala; para quitarla, borra la línea. Un medio estatal no admite etiqueta y `--check-config` lo rechaza. Las etiquetas se entienden dentro del contexto político de **cada país**.

**Idioma de la interfaz** (`site/js/lang/*.js`): seis diccionarios con las mismas claves (`tests/i18n.test.mjs` comprueba que ninguno pierde textos). Para añadir un idioma: copia `en.js`, tradúcelo, regístralo en `site/js/i18n.js` y en la precaché (`site/sw.js`), y añade su código a `targets` en `[translate]` si quieres titulares traducidos en el servidor.

**Traducción en el servidor** (`settings.toml`, sección `[translate]`): activa por defecto (`provider = "m2m100"`; vacío la apaga). Se ajusta `targets`, `per_scope` (titulares por ámbito), `summaries_per_scope`, `time_budget_seconds` y `beam_size`. No usa claves. Ver DEPLOY.md.

**Ajustes** (`settings.toml`): tiempos de espera, antigüedad máxima, topes por medio, umbral de agrupación, vida media de la relevancia.

## Tests

```bash
python -m unittest discover -s tests -v      # feeds, fechas, agrupación, pipeline completo con servidor HTTP local, orientación, traducción del servidor (motor simulado)
node --test tests/filters.test.mjs tests/lean.test.mjs tests/translate.test.mjs tests/sw.test.mjs tests/i18n.test.mjs
                                             # filtros y URL · orientación · traducción en el navegador · precaché del service worker · idiomas de la interfaz
python scripts/translate_news.py --engine fake   # ensayo local de la traducción del servidor (antepone «[es] » al texto; no usa el modelo)
python tests/ui_check.py                     # Chrome headless: consola/CSP, desbordes, interacciones, orientación, traducción, PWA sin conexión (requiere playwright)
```

## Límites que conviene conocer

- **Las URL de los feeds se escribieron sin poder comprobarlas en vivo.** Algunos medios habrán cambiado su RSS: el primer despliegue mostrará cuáles en la pestaña **Fuentes** y en el resumen de la ejecución de Actions. Se corrigen en `config/sources.toml`.
- **La orientación es orientativa y discutible.** Es una etiqueta por medio (no por artículo), fijada a mano y contextual a cada país; no mide veracidad ni calidad y «centro» no significa «neutral». Alrededor del 60 % de las etiquetas son **estimaciones propias** (la web lo indica): revísalas y corrígelas en `config/leans.toml`. Los medios estatales y buena parte de las agencias quedan «sin clasificar».
- **La traducción es automática y de calidad media**: sirve para entender de qué va una noticia, no para citarla (la web marca lo traducido y deja el original a la vista). El modelo del servidor es pequeño (418 M de parámetros): puede equivocarse con nombres propios, ironía o titulares muy comprimidos. Al principio solo estarán traducidas las noticias más relevantes; el resto llega en las siguientes actualizaciones. Lo que no venga traducido del servidor se traduce bajo demanda en el navegador: en Chrome y Edge de escritorio con la API `Translator` (en el propio equipo); en el resto hay que activar la traducción en línea (MyMemory, que envía el titular a un tercero y tiene un límite diario) o usar el enlace a Google Traductor.
- **El modelo de traducción solo se ha podido probar en GitHub Actions**, no en el entorno donde se desarrolló: el código se comprueba con un motor simulado y con librerías simuladas, y el resultado real se revisa en el resumen de cada ejecución (pestaña Actions).
- Los titulares se muestran en su idioma original; con la traducción activa, el original queda visible debajo.
- Los bandos se asignan **por medio, no por contenido**. La etiqueta de tipo de medio describe propiedad y financiación, no veracidad.
- Cuando se usa Google News como respaldo, el enlace pasa por un redireccionamiento de Google antes de abrir la web del medio.
- Las agrupaciones por suceso son heurísticas: aciertan en la mayoría de los casos, pero pueden dejar separadas noticias del mismo hecho si se redactan muy distinto.

## Aviso

Atlas solo muestra titulares, resúmenes breves y enlaces publicados en canales RSS públicos; el contenido pertenece a cada medio y cada tarjeta enlaza a su origen.
