"""Traducción opcional en el pipeline: proveedores, caché, tope mensual y tolerancia a fallos."""

import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from atlas import config as config_mod  # noqa: E402
from atlas.build import Pipeline  # noqa: E402
from atlas.translate import Translator, apply_to_outputs, key_of  # noqa: E402

os.environ["no_proxy"] = "*"
os.environ["NO_PROXY"] = "*"

STATE = {"mode": "ok", "requests": [], "auth": []}


def quiet(*_a, **_k):
    pass


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        STATE["requests"].append((self.path, body))
        STATE["auth"].append(self.headers.get("Authorization"))
        mode = STATE["mode"]

        def send(code, obj):
            raw = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        if mode == "quota":
            return send(456, {"message": "Quota exceeded"})
        if self.path == "/v2/translate":
            texts = body["text"]
            if mode == "short":
                texts = texts[:-1]
            return send(200, {"translations": [{"detected_source_language": "XX", "text": f"[{body['target_lang']}] {t}"} for t in texts]})
        if self.path == "/translate":
            qs = body["q"]
            return send(200, {"translatedText": [f"[{body['target']}] {t}" for t in qs]})
        send(404, {})


def art(i, title, lang, score):
    return {"id": f"a{i}", "title": title, "url": f"https://x.test/{i}", "source": "s", "published": "2026-12-02T10:00:00Z",
            "category": "general", "score": score, "lang": lang}


def outputs_fixture():
    return {
        "countries/UA.json": {"code": "UA", "articles": [art(1, "Заголовок один", "uk", 90), art(2, "Hello headline", "en", 80),
                                                         art(3, "Titular en español", "es", 99), art(4, "Заголовок два", "uk", 10),
                                                         art(5, "Troisième titre", "fr", 5)]},
        "conflicts/c.json": {"id": "c", "articles": [art(6, "Заголовок один", "uk", 70), art(7, "Dritte Schlagzeile", "de", 60)]},
        "world.json": {"code": "WORLD", "articles": [art(8, "World news", "en", 50)]},
        "index.json": {"stats": {}},
    }


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.port}"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def setUp(self):
        STATE.update(mode="ok", requests=[], auth=[])
        self.tmp = Path(tempfile.mkdtemp(prefix="atlas-tr-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.cache = self.tmp / "translations.json"

    def libre(self, **cfg):
        s = {"translate": {"provider": "libretranslate", "endpoint": self.url, "target": "es", "per_scope": 2, **cfg}}
        return Translator(s, cache_path=self.cache, env={}, log=quiet)

    def deepl(self, key="k:fx", **cfg):
        s = {"translate": {"provider": "deepl", "endpoint": self.url, "target": "es", "per_scope": 2, **cfg}}
        return Translator(s, cache_path=self.cache, env={"TRANSLATE_API_KEY": key}, log=quiet)


class Providers(Base):
    def test_off_by_default_and_without_credentials(self):
        self.assertFalse(Translator({}, env={}, log=quiet).enabled)
        self.assertFalse(Translator({"translate": {"provider": ""}}, env={"TRANSLATE_API_KEY": "x"}, log=quiet).enabled)
        self.assertFalse(Translator({"translate": {"provider": "deepl"}}, env={}, log=quiet).enabled)           # sin clave
        self.assertFalse(Translator({"translate": {"provider": "libretranslate"}}, env={}, log=quiet).enabled)  # sin endpoint
        msgs = []
        t = Translator({"translate": {"provider": "google"}}, env={"TRANSLATE_API_KEY": "x"}, log=msgs.append)
        self.assertFalse(t.enabled)
        self.assertTrue(any("desconocido" in m for m in msgs))
        out = outputs_fixture()
        self.assertEqual(apply_to_outputs(Translator({}, env={}, log=quiet), out, quiet), 0)
        self.assertNotIn("tr", out["countries/UA.json"]["articles"][0])
        self.assertEqual(STATE["requests"], [])

    def test_libretranslate_translates_only_top_foreign_headlines_once(self):
        out = outputs_fixture()
        tr = self.libre()
        n = apply_to_outputs(tr, out, quiet)
        ua = {a["id"]: a for a in out["countries/UA.json"]["articles"]}
        self.assertEqual(ua["a1"]["tr"], "[es] Заголовок один")
        self.assertEqual(ua["a2"]["tr"], "[es] Hello headline")
        self.assertNotIn("tr", ua["a3"], "lo que ya está en español no se traduce")
        self.assertNotIn("tr", ua["a4"], "fuera del top por ámbito (per_scope=2)")
        self.assertNotIn("tr", ua["a5"])
        self.assertEqual(out["countries/UA.json"]["tr_lang"], "es")
        self.assertEqual(out["world.json"]["tr_lang"], "es")
        self.assertNotIn("tr_lang", out["index.json"])
        # el mismo titular en otro ámbito (conflicto) reutiliza la traducción; no se envía dos veces
        sent = [t for _, b in STATE["requests"] for t in b["q"]]
        self.assertEqual(sent.count("Заголовок один"), 1)
        self.assertEqual(out["conflicts/c.json"]["articles"][0]["tr"], "[es] Заголовок один")
        self.assertEqual(n, sum(1 for o in out.values() for a in o.get("articles", []) if "tr" in a))
        self.assertTrue(self.cache.exists())
        # segunda ejecución: todo sale de la caché, cero peticiones
        STATE["requests"].clear()
        out2 = outputs_fixture()
        apply_to_outputs(self.libre(), out2, quiet)
        self.assertEqual(STATE["requests"], [])
        self.assertEqual(out2["countries/UA.json"]["articles"][0]["tr"], "[es] Заголовок один")

    def test_deepl_headers_and_endpoint_choice(self):
        out = outputs_fixture()
        apply_to_outputs(self.deepl(key="secret-key:fx"), out, quiet)
        self.assertEqual(STATE["auth"][0], "DeepL-Auth-Key secret-key:fx")
        self.assertEqual(STATE["requests"][0][0], "/v2/translate")
        self.assertEqual(STATE["requests"][0][1]["target_lang"], "ES")
        self.assertTrue(out["countries/UA.json"]["articles"][0]["tr"].startswith("[ES] "))
        # sin endpoint explícito: clave gratuita (:fx) -> api-free, si no -> api.deepl.com; en/pt llevan variante regional
        seen = []
        for key, target, want_url, want_lang in [("abc:fx", "es", "https://api-free.deepl.com/v2/translate", "ES"),
                                                 ("abc", "en", "https://api.deepl.com/v2/translate", "EN-GB"),
                                                 ("abc", "pt", "https://api.deepl.com/v2/translate", "PT-PT")]:
            t = Translator({"translate": {"provider": "deepl", "target": target}}, env={"TRANSLATE_API_KEY": key},
                           post=lambda url, payload, headers, timeout: seen.append((url, payload["target_lang"])) or [], log=quiet)
            t._deepl(["x"])
            self.assertEqual(seen[-1], (want_url, want_lang))

    def test_monthly_budget_stops_in_priority_order_and_warns_once(self):
        msgs = []
        s = {"translate": {"provider": "libretranslate", "endpoint": self.url, "target": "es", "monthly_chars": 20}}
        tr = Translator(s, cache_path=self.cache, env={}, log=msgs.append)
        wanted = [("12345678", "en"), ("1234567890", "en"), ("abcdefghijkl", "en")]
        self.assertEqual(tr.translate_many(wanted), 2)             # 8 + 10 = 18 ≤ 20; el tercero (12) ya no cabe
        self.assertEqual(tr.chars, 18)
        self.assertIsNone(tr.lookup("abcdefghijkl", "en"))
        tr.translate_many([("abcdefghijkl", "en")])
        self.assertEqual(sum("tope mensual" in m for m in msgs), 1)

    def test_month_rollover_resets_the_counter_but_keeps_translations(self):
        tr = self.libre(monthly_chars=100)
        tr.translate_many([("Hello world", "en")])
        tr.save()
        data = json.loads(self.cache.read_text())
        data["month"] = "2020-01"
        data["chars"] = 99
        self.cache.write_text(json.dumps(data))
        again = Translator({"translate": {"provider": "libretranslate", "endpoint": self.url, "target": "es", "monthly_chars": 100}},
                           cache_path=self.cache, env={}, now=time.time(), log=quiet)
        self.assertEqual(again.chars, 0)
        self.assertEqual(again.lookup("Hello world", "en"), "[es] Hello world")

    def test_changing_target_language_discards_the_cache(self):
        tr = self.libre()
        tr.translate_many([("Hello world", "en")])
        tr.save()
        fr = Translator({"translate": {"provider": "libretranslate", "endpoint": self.url, "target": "fr"}}, cache_path=self.cache, env={}, log=quiet)
        self.assertIsNone(fr.lookup("Hello world", "en"))

    def test_provider_errors_never_raise_and_stop_further_calls(self):
        STATE["mode"] = "quota"
        msgs = []
        tr = Translator({"translate": {"provider": "deepl", "endpoint": self.url, "batch_size": 1}}, cache_path=self.cache,
                        env={"TRANSLATE_API_KEY": "k"}, log=msgs.append)
        self.assertEqual(tr.translate_many([("One headline", "en"), ("Two headline", "en"), ("Three headline", "en")]), 0)
        self.assertEqual(len(STATE["requests"]), 1, "tras un rechazo por cuota no se insiste")
        self.assertTrue(tr.stopped)
        self.assertTrue(any("rechazó" in m for m in msgs))
        out = outputs_fixture()
        self.assertEqual(apply_to_outputs(tr, out, quiet), 0)        # sigue sin romper nada
        STATE["mode"] = "short"                                      # respuesta con menos elementos de los enviados
        bad = self.deepl()
        self.assertEqual(bad.translate_many([("A headline", "en"), ("B headline", "en")]), 0)
        self.assertTrue(bad.stopped)

    def test_unreachable_server_is_not_fatal(self):
        tr = Translator({"translate": {"provider": "libretranslate", "endpoint": "http://127.0.0.1:1", "timeout_seconds": 2}},
                        cache_path=self.cache, env={}, log=quiet)
        self.assertEqual(tr.translate_many([("Hello world", "en")]), 0)
        self.assertTrue(tr.stopped)


class InPipeline(Base):
    def test_pipeline_adds_translations_and_survives_translator_crashes(self):
        from atlas.demo import make_getter
        cfg = config_mod.load(ROOT / "config")
        now = time.time()
        tr = Translator({"translate": {"provider": "libretranslate", "endpoint": self.url, "target": "es", "per_scope": 5}},
                        cache_path=self.cache, env={}, log=quiet)
        out = Pipeline(cfg, getter=make_getter(cfg, now), now=now, log=quiet, only={"UA"}, translator=tr).run()
        ua = out["countries/UA.json"]
        self.assertEqual(ua["tr_lang"], "es")
        translated = [a for a in ua["articles"] if "tr" in a]
        self.assertTrue(translated, "el país con prensa en otros idiomas debería tener titulares traducidos")
        self.assertTrue(all(a["tr"].startswith("[es] ") and a["lang"] != "es" for a in translated))
        self.assertLessEqual(len(translated), 5 + 8, "solo el top de cada ámbito (más repetidos por clúster)")

        class Boom(Translator):
            def translate_many(self, wanted):
                raise RuntimeError("explotó")

        msgs = []
        boom = Boom({"translate": {"provider": "libretranslate", "endpoint": self.url}}, env={}, log=quiet)
        out = Pipeline(cfg, getter=make_getter(cfg, now), now=now, log=msgs.append, only={"ES"}, translator=boom).run()
        self.assertIn("countries/ES.json", out)
        self.assertTrue(any("se omite la traducción" in m for m in msgs))

    def test_default_pipeline_translates_nothing(self):
        from atlas.demo import make_getter
        cfg = config_mod.load(ROOT / "config")
        now = time.time()
        out = Pipeline(cfg, getter=make_getter(cfg, now), now=now, log=quiet, only={"UA"}, cache_dir=self.tmp / "feeds").run()
        self.assertFalse(any("tr" in a for a in out["countries/UA.json"]["articles"]))
        self.assertNotIn("tr_lang", out["countries/UA.json"])
        self.assertFalse((self.tmp / "translations.json").exists())


class Secrets(Base):
    def test_api_key_never_reaches_outputs_cache_or_logs(self):
        from atlas.demo import make_getter
        secret = "SUPER-SECRET-KEY-0123456789:fx"
        cfg = config_mod.load(ROOT / "config")
        now = time.time()
        msgs = []
        for mode in ("ok", "quota"):                       # también en el camino de error (los mensajes de error no deben incluirla)
            STATE["mode"] = mode
            tr = Translator({"translate": {"provider": "deepl", "endpoint": self.url, "target": "es", "per_scope": 5}},
                            cache_path=self.cache, env={"TRANSLATE_API_KEY": secret}, log=msgs.append)
            out = Pipeline(cfg, getter=make_getter(cfg, now), now=now, log=msgs.append, only={"UA"}, translator=tr).run()
            blob = json.dumps(out, ensure_ascii=False)
            self.assertNotIn(secret, blob, f"la clave aparece en los datos publicados ({mode})")
            self.assertNotIn("SUPER-SECRET", blob)
        self.assertNotIn(secret, self.cache.read_text(encoding="utf-8"), "la clave aparece en la caché de traducciones")
        self.assertFalse(any(secret in m for m in msgs), "la clave aparece en el registro de la ejecución")
        self.assertEqual(STATE["auth"][0], f"DeepL-Auth-Key {secret}", "sí debe viajar, solo en la cabecera al proveedor")


class Misc(unittest.TestCase):
    def test_key_is_stable_and_language_aware(self):
        self.assertEqual(key_of("x", "en"), key_of("x", "en"))
        self.assertNotEqual(key_of("x", "en"), key_of("x", "fr"))


if __name__ == "__main__":
    unittest.main()
