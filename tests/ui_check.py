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

        def go(page, hash_, wait=".page, .empty"):
            page.goto(f"{base}#{hash_}")
            page.wait_for_selector(wait, timeout=15000)
            page.wait_for_timeout(250)

        def overflow(page, name):
            w = page.evaluate("[document.documentElement.scrollWidth, window.innerWidth]")
            check(w[0] <= w[1] + 1, f"{name}: desborde horizontal ({w[0]} > {w[1]})")

        routes = [
            ("home", "/", ".hero"), ("espana", "/pais/ES", ".story"), ("mundo", "/mundo", ".story"),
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

        def first_tr_button(pg):
            return pg.locator(".story .tr-link:has-text('Traducir')").first

        # a) en el dispositivo (API Translator simulada)
        page, errors = new_page()
        page.add_init_script(DEVICE_STUB)
        go(page, "/pais/FR", ".story")
        check(page.locator(".story .tr-link").count() > 5, "los titulares en otro idioma tienen botón «Traducir»")
        title0 = page.locator(".story .story-title a").first.inner_text()
        first_tr_button(page).click()
        page.wait_for_selector(".story.translated", timeout=5000)
        row = page.locator(".story.translated").first
        check(row.locator(".story-title a").inner_text() == "ES:" + title0, "el titular se sustituye por la traducción")
        check(row.locator(".story-orig").inner_text().strip().endswith(title0), "el titular original sigue visible debajo")
        check(row.locator(".tr-tag").count() == 1 and "dispositivo" in (row.locator(".tr-tag").get_attribute("title") or ""),
              "la etiqueta «Traducido» indica que se tradujo en el dispositivo")
        check(row.locator(".tr-link").get_attribute("aria-pressed") == "true" and "Ver original" in row.locator(".tr-link").inner_text(),
              "el botón pasa a «Ver original»")
        page.screenshot(path=str(shots / "traduccion-titular.png"))
        row.locator(".tr-link").click()
        page.wait_for_timeout(100)
        check(page.locator(".story.translated").count() == 0 and page.locator(".story .story-title a").first.inner_text() == title0,
              "«Ver original» restaura el titular")
        # interruptor global y persistencia
        chip = page.locator(".f-row .chip", has_text="Traducir titulares")
        check(chip.count() == 1, "la barra de filtros ofrece «Traducir titulares»")
        chip.click()
        page.wait_for_function("document.querySelectorAll('.story.translated').length >= 3", timeout=8000)
        check(True, "")
        page.screenshot(path=str(shots / "traduccion-auto.png"))
        page.reload(); page.wait_for_selector(".story")
        page.wait_for_function("document.querySelectorAll('.story.translated').length >= 3", timeout=8000)
        check(True, "")
        # versiones de un suceso agrupado: se traducen al desplegar
        tog = page.locator(".versions-toggle").first
        if tog.count():
            tog.click()
            page.wait_for_timeout(400)
            vers = page.locator(".versions:visible li a").first.inner_text()
            check(vers.startswith("ES:"), f"las versiones desplegadas también se traducen ({vers[:30]!r})")
        errs = [e for e in errors if "ZZ" not in e]
        check(not errs, f"traducción en dispositivo: errores de consola: {errs[:5]}")
        page.context.close()

        # b) lo que ya está en el idioma de destino no ofrece traducción; cambiar el destino sí
        page, errors = new_page()
        go(page, "/pais/ES", ".story")
        check(page.locator(".story .tr-link").count() == 0, "los titulares en español no ofrecen traducción al español")
        check(page.locator(".f-row .chip", has_text="Traducir titulares").count() == 0, "sin idiomas ajenos no aparece el interruptor")
        page.click("#settings-btn")
        check(page.get_by_label("Traducir los titulares a", exact=True).count() == 1, "los ajustes permiten elegir el idioma de destino")
        page.get_by_label("Traducir los titulares a", exact=True).select_option("en")
        page.keyboard.press("Escape")
        page.wait_for_timeout(300)
        check(page.locator(".story .tr-link").count() > 5, "al elegir otro idioma de destino aparecen los botones")
        check(not errors, f"idioma de destino: errores de consola: {errors[:5]}")
        page.context.close()

        # c) sin traductor local ni servicio en línea: ayuda con enlace a Google y a Ajustes
        page, errors = new_page()
        go(page, "/pais/FR", ".story")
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

        # e) traducción ya incluida en los datos (la hace el pipeline): no se llama a nadie
        page, errors = new_page()

        def with_server_tr(route):
            resp = route.fetch()
            d = resp.json()
            d["tr_lang"] = "es"
            for a in d["articles"]:
                a["tr"] = "SRV: " + a["title"]
            route.fulfill(response=resp, json=d)

        page.route("**/data/countries/FR.json", with_server_tr)
        go(page, "/pais/FR", ".story")
        t = page.locator(".story .story-title a").first.inner_text()
        first_tr_button(page).click()
        page.wait_for_selector(".story.translated", timeout=5000)
        row = page.locator(".story.translated").first
        check(row.locator(".story-title a").inner_text().startswith("SRV: "), "se usa la traducción incluida en los datos")
        check("servidor" in (row.locator(".tr-tag").get_attribute("title") or ""), "la etiqueta indica que viene ya traducida del servidor")
        page.locator(".f-row .chip", has_text="Traducir titulares").click()
        page.wait_for_function("document.querySelectorAll('.story.translated').length >= 3", timeout=8000)
        check(True, "")
        check(not errors, f"traducción del servidor: errores de consola: {errors[:5]}")
        page.context.close()

        # f) conflicto con prensa en varios idiomas y móvil
        page, errors = new_page(390, 844, "light", True)
        page.add_init_script(DEVICE_STUB)
        go(page, "/conflicto/ucrania-rusia", ".side-col")
        n_btn = page.locator(".story .tr-link").count()
        check(n_btn > 0, "el conflicto ofrece traducir los titulares de cada bando")
        overflow(page, "conflicto con botones de traducción (móvil)")
        page.locator(".story .tr-link:has-text('Traducir')").first.click()
        page.wait_for_selector(".story.translated", timeout=5000)
        overflow(page, "conflicto con titular traducido (móvil)")
        page.screenshot(path=str(shots / "traduccion-movil.png"))
        check(not errors, f"traducción en móvil: errores de consola: {errors[:5]}")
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
