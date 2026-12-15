"""Clasificación de noticias por sección (heurística multilingüe y sin dependencias).

Orden de evidencias: sección fijada en el feed > ruta de la URL > etiquetas <category> del feed
> palabras clave del titular. Si nada encaja, "general".
"""

from __future__ import annotations

import re
import unicodedata
from urllib.parse import urlparse

CATEGORIES = ("politica", "economia", "internacional", "sociedad", "deportes",
              "tecnologia", "ciencia", "salud", "cultura", "opinion", "general")

# Prioridad: la primera categoría cuyo trozo aparezca gana (opinión y deportes primero:
# /opinion/politica/ es opinión; /deportes/economia/ es deporte).
_STEMS: list[tuple[str, tuple[str, ...]]] = [
    ("opinion", ("opinion", "opini", "editorial", "column", "tribuna", "comment", "analisis", "analysis", "cartas", "letters", "perspectives", "blog")),
    ("deportes", ("sport", "deport", "futbol", "football", "soccer", "fussball", "calcio", "esporte", "basket", "baloncesto", "tennis", "tenis", "nba", "motor", "formula1", "cricket", "rugby", "olymp", "olimp", "ciclismo", "golf", "liga", "laliga")),
    ("economia", ("econom", "business", "negocio", "empresa", "finanz", "wirtschaft", "economie", "market", "mercado", "bolsa", "bourse", "finance", "dinero", "money", "trade", "comercio", "industria", "borsa", "invest")),
    ("tecnologia", ("tecnolog", "tech", "technology", "digital", "ciber", "cyber", "software", "internet", "gadget", "android", "movil", "mobile", "innovaci", "startup", "gaming", "videojuego", "ai", "ia")),
    ("ciencia", ("cienc", "science", "wissenschaft", "espacio", "space", "astronom", "clima", "climate", "medioambiente", "environment", "ambiente", "naturaleza", "nature", "energia", "planeta")),
    ("salud", ("salud", "health", "sante", "gesundheit", "saude", "salute", "medic", "covid", "bienestar", "sanidad", "wellbeing")),
    ("cultura", ("cultur", "arts", "arte", "cine", "film", "movie", "music", "musica", "libros", "books", "entertainment", "kultur", "spectacle", "television", "tv", "teatro", "theatre", "celebrit", "ocio", "estilo", "lifestyle", "viajes", "travel", "gastronom", "food", "sociedad-y-cultura")),
    ("politica", ("politic", "politik", "politique", "politica", "election", "elecci", "parliament", "parlamento", "government", "gobierno", "congress", "congreso", "senate", "senado", "wahl", "elezioni", "policy")),
    ("internacional", ("internacional", "international", "world", "mundo", "welt", "monde", "ausland", "esteri", "exterior", "global", "europe", "europa", "asia", "africa", "americas", "middle-east", "oriente", "latinoamerica", "foreign", "us-world")),
    ("sociedad", ("sociedad", "society", "sucesos", "crime", "crimen", "justice", "justicia", "tribunales", "local", "nacional", "national", "education", "educacion", "vivienda", "inmigra", "migraci", "immigra", "accident", "tiempo", "weather", "police", "polic", "nation", "uk-news", "us-news", "australia-news")),
]

_KEYWORDS: list[tuple[str, re.Pattern]] = [
    ("deportes", re.compile(r"\b(f[uú]tbol|laliga|champions|nba|tenis|baloncesto|football|soccer|olympic|olimpic|grand slam|formula 1|rugby|cricket|premier league|mundial de)\b", re.I)),
    ("economia", re.compile(r"\b(econom[ií]a|inflaci[oó]n|ibex|bolsa|mercados?|pib|gdp|inflation|stocks?|shares|earnings|tipos de inter[eé]s|interest rates?|tariffs?|aranceles?|petr[oó]leo|bitcoin|banco central|central bank|wall street)\b", re.I)),
    ("tecnologia", re.compile(r"\b(inteligencia artificial|chatgpt|openai|iphone|ciberataque|hackers?|software|startup|semiconductor|artificial intelligence|cyberattack|smartphone)\b", re.I)),
    ("salud", re.compile(r"\b(salud|hospital|vacuna|virus|c[aá]ncer|health|vaccine|cancer|outbreak|brote|epidemia|pandemic)\b", re.I)),
    ("ciencia", re.compile(r"\b(cient[ií]ficos?|nasa|astronaut|climate change|cambio clim[aá]tico|telescop|scientists?|researchers?)\b", re.I)),
    ("cultura", re.compile(r"\b(pel[ií]cula|festival de cine|[aá]lbum|concierto|oscar|goya|novela|exposici[oó]n|museo|film|movie|concert|box office)\b", re.I)),
    ("politica", re.compile(r"\b(gobierno|ministr[oa]s?|parlament|congreso|senado|elecciones|election|vote|parliament|senate|congress|government|president|presidente|primer ministro|prime minister)\b", re.I)),
]

_SPLIT = re.compile(r"[/\-_.?=&+:,;]+")


def _fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.lower())
    return "".join(c for c in s if not unicodedata.combining(c))


def _match_stem(token: str) -> str | None:
    for cat, stems in _STEMS:
        for st in stems:
            if token == st or (len(st) >= 5 and token.startswith(st)):
                return cat
    return None


def from_path(url: str) -> str | None:
    """Categoría deducida de los segmentos de la ruta (/deportes/futbol/...)."""
    segs = [s for s in _SPLIT.split(_fold(urlparse(url).path)) if s]
    # Se evalúan los segmentos en orden: el primero que encaja manda.
    for seg in segs[:5]:
        cat = _match_stem(seg)
        if cat:
            return cat
    return None


def from_tags(tags: list[str]) -> str | None:
    for tag in tags:
        for tok in _SPLIT.split(_fold(tag).replace(" ", "-")):
            cat = _match_stem(tok) if tok else None
            if cat:
                return cat
    return None


def from_title(title: str) -> str | None:
    for cat, rx in _KEYWORDS:
        if rx.search(title):
            return cat
    return None


def normalize_hint(hint: str | None) -> str | None:
    if not hint:
        return None
    h = _fold(hint)
    return h if h in CATEGORIES else _match_stem(h)


def classify(url: str, tags: list[str], title: str, hint: str | None = None, default: str = "general") -> str:
    return (normalize_hint(hint) or from_path(url) or from_tags(tags) or from_title(title) or default)
