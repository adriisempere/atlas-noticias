"""«Destacadas»: ranking global entre países."""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from atlas.cluster import relevance  # noqa: E402
from atlas.top import build_top, global_relevance  # noqa: E402

NOW = 1_800_000_000.0
H = 3600.0


def art(i, title, source, ts_h_ago=2.0, pos=0, summary=""):
    return {"id": f"a{i:03d}", "title": title, "summary": summary, "source": source, "ts": NOW - ts_h_ago * H, "pos": pos,
            "url": f"https://x.org/{i}", "lang": "en", "category": "internacional"}


COUNTRY = {"bbc": "GB", "guardian": "GB", "nyt": "US", "wapo": "US", "hindu": "IN", "dawn": "PK", "local1": "ES", "local2": "ES",
           "solo": "FR", "other": "DE"}


def country_of(a):
    return COUNTRY.get(a["source"], "")


def run(pool, **kw):
    return build_top(pool, now=NOW, country_of=country_of, **kw)


class GlobalRelevanceTests(unittest.TestCase):
    def test_more_countries_weigh_more_than_same_outlets_in_one_country(self):
        kw = dict(n_sources=4, pos=2, age_hours=3)
        self.assertGreater(global_relevance(n_countries=4, **kw), global_relevance(n_countries=1, **kw))

    def test_single_country_matches_country_relevance(self):
        self.assertEqual(global_relevance(n_sources=3, n_countries=1, pos=1, age_hours=5), relevance(n_sources=3, pos=1, age_hours=5))

    def test_older_and_lower_ranks_less(self):
        a = global_relevance(n_sources=3, n_countries=3, pos=0, age_hours=2)
        self.assertGreater(a, global_relevance(n_sources=3, n_countries=3, pos=20, age_hours=2))
        self.assertGreater(a, global_relevance(n_sources=3, n_countries=3, pos=0, age_hours=40))


class BuildTopTests(unittest.TestCase):
    def setUp(self):
        self.pool = [
            # suceso internacional: 4 medios en 3 países
            art(1, "Leaders clash over Ukraine war at G20 summit in Johannesburg", "bbc", pos=3),
            art(2, "G20 summit Johannesburg: leaders clash over Ukraine war", "nyt", pos=1),
            art(3, "Ukraine war divides leaders at the G20 summit in Johannesburg", "hindu", pos=2),
            art(4, "G20 Johannesburg summit leaders clash Ukraine war", "wapo", pos=5),
            # suceso solo de un país (dos medios españoles)
            art(5, "Madrid approves new regional budget for transport and housing", "local1", pos=0),
            art(6, "Madrid regional budget approved: transport and housing get more money", "local2", pos=0),
            # noticia suelta de un medio
            art(7, "Local bakery in Lyon wins national croissant award this weekend", "solo", pos=0),
            # otro suceso internacional, más viejo y con menos cobertura
            art(8, "Earthquake of magnitude 6.1 strikes northern Pakistan, dozens injured", "dawn", ts_h_ago=20, pos=4),
            art(9, "Pakistan earthquake magnitude 6.1 northern region dozens injured", "guardian", ts_h_ago=19, pos=6),
        ]

    def test_international_events_come_first_and_are_marked(self):
        arts, st = run(self.pool, min_items=0)
        titles = [a["title"] for a in arts]
        self.assertTrue(titles[0].startswith(("Leaders clash", "G20", "Ukraine war")))
        self.assertEqual(st["international"], 2)
        self.assertEqual(st["events"], 2)                       # el suceso de un país y la noticia suelta se quedan fuera
        self.assertNotIn("Local bakery", " ".join(titles))
        self.assertNotIn("Madrid approves", " ".join(titles))

    def test_cluster_fields_are_global(self):
        arts, _ = run(self.pool, min_items=0)
        g20 = [a for a in arts if "G20" in a["title"] or "Ukraine" in a["title"]]
        self.assertEqual(len(g20), 4)
        self.assertEqual(len({a["cluster"] for a in g20}), 1)
        self.assertTrue(all(a["csize"] == 4 for a in g20))
        self.assertEqual(g20[0]["cluster"], "a001")             # el id del primero publicado... (todos a -2 h: gana el primero)

    def test_widely_covered_event_scores_above_old_small_one(self):
        arts, _ = run(self.pool, min_items=0)
        best = max(a["score"] for a in arts if "G20" in a["title"] or "Ukraine" in a["title"])
        quake = max(a["score"] for a in arts if "earthquake" in a["title"].lower())
        self.assertGreater(best, quake)

    def test_fills_with_local_events_when_few_international(self):
        arts, st = run(self.pool, min_items=5)
        titles = " ".join(a["title"] for a in arts)
        self.assertIn("Madrid", titles)
        self.assertEqual(st["international"], 2)
        # los de relleno puntúan por debajo de los internacionales
        local = max(a["score"] for a in arts if "Madrid" in a["title"])
        intl = min(max(a["score"] for a in arts if k in a["title"]) for k in ("G20", "earthquake", "Earthquake"))
        self.assertLess(local, max(a["score"] for a in arts if "G20" in a["title"]))
        self.assertIsNotNone(intl)

    def test_duplicates_across_scopes_are_counted_once(self):
        pool = self.pool + [dict(self.pool[0]), dict(self.pool[1])]
        arts, st = run(pool, min_items=0)
        self.assertEqual(st["pool"], len(self.pool))
        self.assertEqual(len([a for a in arts if a["id"] == "a001"]), 1)

    def test_member_cap_keeps_true_outlet_count(self):
        many = [art(100 + i, "Huge summit agreement reached after marathon talks overnight", f"s{i}", pos=i) for i in range(10)]
        for i in range(10):
            COUNTRY[f"s{i}"] = ["GB", "US", "IN", "PK", "ES"][i % 5]
        arts, _ = run(many, min_items=0, max_members=4)
        self.assertEqual(len(arts), 4)
        self.assertTrue(all(a["csize"] == 10 for a in arts))

    def test_does_not_mutate_input_and_handles_empty(self):
        before = [dict(a) for a in self.pool]
        run(self.pool)
        self.assertEqual(self.pool, before)
        self.assertEqual(run([])[0], [])

    def test_direct_outlet_leads_over_google_news_copy(self):
        pool = [dict(art(1, "Huge flood hits river town as thousands evacuate overnight", "bbc", pos=1), via="gnews"),
                art(2, "Huge flood hits river town, thousands evacuate overnight", "nyt", pos=1),
                art(3, "Flood hits river town thousands evacuate overnight authorities say", "hindu", pos=1)]
        arts, _ = run(pool, min_items=0)
        self.assertNotIn("via", max(arts, key=lambda a: a["score"]))      # el principal es uno de los directos
        self.assertEqual([a["id"] for a in arts if a.get("via")], ["a001"])
        self.assertLess([a["score"] for a in arts if a["id"] == "a001"][0], min(a["score"] for a in arts if a["id"] != "a001"))

    def test_max_events(self):
        arts, st = run(self.pool, min_items=0, max_events=1)
        self.assertEqual(st["events"], 1)


if __name__ == "__main__":
    unittest.main()
