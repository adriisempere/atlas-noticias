"""«Destacadas»: los sucesos más importantes del mundo, tomando todos los países a la vez.

Se parte de las noticias mejor situadas de cada país y de la portada mundial, se vuelven a agrupar por suceso
(esta vez entre países) y se puntúa cada suceso por lo que lo cuentan:

  · cuántos medios distintos lo publican,
  · en cuántos países distintos (un suceso que aparece en 8 países pesa más que uno que cuentan 8 medios de un solo país),
  · lo arriba que lo pone cada medio en su portada y lo reciente que es.

No hay criterio editorial: es el mismo principio que la relevancia de cada país, ampliado al conjunto.
Limitación conocida: el agrupamiento compara palabras, no significados, así que un mismo suceso contado en idiomas
distintos solo se une si comparten nombres, cifras o términos (Trump, G20, 2,15…).
"""

from __future__ import annotations

import math
from collections import defaultdict
from typing import Callable

from .cluster import cluster_articles


def global_relevance(*, n_sources: int, n_countries: int, pos: int, age_hours: float, half_life: float = 18.0) -> float:
    """Como `relevance`, pero un suceso cubierto en varios países pesa más que el mismo número de medios de un solo país."""
    boost = 1.0 + 0.9 * math.log(max(1, n_sources)) + 0.8 * math.log(max(1, n_countries))
    prominence = 1.0 / (1.0 + max(0, pos) / 6.0)
    decay = 0.5 ** (max(0.0, age_hours) / half_life)
    return round(100 * boost * (0.55 + 0.9 * prominence) * (0.12 + 0.88 * decay) / 1.45, 2)


# Los sucesos que solo cuenta un país (o un medio) se incluyen únicamente para rellenar, y puntúan menos.
TIER_FACTOR = {0: 1.0, 1: 0.5, 2: 0.3}
VIA_FACTOR = 0.92


def build_top(pool: list[dict], *, now: float, country_of: Callable[[dict], str], threshold: float = 0.30,
              max_hours: float = 72, half_life: float = 18.0, min_countries: int = 2, min_items: int = 30,
              max_events: int = 120, max_members: int = 12) -> tuple[list[dict], dict]:
    """De una lista de noticias (de todos los países) saca los sucesos más importantes.

    `pool`: dicts con id, title, summary, ts, source, pos. `country_of(a)` da el país del medio.
    Devuelve (noticias de los sucesos elegidos, copias con `score` global y `cluster`/`csize` globales; estadísticas).
    """
    seen: set[str] = set()
    uniq = []
    for a in pool:                                   # una misma noticia puede venir de «mundo» y de un país
        if a["id"] not in seen:
            seen.add(a["id"])
            uniq.append(a)
    if not uniq:
        return [], {"pool": 0, "events": 0, "international": 0}
    labels = cluster_articles(uniq, threshold=threshold, max_hours=max_hours)
    groups: dict[int, list[dict]] = defaultdict(list)
    for a, lb in zip(uniq, labels):
        groups[lb].append(a)

    events = []
    for members in groups.values():
        n_src = len({m["source"] for m in members})
        countries = {c for c in (country_of(m) for m in members) if c}
        n_ctry = max(1, len(countries))
        tier = 0 if n_ctry >= min_countries else 1 if n_src >= 2 else 2
        scored = []
        for m in members:
            sc = global_relevance(n_sources=n_src, n_countries=n_ctry, pos=m.get("pos", 0),
                                  age_hours=(now - m["ts"]) / 3600, half_life=half_life)
            if m.get("via"):                          # a igualdad de cobertura, encabeza el medio directo y no el enlace de Google News
                sc *= VIA_FACTOR
            scored.append((round(sc * TIER_FACTOR[tier], 2), m))
        scored.sort(key=lambda x: -x[0])
        events.append({"tier": tier, "score": scored[0][0], "members": scored, "n_src": n_src, "n_ctry": n_ctry,
                       "cid": min(members, key=lambda m: m["ts"])["id"]})

    events.sort(key=lambda e: -e["score"])
    chosen = [e for e in events if e["tier"] == 0][:max_events]
    if len(chosen) < min_items:                      # pocos sucesos internacionales (datos escasos): se rellena con los demás
        for e in events:
            if len(chosen) >= min(min_items, max_events):
                break
            if e["tier"] > 0:
                chosen.append(e)
    chosen.sort(key=lambda e: -e["score"])

    out: list[dict] = []
    for e in chosen:
        for sc, m in e["members"][:max_members]:
            d = dict(m)
            d["score"] = sc
            d.pop("cluster", None)
            d.pop("csize", None)
            if len(e["members"]) > 1:
                d["cluster"], d["csize"] = e["cid"], e["n_src"]
            out.append(d)
    stats = {"pool": len(uniq), "events": len(chosen), "international": sum(1 for e in chosen if e["tier"] == 0),
             "outlets": len({m["source"] for e in chosen for _s, m in e["members"]}),
             "countries": len({c for e in chosen for c in (country_of(m) for _s, m in e["members"]) if c})}
    return out, stats
