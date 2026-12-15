"""Agrupación de titulares del mismo suceso y cálculo de relevancia.

La relevancia de una noticia no se decide a mano: sube cuando muchos medios distintos
cuentan lo mismo, cuando el medio la sitúa arriba de su portada y cuando es reciente.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter, defaultdict

# las cifras con separadores (2,15 · 6.4 · 2-1 · 1.250) cuentan como UN token: identifican el suceso
_WORD = re.compile(r"\d+(?:[.,:/\-]\d+)+|\w+", re.UNICODE)

# Palabras vacías mínimas en varios idiomas + ruido típico de titulares.
_STOP = frozenset("""
a al algo ante antes aqui asi aun aunque bajo bien cada como con contra cual cuando de del desde donde dos el ella ellos en entre era es esa ese eso esta estan este esto fue ha han hasta hay la las le les lo los mas me mi muy no nos nuestro o os otra otro para pero por porque que quien se ser si sin sobre son su sus te tiene tras tu un una uno unos y ya
the and for are but not you all any can had her was one our out day get has him his how man new now old see two way who boy did its let put say she too use that with have this will your from they been were what when which their there about after again against also amid says said over into more than then them these those would could should while where being between during before under until very just only still each other some such
le la les des du de un une et est en pour que qui dans par sur au aux ce ces cette son sa ses leur leurs plus pas ne se sont ont avec sans
der die das den dem des ein eine einen und ist sind war von zu mit auf fur im am bei nach auch nicht wie als oder aus um bis noch nur aber
il lo gli di da che per con una dei delle del della nel nella sono come anche piu
os as um uma uns umas do da dos das no na nos nas em por para com mais como foi sao
video fotos foto live update updates news noticias noticia ultima hora direct directo vivo breaking exclusive watch read opinion
""".split())

_ALIAS = {"kiev": "kyiv", "kyev": "kyiv", "moscu": "moscow", "moscou": "moscow", "moskau": "moscow",
          "pekin": "beijing", "peking": "beijing", "ee": "usa", "eeuu": "usa", "washington": "usa"}


def fold(text: str) -> str:
    s = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in s if not unicodedata.combining(c))


def _stem(tok: str) -> str:
    tok = _ALIAS.get(tok, tok)
    return tok[:6] if len(tok) > 6 and not tok[0].isdigit() else tok


def tokens(text: str) -> set[str]:
    out = set()
    for w in _WORD.findall(fold(text)):
        if w in _STOP or (len(w) < 3 and not w.isdigit()) or (w.isdigit() and len(w) < 2):
            continue
        out.add(_stem(w))
    return out


def _norm(vec: dict[str, float]) -> float:
    return math.sqrt(sum(v * v for v in vec.values())) or 1.0


def cluster_articles(arts: list[dict], *, threshold: float = 0.30, max_hours: float = 72,
                     max_size: int = 25, min_shared: int = 2) -> list[int]:
    """Devuelve, para cada noticia, el número de su grupo (0..K-1).

    Cada noticia necesita 'title', 'summary', 'ts' y 'source'. Se usa TF-IDF sobre titular
    (peso 1) y resumen (peso 0,3) con similitud coseno; dos noticias de un mismo medio casi
    nunca se agrupan (series tipo "día 1.371" no son el mismo suceso).
    """
    n = len(arts)
    if n == 0:
        return []
    docs: list[Counter] = []
    for a in arts:
        t = tokens(a["title"])
        s = tokens((a.get("summary") or "")[:220]) - t
        tf: Counter = Counter()
        for tok in t:
            tf[tok] += 1.0
        for tok in s:
            tf[tok] += 0.3
        docs.append(tf)
    df: Counter = Counter()
    for d in docs:
        df.update(d.keys())
    cutoff = max(30, int(0.12 * n))
    vecs: list[dict[str, float]] = []
    for d in docs:
        v = {t: w * math.log((n + 1) / (df[t] + 0.5)) for t, w in d.items() if df[t] <= cutoff}
        norm = _norm(v)
        vecs.append({t: x / norm for t, x in v.items()})

    order = sorted(range(n), key=lambda i: arts[i]["ts"])
    postings: dict[str, list[tuple[int, float]]] = defaultdict(list)
    label = [-1] * n
    members: list[list[int]] = []
    csum: list[dict[str, float]] = []
    csrc: list[set[str]] = []

    for i in order:
        v = vecs[i]
        best_c = -1
        if v:
            sims: dict[int, float] = defaultdict(float)
            shared: dict[int, int] = defaultdict(int)
            for t, w in v.items():
                for j, wj in postings.get(t, ()):
                    sims[j] += w * wj
                    shared[j] += 1
            per: dict[int, tuple[float, int]] = {}
            for j, s in sims.items():
                if shared[j] < min_shared:
                    continue
                c = label[j]
                if s > per.get(c, (0.0, -1))[0]:
                    per[c] = (s, j)
            for c, (s, j) in sorted(per.items(), key=lambda kv: -kv[1][0]):
                if s < threshold:
                    break
                if len(members[c]) >= max_size:
                    continue
                if abs(arts[i]["ts"] - arts[j]["ts"]) > max_hours * 3600:
                    continue
                if arts[i]["source"] in csrc[c] and s < 0.88:
                    continue
                cs = csum[c]
                cos = sum(w * cs.get(t, 0.0) for t, w in v.items()) / _norm(cs)
                if cos < threshold * 0.6:
                    continue
                best_c = c
                break
        if best_c < 0:
            best_c = len(members)
            members.append([])
            csum.append({})
            csrc.append(set())
        label[i] = best_c
        members[best_c].append(i)
        csrc[best_c].add(arts[i]["source"])
        cs = csum[best_c]
        for t, w in v.items():
            cs[t] = cs.get(t, 0.0) + w
            postings[t].append((i, w))
    return label


def relevance(*, n_sources: int, pos: int, age_hours: float, half_life: float = 18.0) -> float:
    """Puntuación 0-~200: más medios, mejor posición en portada y más reciente => más alta."""
    boost = 1.0 + 0.9 * math.log(max(1, n_sources))
    prominence = 1.0 / (1.0 + max(0, pos) / 6.0)
    decay = 0.5 ** (max(0.0, age_hours) / half_life)
    return round(100 * boost * (0.55 + 0.9 * prominence) * (0.12 + 0.88 * decay) / 1.45, 2)
