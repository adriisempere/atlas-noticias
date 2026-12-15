"""Traducción de titulares y resúmenes: división en frases, caché, selección por relevancia, tiempo máximo,
tolerancia a fallos y ficheros que lee la web. Se usa un motor falso: el modelo real solo corre en GitHub Actions."""

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import translate_news  # noqa: E402
from atlas import translate as tr  # noqa: E402

TARGETS = ("es", "en", "fr", "de", "pt", "it")


def quiet(*_a, **_k):
    pass


def article(i, lang="en", score=1.0, title=None, summary=None):
    return {"id": f"a{i:03d}", "title": title or f"Headline number {i}", "summary": summary if summary is not None else f"Summary one of {i}. Summary two of {i}.",
            "lang": lang, "score": score, "url": f"https://example.org/{i}"}


def make_data(tmp: Path, articles_by_scope: dict[str, list[dict]], world_top=None, countries=None) -> Path:
    data = tmp / "data"
    for scope, arts in articles_by_scope.items():
        p = data / f"{scope}.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"articles": arts}), "utf-8")
    (data / "index.json").write_text(json.dumps({"world_top": world_top or [], "countries": countries or []}), "utf-8")
    return data


class CountingEngine(tr.FakeEngine):
    name = tr.M2M100Engine.name          # misma «calidad» que el motor real: así la caché es compartida
    label = "counting"

    def __init__(self, fail_after=None, tick=None):
        super().__init__()
        self.fail_after, self.tick, self.seen = fail_after, tick, []

    def translate(self, items):
        if self.fail_after is not None and self.calls >= self.fail_after:
            raise RuntimeError("motor caído")
        if self.tick:
            self.tick()
        self.seen.extend(items)
        return super().translate(items)


class SplitTests(unittest.TestCase):
    def test_short_text_is_one_piece(self):
        self.assertEqual(tr.split_text("Hola mundo."), ["Hola mundo."])
        self.assertEqual(tr.split_text("   "), [])
        self.assertEqual(tr.split_text(None), [])

    def test_splits_on_sentences_and_respects_limit(self):
        text = " ".join(f"This is sentence number {i} of the summary." for i in range(12))
        parts = tr.split_text(text, 100)
        self.assertGreater(len(parts), 3)
        self.assertTrue(all(len(p) <= 100 for p in parts))
        self.assertEqual(" ".join(parts), text)

    def test_does_not_split_abbreviations(self):
        parts = tr.split_text("The U.S. Navy said on Monday that it had sunk a boat. A second boat fled.", 40)
        self.assertTrue(parts[0].startswith("The U.S. Navy"))

    def test_very_long_sentence_is_cut_at_spaces(self):
        text = " ".join(["palabra"] * 100)
        parts = tr.split_text(text, 80)
        self.assertTrue(all(len(p) <= 80 for p in parts))
        self.assertEqual(" ".join(parts), text)

    def test_cjk_sentences(self):
        parts = tr.split_text("これはテストです。" * 30, 60)
        self.assertGreater(len(parts), 1)
        self.assertTrue(all(len(p) <= 60 for p in parts))


class GuardTests(unittest.TestCase):
    def test_plausible(self):
        self.assertTrue(tr.plausible("Hello world", "Hola mundo"))
        self.assertFalse(tr.plausible("Hello", ""))
        self.assertFalse(tr.plausible("Hello", "   "))
        self.assertFalse(tr.plausible("Hello", "x" * 500))
        self.assertFalse(tr.plausible("Hello world", "el el el el el el el el"))
        self.assertFalse(tr.plausible("Hello", "ab�cd"))

    def test_norm_lang(self):
        self.assertEqual(tr.norm_lang("EN-us"), "en")
        self.assertEqual(tr.norm_lang("nb"), "no")
        self.assertEqual(tr.norm_lang("iw"), "he")
        self.assertEqual(tr.norm_lang(None), "")


class CacheTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_roundtrip_and_key_depends_on_pair(self):
        p = self.tmp / "c.json"
        c = tr.Cache(p, "m", now=86400 * 100)
        c.put("hello", "en", "es", "hola")
        c.save()
        c2 = tr.Cache(p, "m", now=86400 * 100)
        self.assertEqual(c2.get("hello", "en", "es"), "hola")
        self.assertIsNone(c2.get("hello", "en", "fr"))
        self.assertIsNone(c2.get("hello", "de", "es"))
        self.assertIsNone(tr.Cache(p, "otro-motor", now=86400 * 100).get("hello", "en", "es"))   # otro motor = otra calidad

    def test_unseen_entries_expire_but_seen_ones_stay(self):
        p = self.tmp / "c.json"
        c = tr.Cache(p, "m", keep_days=5, now=86400 * 100)
        c.put("old", "en", "es", "viejo")
        c.put("kept", "en", "es", "guardado")
        c.save()
        c = tr.Cache(p, "m", keep_days=5, now=86400 * 104)
        self.assertEqual(c.get("kept", "en", "es"), "guardado")         # visto el día 104
        c.save()
        c = tr.Cache(p, "m", keep_days=5, now=86400 * 107)
        c.save()
        c = tr.Cache(p, "m", keep_days=5, now=86400 * 107)
        self.assertEqual(c.get("kept", "en", "es"), "guardado")
        self.assertIsNone(c.get("old", "en", "es"))

    def test_corrupt_or_old_cache_is_ignored(self):
        p = self.tmp / "c.json"
        p.write_text("{no es json", "utf-8")
        self.assertEqual(tr.Cache(p, "m").items, {})
        p.write_text(json.dumps({"version": 1, "items": {"x": "y"}}), "utf-8")
        self.assertEqual(tr.Cache(p, "m").items, {})


class PlanTests(unittest.TestCase):
    def test_titles_before_summaries_and_by_score(self):
        scopes = {"world": [article(1, score=1), article(2, score=9), article(3, score=5)]}
        jobs, info = tr.plan_jobs(scopes, ("es", "en"), {"per_scope": 10, "summaries_per_scope": 10})
        kinds = [j.kind for j in jobs]
        self.assertEqual(kinds, sorted(kinds, reverse=True))              # primero "t" (titulares) y después "s"
        self.assertEqual(jobs[0].text, "Headline number 2")
        self.assertTrue(all(j.tgt != j.src for j in jobs))
        self.assertEqual(info["titles"], 3)                               # solo a "es": el original ya está en inglés

    def test_same_article_in_two_scopes_is_not_duplicated(self):
        a = article(1, score=3)
        jobs, _ = tr.plan_jobs({"world": [a], "countries/ES": [dict(a, score=8)]}, ("es",), {})
        self.assertEqual(len([j for j in jobs if j.kind == "t"]), 1)
        self.assertEqual(jobs[0].score, 8)

    def test_unsupported_source_language_is_skipped(self):
        jobs, info = tr.plan_jobs({"world": [article(1, lang="xx"), article(2, lang="en")]}, ("es",), {})
        self.assertEqual({j.text for j in jobs if j.kind == "t"}, {"Headline number 2"})
        self.assertEqual(info["skipped_langs"], {"xx": 1})

    def test_limits_per_scope(self):
        arts = [article(i, score=100 - i) for i in range(50)]
        jobs, _ = tr.plan_jobs({"world": arts}, ("es",), {"per_scope": 5, "summaries_per_scope": 2})
        self.assertEqual(len([j for j in jobs if j.kind == "t"]), 5)
        self.assertEqual(len([j for j in jobs if j.kind == "s"]), 2)

    def test_top_scope_is_planned_with_its_own_larger_limits(self):
        arts = [article(i, score=500 - i) for i in range(200)]
        jobs, _ = tr.plan_jobs({"top": arts}, ("es",), {"per_scope": 5, "summaries_per_scope": 2, "per_scope_top": 30, "summaries_per_scope_top": 10})
        self.assertEqual(len([j for j in jobs if j.kind == "t"]), 30)
        self.assertEqual(len([j for j in jobs if j.kind == "s"]), 10)

    def test_top_json_is_a_scope(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        data = make_data(tmp, {"top": [article(1)], "world": [article(2)]})
        self.assertEqual(set(tr.load_scopes(data)), {"top", "world"})

    def test_article_without_summary(self):
        jobs, _ = tr.plan_jobs({"world": [article(1, summary="")]}, ("es",), {})
        self.assertEqual([j.kind for j in jobs], ["t"])


class RunTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.settings = {"translate": {"provider": "fake", "targets": list(TARGETS), "per_scope": 20, "summaries_per_scope": 10}}
        arts = [article(i, score=50 - i) for i in range(8)] + [article(20, lang="es", title="Titular en español", summary="Resumen. Otro resumen.")]
        self.scopes = {"world": arts, "countries/FR": arts[:4], "conflicts/uk-ru": arts[2:6]}
        self.world_top = [{"id": "a000", "title": "Headline number 0", "summary": "Summary one of 0. Summary two of 0.", "lang": "en"}]
        self.countries = [{"code": "FR", "top": {"id": "a001", "title": "Headline number 1"}}, {"code": "XX", "top": None}]
        self.data = make_data(self.tmp, self.scopes, self.world_top, self.countries)
        self.cache = self.tmp / "cache.json"

    def run_it(self, engine, **kw):
        return tr.run(self.data, self.settings, root=self.tmp, cache_path=self.cache, engine=engine, log=quiet, **kw)

    def test_writes_shards_for_every_scope_and_language(self):
        res = self.run_it(CountingEngine())
        self.assertTrue(res["enabled"])
        for lang in TARGETS:
            for scope in self.scopes:
                f = self.data / "tr" / lang / f"{scope}.json"
                self.assertTrue(f.exists(), f)
                obj = json.loads(f.read_text("utf-8"))
                self.assertEqual((obj["lang"], obj["scope"]), (lang, scope))
        obj = json.loads((self.data / "tr" / "es" / "world.json").read_text("utf-8"))
        self.assertEqual(obj["items"]["a000"][0], "[es] Headline number 0")
        self.assertEqual(obj["items"]["a000"][1], "[es] Summary one of 0. Summary two of 0.")
        self.assertNotIn("a020", obj["items"])                      # ya está en español: no se traduce a «es»
        en = json.loads((self.data / "tr" / "en" / "world.json").read_text("utf-8"))
        self.assertNotIn("a000", en["items"])                       # ni a inglés lo que ya está en inglés
        self.assertEqual(en["items"]["a020"][0], "[en] Titular en español")

    def test_index_gets_languages_and_inline_translations(self):
        self.run_it(CountingEngine())
        idx = json.loads((self.data / "index.json").read_text("utf-8"))
        self.assertEqual(idx["tr"]["langs"], list(TARGETS))
        self.assertEqual(idx["world_top"][0]["tr"]["es"][0], "[es] Headline number 0")
        self.assertNotIn("en", idx["world_top"][0]["tr"])
        self.assertEqual(idx["countries"][0]["top"]["tr"]["fr"], "[fr] Headline number 1")
        self.assertIsNone(idx["countries"][1]["top"])

    def test_second_run_uses_cache_and_translates_nothing(self):
        self.run_it(CountingEngine())
        eng = CountingEngine()
        res = self.run_it(eng)
        self.assertEqual(eng.items, 0)
        self.assertEqual(res["new"], 0)
        self.assertGreater(res["cached"], 0)
        self.assertEqual(res["pending"], 0)

    def test_new_article_only_translates_the_new_one(self):
        self.run_it(CountingEngine())
        arts = self.scopes["world"] + [article(99, score=99, title="Brand new headline", summary="")]
        make_data(self.tmp, {**self.scopes, "world": arts}, self.world_top, self.countries)
        eng = CountingEngine()
        self.run_it(eng)
        self.assertEqual({t for t, _s, _g in eng.seen}, {"Brand new headline"})
        self.assertEqual(len(eng.seen), len(TARGETS) - 1)             # a todos los idiomas menos al inglés original

    def test_engine_failure_keeps_cached_translations_published(self):
        self.run_it(CountingEngine())
        arts = self.scopes["world"] + [article(99, score=99, title="Another new one", summary="")]
        make_data(self.tmp, {**self.scopes, "world": arts}, self.world_top, self.countries)
        res = self.run_it(CountingEngine(fail_after=0))
        self.assertIn("error del motor", res["stopped"])
        obj = json.loads((self.data / "tr" / "es" / "world.json").read_text("utf-8"))
        self.assertEqual(obj["items"]["a000"][0], "[es] Headline number 0")     # lo ya traducido sigue publicado
        self.assertNotIn("a099", obj["items"])

    def test_no_engine_publishes_only_cache(self):
        self.run_it(CountingEngine())
        shutil.rmtree(self.data / "tr")
        res = self.run_it(None, reason="sin modelo")
        self.assertEqual(res["reason"], "sin modelo")
        obj = json.loads((self.data / "tr" / "es" / "world.json").read_text("utf-8"))
        self.assertIn("a000", obj["items"])

    def test_no_engine_and_no_cache_still_writes_empty_shards(self):
        res = self.run_it(None, reason="sin modelo")
        self.assertTrue(res["enabled"])
        obj = json.loads((self.data / "tr" / "de" / "world.json").read_text("utf-8"))
        self.assertEqual(obj["items"], {})                          # existe (sin 404 en la web) pero vacío

    def test_disabled_removes_previous_output(self):
        self.run_it(CountingEngine())
        self.settings["translate"]["provider"] = ""
        res = self.run_it(None)
        self.assertEqual(res, {"enabled": False})
        self.assertFalse((self.data / "tr").exists())
        self.assertNotIn("tr", json.loads((self.data / "index.json").read_text("utf-8")))

    def test_time_budget_stops_and_leaves_rest_pending(self):
        now = [0.0]
        eng = CountingEngine(tick=lambda: now.__setitem__(0, now[0] + 10))
        self.settings["translate"]["batch_items"] = 4
        res = tr.run(self.data, self.settings, root=self.tmp, cache_path=self.cache, engine=eng, budget=25, clock=lambda: now[0], log=quiet)
        self.assertEqual(res["stopped"], "tiempo")
        self.assertGreater(res["pending"], 0)
        self.assertGreater(res["new"], 0)
        res2 = self.run_it(CountingEngine())                          # la siguiente ejecución termina el trabajo
        self.assertEqual(res2["pending"], 0)
        self.assertEqual(res2["stopped"], "")

    def test_implausible_output_is_not_cached(self):
        class Bad(CountingEngine):
            def translate(self, items):
                return ["" for _ in items]
        res = self.run_it(Bad())
        self.assertEqual(res["new"], 0)
        self.assertGreater(res["rejected"], 0)
        self.assertEqual(tr.Cache(self.cache, CountingEngine.name).items, {})

    def test_wrong_number_of_outputs_stops_safely(self):
        class Short(CountingEngine):
            def translate(self, items):
                return super().translate(items)[:-1]
        res = self.run_it(Short())
        self.assertEqual(res["stopped"], "respuesta inesperada del motor")

    def test_long_summaries_are_split_and_rejoined(self):
        long = " ".join(f"Sentence {i} is here." for i in range(30))
        make_data(self.tmp, {"world": [article(1, summary=long)]}, [], [])
        eng = CountingEngine()
        tr.run(self.data, {"translate": {**self.settings["translate"], "targets": ["es"], "max_segment_chars": 80}},
               root=self.tmp, cache_path=self.cache, engine=eng, log=quiet)
        self.assertTrue(all(len(t) <= 80 for t, _s, _g in eng.seen))
        obj = json.loads((self.data / "tr" / "es" / "world.json").read_text("utf-8"))
        self.assertEqual(obj["items"]["a001"][1], "[es] " + " [es] ".join(tr.split_text(long, 80)))

    def test_summary_markdown(self):
        res = self.run_it(CountingEngine())
        md = tr.summary_markdown(res)
        self.assertIn("| es |", md)
        self.assertIn(tr.M2M100Engine.name, md)
        self.assertIn("Desactivada", tr.summary_markdown({"enabled": False}))


class EngineFactoryTests(unittest.TestCase):
    def test_off_by_default_and_unknown_provider(self):
        self.assertIsNone(tr.make_engine({}, ROOT)[0])
        eng, why = tr.make_engine({"provider": "nada"}, ROOT)
        self.assertIsNone(eng)
        self.assertIn("desconocido", why)

    def test_missing_model_is_reported_not_raised(self):
        eng, why = tr.make_engine({"provider": "m2m100", "model_dir": "no/existe"}, ROOT)
        self.assertIsNone(eng)
        self.assertIn("modelo", why)

    def test_fake_provider(self):
        eng, _ = tr.make_engine({"provider": "fake"}, ROOT)
        self.assertEqual(eng.translate([("hi", "en", "es")]), ["[es] hi"])


class M2M100PlumbingTests(unittest.TestCase):
    """El modelo real solo corre en Actions; aquí se comprueba, con librerías simuladas, que se les llama como toca."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        (self.tmp / "model.bin").write_bytes(b"x")
        calls = self.calls = {"batches": [], "src_langs": []}

        class Tok:
            def __init__(self):
                self._src = "en"

            @classmethod
            def from_pretrained(cls, path):
                return cls()

            @property
            def src_lang(self):
                return self._src

            @src_lang.setter
            def src_lang(self, v):
                self._src = v
                calls["src_langs"].append(v)

            def encode(self, text, truncation=True, max_length=200):
                return [ord(c) for c in text[:max_length]]

            def convert_ids_to_tokens(self, ids):
                return [chr(i) for i in ids]

            def convert_tokens_to_ids(self, toks):
                return [ord(t) for t in toks]

            def get_lang_token(self, lang):
                return f"__{lang}__"

            def decode(self, ids, skip_special_tokens=True):
                return "".join(chr(i) for i in ids)

        class Result:
            def __init__(self, hyp):
                self.hypotheses = [hyp]

        class Translator:
            def __init__(self, path, **kw):
                calls["init"] = kw

            def translate_batch(self, sources, **kw):
                calls["batches"].append((sources, kw))
                out = []
                for src, pre in zip(sources, kw["target_prefix"]):
                    text = "<" + "".join(src).upper() + ">"
                    out.append(Result(pre + list(text)))
                return out

        import types
        self.fake_ct2 = types.SimpleNamespace(Translator=Translator)
        self.fake_tf = types.SimpleNamespace(M2M100Tokenizer=Tok, AutoTokenizer=Tok)
        self._saved = {k: sys.modules.get(k) for k in ("ctranslate2", "transformers")}
        sys.modules["ctranslate2"], sys.modules["transformers"] = self.fake_ct2, self.fake_tf
        self.addCleanup(self._restore)

    def _restore(self):
        for k, v in self._saved.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v

    def test_translate_passes_languages_and_prefix(self):
        eng = tr.M2M100Engine(self.tmp)
        out = eng.translate([("hello", "en", "es"), ("bonjour", "fr", "de")])
        self.assertEqual(out, ["<HELLO>", "<BONJOUR>"])
        sources, kw = self.calls["batches"][0]
        self.assertEqual(kw["target_prefix"], [["__es__"], ["__de__"]])      # el idioma de destino va como prefijo
        self.assertEqual(self.calls["src_langs"], ["en", "fr"])               # y el de origen se fija antes de codificar
        self.assertEqual(kw["batch_type"], "tokens")
        self.assertEqual(self.calls["init"]["compute_type"], "int8")
        self.assertEqual(self.calls["init"]["device"], "cpu")

    def test_missing_model_file_and_missing_libraries(self):
        with self.assertRaises(tr.EngineError):
            tr.M2M100Engine(self.tmp / "no")
        sys.modules["ctranslate2"] = None                                      # import falla como si no estuviera instalada
        with self.assertRaises(tr.EngineError):
            tr.M2M100Engine(self.tmp)

    def test_selftest_rejects_an_engine_that_echoes_the_input(self):
        eng = tr.M2M100Engine(self.tmp)
        eng.selftest()                                                         # el «modelo» simulado sí cambia el texto
        for bad in ("Good morning, how are you?", "", "   "):
            eng.translate = lambda items, bad=bad: [bad]
            with self.assertRaises(tr.EngineError):
                eng.selftest()

    def test_factory_builds_engine_from_config(self):
        eng, why = tr.make_engine({"provider": "m2m100", "model_dir": str(self.tmp)}, ROOT)
        self.assertEqual(why, "")
        self.assertEqual(eng.name, "m2m100-418m-int8")


class CliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.data = make_data(self.tmp, {"world": [article(i, score=10 - i) for i in range(5)]}, [], [])

    def run_cli(self, *extra):
        return translate_news.main(["--data", str(self.data), "--cache", str(self.tmp / "c.json"), *extra])

    def test_fake_engine_dry_run_and_summary(self):
        summary = self.tmp / "summary.md"
        self.assertEqual(self.run_cli("--engine", "fake", "--summary", str(summary)), 0)
        self.assertTrue((self.data / "tr" / "es" / "world.json").exists())
        self.assertIn("Traducción", summary.read_text("utf-8"))

    def test_without_model_never_fails(self):
        # con el ajuste real (m2m100) y sin modelo descargado, el paso termina bien y publica fragmentos vacíos
        self.assertEqual(self.run_cli(), 0)
        obj = json.loads((self.data / "tr" / "es" / "world.json").read_text("utf-8"))
        self.assertEqual(obj["items"], {})

    def test_secrets_never_reach_the_data(self):
        self.run_cli("--engine", "fake")
        blob = "".join(p.read_text("utf-8") for p in self.data.rglob("*.json"))
        self.assertNotIn("TRANSLATE_API_KEY", blob)


if __name__ == "__main__":
    unittest.main()
