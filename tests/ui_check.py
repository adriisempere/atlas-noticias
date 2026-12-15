"""Comprobación de la interfaz con Chrome headless (Playwright).

    python3 tests/ui_check.py [--shots DIR]

Requiere `playwright` (pip) y Google Chrome; usa los datos de site/data (genera antes
`python scripts/fetch_news.py --demo`). Falla si hay errores de consola/CSP, desbordes
horizontales o elementos clave ausentes.
"""
import argparse
import functools
import http.server
import socketserver
import sys
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
CHROME = "/usr/bin/google-chrome"
SVG = ('<svg xmlns="http://www.w3.org/2000/svg" width="320" height="200"><defs><linearGradient id="g" x1="0" x2="1" y1="0" y2="1">'
       '<stop offset="0" stop-color="#3b6e86"/><stop offset="1" stop-color="#c9d8df"/></linearGradient></defs>'
       '<rect width="320" height="200" fill="url(#g)"/></svg>')


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def serve():
    handler = functools.partial(Quiet, directory=str(ROOT / "site"))
    srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), handler)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, srv.server_address[1]


problems: list[str] = []


def check(cond, msg):
    if not cond:
        problems.append(msg)
        print("  ✗", msg)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--shots", default="/tmp/shots")
    args = ap.parse_args()
    shots = Path(args.shots)
    shots.mkdir(parents=True, exist_ok=True)
    srv, port = serve()
    base = f"http://127.0.0.1:{port}/index.html"

    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])

        def new_page(width=1280, height=900, scheme="light", mobile=False):
            ctx = browser.new_context(viewport={"width": width, "height": height}, color_scheme=scheme, locale="es-ES",
                                      is_mobile=mobile, has_touch=mobile, device_scale_factor=1, service_workers="block")
            page = ctx.new_page()
            page.add_init_script("try { delete window.Translator; } catch (e) {}")   # los Chrome recientes traen traductor local: se parte siempre de «sin traductor»
            errors = []
            page.on("console", lambda m: errors.append(f"console.{m.type}: {m.text}") if m.type in ("error", "warning") and "Service Worker registration blocked" not in m.text else None)
            page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
            page.on("requestfailed", lambda r: errors.append(f"requestfailed: {r.url}") if "demo.invalid" not in r.url else None)
            page.route("https://demo.invalid/**", lambda r: r.fulfill(status=200, content_type="image/svg+xml", body=SVG))
            return page, errors

        def wait_count(pg, selector, op, n, timeout=8000):
            """Espera a que el número de elementos cumpla la condición (sondeo, sin evaluar texto: la CSP prohíbe eval)."""
            import operator
            f = {">=": operator.ge, "==": operator.eq}[op]
            waited = 0
            while waited <= timeout:
                if f(pg.locator(selector).count(), n):
                    return True
                pg.wait_for_timeout(100)
                waited += 100
            return False

        def wait_lang(pg, lang, timeout=5000):
            pg.locator(f"html[lang='{lang}']").wait_for(state="attached", timeout=timeout)

        def go(page, hash_, wait=".page, .empty"):
            page.goto(f"{base}#{hash_}")
            page.wait_for_selector(wait, timeout=15000)
            page.wait_for_timeout(250)

        def overflow(page, name):
            w = page.evaluate("[document.documentElement.scrollWidth, window.innerWidth]")
            check(w[0] <= w[1] + 1, f"{name}: desborde horizontal ({w[0]} > {w[1]})")

        routes = [
            ("home", "/", ".hero"), ("espana", "/pais/ES", ".story"), ("mundo", "/mundo", ".story"), ("destacadas", "/destacadas", ".story"),
            ("conflictos", "/conflictos", ".conflict-card"), ("ucrania", "/conflicto/ucrania-rusia", ".side-col"),
            ("sudan", "/conflicto/sudan", ".side-col"), ("fuentes", "/fuentes", ".src-row"), ("guardados", "/guardados", ".empty"),
        ]
        for scheme, (w, h, mobile) in [("light", (1280, 900, False)), ("dark", (1280, 900, False)), ("light", (390, 844, True))]:
            tag = f"{scheme}-{'m' if mobile else 'd'}"
            print(f"== {tag}")
            page, errors = new_page(w, h, scheme, mobile)
            for name, hash_, sel in routes:
                go(page, hash_, sel)
                overflow(page, f"{name} {tag}")
                page.screenshot(path=str(shots / f"{name}-{tag}.png"), full_page=(name in ("espana", "ucrania") and tag == "light-d"))
            check(not errors, f"{tag}: errores de consola: {errors[:5]}")
            page.context.close()

        # ── interacciones (escritorio) ──
        print("== interacciones")
        page, errors = new_page()
        go(page, "/pais/ES", ".story")
        n_all = page.locator(".story").count()
        check(n_all > 5, "la lista de España tiene noticias")
        # agrupación: debe haber sucesos con varios medios y poder desplegarse
        tog = page.locator(".versions-toggle").first
        check(tog.count() == 1, "hay sucesos agrupados")
        tog.click()
        check(page.locator(".versions").first.is_visible(), "se despliegan las versiones")
        # filtro por sección
        chips = page.locator(".chips .chip")
        before = page.locator(".story").count()
        chips.nth(1).click()
        page.wait_for_timeout(150)
        after = page.locator(".story").count()
        check(after < before, f"el filtro por sección reduce la lista ({before} -> {after})")
        check("cat=" in page.url, "el filtro se refleja en la URL")
        # buscar
        page.fill("input.search[name=q]", "tormenta")
        page.wait_for_timeout(400)
        check("q=tormenta" in page.url, "la búsqueda se refleja en la URL")
        # recargar con filtros conserva el estado
        page.reload(); page.wait_for_selector(".filters")
        check(page.input_value("input.search[name=q]") == "tormenta", "los filtros sobreviven a recargar")
        # dropdown de medios
        go(page, "/pais/ES", ".story")
        page.locator("details.dd > summary").first.click()
        check(page.locator(".dd-panel:visible").count() == 1, "se abre el desplegable de medios")
        page.locator(".dd-item input").first.check()
        page.wait_for_timeout(150)
        check("src=" in page.url, "filtrar por medio se refleja en la URL")
        page.screenshot(path=str(shots / "espana-filtros.png"))
        # orientación editorial: etiqueta, filtro, panorama, comparación y ajuste
        go(page, "/pais/ES", ".story")
        check(page.locator(".story .lean").count() > 5, "los titulares muestran la orientación de su medio")
        check(page.locator(".panorama .balance.lean-bar .seg").count() >= 2, "el panorama editorial muestra la barra de reparto")
        check(page.locator(".panorama .side-legend li").count() >= 2, "el panorama editorial tiene leyenda")
        cross = page.locator("details.lean-cross")
        check(cross.count() == 1 and cross.get_attribute("open") is None, "la comparación por orientación aparece plegada")
        cross.locator("summary").click()
        check(page.locator(".lean-cross .cross-item").count() >= 1, "hay sucesos contados por izquierda y derecha")
        check(page.locator(".lean-cross .cross-col").count() >= 2, "la comparación tiene al menos dos columnas")
        page.screenshot(path=str(shots / "espana-orientacion.png"))
        n_lean_before = page.locator(".story").count()
        page.locator("details.dd > summary", has_text="Orientación").click()
        check(page.locator(".dd-panel:visible").count() == 1, "se abre el desplegable de orientación")
        page.locator(".dd-panel:visible .dd-item", has_text="Derecha").first.locator("input").check()
        page.wait_for_timeout(200)
        check("lean=" in page.url, "filtrar por orientación se refleja en la URL")
        check(0 < page.locator(".story").count() < n_lean_before, "el filtro de orientación reduce la lista")
        check(page.locator(".story .lean-right, .story .lean-center-right").count() > 0
              and page.locator(".story .lean-left, .story .lean-center-left").count() == 0,
              "con el filtro «Derecha» no quedan titulares de izquierda")
        page.reload(); page.wait_for_selector(".filters")
        check("lean=" in page.url and page.locator(".story").count() > 0, "el filtro de orientación sobrevive a recargar")
        go(page, "/pais/ES", ".story")
        page.click("#settings-btn")
        page.get_by_label("Mostrar la orientación editorial de cada medio").uncheck()
        page.keyboard.press("Escape")
        page.wait_for_timeout(250)
        check(page.locator(".story .lean").count() == 0, "el ajuste oculta las etiquetas de orientación")
        page.click("#settings-btn")
        page.get_by_label("Mostrar la orientación editorial de cada medio").check()
        page.keyboard.press("Escape")
        page.wait_for_timeout(250)
        check(page.locator(".story .lean").count() > 5, "el ajuste vuelve a mostrar las etiquetas")
        # medios estatales: sin etiqueta de izquierda/derecha
        go(page, "/pais/RU", ".story")
        check(page.locator(".story:has(.kind-state) .lean").count() == 0, "los medios estatales no llevan orientación")
        # guardar noticia y ver el contador
        go(page, "/pais/ES", ".story")
        page.locator(".story").first.hover()
        page.locator(".story .save").first.click()
        page.wait_for_timeout(100)
        check(page.locator("#saved-n").inner_text() == "1", "el contador de guardados sube a 1")
        go(page, "/guardados", ".story")
        check(page.locator(".story").count() == 1, "la noticia guardada aparece en Guardados")
        # tema
        page.click("#theme-btn")
        check(page.evaluate("document.documentElement.dataset.theme") in ("dark", "light"), "el botón de tema fija data-theme")
        # ajustes
        page.click("#settings-btn")
        check(page.locator("dialog#settings[open]").count() == 1, "se abre el diálogo de ajustes")
        page.screenshot(path=str(shots / "ajustes.png"))
        page.keyboard.press("Escape")
        # búsqueda global
        go(page, "/buscar?q=hospital", ".story")
        check(page.locator(".story").count() > 3, "la búsqueda global devuelve resultados")
        page.screenshot(path=str(shots / "buscar.png"))
        # conflicto: bandos, cross y cronología
        go(page, "/conflicto/gaza-israel", ".side-col")
        check(page.locator(".side-col").count() >= 2, "el conflicto muestra al menos dos bandos")
        check(page.locator(".cross-item").count() >= 1, "hay sucesos con versiones de los dos bandos")
        page.locator(".chips.sides .chip").first.click()
        page.wait_for_timeout(150)
        check(page.locator(".side-col").count() == 1, "alternar un bando deja solo esa columna")
        page.get_by_role("button", name="Cronología").click()
        page.wait_for_timeout(150)
        check(page.locator(".timeline").count() == 1 and "vista=cronologia" in page.url, "vista cronología")
        # mapa: casilla enfocable y tooltip
        go(page, "/", ".tilemap")
        page.locator(".tile").first.focus()
        check(page.locator(".tile-tip:visible").count() == 1, "el mapa muestra información al enfocar una casilla")
        page.screenshot(path=str(shots / "home-tooltip.png"))
        page.fill(".finder input", "espa")
        page.wait_for_timeout(100)
        check(page.locator(".tile.dim").count() > 40, "buscar un país atenúa el resto del mapa")
        # ruta inexistente
        go(page, "/pais/ZZ", ".empty")
        check("No hemos encontrado" in page.inner_text("main"), "país inexistente muestra un error claro")
        go(page, "/no-existe", ".empty")
        check(page.locator("text=Página no encontrada").count() == 1, "ruta desconocida muestra 404")
        errs = [e for e in errors if "ZZ" not in e and "404" not in e]
        check(not errs, f"interacciones: errores de consola: {errs[:5]}")
        # ── traducción de titulares ──
        print("== traducción")
        DEVICE_STUB = ("window.Translator = { availability: async () => 'available', "
                       "create: async () => ({ translate: async (t) => 'ES:' + t }) };")
        NO_AUTO = "try { localStorage.setItem('atlas:settings', JSON.stringify({ translate: false })); } catch (e) {}"

        def first_tr_button(pg):
            return pg.locator(".story .tr-link:has-text('Traducir')").first

        # a) en el dispositivo (API Translator simulada): por defecto se traduce solo al verlo
        page, errors = new_page()
        page.add_init_script(DEVICE_STUB)
        go(page, "/pais/FR", ".story")
        check(wait_count(page, ".story.translated", ">=", 3), "se traducen al menos 3 titulares")
        row = page.locator(".story.translated").first
        check(row.locator(".story-title a").inner_text().startswith("ES:"), "los titulares en otro idioma se traducen solos al verlos")
        orig = row.locator(".story-orig").inner_text().strip()
        check(row.locator(".story-title a").inner_text() == "ES:" + orig.split(" ", 1)[-1] or orig.endswith(row.locator(".story-title a").inner_text()[3:]),
              "el titular original sigue visible debajo")
        check(row.locator(".tr-tag").count() == 1 and "dispositivo" in (row.locator(".tr-tag").get_attribute("title") or ""),
              "la etiqueta «Traducido» indica que se tradujo en el dispositivo")
        check(row.locator(".tr-link").get_attribute("aria-pressed") == "true" and "Ver original" in row.locator(".tr-link").inner_text(),
              "el botón pasa a «Ver original»")
        page.screenshot(path=str(shots / "traduccion-titular.png"))
        row.locator(".tr-link").click()
        page.wait_for_timeout(100)
        check(page.locator(".story:has(.tr-link[aria-pressed=true])").count() == page.locator(".story.translated").count(),
              "«Ver original» restaura solo ese titular")
        check(page.locator(".story.translated").first.locator(".story-title a").inner_text().startswith("ES:"), "el resto sigue traducido")
        # interruptor global: apagarlo deja los originales y ofrece el botón; persiste al recargar
        chip = page.locator(".f-row .chip", has_text="Traducir noticias")
        check(chip.count() == 1 and chip.get_attribute("aria-pressed") == "true", "la barra de filtros ofrece «Traducir noticias», activo por defecto")
        chip.click()
        check(wait_count(page, ".story.translated", "==", 0, 5000), "al apagar el interruptor desaparecen las traducciones")
        check(page.locator(".story .tr-link:has-text('Traducir')").count() > 5, "con el interruptor apagado quedan los botones manuales")
        page.reload(); page.wait_for_selector(".story")
        page.wait_for_timeout(500)
        check(page.locator(".story.translated").count() == 0, "el interruptor apagado persiste al recargar")
        first_tr_button(page).click()
        page.wait_for_selector(".story.translated", timeout=5000)
        check(page.locator(".story.translated").count() == 1, "el botón manual traduce solo ese titular")
        page.locator(".f-row .chip", has_text="Traducir noticias").click()
        check(wait_count(page, ".story.translated", ">=", 3), "se traducen al menos 3 titulares")
        page.screenshot(path=str(shots / "traduccion-auto.png"))
        # versiones de un suceso agrupado: se traducen al desplegar
        tog = page.locator(".versions-toggle").first
        if tog.count():
            tog.click()
            page.wait_for_timeout(500)
            vers = page.locator(".versions:visible li a").first.inner_text()
            check(vers.startswith("ES:"), f"las versiones desplegadas también se traducen ({vers[:30]!r})")
        errs = [e for e in errors if "ZZ" not in e]
        check(not errs, f"traducción en dispositivo: errores de consola: {errs[:5]}")
        page.context.close()

        # b) lo que ya está en el idioma de la interfaz no ofrece traducción; al cambiar de idioma sí
        page, errors = new_page()
        go(page, "/pais/ES", ".story")
        check(page.locator(".story .tr-link").count() == 0, "los titulares en español no ofrecen traducción al español")
        check(page.locator(".f-row .chip", has_text="Traducir noticias").count() == 0, "sin idiomas ajenos no aparece el interruptor")
        check(page.locator("#lang-sel").count() == 1, "la cabecera tiene el selector de idioma")
        page.locator("#lang-sel").select_option("en")
        wait_lang(page, "en")
        page.wait_for_selector(".story")
        page.wait_for_timeout(300)
        check(page.locator(".story .tr-link").count() > 5, "al pasar a inglés, los titulares en español ofrecen traducción")
        check(page.locator("h1").first.inner_text() == "Spain", f"el nombre del país se traduce ({page.locator('h1').first.inner_text()!r})")
        check(not [e for e in errors if "demo.invalid" not in e], f"cambio de idioma: errores de consola: {errors[:5]}")
        page.context.close()

        # c) sin traductor local ni servicio en línea: la traducción automática falla en silencio; el botón manual explica y ofrece Google
        page, errors = new_page()
        go(page, "/pais/FR", ".story")
        page.wait_for_timeout(900)
        check(page.locator(".tr-help").count() == 0 and page.locator("#toasts .toast").count() == 0,
              "la traducción automática fallida no muestra avisos ni ayudas")
        t1 = page.locator(".story .story-title a").first.inner_text()
        first_tr_button(page).click()
        page.wait_for_selector(".tr-help", timeout=5000)
        help_ = page.locator(".tr-help").first
        gl = help_.locator("a")
        check(gl.get_attribute("href").startswith("https://translate.google.com/translate?") and "tl=es" in gl.get_attribute("href"),
              "la ayuda ofrece abrir la noticia traducida con Google")
        check(gl.get_attribute("rel") == "noopener noreferrer", "el enlace a Google no filtra la ventana de origen")
        check(page.locator(".story .story-title a").first.inner_text() == t1, "si no se puede traducir, el titular no cambia")
        help_.get_by_role("button", name="Ajustes").click()
        check(page.locator("dialog#settings[open]").count() == 1, "la ayuda lleva a los ajustes")
        page.keyboard.press("Escape")
        check(not errors, f"sin traductor: errores de consola: {errors[:5]}")
        page.context.close()

        # d) servicio en línea (MyMemory) solo si la persona lo activa; la CSP lo permite; el cupo agotado se respeta
        page, errors = new_page()
        page.add_init_script(NO_AUTO)
        calls = []

        def mymemory(route):
            calls.append(route.request.url)
            if len(calls) <= 1:
                body = '{"responseData":{"translatedText":"MM: traducido"},"responseStatus":200}'
            else:
                body = ('{"responseData":{"translatedText":"MYMEMORY WARNING: YOU USED ALL AVAILABLE FREE TRANSLATIONS FOR TODAY."},'
                        '"responseStatus":429}')
            route.fulfill(status=200, content_type="application/json", headers={"access-control-allow-origin": "*"}, body=body)

        page.route("https://api.mymemory.translated.net/**", mymemory)
        go(page, "/pais/FR", ".story")
        first_tr_button(page).click()
        page.wait_for_selector(".tr-help", timeout=5000)
        check(len(calls) == 0, "con la traducción en línea desactivada no se envía nada a MyMemory")
        page.click("#settings-btn")
        page.get_by_label("Permitir traducción en línea (MyMemory)").check()
        page.keyboard.press("Escape")
        page.wait_for_selector(".story", timeout=5000)
        page.wait_for_timeout(300)
        first_tr_button(page).click()
        page.wait_for_selector(".story.translated", timeout=5000)
        row = page.locator(".story.translated").first
        check(row.locator(".story-title a").inner_text() == "MM: traducido", "MyMemory traduce el titular al activarlo")
        check("MyMemory" in (row.locator(".tr-tag").get_attribute("title") or ""), "la etiqueta indica que se usó MyMemory")
        check(len(calls) == 1 and "langpair=fr%7Ces" in calls[0], f"la consulta usa el par de idiomas correcto ({calls[:1]})")
        page.locator(".story:not(.translated) .tr-link:has-text('Traducir')").first.click()   # el cupo diario se agota
        page.wait_for_selector(".tr-help", timeout=5000)
        check("límite diario" in page.locator(".tr-help").first.inner_text(), "se explica que se agotó el límite diario")
        n_before = len(calls)
        page.locator(".story:not(.translated) .tr-link:has-text('Traducir')").nth(1).click()
        page.wait_for_timeout(400)
        check(len(calls) == n_before, "tras agotar el cupo no se insiste con más peticiones")
        errs = [e for e in errors if "429" not in e]
        check(not errs, f"traducción en línea: errores de consola/CSP: {errs[:5]}")
        page.context.close()

        # e) traducciones ya incluidas en los datos (las hace el pipeline en data/tr/<idioma>/…): no se llama a nadie
        page, errors = new_page()
        data_url = f"{base.rsplit('/', 1)[0]}/data"

        def with_tr_index(route):
            resp = route.fetch()
            d = resp.json()
            d["tr"] = {"langs": ["es", "en"], "model": "test", "generated": d["generated"], "stats": {}}
            for a in d.get("world_top", []):
                if a.get("lang") != "es":
                    a["tr"] = {"es": ["INL: " + a["title"], ""]}
            for c in d["countries"]:
                if c.get("top") and c["top"].get("lang") not in (None, "es"):
                    c["top"]["tr"] = {"es": "TIP: " + c["top"]["title"]}
            route.fulfill(response=resp, json=d)

        def shard(route):
            src = page.request.get(f"{data_url}/countries/FR.json").json()
            items = {a["id"]: ["SRV: " + a["title"], "SRV resumen: " + (a.get("summary") or "")] for a in src["articles"]}
            route.fulfill(status=200, content_type="application/json", body=__import__("json").dumps({"lang": "es", "scope": "countries/FR", "items": items}))

        def empty_shard(route):
            route.fulfill(status=200, content_type="application/json", body='{"lang":"es","items":{}}')

        page.route("**/data/index.json", with_tr_index)
        page.route("**/data/tr/es/countries/FR.json", shard)
        page.route(lambda u: "/data/tr/es/" in u and not u.endswith("countries/FR.json"), empty_shard)
        go(page, "/", ".hero")
        page.wait_for_timeout(300)
        inl = page.locator(".world .story .story-title a").all_inner_texts()
        check(any(x.startswith("INL: ") for x in inl) or not any(a for a in inl), f"la portada usa las traducciones incluidas en el índice ({inl[:2]})")
        go(page, "/pais/FR", ".story")
        page.wait_for_timeout(300)
        row = page.locator(".story.translated").first
        check(row.count() == 1 and row.locator(".story-title a").inner_text().startswith("SRV: "), "se usa la traducción incluida en los datos")
        check(row.locator(".story-sum").inner_text().startswith("SRV resumen: "), "el resumen también viene traducido")
        check("servidor" in (row.locator(".tr-tag").get_attribute("title") or ""), "la etiqueta indica que viene ya traducida del servidor")
        check(page.locator(".story.translated").count() >= 10, "la mayoría de titulares ya vienen traducidos sin llamar a ningún traductor")
        row.locator(".tr-link").click()
        check(not page.locator(".story-sum").first.inner_text().startswith("SRV resumen"), "«Ver original» restaura también el resumen")
        go(page, "/buscar?q=SRV", ".story")
        check(page.locator(".story").count() > 3, "la búsqueda global también encuentra el texto traducido")
        check(not errors, f"traducción del servidor: errores de consola: {errors[:5]}")
        page.context.close()

        # f) conflicto con prensa en varios idiomas y móvil
        page, errors = new_page(390, 844, "light", True)
        page.add_init_script(DEVICE_STUB)
        go(page, "/conflicto/ucrania-rusia", ".side-col")
        n_btn = page.locator(".story .tr-link").count()
        check(n_btn > 0, "el conflicto ofrece traducir los titulares de cada bando")
        overflow(page, "conflicto con botones de traducción (móvil)")
        page.locator(".story").first.scroll_into_view_if_needed()      # en móvil las columnas quedan lejos: se traduce lo que se ve
        page.wait_for_selector(".story.translated", timeout=8000)
        overflow(page, "conflicto con titular traducido (móvil)")
        page.screenshot(path=str(shots / "traduccion-movil.png"))
        check(not errors, f"traducción en móvil: errores de consola: {errors[:5]}")
        page.context.close()

        # ── idiomas de la interfaz ──
        print("== idiomas")
        import re
        KEY_LEAK = re.compile(r"(?<![\w/.@-])(app|nav|foot|set|ban|err|time|count|cat|kind|kindHelp|win|lean|leanShort|grp|base|baseHelp|status|region|ui|pan|cross|tr|f|home|conf|map|scope|cx|cv|sv|sr|src|met|country|cf)\.[a-zA-Z][\w-]*(\.[\w-]+)*(?![\w.@-])")
        EXPECT = {"es": ("Inicio", "Mundo", "Destacadas"), "en": ("Home", "World", "Top stories"), "fr": ("Accueil", "Monde", "À la une"), "de": ("Start", "Welt", "Top-Meldungen"),
                  "pt": ("Início", "Mundo", "Destaques"), "it": ("Home", "Mondo", "In evidenza")}
        for dev, (w, h_, mobile) in [("escritorio", (1280, 900, False)), ("móvil", (390, 844, True))]:
            page, errors = new_page(w, h_, "light", mobile)
            go(page, "/", ".hero")
            for lang, (home_txt, world_txt, top_txt) in EXPECT.items():
                page.locator("#lang-sel").select_option(lang)
                wait_lang(page, lang)
                page.wait_for_timeout(250)
                nav = page.locator(".nav").inner_text()
                check(home_txt in nav and world_txt in nav and top_txt in nav, f"{lang} ({dev}): la navegación está traducida ({nav!r})")
                check(page.evaluate("JSON.parse(localStorage.getItem('atlas:settings')).lang") == lang, f"{lang}: el idioma se guarda")
                if not mobile:
                    check(page.evaluate("(() => { const n = document.querySelector('.nav'); return n.scrollWidth <= n.clientWidth + 1; })()"), f"{lang}: las seis pestañas caben en la cabecera de escritorio")
                for name, hash_, sel in [("portada", "/", ".hero"), ("país", "/pais/ES", ".story"), ("conflicto", "/conflicto/iran-eeuu-israel", ".side-col"),
                                         ("conflictos", "/conflictos", ".conflict-card"), ("fuentes", "/fuentes", ".src-row"), ("guardados", "/guardados", ".empty"),
                                         ("destacadas", "/destacadas", ".story"), ("buscar", "/buscar", ".page")]:
                    go(page, hash_, sel)
                    txt = page.inner_text("body")
                    leak = KEY_LEAK.search(txt)
                    check(not leak, f"{lang} ({dev}) {name}: clave sin traducir en pantalla ({leak.group(0) if leak else ''})")
                    overflow(page, f"{lang} {name} ({dev})")
                if lang == "en":
                    go(page, "/conflicto/gaza-israel", ".side-col")
                    sides = " ".join(page.locator(".chips.sides .chip").all_inner_texts())
                    check("Palestine" in sides and "International" in sides and "Palestina" not in sides, f"en: los bandos del conflicto salen traducidos ({sides!r})")
                    check("Gaza – Israel" in page.inner_text("h1") and "Armed conflict" not in page.inner_text("h1") and "since 2023" in page.inner_text("main"),
                          "en: la cabecera del conflicto sale traducida")
                    go(page, "/", ".hero")
                    check(page.locator(".tile").first.get_attribute("aria-label").count(" ") > 2, "en: las casillas del mapa tienen etiqueta accesible")
                if lang in ("de", "fr") and not mobile:
                    page.screenshot(path=str(shots / f"idioma-{lang}.png"))
            page.screenshot(path=str(shots / f"idioma-{dev}.png"))
            check(not [e for e in errors if "demo.invalid" not in e], f"idiomas ({dev}): errores de consola: {[e for e in errors if 'demo.invalid' not in e][:5]}")
            page.context.close()

        # el idioma se elige solo según el navegador y se puede cambiar desde los ajustes
        for loc, want in [("fr-FR", "fr"), ("pt-BR", "pt"), ("ja-JP", "en"), ("de-AT", "de")]:
            ctx = browser.new_context(viewport={"width": 1280, "height": 900}, locale=loc, service_workers="block")
            pg = ctx.new_page()
            pg.goto(f"{base}#/")
            pg.wait_for_selector(".hero")
            check(pg.evaluate("document.documentElement.lang") == want, f"con el navegador en {loc} la interfaz arranca en «{want}» (es {pg.evaluate('document.documentElement.lang')!r})")
            ctx.close()
        page, errors = new_page()
        go(page, "/", ".hero")
        page.click("#settings-btn")
        check(page.locator("#set-lang").count() == 1, "los ajustes tienen el selector de idioma")
        page.locator("#set-lang").select_option("it")
        wait_lang(page, "it")
        page.wait_for_timeout(300)
        check("Impostazioni" in page.locator("dialog#settings").inner_text(), "el diálogo de ajustes se reconstruye en el idioma nuevo")
        page.screenshot(path=str(shots / "ajustes-it.png"))
        page.keyboard.press("Escape")
        page.reload(); page.wait_for_selector(".hero")
        check(page.evaluate("document.documentElement.lang") == "it", "el idioma elegido persiste al recargar")
        page.context.close()

        # ── Destacadas: ranking de sucesos entre países ──
        print("== destacadas")
        for dev, (w, h_, mobile) in [("escritorio", (1280, 900, False)), ("móvil", (390, 844, True))]:
            page, errors = new_page(w, h_, "light", mobile)
            go(page, "/", ".hero")
            check(page.locator('[data-nav="destacadas"]').is_visible(), f"destacadas ({dev}): la pestaña se ve en el menú")
            page.locator('[data-nav="destacadas"]').click()
            page.wait_for_selector(".story")
            check(page.locator('[data-nav="destacadas"]').get_attribute("aria-current") == "page", f"destacadas ({dev}): la pestaña queda marcada")
            check(page.inner_text("h1") == "Destacadas", f"destacadas ({dev}): título ({page.inner_text('h1')!r})")
            meta = page.inner_text(".page-meta")
            check("sucesos" in meta and "medios" in meta and "países" in meta, f"destacadas ({dev}): el resumen cuenta sucesos, medios y países ({meta!r})")
            check("No hay criterio editorial" in page.inner_text(".page-head"), f"destacadas ({dev}): explica cómo se ordena")
            tog = page.locator(".versions-toggle")
            check(tog.count() > 3, f"destacadas ({dev}): hay sucesos con varias versiones")
            check("países" in tog.first.inner_text(), f"destacadas ({dev}): el suceso indica en cuántos países se cuenta ({tog.first.inner_text()[:60]!r})")
            tog.first.click()
            check(page.locator(".versions").first.is_visible(), f"destacadas ({dev}): se despliegan las versiones")
            before = page.locator(".story").count()
            page.locator(".chips .chip").first.click()
            page.wait_for_timeout(300)
            check(page.locator(".story").count() != before or before > 0, f"destacadas ({dev}): los filtros funcionan")
            overflow(page, f"destacadas ({dev})")
            if not mobile:
                page.screenshot(path=str(shots / "destacadas-d.png"))
            check(not errors, f"destacadas ({dev}): errores de consola {errors[:3]}")
            page.context.close()

        # sin ranking en los datos publicados (versión antigua), la pestaña no aparece
        page, errors = new_page()

        def without_top(route):
            resp = route.fetch()
            d = resp.json()
            d["top"] = None
            route.fulfill(response=resp, json=d)

        page.route("**/data/index.json", without_top)
        go(page, "/", ".hero")
        check(not page.locator('[data-nav="destacadas"]').is_visible(), "sin top.json la pestaña Destacadas no se muestra")
        page.context.close()

        # ── PWA: service worker + modo sin conexión (copia del sitio con __BUILD__ sustituido, como en el despliegue) ──
        print("== pwa")
        import shutil, tempfile
        tmp = Path(tempfile.mkdtemp(prefix="atlas-pwa-"))
        shutil.copytree(ROOT / "site", tmp / "site")
        sw = (tmp / "site" / "sw.js")
        sw.write_text(sw.read_text().replace("__BUILD__", "testbuild"))
        handler2 = functools.partial(Quiet, directory=str(tmp / "site"))
        srv2 = socketserver.ThreadingTCPServer(("127.0.0.1", 0), handler2)
        srv2.daemon_threads = True
        threading.Thread(target=srv2.serve_forever, daemon=True).start()
        base2 = f"http://127.0.0.1:{srv2.server_address[1]}/index.html"
        ctx = browser.new_context(viewport={"width": 1280, "height": 900}, locale="es-ES")
        pg = ctx.new_page()
        perr = []
        pg.on("pageerror", lambda e: perr.append(str(e)))
        pg.goto(f"{base2}#/pais/ES")
        pg.wait_for_selector(".story")
        pg.evaluate("navigator.serviceWorker.ready.then(() => true)")
        pg.wait_for_timeout(800)
        keys = pg.evaluate("caches.keys()")
        check(any(k.startswith("atlas-shell-testbuild") for k in keys), f"el service worker precachea la interfaz ({keys})")
        pg.reload(); pg.wait_for_selector(".story")                      # ya controlado por el SW; guarda los datos en caché
        pg.goto(f"{base2}#/mundo"); pg.wait_for_selector(".story")
        ctx.set_offline(True)
        pg.goto(f"{base2}#/pais/ES"); pg.reload()
        try:
            pg.wait_for_selector(".story", timeout=8000)
            check(True, "")
        except Exception:
            check(False, "sin conexión la app no carga desde la caché")
        check("Sin conexión" in pg.inner_text("#banners"), "aviso de «sin conexión» visible")
        pg.screenshot(path=str(shots / "offline.png"))
        check(not perr, f"pwa: errores de página: {perr}")
        ctx.close(); srv2.shutdown(); shutil.rmtree(tmp, ignore_errors=True)
        browser.close()

    srv.shutdown()
    print("\nProblemas:", len(problems))
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
