"""Descarga y lectura robusta de feeds RSS 2.0, Atom y RSS 1.0 (RDF).

Solo biblioteca estándar. Pensado para feeds "del mundo real": XML mal formado,
entidades HTML sueltas, fechas en mil formatos, imágenes escondidas en el HTML...
"""

from __future__ import annotations

import hashlib
import html
import http.client
import random
import re
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
import zlib
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html.entities import name2codepoint
from urllib.parse import parse_qsl, quote_plus, urlencode, urljoin, urlparse, urlsplit, urlunsplit


class FeedError(Exception):
    """Error legible al descargar o interpretar un feed."""


# ───────────────────────────── HTTP ─────────────────────────────

ACCEPT = ("application/rss+xml, application/atom+xml, application/rdf+xml, "
          "application/xml;q=0.9, text/xml;q=0.8, */*;q=0.5")


def _inflate(raw: bytes, wbits: int, limit: int) -> bytes:
    d = zlib.decompressobj(wbits)
    out = d.decompress(raw, limit + 1)
    if len(out) > limit:
        raise FeedError("respuesta demasiado grande")
    return out


def _decode_body(raw: bytes, encoding: str, limit: int) -> bytes:
    try:
        if "gzip" in encoding or raw[:2] == b"\x1f\x8b":
            return _inflate(raw, 16 + zlib.MAX_WBITS, limit)
        if "deflate" in encoding:
            try:
                return _inflate(raw, zlib.MAX_WBITS, limit)
            except zlib.error:
                return _inflate(raw, -zlib.MAX_WBITS, limit)
    except zlib.error:
        raise FeedError("contenido comprimido corrupto") from None
    return raw


def http_get(url: str, *, timeout: float = 15, max_bytes: int = 4_000_000,
             user_agent: str = "AtlasNoticias/1.0", retries: int = 1) -> bytes:
    """Descarga una URL (solo http/https) con límite de tamaño y reintentos."""
    if urlparse(url).scheme not in ("http", "https"):
        raise FeedError("esquema de URL no permitido")
    last: FeedError | None = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": user_agent,
                "Accept": ACCEPT,
                "Accept-Encoding": "gzip, deflate",
                "Accept-Language": "es,en;q=0.8",
            })
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read(max_bytes + 1)
                if len(raw) > max_bytes:
                    raise FeedError("respuesta demasiado grande")
                return _decode_body(raw, (resp.headers.get("Content-Encoding") or "").lower(), max_bytes)
        except FeedError:
            raise
        except urllib.error.HTTPError as exc:
            last = FeedError(f"HTTP {exc.code}")
            if exc.code not in (408, 429, 500, 502, 503, 504):
                raise last from None
        except (urllib.error.URLError, http.client.HTTPException, OSError) as exc:
            reason = getattr(exc, "reason", exc)
            last = FeedError(f"red: {reason}")
        if attempt < retries:
            time.sleep(1.0 + random.random())
    assert last is not None
    raise last


# ───────────────────────────── Texto y fechas ─────────────────────────────

_TAG = re.compile(r"<[^>]+>")
_WS = re.compile(r"\s+")
_BLOCKS = re.compile(r"(?is)<(script|style)[^>]*>.*?</\1>")
_BREAKS = re.compile(r"(?i)<br\s*/?>|</p>|</div>|</li>|</h\d>")
_WP_TAIL = re.compile(r"(?is)\s*The post .{0,200}? appeared first on .{0,120}?\.?\s*$")


def clean_text(s: str | None) -> str:
    """Convierte HTML/entidades en texto plano de una línea."""
    if not s:
        return ""
    s = _BLOCKS.sub(" ", s)
    s = _BREAKS.sub(" ", s)
    s = _TAG.sub(" ", s)
    s = html.unescape(s)
    return _WS.sub(" ", s).strip()


def truncate(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    cut = text[:limit]
    space = cut.rfind(" ")
    if space > limit * 0.6:
        cut = cut[:space]
    return cut.rstrip(" ,;:.-–—") + "…"


_TZ = {"UT": 0, "UTC": 0, "GMT": 0, "Z": 0, "EST": -5, "EDT": -4, "CST": -6, "CDT": -5, "MST": -7,
       "MDT": -6, "PST": -8, "PDT": -7, "CET": 1, "CEST": 2, "EET": 2, "EEST": 3, "MSK": 3,
       "BST": 1, "WET": 0, "WEST": 1, "IST": 5.5, "PKT": 5, "JST": 9, "KST": 9, "HKT": 8,
       "SGT": 8, "AEST": 10, "AEDT": 11, "NZST": 12, "NZDT": 13}
_TZ_TAIL = re.compile(r"\s([A-Za-z]{1,5})$")
_FORMATS = ("%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%d.%m.%Y %H:%M:%S", "%d.%m.%Y %H:%M",
            "%Y/%m/%d %H:%M:%S", "%a, %d %b %Y %H:%M:%S", "%d %b %Y %H:%M:%S", "%b %d, %Y %H:%M:%S")


def parse_date(value: str | None) -> float | None:
    """Devuelve un timestamp UTC (segundos) o None si no se entiende."""
    if not value:
        return None
    s = value.strip()
    if not s:
        return None
    if s.isdigit() and len(s) in (10, 13):
        return int(s) / (1000 if len(s) == 13 else 1)
    # RFC 822 con zona en texto (CEST, EST...) -> desplazamiento numérico
    m = _TZ_TAIL.search(s)
    rfc = s
    if m and m.group(1).upper() in _TZ and not s[: m.start()].endswith(("+", "-")):
        off = _TZ[m.group(1).upper()]
        sign = "+" if off >= 0 else "-"
        hh, mm = int(abs(off)), int(round((abs(off) % 1) * 60))
        rfc = f"{s[: m.start()]} {sign}{hh:02d}{mm:02d}"
    try:
        dt = parsedate_to_datetime(rfc)
        if dt is not None:
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.timestamp()
    except (TypeError, ValueError, IndexError, OverflowError):
        pass
    iso = s.replace(",", ".") if re.search(r"\d,\d{1,6}(Z|[+-]|$)", s) else s
    try:
        dt = datetime.fromisoformat(iso)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except ValueError:
        pass
    for fmt in _FORMATS:
        try:
            return datetime.strptime(s, fmt).replace(tzinfo=timezone.utc).timestamp()
        except ValueError:
            continue
    return None


# ───────────────────────────── URLs ─────────────────────────────

_TRACK = re.compile(r"^(utm_|fbclid|gclid|mc_|ocid|cmpid|xtor|at_|ref$|ref_src|_ga|oc$|taid|ito$|cid$|ns_|dicbo|sref|smid|share)", re.I)


def canon_url(url: str) -> str:
    """URL normalizada para deduplicar (sin parámetros de seguimiento ni fragmento)."""
    p = urlsplit(url.strip())
    query = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True) if not _TRACK.match(k)]
    path = p.path or "/"
    if len(path) > 1:
        path = path.rstrip("/") or "/"
    host = p.netloc.lower()
    host = host[4:] if host.startswith("www.") else host
    # http/https y con/sin «www.» son la misma noticia a efectos de duplicados
    return urlunsplit(("https" if p.scheme.lower() in ("http", "https") else p.scheme.lower(), host, path, urlencode(query), ""))


def article_id(url: str) -> str:
    return hashlib.sha1(canon_url(url).encode("utf-8")).hexdigest()[:12]


def safe_http_url(url: str | None, base: str | None = None) -> str:
    """Devuelve la URL si es http(s); si no, cadena vacía (evita javascript:, data:, etc.)."""
    if not url:
        return ""
    url = url.strip()
    if base:
        url = urljoin(base, url)
    if url.startswith("//"):
        url = "https:" + url
    return url if urlparse(url).scheme in ("http", "https") and len(url) < 1500 else ""


def https_image(url: str | None, base: str | None = None) -> str:
    u = safe_http_url(url, base)
    if u.startswith("http://"):
        u = "https://" + u[7:]
    return u


# ───────────────────────────── XML ─────────────────────────────

_XML_BAD = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f]")
_BARE_AMP = re.compile(r"&(?!(?:[A-Za-z][A-Za-z0-9]*|#\d+|#x[0-9A-Fa-f]+);)")
_NAMED_ENT = re.compile(r"&([A-Za-z][A-Za-z0-9]*);")
_XML_ENTS = {"amp", "lt", "gt", "quot", "apos"}
_XML_DECL = re.compile(r"^\s*<\?xml[^>]*\?>", re.I)


def _ln(tag) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _sanitize(text: str) -> str:
    text = _XML_BAD.sub("", text)

    def ent(m: re.Match) -> str:
        name = m.group(1)
        if name in _XML_ENTS:
            return m.group(0)
        code = name2codepoint.get(name)
        return f"&#{code};" if code else m.group(0)

    text = _NAMED_ENT.sub(ent, text)
    return _BARE_AMP.sub("&amp;", text)


def _decode_text(data: bytes) -> str:
    head = data[:200].decode("ascii", "ignore")
    m = re.search(r'encoding=["\']([\w.-]+)["\']', head)
    for enc in ([m.group(1)] if m else []) + ["utf-8", "cp1252"]:
        try:
            return data.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return data.decode("utf-8", "replace")


def _parse_xml(data: bytes) -> ET.Element:
    data = data.lstrip()
    if re.search(rb"<!ENTITY", data[:5000], re.I):
        raise FeedError("XML con definiciones de entidades (rechazado por seguridad)")
    head = data[:600].lower()
    if head.startswith(b"<!doctype html") or b"<html" in head:
        raise FeedError("la URL devuelve una página HTML, no un feed (¿bloqueo anti-bots o URL cambiada?)")
    try:
        return ET.fromstring(data)
    except ET.ParseError:
        pass
    text = _XML_DECL.sub("", _sanitize(_decode_text(data)))
    try:
        return ET.fromstring(text.encode("utf-8"))
    except ET.ParseError as exc:
        raise FeedError(f"XML inválido: {exc}") from None


_IMG_EXT = re.compile(r"\.(jpe?g|png|webp|avif|gif)(\?|$)", re.I)
_IMG_SRC = re.compile(r"""<img[^>]+?src=["']([^"']+)["']""", re.I)
_PIXEL = re.compile(r"(pixel|1x1|spacer|blank\.gif|/ads?/|feedburner\.com/~)", re.I)


def _t(el: ET.Element | None) -> str:
    return "".join(el.itertext()).strip() if el is not None else ""


def _by_name(el: ET.Element) -> dict[str, list[ET.Element]]:
    out: dict[str, list[ET.Element]] = {}
    for c in el:
        n = _ln(c.tag).lower()
        if n:
            out.setdefault(n, []).append(c)
    return out


def _find_link(ch: dict[str, list[ET.Element]], base: str) -> str:
    for e in ch.get("origlink", []):
        u = safe_http_url(_t(e), base)
        if u:
            return u
    for e in ch.get("link", []):
        href = e.get("href")
        if href and e.get("rel") in (None, "alternate"):
            u = safe_http_url(href, base)
            if u:
                return u
    for e in ch.get("link", []):
        u = safe_http_url(_t(e), base)
        if u:
            return u
    for e in ch.get("guid", []) + ch.get("id", []):
        if e.get("isPermaLink", "true").lower() != "false":
            u = safe_http_url(_t(e), base)
            if u:
                return u
    return ""


def _find_image(el: ET.Element, ch: dict[str, list[ET.Element]], base: str, html_blobs: list[str]) -> str:
    cands: list[str] = []
    for e in el.iter():
        n = _ln(e.tag).lower()
        if n in ("content", "thumbnail") and e.get("url"):
            medium, typ = (e.get("medium") or "").lower(), (e.get("type") or "").lower()
            if n == "thumbnail" or medium == "image" or typ.startswith("image/") or (not typ and _IMG_EXT.search(e.get("url", ""))):
                cands.append(e.get("url", ""))
        elif n == "enclosure" and e.get("url"):
            typ = (e.get("type") or "").lower()
            if typ.startswith("image/") or (not typ and _IMG_EXT.search(e.get("url", ""))):
                cands.append(e.get("url", ""))
        elif n == "image" and e.get("href"):  # itunes:image
            cands.append(e.get("href", ""))
        elif n == "link" and (e.get("rel") or "").lower() == "enclosure" and e.get("href"):  # Atom
            typ = (e.get("type") or "").lower()
            if typ.startswith("image/") or (not typ and _IMG_EXT.search(e.get("href", ""))):
                cands.append(e.get("href", ""))
    for blob in html_blobs:
        for m in _IMG_SRC.finditer(blob or ""):
            cands.append(m.group(1))
    for c in cands:
        u = https_image(html.unescape(c), base)
        if u and not _PIXEL.search(u) and not u.startswith("data:"):
            return u
    return ""


def _item(el: ET.Element, base: str) -> dict:
    ch = _by_name(el)
    first = lambda *names: next((_t(e) for n in names for e in ch.get(n, []) if _t(e)), "")  # noqa: E731
    raw_blobs = [_t(e) if not len(e) else ET.tostring(e, encoding="unicode") for n in ("encoded", "content", "description", "summary") for e in ch.get(n, [])]
    title = clean_text(first("title"))
    summary_raw = first("description", "summary", "content", "encoded")
    summary = clean_text(_WP_TAIL.sub("", summary_raw))
    cats = []
    for e in ch.get("category", []):
        term = clean_text(e.get("term") or e.get("label") or _t(e))
        if term:
            cats.append(term)
    src = ch.get("source", [None])[0]
    return {
        "title": title,
        "url": _find_link(ch, base),
        "summary": summary,
        "image": _find_image(el, ch, base, raw_blobs),
        "ts": parse_date(first("pubdate", "published", "updated", "date", "created", "issued", "modified")),
        "cats": cats[:8],
        "pub": clean_text(_t(src)) if src is not None else "",
        "pub_url": safe_http_url(src.get("url")) if src is not None else "",
    }


def parse_feed(data: bytes, base_url: str = "") -> list[dict]:
    """Lee un feed y devuelve la lista de noticias (dicts con title, url, summary, image, ts, cats...)."""
    root = _parse_xml(data)
    items = [_item(el, base_url) for el in root.iter() if _ln(el.tag) in ("item", "entry")]
    out = []
    for pos, it in enumerate(items):
        if not it["title"] or not it["url"]:
            continue
        pub = it["pub"]
        if pub:  # Google News: «Titular - Medio»
            it["title"] = re.sub(rf"\s+[-–—|]\s+{re.escape(pub)}\s*$", "", it["title"])
        it["pos"] = pos
        out.append(it)
    # el orden dentro del feed importa para la "prominencia": reindexamos tras filtrar
    for i, it in enumerate(out):
        it["pos"] = i
    return out


# ───────────────────────────── Google News ─────────────────────────────

def gnews_country_url(base: str, hl: str, gl: str, ceid: str) -> str:
    return f"{base}?hl={hl}&gl={gl}&ceid={ceid}"


def gnews_search_url(base: str, query: str, window: str, hl: str = "en-US", gl: str = "US", ceid: str = "US:en") -> str:
    q = f"{query} when:{window}" if window else query
    return f"{base}/search?q={quote_plus(q)}&hl={hl}&gl={gl}&ceid={ceid}"
