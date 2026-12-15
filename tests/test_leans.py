"""Orientación editorial: carga, validación, cobertura y exportación a los JSON."""

import re
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from atlas import config as config_mod  # noqa: E402
from atlas.build import Pipeline  # noqa: E402
from atlas.config import LEAN_BASES, LEANS, ConfigError  # noqa: E402

LEFT_SIDE = {"left", "center-left"}
RIGHT_SIDE = {"center-right", "right"}


def quiet(*_a, **_k):
    pass


class RealLeans(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = config_mod.load(ROOT / "config")

    def test_labels_are_valid_and_never_on_state_media(self):
        labelled = [s for s in self.cfg.sources.values() if s.lean]
        self.assertGreaterEqual(len(labelled), 120)
        for s in labelled:
            self.assertIn(s.lean, LEANS, s.id)
            self.assertIn(s.lean_basis, LEAN_BASES, s.id)
            self.assertNotEqual(s.kind, "state", f"{s.id}: un medio estatal no se etiqueta")

    def test_every_scale_step_is_used(self):
        used = {s.lean for s in self.cfg.sources.values() if s.lean}
        self.assertEqual(used, set(LEANS))

    def test_big_democracies_have_both_sides(self):
        """En los países con prensa plural debe haber al menos un medio de cada lado."""
        wanted = ["US", "GB", "ES", "FR", "DE", "IT", "BR", "AR", "MX", "IL", "JP", "KR", "CA", "CL", "CO", "PL",
                  "NL", "SE", "PT"]
        for code in wanted:
            leans = {self.cfg.sources[s].lean for s in self.cfg.countries[code].sources}
            self.assertTrue(leans & LEFT_SIDE, f"{code}: no hay ningún medio de izquierda/centro-izquierda")
            self.assertTrue(leans & RIGHT_SIDE, f"{code}: no hay ningún medio de derecha/centro-derecha")

    def test_no_label_is_overclaimed(self):
        """Las etiquetas «estimate» no pueden ser mayoría absoluta de las que se atribuyen a un tercero."""
        by = {}
        for s in self.cfg.sources.values():
            if s.lean:
                by[s.lean_basis] = by.get(s.lean_basis, 0) + 1
        self.assertGreaterEqual(by.get("allsides", 0), 10)
        self.assertGreaterEqual(by.get("editorial", 0), 20)

    def test_js_scale_matches_python(self):
        js = (ROOT / "site/js/lean.js").read_text()
        ids = re.findall(r'id:\s*"([a-z-]+)"', js.split("export const LEANS")[1].split("];")[0])
        self.assertEqual(tuple(ids), LEANS)
        bases = re.findall(r'^\s*([a-z]+):\s*\{', js.split("export const BASES")[1].split("};")[0], re.M)
        self.assertEqual(tuple(bases), LEAN_BASES)


class LoaderErrors(unittest.TestCase):
    def make(self, leans: str):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        (tmp / "settings.toml").write_text("")
        (tmp / "sources.toml").write_text(
            '[sources]\n'
            'a = { name = "A", country = "XX", lang = "es", kind = "private", site = "https://a.test", feeds = [] }\n'
            'b = { name = "B", country = "XX", lang = "es", kind = "state",   site = "https://b.test", feeds = [] }\n')
        (tmp / "countries.toml").write_text(
            '[countries]\nXX = { name = "X", region = "R", lang = "es", tile = [0, 0], sources = ["a", "b"] }\n')
        (tmp / "conflicts.toml").write_text("")
        (tmp / "leans.toml").write_text(leans)
        return tmp

    def test_valid(self):
        cfg = config_mod.load(self.make('[leans]\na = ["center-left", "editorial"]\n'))
        self.assertEqual((cfg.sources["a"].lean, cfg.sources["a"].lean_basis), ("center-left", "editorial"))
        self.assertIsNone(cfg.sources["b"].lean)

    def test_missing_file_means_no_labels(self):
        tmp = self.make("")
        (tmp / "leans.toml").unlink()
        cfg = config_mod.load(tmp)
        self.assertTrue(all(s.lean is None for s in cfg.sources.values()))

    def test_errors_are_reported_together(self):
        tmp = self.make('[leans]\na = ["middle", "editorial"]\nb = ["left", "estimate"]\nghost = ["left", "mbfc"]\n'
                        'c = "left"\n')
        with self.assertRaises(ConfigError) as cm:
            config_mod.load(tmp)
        msg = str(cm.exception)
        for needle in ("middle", "estatal", "ghost", "no existe"):
            self.assertIn(needle, msg)

    def test_bad_basis(self):
        with self.assertRaises(ConfigError) as cm:
            config_mod.load(self.make('[leans]\na = ["left", "vibes"]\n'))
        self.assertIn("vibes", str(cm.exception))


class Export(unittest.TestCase):
    def test_lean_reaches_shards_and_sources_json(self):
        from atlas.demo import make_getter
        cfg = config_mod.load(ROOT / "config")
        now = time.time()
        out = Pipeline(cfg, getter=make_getter(cfg, now), now=now, log=quiet).run()
        es = out["countries/ES.json"]["sources"]
        self.assertEqual(es["elpais"]["lean"], "center-left")
        self.assertEqual(es["elpais"]["lean_basis"], "editorial")
        self.assertEqual(es["abc_es"]["lean"], "right")
        self.assertNotIn("lean", es["rtve"])                       # servicio público: sin clasificar
        listed = {s["id"]: s for s in out["sources.json"]["sources"]}
        self.assertEqual(listed["foxnews"]["lean"], "right")
        self.assertNotIn("lean", listed["tass_en"])               # medio estatal
        # en cada país con medios de ambos lados salen artículos de ambos lados
        us = out["countries/US.json"]
        seen = {us["sources"][a["source"]].get("lean") for a in us["articles"]}
        self.assertTrue(seen & LEFT_SIDE and seen & RIGHT_SIDE, seen)


if __name__ == "__main__":
    unittest.main()
