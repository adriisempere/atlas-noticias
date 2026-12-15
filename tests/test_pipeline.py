import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from email.utils import format_datetime
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from atlas import config as config_mod  # noqa: E402
from atlas.build import BuildError, Pipeline, markdown_summary, write_outputs  # noqa: E402
from atlas.config import ConfigError  # noqa: E402

os.environ["no_proxy"] = "*"      # el servidor de pruebas es local; que no pase por ningún proxy
os.environ["NO_PROXY"] = "*"

NOW = time.time()
STATE = {"alpha_ok": True, "down": False}
PORT = 0


def rfc(hours_ago: float) -> str:
    return format_datetime(datetime.fromtimestamp(NOW - hours_ago * 3600, tz=timezone.utc), usegmt=True)


def rss(items: list[str]) -> bytes:
    return ('<?xml version="1.0" encoding="utf-8"?><rss version="2.0"><channel><title>t</title>'
            + "".join(items) + "</channel></rss>").encode()


def item(title, link, hours=1.0, extra="", date=True, summary=""):
    d = f"<pubDate>{rfc(hours)}</pubDate>" if date else ""
    return (f"<item><title>{escape(title)}</title><link>{escape(link)}</link>"
            f"<description>{escape(summary)}</description>{d}{extra}</item>")


def gsrc(host, name):
    return f'<source url="http://{host}:{PORT}">{name}</source>'


STORM = "Fuerte tormenta provoca inundaciones en el sur del país"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):  # silencio
        pass

    def send(self, code, body=b"", ctype="application/xml"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if STATE["down"]:
            return self.send(500)
        if u.path == "/alpha/rss.xml":
            if not STATE["alpha_ok"]:
                return self.send(500)
            return self.send(200, rss([
                item(STORM, "https://alpha.example/a1", 1),
                item("Partido de deportes suspendido por la tormenta", "https://alpha.example/a2", 2),
                item("Noticia antigua de hace diez días", "https://alpha.example/old", 240),
                item("Noticia sin fecha", "https://alpha.example/nodate", date=False),
                item(STORM, "https://alpha.example/a1?utm_source=newsletter", 1),       # duplicado con tracking
                item("Economía: los tipos de interés se mantienen", "https://alpha.example/economia/tipos", 3,
                     extra="<category>Economía</category>"),
            ]))
        if u.path == "/beta/rss.xml":
            return self.send(500)
        if u.path == "/gamma/rss.xml":
            return self.send(200, b"<!DOCTYPE html><html><body>Please enable JavaScript</body></html>", "text/html")
        if u.path == "/gn":                                     # titulares por país
            return self.send(200, rss([
                item("Segunda noticia de Alpha - Alpha Diario", "https://news.google.com/rss/articles/g1", 2,
                     extra=gsrc("127.0.0.1", "Alpha Diario")),
                item("Un medio regional informa de algo local - Otro Medio", "https://news.google.com/rss/articles/g2", 4,
                     extra='<source url="https://otromedio.example.org">Otro Medio</source>'),
            ]))
        if u.path == "/gn/search":
            query = q.get("q", [""])[0]
            host = query.split("site:")[1].split()[0] if "site:" in query else ""
            name = {"127.0.0.1": "Alpha Diario", "127.0.0.2": "Beta Diario"}.get(host, host)
            if "(tormenta)" in query:                                    # complemento de conflicto
                title = {"127.0.0.1": "Alpha: alerta por tormenta en la costa",
                         "127.0.0.2": "Tormenta deja miles de afectados en la región"}.get(host)
                items = [item(f"{title} - {name}", f"https://news.google.com/rss/articles/s-{host}", 2,
                              extra=gsrc(host, name))] if title else []
                return self.send(200, rss(items))
            if host == "127.0.0.2":                                     # red de seguridad de Beta
                return self.send(200, rss([
                    item(f"{STORM} - Beta Diario", "https://news.google.com/rss/articles/b1", 1.5, extra=gsrc(host, name)),
                    item("Beta publica un reportaje de cultura - Beta Diario", "https://news.google.com/rss/articles/b2", 5,
                         extra=gsrc(host, name)),
                ]))
            if host == "127.0.0.1":                                     # red de seguridad de Alpha
                return self.send(200, rss([item("Alpha vía Google News - Alpha Diario", "https://news.google.com/rss/articles/a9", 1,
                                                extra=gsrc(host, name))]))
            return self.send(200, rss([]))
        self.send(404)


def make_config(tmp: Path):
    p = f":{PORT}"
    (tmp / "settings.toml").write_text(f"""
[fetch]
timeout_seconds = 5
max_workers = 4
max_per_host = 2
retries = 0
stale_hours = 36
max_total_seconds = 60
[content]
max_age_days = 7
max_per_source = 30
[ranking]
cluster_threshold = 0.30
[google_news]
enabled = true
base = "http://127.0.0.1{p}/gn"
country_min_items = 14
conflict_min_items = 8
[site]
name = "Test"
""")
    (tmp / "sources.toml").write_text(f"""
[sources]
alpha = {{ name = "Alpha Diario", country = "XX", lang = "es", kind = "private", site = "http://127.0.0.1{p}", feeds = ["http://127.0.0.1{p}/alpha/rss.xml"] }}
beta  = {{ name = "Beta Diario",  country = "XX", lang = "es", kind = "public",  site = "http://127.0.0.2{p}", feeds = ["http://127.0.0.2{p}/beta/rss.xml"] }}
gamma = {{ name = "Gamma",        country = "XX", lang = "es", kind = "state",   site = "http://127.0.0.3{p}", feeds = ["http://127.0.0.3{p}/gamma/rss.xml"], gnews = false }}
""")
    (tmp / "countries.toml").write_text("""
regions = ["América"]
[world]
name = "Mundo"
sources = ["alpha"]
[countries]
XX = { name = "Equis", region = "América", lang = "es", tile = [0, 0], sources = ["alpha", "beta", "gamma"] }
""")
    (tmp / "conflicts.toml").write_text("""
[conflicts.cx]
name = "Tormenta X"
since = 2026
region = "América"
summary = "Conflicto de prueba."
countries = ["XX"]
keywords = ["tormenta"]
exclude = ["deportes"]
query = "tormenta"
sides = [
  { id = "s1", label = "Lado uno", color = "a" },
  { id = "s2", label = "Lado dos", color = "b" },
  { id = "n",  label = "Neutral",  color = "n", neutral = true },
]
sources = [
  { source = "alpha", side = "s1" },
  { source = "beta",  side = "s2" },
  { source = "gamma", side = "n" },
]
""")


def quiet(*_a, **_k):
    pass


class PipelineE2E(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        global PORT
        cls.srv = ThreadingHTTPServer(("0.0.0.0", 0), Handler)
        PORT = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.tmp = Path(tempfile.mkdtemp(prefix="atlas-test-"))
        make_config(cls.tmp)
        cls.cfg = config_mod.load(cls.tmp)
        cls.cache = cls.tmp / "cache"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def run_pipe(self, cache=None, **kw):
        STATE.update(alpha_ok=True, down=False)
        STATE.update(kw.pop("state", {}))
        return Pipeline(self.cfg, cache_dir=cache if cache is not None else self.cache, now=NOW, log=quiet, **kw).run()

    # ── primera ejecución: alpha ok, beta caído (red de seguridad), gamma devuelve HTML ──
    def test_1_normal_run(self):
        shutil.rmtree(self.cache, ignore_errors=True)
        out = self.run_pipe()
        status = {s["id"]: s["status"] for s in out["sources.json"]["sources"]}
        self.assertEqual(status, {"alpha": "ok", "beta": "fallback", "gamma": "error"})
        self.assertIn("HTML", " ".join(f["error"] for s in out["sources.json"]["sources"] if s["id"] == "gamma" for f in s["feeds"]))

        xx = out["countries/XX.json"]
        titles = [a["title"] for a in xx["articles"]]
        self.assertEqual(titles.count(STORM), 2, titles)              # alpha (directo) + beta (Google News), una vez cada uno
        self.assertNotIn("Noticia antigua de hace diez días", titles)  # fuera de la ventana de 7 días
        nodate = next(a for a in xx["articles"] if a["title"] == "Noticia sin fecha")
        self.assertTrue(nodate.get("nodate"))
        beta = [a for a in xx["articles"] if a["source"] == "beta"]
        self.assertTrue(beta and all(a.get("via") == "gnews" for a in beta))
        self.assertTrue(all("Beta Diario" not in a["title"] for a in xx["articles"]), "debe quitarse el « - Medio» de los titulares")
        # el titular que viene de Google News con editor conocido se asigna a su medio (por dominio)
        seg = next(a for a in xx["articles"] if a["title"] == "Segunda noticia de Alpha")
        self.assertEqual(seg["source"], "alpha")
        # editor desconocido -> medio dinámico de tipo «unknown»
        dyn = next(a for a in xx["articles"] if a["title"].startswith("Un medio regional"))
        self.assertTrue(dyn["source"].startswith("g-"))
        self.assertEqual(xx["sources"][dyn["source"]]["kind"], "unknown")
        # Google News: sin resumen cuando solo trae el nombre del medio
        self.assertTrue(all(a.get("summary", "x" * 40) != "Beta Diario" for a in xx["articles"]))
        self.assertTrue(all(len(a.get("summary", "x" * 40)) >= 40 for a in xx["articles"] if a.get("via") == "gnews"))
        # categoría por URL/etiqueta
        eco = next(a for a in xx["articles"] if a["title"].startswith("Economía:"))
        self.assertEqual(eco["category"], "economia")
        # agrupación: el mismo titular en dos medios => un grupo de 2 medios que además sube en el ranking
        storm = [a for a in xx["articles"] if a["title"] == STORM]
        self.assertEqual({a["csize"] for a in storm}, {2})
        self.assertEqual(len({a["cluster"] for a in storm}), 1)
        self.assertEqual(xx["articles"][0]["title"], STORM)
        scores = [a["score"] for a in xx["articles"]]
        self.assertEqual(scores, sorted(scores, reverse=True))
        # sin enlaces ni imágenes inseguros
        for a in xx["articles"]:
            self.assertTrue(a["url"].startswith(("http://", "https://")))
            self.assertTrue(a.get("image", "https://").startswith("https://"))

        idx = out["index.json"]
        self.assertEqual((idx["stats"]["countries"], idx["stats"]["conflicts"], idx["stats"]["sources"]), (1, 1, 3))
        self.assertEqual(idx["stats"]["sources_failed"], 1)
        self.assertEqual(idx["countries"][0]["sources_ok"], 2)
        self.assertEqual(idx["countries"][0]["conflicts"], ["cx"])
        self.assertEqual(out["world.json"]["articles"][0]["category"] in ("internacional", "economia", "general", "sociedad"), True)
        # «Destacadas»: se genera en ejecuciones completas y cada noticia tiene su medio descrito
        top = out["top.json"]
        self.assertEqual(top["code"], "TOP")
        self.assertTrue(top["articles"])
        self.assertTrue(all(a["source"] in top["sources"] for a in top["articles"]))
        self.assertEqual(idx["top"]["count"], len(top["articles"]))

    def test_2_conflict_sides_filters_and_cross(self):
        out = self.run_pipe()
        cx = out["conflicts/cx.json"]
        arts = cx["articles"]
        self.assertTrue(arts)
        for a in arts:
            self.assertIn("tormenta", a["title"].lower(), a["title"])      # filtro por palabras clave
            self.assertNotIn("deportes", a["title"].lower())               # exclusión
        by_side = {}
        for a in arts:
            by_side.setdefault(a["side"], set()).add(a["source"])
        self.assertEqual(by_side, {"s1": {"alpha"}, "s2": {"beta"}})        # cada medio, en su bando
        titles = {a["title"] for a in arts}
        self.assertIn("Tormenta deja miles de afectados en la región", titles)   # complemento por búsqueda
        side = {s["id"]: s for s in out["index.json"]["conflicts"][0]["sides"]}
        self.assertEqual(side["s1"]["sources"], 1)
        self.assertEqual(side["n"]["count"], 0)
        self.assertEqual(out["index.json"]["conflicts"][0]["cross"], 1)    # mismo suceso contado por los dos bandos
        self.assertTrue(side["s2"]["latest"]["title"])

    def test_3_stale_cache_when_feed_breaks(self):
        shutil.rmtree(self.cache, ignore_errors=True)
        self.run_pipe()                                                    # rellena la caché
        out = self.run_pipe(state={"alpha_ok": False})                     # alpha empieza a fallar
        status = {s["id"]: s["status"] for s in out["sources.json"]["sources"]}
        self.assertEqual(status["alpha"], "stale")
        self.assertIn(STORM, [a["title"] for a in out["countries/XX.json"]["articles"] if a["source"] == "alpha"])

    def test_4_fallback_when_feed_breaks_and_no_cache(self):
        out = self.run_pipe(cache=self.tmp / "cache-fresh", state={"alpha_ok": False})
        status = {s["id"]: s["status"] for s in out["sources.json"]["sources"]}
        self.assertEqual(status["alpha"], "fallback")
        self.assertIn("Alpha vía Google News", [a["title"] for a in out["countries/XX.json"]["articles"]])

    def test_5_everything_down_raises(self):
        with self.assertRaises(BuildError):
            self.run_pipe(cache=self.tmp / "cache-empty", state={"down": True})

    def test_6_only_and_outputs(self):
        out = self.run_pipe(only={"XX"})
        self.assertIn("countries/XX.json", out)
        self.assertNotIn("world.json", out)
        self.assertNotIn("top.json", out)                                  # el ranking global solo tiene sentido con todos los países
        self.assertIsNone(out["index.json"]["top"])
        out = self.run_pipe(only={"cx"})
        self.assertEqual(out["index.json"]["stats"]["countries"], 0)
        self.assertIn("conflicts/cx.json", out)

    def test_7_write_is_atomic_and_summary(self):
        out = self.run_pipe()
        d = self.tmp / "site-data"
        write_outputs(out, d)
        write_outputs(out, d)                                              # reescribir sustituye, no mezcla
        self.assertFalse((self.tmp / "site-data.tmp").exists())
        idx = json.loads((d / "index.json").read_text("utf-8"))
        self.assertEqual(idx["version"], 1)
        self.assertTrue((d / "countries" / "XX.json").exists())
        md = markdown_summary(out)
        self.assertIn("Gamma", md)
        self.assertIn("Beta Diario", md)
        self.assertNotIn("|  |", md)


class ConfigTests(unittest.TestCase):
    def test_real_config_is_valid_and_consistent(self):
        cfg = config_mod.load(ROOT / "config")
        self.assertGreaterEqual(len(cfg.countries), 60)
        self.assertGreaterEqual(len(cfg.conflicts), 6)
        used = {s for c in cfg.countries.values() for s in c.sources} | set(cfg.world_sources) \
            | {e.source for c in cfg.conflicts.values() for e in c.sources}
        self.assertEqual(set(cfg.sources) - used, set(), "medios definidos pero sin usar")
        for c in cfg.conflicts.values():
            real_sides = [s for s in c.sides if not s.neutral]
            self.assertGreaterEqual(len(real_sides), 2, c.id)
            for s in real_sides:                                            # ambos lados con medios propios
                self.assertTrue([e for e in c.sources if e.side == s.id], f"{c.id}: el bando {s.id} no tiene medios")
        for sid, s in cfg.sources.items():
            self.assertTrue(s.domain, sid)
            urls = [f.url for f in s.feeds]
            self.assertEqual(len(urls), len(set(urls)), sid)
        for c in cfg.countries.values():
            self.assertTrue(c.sources, f"{c.code} sin medios")

    def test_errors_are_reported_together(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            (tmp / "settings.toml").write_text("")
            (tmp / "sources.toml").write_text('[sources]\na = { name = "A", country = "XX", lang = "es", kind = "weird", site = "ftp://a", feeds = ["gopher://x"] }\n')
            (tmp / "countries.toml").write_text('[countries]\nXX = { name = "X", region = "R", lang = "es", tile = [0,0], sources = ["a", "ghost"] }\nYY = { name = "Y", region = "R", lang = "es", tile = [0,0], sources = [] }\n')
            (tmp / "conflicts.toml").write_text("")
            with self.assertRaises(ConfigError) as cm:
                config_mod.load(tmp)
            msg = str(cm.exception)
            for needle in ("kind", "ghost", "casilla", "http(s)"):
                self.assertIn(needle, msg)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class DemoOnRealConfig(unittest.TestCase):
    def test_full_pipeline_with_demo_data(self):
        from atlas.demo import make_getter
        cfg = config_mod.load(ROOT / "config")
        now = time.time()
        out = Pipeline(cfg, getter=make_getter(cfg, now), now=now, log=quiet).run()
        idx = out["index.json"]
        self.assertEqual(idx["stats"]["countries"], len(cfg.countries))
        self.assertEqual(idx["stats"]["conflicts"], len(cfg.conflicts))
        empty = [c["code"] for c in idx["countries"] if c["count"] == 0]
        self.assertEqual(empty, [])
        self.assertTrue(all(c["cross"] > 0 for c in idx["conflicts"]), "cada conflicto debería tener sucesos cubiertos por ambos lados")
        for c in idx["conflicts"]:
            for s in c["sides"]:
                self.assertGreater(s["count"], 0, f"{c['id']}/{s['id']}")
        self.assertGreater(idx["stats"]["sources_ok"], 0.9 * idx["stats"]["sources"])
        self.assertTrue(idx["world_top"])
        top = out["top.json"]
        self.assertGreater(idx["top"]["events"], 5)
        self.assertGreater(idx["top"]["countries"], 3)                     # el ranking mezcla países distintos
        self.assertLessEqual(idx["top"]["events"], 120)
        summary = out["sources.json"]["summary"]
        self.assertIn("fallback", summary)                                 # los caídos usan Google News
        self.assertTrue(idx["site"]["demo"] in (False, True))
        # tamaño razonable de cada fichero (se sirve a móviles)
        for rel, obj in out.items():
            self.assertLess(len(json.dumps(obj, ensure_ascii=False)), 600_000, rel)
        # ningún artículo sin los campos obligatorios
        for rel, obj in out.items():
            if rel.startswith(("countries/", "conflicts/")) or rel in ("world.json", "top.json"):
                for a in obj["articles"]:
                    for k in ("id", "title", "url", "source", "published", "category", "score", "lang"):
                        self.assertIn(k, a, rel)
                    self.assertIn(a["source"], obj["sources"], rel)


if __name__ == "__main__":
    unittest.main()
