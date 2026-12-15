"""Generador de datos DE EJEMPLO (sin red) para probar la interfaz y el pipeline completo.

Devuelve un «getter» que sustituye a `http_get`: fabrica feeds RSS sintéticos para cada URL
de la configuración, de modo que todo el pipeline (parseo, clasificación, agrupación,
ranking, conflictos, red de seguridad de Google News…) se ejecuta de verdad.

Los titulares son genéricos e inventados; no describen hechos reales. Los de los conflictos
son deliberadamente neutros («Situación humanitaria en X: la versión de Y») para no fabricar
noticias sobre guerras reales. Los enlaces apuntan a example.com y el resumen empieza por [DEMO].
"""

from __future__ import annotations

import hashlib
import random
import re
from email.utils import format_datetime
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlparse
from xml.sax.saxutils import escape

from .config import Config
from .feeds import FeedError

# (plantilla, etiqueta <category>)
STORIES_ES = [
    ("El Gobierno de {c} presenta el proyecto de presupuestos para el próximo año", "Política"),
    ("La selección de {c} se prepara para el partido decisivo del fin de semana", "Deportes"),
    ("{c} registra el mayor aumento del turismo en la última década", "Economía"),
    ("Un nuevo estudio alerta del impacto del cambio climático en la costa de {c}", "Ciencia"),
    ("Las empresas tecnológicas de {c} anuncian un plan de inversión en inteligencia artificial", "Tecnología"),
    ("El Parlamento de {c} debate la reforma del sistema de pensiones", "Política"),
    ("Estrenan en {c} el documental que recorre cinco siglos de historia del país", "Cultura"),
    ("Los precios de la vivienda en {c} suben por tercer trimestre consecutivo", "Economía"),
    ("Sanidad de {c} lanza una campaña de vacunación contra la gripe invernal", "Salud"),
    ("Una tormenta invernal obliga a cerrar varias carreteras en el norte de {c}", "Sociedad"),
    ("Científicos de {c} desarrollan una batería que se carga en cinco minutos", "Ciencia"),
    ("El banco central de {c} mantiene los tipos de interés sin cambios", "Economía"),
    ("Cientos de personas se manifiestan en la capital de {c} por un mejor transporte público", "Sociedad"),
    ("{c} inaugura la mayor planta solar de la región", "Ciencia"),
    ("La final de la copa nacional de {c} se decide en la prórroga", "Deportes"),
    ("El festival de música de {c} anuncia su cartel con artistas internacionales", "Cultura"),
    ("Los agricultores de {c} piden ayudas ante la subida de los costes de producción", "Economía"),
    ("Un hospital de {c} estrena un innovador tratamiento contra el cáncer", "Salud"),
    ("{c} aprueba una ley para reforzar la protección de datos personales", "Política"),
    ("Opinión: el reto educativo de {c} en la era digital", "Opinión"),
    ("La inflación en {c} se modera en el último mes, según los datos oficiales", "Economía"),
    ("Descubren en {c} un yacimiento arqueológico de más de dos mil años", "Cultura"),
    ("El mercado laboral de {c} cierra el año con cifras récord de empleo", "Economía"),
    ("Una startup de {c} presenta un robot para asistir en tareas del hogar", "Tecnología"),
]
STORIES_EN = [
    ("{c} government unveils budget proposal for the coming year", "Politics"),
    ("{c} national team prepares for the decisive weekend match", "Sport"),
    ("{c} records the biggest rise in tourism in a decade", "Business"),
    ("New study warns of climate change impact on the coast of {c}", "Science"),
    ("Tech firms in {c} announce investment plan in artificial intelligence", "Technology"),
    ("Parliament in {c} debates pension system reform", "Politics"),
    ("Documentary tracing five centuries of {c} history premieres", "Culture"),
    ("House prices in {c} rise for a third consecutive quarter", "Business"),
    ("Health ministry in {c} launches winter flu vaccination campaign", "Health"),
    ("Winter storm forces road closures across northern {c}", "Society"),
    ("Scientists in {c} develop a battery that charges in five minutes", "Science"),
    ("Central bank of {c} holds interest rates steady", "Business"),
    ("Hundreds march in the capital of {c} demanding better public transport", "Society"),
    ("{c} opens the largest solar plant in the region", "Science"),
    ("{c} national cup final goes to extra time", "Sport"),
    ("Music festival in {c} announces lineup with international artists", "Culture"),
    ("Farmers in {c} ask for aid as production costs climb", "Business"),
    ("Hospital in {c} introduces an innovative cancer treatment", "Health"),
    ("{c} passes law to strengthen personal data protection", "Politics"),
    ("Opinion: the education challenge facing {c} in the digital age", "Opinion"),
    ("Inflation in {c} eases last month, official figures show", "Business"),
    ("Archaeologists uncover a site more than two thousand years old in {c}", "Culture"),
    ("Labour market in {c} ends the year with record employment", "Business"),
    ("{c} startup unveils a robot to help with household chores", "Technology"),
]
WORLD_ES = [
    ("La ONU advierte de una crisis alimentaria creciente en varias regiones", "Internacional"),
    ("Los líderes mundiales se reúnen para negociar un nuevo acuerdo climático", "Internacional"),
    ("La inflación global se modera pero preocupa el precio de la energía", "Economía"),
    ("Un nuevo telescopio captura imágenes inéditas de una galaxia lejana", "Ciencia"),
    ("La OMS recomienda reforzar la vigilancia de las enfermedades respiratorias", "Salud"),
    ("Las bolsas mundiales cierran con ganancias tras los datos de empleo", "Economía"),
    ("El comercio internacional se recupera, según el último informe", "Economía"),
    ("Cumbre internacional sobre inteligencia artificial concluye con una declaración conjunta", "Tecnología"),
    ("Los precios del petróleo fluctúan ante la incertidumbre sobre la demanda", "Economía"),
    ("Una misión espacial internacional prepara su próximo lanzamiento", "Ciencia"),
    ("Científicos publican el mayor mapa del fondo oceánico hasta la fecha", "Ciencia"),
    ("El deporte mundial vive una semana de récords y sorpresas", "Deportes"),
]
WORLD_EN = [
    ("UN warns of growing food crisis across several regions", "World"),
    ("World leaders meet to negotiate a new climate agreement", "World"),
    ("Global inflation eases but energy prices remain a concern", "Business"),
    ("New telescope captures unseen images of a distant galaxy", "Science"),
    ("WHO recommends stronger surveillance of respiratory diseases", "Health"),
    ("World stock markets close higher after jobs data", "Business"),
    ("International trade recovers, latest report finds", "Business"),
    ("International AI summit ends with a joint declaration", "Technology"),
    ("Oil prices swing on demand uncertainty", "Business"),
    ("International space mission prepares its next launch", "Science"),
    ("Scientists publish the largest map of the ocean floor to date", "Science"),
    ("World sport enjoys a week of records and surprises", "Sport"),
]
TOPICS_ES = ["Situación humanitaria", "Negociaciones diplomáticas", "Reacciones internacionales",
             "Impacto económico", "Balance de la jornada", "Ayuda humanitaria", "Declaraciones oficiales",
             "Evolución de la situación", "Posición de los gobiernos", "Consecuencias para la población"]
TOPICS_EN = ["Humanitarian situation", "Diplomatic talks", "International reaction", "Economic impact",
             "Daily briefing", "Aid deliveries", "Official statements", "Developments on the ground",
             "Government positions", "Consequences for civilians"]
VARIANTS = ["", "", " tras una jornada intensa", " según fuentes oficiales", ": las claves", " y ahora qué"]
VARIANTS_EN = ["", "", " after a busy day", ", officials say", ": what we know", " and what comes next"]


def _rng(*parts: str) -> random.Random:
    return random.Random(int(hashlib.sha1("|".join(parts).encode()).hexdigest()[:12], 16))


def _rfc822(ts: float) -> str:
    return format_datetime(datetime.fromtimestamp(ts, tz=timezone.utc), usegmt=True)


def _rss(items: list[dict]) -> bytes:
    out = ['<?xml version="1.0" encoding="utf-8"?>',
           '<rss version="2.0" xmlns:media="http://search.yahoo.com/mrss/"><channel><title>demo</title>']
    for it in items:
        row = [f"<title>{escape(it['title'])}</title>", f"<link>{escape(it['link'])}</link>",
               f"<description>{escape(it['summary'])}</description>",
               f"<pubDate>{_rfc822(it['ts'])}</pubDate>"]
        if it.get("cat"):
            row.append(f"<category>{escape(it['cat'])}</category>")
        if it.get("image"):
            row.append(f'<media:thumbnail url="{escape(it["image"])}" width="640" height="360"/>')
        if it.get("pub"):
            row.append(f'<source url="{escape(it["pub_url"])}">{escape(it["pub"])}</source>')
        out.append("<item>" + "".join(row) + "</item>")
    out.append("</channel></rss>")
    return "".join(out).encode("utf-8")


def make_getter(cfg: Config, now: float):
    """Devuelve una función con la firma de `feeds.http_get` que fabrica feeds de ejemplo."""
    feed_src: dict[str, str] = {}
    for sid, s in cfg.sources.items():
        for f in s.feeds:
            feed_src[f.url] = sid
    for c in cfg.conflicts.values():
        for e in c.sources:
            for f in e.feeds or []:
                feed_src[f.url] = e.source
    member: dict[str, list] = {}
    for c in cfg.conflicts.values():
        side_label = {s.id: s.label for s in c.sides}
        for e in c.sources:
            member.setdefault(e.source, []).append((c, e.side, side_label[e.side]))
    by_domain = {s.domain: sid for sid, s in cfg.sources.items() if s.domain}
    gn_host = urlparse(cfg.settings.get("google_news", {}).get("base", "https://news.google.com/rss")).hostname

    def story_items(sid: str, with_conflicts: bool, as_gnews: bool = False) -> list[dict]:
        s = cfg.sources[sid]
        rng = _rng("src", sid)
        es = s.lang == "es"
        country = cfg.countries.get(s.country)
        if country:
            bank, cname = (STORIES_ES if es else STORIES_EN), country.name
            order = list(range(len(bank)))
            _rng("order", country.code).shuffle(order)       # misma selección de historias por país
        else:
            bank, cname = (WORLD_ES if es else WORLD_EN), ""
            order = list(range(len(bank)))
            _rng("order", "world").shuffle(order)
        n = min(len(bank), rng.randint(max(8, len(bank) // 2), len(bank)))
        picked = [order[i] for i in sorted(rng.sample(range(len(order)), n))]
        variants = VARIANTS if es else VARIANTS_EN
        items = []
        for rank, k in enumerate(picked):
            tpl, cat = bank[k]
            age_h = 0.6 + order.index(k) * 2.9 + rng.uniform(-1.2, 1.2)
            title = tpl.format(c=cname) + rng.choice(variants)
            has_img = rng.random() < 0.7
            items.append({
                "title": title, "link": f"https://example.com/demo/{sid}/{k}",
                "summary": "[DEMO] " + ("Texto de ejemplo generado automáticamente para probar la interfaz. "
                                        "Este contenido no es una noticia real." if es else
                                        "Sample text generated to test the interface. This is not a real news story."),
                "ts": now - max(0.2, age_h) * 3600, "cat": cat,
                "image": f"https://demo.invalid/img/{sid}-{k}.svg" if has_img else "",
            })
        if with_conflicts:
            items += conflict_items(sid)
        items.sort(key=lambda x: -x["ts"])
        if as_gnews:
            for it in items:
                it.update(pub=s.name, pub_url=s.site, title=it["title"] + f" - {s.name}",
                          link=f"https://news.google.com/rss/articles/demo-{hashlib.sha1(it['link'].encode()).hexdigest()[:16]}")
        return items

    def conflict_items(sid: str, only: str | None = None) -> list[dict]:
        s = cfg.sources[sid]
        es = s.lang == "es"
        out = []
        for c, side, label in member.get(sid, []):
            if only and c.id != only:
                continue
            rng = _rng("conf", sid, c.id)
            topics = TOPICS_ES if es else TOPICS_EN
            nm = c.name.lower()
            kw = next((k for k in c.keywords if k in nm), c.keywords[0]).capitalize()
            extra = f" ({c.require[0]})" if c.require else ""
            for t in rng.sample(range(len(topics)), min(len(topics), rng.randint(5, 9))):
                variants = VARIANTS if es else VARIANTS_EN
                title = f"{topics[t]} en {kw}{extra}" if es else f"{topics[t]} in {kw}{extra}"
                title += rng.choice(variants)
                out.append({
                    "title": title, "link": f"https://example.com/demo/{sid}/{c.id}/{t}",
                    "summary": f"[DEMO] Cobertura de ejemplo desde la perspectiva de «{label}». Contenido ficticio.",
                    "ts": now - (1.0 + t * 5.5 + rng.uniform(0, 3)) * 3600, "cat": "Internacional" if es else "World",
                    "image": f"https://demo.invalid/img/{sid}-{c.id}-{t}.svg" if rng.random() < 0.6 else "",
                })
        return out

    def broken(sid: str) -> str | None:
        h = int(hashlib.sha1(sid.encode()).hexdigest()[:6], 16)
        if h % 19 == 0:
            return "http"       # error de red
        if h % 29 == 0:
            return "empty"
        return None

    def getter(url, *, timeout=15, max_bytes=0, user_agent="", retries=0):  # noqa: ARG001
        p = urlparse(url)
        if p.hostname == gn_host:
            q = parse_qs(p.query)
            if p.path.endswith("/search"):
                query = (q.get("q") or [""])[0]
                m = re.search(r"site:(\S+)", query)
                sid = by_domain.get(m.group(1)) if m else None
                if not sid:
                    return _rss([])
                rest = re.sub(r"when:\S+", "", query[m.end():]).strip()
                if rest:                                    # complemento de conflicto
                    for c, _side, _l in member.get(sid, []):
                        if c.query and c.query in rest:
                            its = conflict_items(sid, c.id)
                            for it in its:
                                it.update(pub=cfg.sources[sid].name, pub_url=cfg.sources[sid].site,
                                          title=it["title"] + f" - {cfg.sources[sid].name}",
                                          link=f"https://news.google.com/rss/articles/demo-{hashlib.sha1(it['link'].encode()).hexdigest()[:16]}")
                            return _rss(its)
                    return _rss([])
                return _rss(story_items(sid, with_conflicts=False, as_gnews=True)[:20])
            gl = (q.get("gl") or [""])[0]                  # titulares por país
            ids = [sid for sid, s in cfg.sources.items() if s.country == gl][:4]
            its: list[dict] = []
            for sid in ids:
                its += story_items(sid, with_conflicts=False, as_gnews=True)[:6]
            its.append({"title": "Diario Regional de Ejemplo informa de novedades locales - Diario Regional",
                        "link": f"https://news.google.com/rss/articles/demo-reg-{gl}", "summary": "[DEMO]",
                        "ts": now - 3 * 3600, "pub": "Diario Regional", "pub_url": "https://diario-regional.example.org"})
            its.sort(key=lambda x: -x["ts"])
            return _rss(its)
        sid = feed_src.get(url)
        if sid is None:
            raise FeedError("HTTP 404 (demo)")
        mode = broken(sid)
        if mode == "http":
            raise FeedError("HTTP 503 (demo)")
        if mode == "empty":
            return _rss([])
        return _rss(story_items(sid, with_conflicts=True))

    return getter
