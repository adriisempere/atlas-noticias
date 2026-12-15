import sys
import time
import unittest
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from atlas.classify import classify  # noqa: E402
from atlas.cluster import cluster_articles, relevance  # noqa: E402
from atlas.feeds import (FeedError, article_id, canon_url, https_image, parse_date, parse_feed,  # noqa: E402
                         safe_http_url, truncate)

RSS = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:media="http://search.yahoo.com/mrss/" xmlns:content="http://purl.org/rss/1.0/modules/content/"
     xmlns:dc="http://purl.org/dc/elements/1.1/">
<channel><title>Demo</title>
<item><title><![CDATA[Gran &amp; titular con <b>HTML</b>]]></title><link>https://ex.com/a?utm_source=x&amp;id=3</link>
 <description><![CDATA[<p>Resumen con <a href="/x">enlace</a> y&nbsp;espacio.</p><img src="http://ex.com/i.jpg"/>]]></description>
 <pubDate>Tue, 01 Dec 2026 10:00:00 GMT</pubDate><category>Economía</category>
 <media:thumbnail url="http://ex.com/thumb.jpg"/></item>
<item><title>Otro</title><link>/relativa/2</link><pubDate>Tue, 01 Dec 2026 05:00:00 EST</pubDate></item>
<item><title></title><link>https://ex.com/vacio</link></item>
<item><title>Sin enlace</title></item>
<item><title>Gnews titular - Diario Uno</title><link>https://news.google.com/rss/articles/abc</link>
 <source url="https://diario.uno">Diario Uno</source><pubDate>Tue, 01 Dec 2026 09:00:00 GMT</pubDate></item>
</channel></rss>""".encode()

ATOM = """<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom"><title>A</title>
<entry><title type="html">Atom &lt;b&gt;uno&lt;/b&gt;</title><link rel="alternate" href="https://a.org/1"/>
<link rel="enclosure" type="image/jpeg" href="https://a.org/1.jpg"/>
<updated>2026-12-01T12:30:00+02:00</updated><summary>Resumen</summary></entry></feed>""".encode()

RDF = """<?xml version="1.0"?><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" xmlns="http://purl.org/rss/1.0/"
xmlns:dc="http://purl.org/dc/elements/1.1/"><channel><title>R</title></channel>
<item><title>RDF uno</title><link>https://r.org/1</link><dc:date>2026-12-01T08:00:00Z</dc:date></item></rdf:RDF>""".encode()


class FeedParsing(unittest.TestCase):
    def test_rss_basics(self):
        items = parse_feed(RSS, "https://ex.com/feed")
        titles = [i["title"] for i in items]
        self.assertEqual(titles[0], "Gran & titular con HTML")
        self.assertEqual(len(items), 3, titles)            # sin título y sin enlace se descartan
        self.assertEqual(items[0]["summary"].startswith("Resumen con enlace y espacio"), True)
        self.assertEqual(items[0]["cats"], ["Economía"])
        self.assertTrue(items[0]["image"].startswith("https://ex.com/thumb.jpg"))   # http -> https
        self.assertEqual(items[1]["url"], "https://ex.com/relativa/2")
        self.assertEqual([i["pos"] for i in items], [0, 1, 2])

    def test_dates(self):
        items = parse_feed(RSS, "https://ex.com/feed")
        self.assertEqual(items[0]["ts"], parse_date("2026-12-01T10:00:00Z"))
        self.assertEqual(items[1]["ts"], parse_date("2026-12-01T10:00:00Z"))      # 05:00 EST == 10:00 UTC
        self.assertEqual(parse_date("Tue, 01 Dec 2026 05:00:00 EST"), parse_date("2026-12-01T10:00:00Z"))
        self.assertEqual(parse_date("2026-12-01T12:30:00+02:00"), parse_date("2026-12-01T10:30:00Z"))
        self.assertEqual(parse_date("1796119200"), 1796119200.0)
        self.assertIsNone(parse_date("no es una fecha"))
        self.assertIsNone(parse_date(""))

    def test_google_news_suffix_and_source(self):
        g = parse_feed(RSS, "https://ex.com/feed")[2]
        self.assertEqual(g["title"], "Gnews titular")
        self.assertEqual(g["pub"], "Diario Uno")
        self.assertEqual(g["pub_url"], "https://diario.uno")

    def test_atom_and_rdf(self):
        a = parse_feed(ATOM, "https://a.org/")[0]
        self.assertEqual(a["title"], "Atom uno")
        self.assertEqual(a["url"], "https://a.org/1")
        self.assertEqual(a["image"], "https://a.org/1.jpg")
        r = parse_feed(RDF, "https://r.org/")[0]
        self.assertEqual((r["title"], r["url"]), ("RDF uno", "https://r.org/1"))
        self.assertEqual(r["ts"], parse_date("2026-12-01T08:00:00Z"))

    def test_malformed_xml_is_recovered(self):
        bad = b"<?xml version='1.0'?><rss><channel><item><title>Caf&eacute; &nbsp; ok</title><link>https://x.org/1</link>" \
              b"<description>a & b \x08 c</description></item></channel></rss>"
        it = parse_feed(bad, "https://x.org/")[0]
        self.assertEqual(it["title"], "Café ok")
        self.assertIn("a & b", it["summary"])

    def test_latin1_encoding(self):
        data = '<?xml version="1.0" encoding="ISO-8859-1"?><rss><channel><item><title>Niño año</title><link>https://x.org/n</link></item></channel></rss>'.encode("latin-1")
        self.assertEqual(parse_feed(data)[0]["title"], "Niño año")

    def test_hostile_inputs_are_rejected(self):
        bomb = b'<?xml version="1.0"?><!DOCTYPE l [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;&a;&a;">]><rss><channel><item><title>&b;</title><link>https://x.org</link></item></channel></rss>'
        with self.assertRaises(FeedError):
            parse_feed(bomb)
        with self.assertRaises(FeedError):
            parse_feed(b"<!DOCTYPE html><html><body>Not a feed</body></html>")
        with self.assertRaises(FeedError):
            parse_feed(b"")
        with self.assertRaises(FeedError):
            parse_feed(b"\x00\x01\x02 binary")

    def test_unsafe_urls(self):
        self.assertEqual(safe_http_url("javascript:alert(1)"), "")
        self.assertEqual(safe_http_url("data:text/html,x"), "")
        self.assertEqual(safe_http_url("//cdn.ex.com/a.jpg", "https://ex.com/"), "https://cdn.ex.com/a.jpg")
        self.assertEqual(https_image("http://a.com/x.jpg"), "https://a.com/x.jpg")
        self.assertEqual(https_image("javascript:1"), "")

    def test_url_helpers(self):
        self.assertEqual(canon_url("https://www.Ex.com/a/?utm_source=t&id=3&fbclid=z#frag"), canon_url("http://ex.com/a?id=3"))
        self.assertNotEqual(canon_url("https://ex.com/a?id=3"), canon_url("https://ex.com/a?id=4"))
        self.assertEqual(len(article_id("https://ex.com/a")), 12)
        self.assertEqual(article_id("https://ex.com/a?utm_medium=x"), article_id("https://ex.com/a"))

    def test_truncate(self):
        self.assertEqual(truncate("corto", 50), "corto")
        t = truncate("palabra " * 100, 40)
        self.assertLessEqual(len(t), 41)
        self.assertTrue(t.endswith("…"))
        self.assertNotIn("palabr…", t)                     # corta en límite de palabra

    def test_gzip_and_deflate_bounds(self):
        from atlas.feeds import _decode_body
        raw = b"x" * 1000
        comp = zlib.compress(raw)
        self.assertEqual(_decode_body(comp, "deflate", 10_000), raw)
        with self.assertRaises(FeedError):                  # «bomba» de descompresión
            _decode_body(zlib.compress(b"0" * 5_000_000), "deflate", 100_000)


class Classification(unittest.TestCase):
    def test_priority(self):
        self.assertEqual(classify("https://x.com/anything", [], "t", hint="sport"), "deportes")
        self.assertEqual(classify("https://x.com/opinion/politica/foo", [], "t"), "opinion")
        self.assertEqual(classify("https://x.com/deportes/economia/foo", [], "t"), "deportes")
        self.assertEqual(classify("https://x.com/2026/12/foo", ["Salud"], "t"), "salud")
        self.assertEqual(classify("https://x.com/2026/12/foo", [], "El Ibex 35 cierra al alza y la inflación baja"), "economia")
        self.assertEqual(classify("https://x.com/a", [], "Nada que ver"), "general")
        self.assertEqual(classify("https://x.com/a", [], "Nada que ver", default="internacional"), "internacional")

    def test_no_false_positive_from_short_stems(self):
        # «ai» / «ia» no deben activarse dentro de palabras como «main» o «media»
        self.assertEqual(classify("https://x.com/main/media/story", [], "x"), "general")

    def test_multilingual_paths(self):
        self.assertEqual(classify("https://x.de/wirtschaft/a", [], "x"), "economia")
        self.assertEqual(classify("https://x.fr/politique/a", [], "x"), "politica")
        self.assertEqual(classify("https://x.it/esteri/a", [], "x"), "internacional")


def mk(title, source, hours=1.0, summary="", now=None):
    return {"title": title, "summary": summary, "source": source, "ts": (now or time.time()) - hours * 3600}


class Clustering(unittest.TestCase):
    def groups(self, arts, **kw):
        lab = cluster_articles(arts, **kw)
        out = {}
        for i, l in enumerate(lab):
            out.setdefault(l, []).append(i)
        return sorted(out.values())

    def test_realistic_corpus_precision_and_recall(self):
        """Sucesos reales contados con otras palabras, mezclados con ~400 titulares de fondo.

        Se prioriza la precisión (no unir sucesos distintos) sobre la exhaustividad."""
        import itertools
        import headline_sets as H
        now = time.time()
        arts, truth = [], []
        for k, (name, titles) in enumerate(H.EVENTS.items()):
            for j, t in enumerate(titles):
                arts.append(mk(t, f"s{k}_{j}", hours=1 + 0.7 * j, now=now))
                truth.append(name)
        for j, t in enumerate(H.NEAR_MISSES):
            arts.append(mk(t, f"nm{j}", hours=2 + 0.3 * j, now=now))
            truth.append(f"nm{j}")
        n_ev = len(arts)
        for j, t in enumerate(H.background(400)):
            arts.append(mk(t, f"bg{j % 30}", hours=j % 48, now=now))
            truth.append(f"bg{j}")
        lab = cluster_articles(arts)
        tp = fn = fp = 0
        for i, j in itertools.combinations(range(n_ev), 2):
            same_t, same_l = truth[i] == truth[j], lab[i] == lab[j]
            tp += same_t and same_l
            fn += same_t and not same_l
            fp += (not same_t) and same_l
        self.assertEqual(fp, 0, "se han unido sucesos distintos")
        self.assertGreaterEqual(tp / (tp + fn), 0.65, f"recall bajo: tp={tp} fn={fn}")
        in_cluster = sum(1 for i in range(n_ev, len(arts)) if lab.count(lab[i]) > 1)
        self.assertEqual(in_cluster, 0, "el ruido de fondo no debe formar grupos")

    def test_numbers_are_single_tokens(self):
        from atlas.cluster import tokens
        t = tokens("El BCE deja los tipos en el 2,15 % y el Madrid gana 2-1; sismo de 6.4")
        self.assertTrue({"2,15", "2-1", "6.4"} <= t, t)

    def test_generic_words_do_not_merge(self):
        arts = [
            mk("El Gobierno aprueba el decreto de ayudas para la vivienda", "a"),
            mk("El Gobierno aprueba el plan de defensa para la próxima década", "b"),
            mk("El Gobierno presenta el proyecto de presupuestos para el próximo año", "c"),
        ]
        self.assertEqual(self.groups(arts), [[0], [1], [2]])

    def test_time_window(self):
        arts = [mk("Terremoto de magnitud 6 sacude la costa de Chile", "a", hours=1),
                mk("Terremoto de magnitud 6 sacude la costa de Chile", "b", hours=200)]
        self.assertEqual(self.groups(arts, max_hours=72), [[0], [1]])

    def test_same_source_not_merged_unless_nearly_identical(self):
        # series y actualizaciones de un mismo medio no son «varios medios cuentan lo mismo»
        arts = [mk("Incendio forestal obliga a evacuar tres pueblos de Cuenca", "a"),
                mk("Incendio forestal en Cuenca: evacuados tres pueblos", "a")]
        self.assertEqual(len(self.groups(arts)), 2)
        same = [mk("Incendio forestal obliga a evacuar tres pueblos de Cuenca", "a"),
                mk("Incendio forestal obliga a evacuar tres pueblos de Cuenca", "a", hours=2)]
        self.assertEqual(len(self.groups(same)), 1)

    def test_empty_and_single(self):
        self.assertEqual(cluster_articles([]), [])
        self.assertEqual(len(cluster_articles([mk("Solo uno", "a")])), 1)

    def test_scales(self):
        arts = [mk(f"Titular número {i} sobre el tema {i % 37} con palabras {i * 7 % 101} distintas", f"s{i % 9}") for i in range(1500)]
        t = time.time()
        cluster_articles(arts)
        self.assertLess(time.time() - t, 15)


class Relevance(unittest.TestCase):
    def test_monotonic(self):
        base = relevance(n_sources=1, pos=3, age_hours=5)
        self.assertGreater(relevance(n_sources=4, pos=3, age_hours=5), base)     # más medios
        self.assertGreater(relevance(n_sources=1, pos=0, age_hours=5), base)     # más arriba en la portada
        self.assertGreater(relevance(n_sources=1, pos=3, age_hours=1), base)     # más reciente
        self.assertGreater(base, 0)


if __name__ == "__main__":
    unittest.main()
