"""Pipeline completo: descarga -> normalización -> agrupación -> ranking -> JSON para la web."""

from __future__ import annotations

import hashlib
import itertools
import json
import random
import re
import shutil
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

from . import __version__
from .classify import classify
from .cluster import cluster_articles, fold, relevance
from .top import build_top
from .config import Config, Conflict, domain_of
from .feeds import (FeedError, article_id, canon_url, gnews_country_url, gnews_search_url,
                    http_get, parse_feed, truncate)

SCHEMA_VERSION = 1


class BuildError(Exception):
    pass


def iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", fold(text)).strip("-")[:48] or "x"


# ───────────────────────────── Descarga ─────────────────────────────

@dataclass
class FeedResult:
    url: str
    status: str = "pending"          # ok | empty | stale | error
    items: list[dict] = field(default_factory=list)
    error: str = ""
    ms: int = 0


def _interleave(urls: list[str]) -> list[str]:
    """Reparte las URLs por dominio para no bloquear a todos los hilos con un mismo sitio."""
    buckets: dict[str, list[str]] = defaultdict(list)
    for u in urls:
        buckets[urlparse(u).hostname or ""].append(u)
    return [u for row in itertools.zip_longest(*buckets.values()) for u in row if u]


class Fetcher:
    def __init__(self, settings: dict, cache_dir: str | Path | None = None, getter=http_get, log=print):
        f = settings.get("fetch", {})
        self.timeout = float(f.get("timeout_seconds", 15))
        self.workers = int(f.get("max_workers", 16))
        self.per_host = int(f.get("max_per_host", 3))
        self.max_bytes = int(f.get("max_bytes", 4_000_000))
        self.retries = int(f.get("retries", 1))
        self.max_total = float(f.get("max_total_seconds", 420))
        self.stale_seconds = float(f.get("stale_hours", 36)) * 3600
        self.ua = f.get("user_agent", "AtlasNoticias/1.0")
        self.max_items = int(settings.get("content", {}).get("max_items_per_feed", 60))
        gn = settings.get("google_news", {})
        self.gn_host = urlparse(gn.get("base", "https://news.google.com/rss")).hostname or ""
        self.gn_per_host = int(gn.get("max_per_host", 3))
        self.cache_dir = Path(cache_dir) if cache_dir else None
        if self.cache_dir:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.getter = getter
        self.log = log
        self._sems: dict[str, threading.BoundedSemaphore] = {}
        self._lock = threading.Lock()

    def _sem(self, host: str) -> threading.BoundedSemaphore:
        with self._lock:
            if host not in self._sems:
                n = self.gn_per_host if host == self.gn_host else self.per_host
                self._sems[host] = threading.BoundedSemaphore(max(1, n))
            return self._sems[host]

    def _cache_path(self, url: str) -> Path | None:
        if not self.cache_dir:
            return None
        return self.cache_dir / (hashlib.sha1(url.encode()).hexdigest()[:20] + ".json")

    def _load_cache(self, url: str) -> list[dict] | None:
        p = self._cache_path(url)
        if not p or not p.exists():
            return None
        try:
            data = json.loads(p.read_text("utf-8"))
            if time.time() - float(data["saved"]) <= self.stale_seconds and data.get("items"):
                return data["items"]
        except (OSError, ValueError, KeyError):
            pass
        return None

    def _save_cache(self, url: str, items: list[dict]) -> None:
        p = self._cache_path(url)
        if p and items:
            try:
                p.write_text(json.dumps({"url": url, "saved": time.time(), "items": items}, ensure_ascii=False), "utf-8")
            except OSError:
                pass

    def _one(self, url: str, deadline: float) -> FeedResult:
        host = urlparse(url).hostname or ""
        res = FeedResult(url)
        t0 = time.monotonic()
        with self._sem(host):
            if time.monotonic() > deadline:
                res.status, res.error = "error", "tiempo total agotado"
            else:
                if host == self.gn_host:
                    time.sleep(random.uniform(0.05, 0.3))
                try:
                    data = self.getter(url, timeout=self.timeout, max_bytes=self.max_bytes,
                                       user_agent=self.ua, retries=self.retries)
                    items = parse_feed(data, base_url=url)[: self.max_items]
                    res.items = items
                    res.status = "ok" if items else "empty"
                except FeedError as exc:
                    res.status, res.error = "error", str(exc)
                except Exception as exc:  # noqa: BLE001 - un feed roto nunca debe tumbar el resto
                    res.status, res.error = "error", f"{type(exc).__name__}: {exc}"[:200]
        res.ms = int((time.monotonic() - t0) * 1000)
        if res.status == "ok":
            self._save_cache(url, res.items)
        elif res.status == "error":
            cached = self._load_cache(url)
            if cached:
                res.items, res.status = cached, "stale"
        return res

    def run(self, urls: list[str]) -> dict[str, FeedResult]:
        urls = _interleave(list(dict.fromkeys(urls)))
        results: dict[str, FeedResult] = {}
        if not urls:
            return results
        deadline = time.monotonic() + self.max_total
        with ThreadPoolExecutor(max_workers=self.workers) as ex:
            futs = {ex.submit(self._one, u, deadline): u for u in urls}
            for fut in as_completed(futs):
                u = futs[fut]
                try:
                    results[u] = fut.result()
                except Exception as exc:  # noqa: BLE001
                    results[u] = FeedResult(u, status="error", error=f"interno: {exc}")
        return results


# ───────────────────────────── Pipeline ─────────────────────────────

class Pipeline:
    def __init__(self, cfg: Config, *, cache_dir=None, only: set[str] | None = None,
                 now: float | None = None, getter=http_get, log=print):
        self.cfg = cfg
        self.now = now if now is not None else time.time()
        self.log = log
        s = cfg.settings
        self.content = s.get("content", {})
        self.rank = s.get("ranking", {})
        self.gn = s.get("google_news", {})
        self.gn_on = bool(self.gn.get("enabled", True))
        self.gn_base = self.gn.get("base", "https://news.google.com/rss")
        self.gn_window = self.gn.get("search_window", "3d")
        self.fetcher = Fetcher(s, cache_dir, getter, log)
        only = set(only or ())
        upper = {o.upper() for o in only}
        self.only = only
        self.countries = [c for c in cfg.countries.values() if not only or c.code in upper]
        self.conflicts = [c for c in cfg.conflicts.values() if not only or c.id in only or c.id.lower() in {o.lower() for o in only}]
        self.do_world = not only or "WORLD" in upper
        used: dict[str, None] = {}
        for c in self.countries:
            used.update(dict.fromkeys(c.sources))
        for c in self.conflicts:
            used.update(dict.fromkeys(e.source for e in c.sources))
        if self.do_world:
            used.update(dict.fromkeys(cfg.world_sources))
        self.used = list(used)
        self.results: dict[str, FeedResult] = {}
        self.fallback_url: dict[str, str] = {}
        self.supplement_url: dict[tuple[str, int], str] = {}
        self.domain_index: dict[str, str] = {}
        for sid, src in cfg.sources.items():
            self.domain_index.setdefault(src.domain, sid)
        self.dynamic: dict[str, dict] = {}

    # ── helpers de configuración ──
    def _n(self, key: str, default):
        return type(default)(self.content.get(key, default))

    # ── ítems crudos por medio ──
    def direct_items(self, sid: str, feeds=None) -> list[dict]:
        src = self.cfg.sources[sid]
        out: list[dict] = []
        for f in (feeds if feeds is not None else src.feeds):
            r = self.results.get(f.url)
            if r:
                out.extend({**it, "_hint": f.category} for it in r.items)
        return out

    def source_items(self, sid: str) -> tuple[list[dict], str | None]:
        """Ítems directos del medio; si no hay, los de la red de seguridad de Google News."""
        items = self.direct_items(sid)
        if items:
            return items, None
        url = self.fallback_url.get(sid)
        r = self.results.get(url) if url else None
        if r and r.items:
            return [{**it, "_hint": None} for it in r.items], "gnews"
        return [], None

    # ── normalización ──
    def make_articles(self, items: list[dict], sid: str, *, side: str | None = None,
                      default_cat: str | None = None, via: str | None = None) -> list[dict]:
        src = self.cfg.sources.get(sid)
        max_age = self._n("max_age_days", 7) * 86400
        sum_chars = self._n("summary_chars", 280)
        out = []
        for it in items:
            title = truncate(it["title"], 300)
            ts, nodate = it.get("ts"), False
            if ts is None:
                ts, nodate = self.now - it["pos"] * 90, True
            ts = min(ts, self.now)
            if self.now - ts > max_age:
                continue
            summary = it.get("summary") or ""
            if summary.lower().startswith(title.lower()[:60]):
                summary = summary[len(title):].lstrip(" -–—:.…")
            summary = truncate(summary, sum_chars)
            if fold(summary) == fold(title):
                summary = ""
            if via == "gnews" and len(summary) < 40:
                summary = ""              # Google News solo trae «Titular  Medio»: al quitar el titular queda el nombre del medio, que no es un resumen
            real_sid, lang = sid, (src.lang if src else "en")
            a = {
                "id": article_id(it["url"]), "title": title, "summary": summary, "url": it["url"],
                "image": it.get("image") or "", "source": real_sid, "ts": ts, "lang": lang,
                "category": classify(it["url"], it.get("cats", []), title, it.get("_hint"), default_cat or "general"),
                "pos": it.get("pos", 0),
            }
            if nodate:
                a["nodate"] = True
            if side:
                a["side"] = side
            if via:
                a["via"] = via
            out.append(a)
        return out

    def resolve_gnews(self, items: list[dict], lang: str) -> list[dict]:
        """Asigna cada ítem de Google News a un medio conocido (por dominio) o crea uno dinámico."""
        arts = []
        for it in items:
            host = domain_of(it["pub_url"]) if it.get("pub_url") else ""
            sid = None
            parts = host.split(".")
            for k in range(len(parts) - 1):
                sid = self.domain_index.get(".".join(parts[k:]))
                if sid:
                    break
            if not sid:
                name = it.get("pub") or host or "Google News"
                sid = "g-" + slug(name)
                self.dynamic.setdefault(sid, {"name": name, "kind": "unknown", "country": "", "lang": lang,
                                              "site": it.get("pub_url", ""), "agg": True})
            arts.append((sid, it))
        out = []
        for sid, it in arts:
            if sid in self.dynamic:
                out.extend(self._dyn_articles([it], sid, lang))
            else:
                out.extend(self.make_articles([it], sid, via="gnews"))
        return out

    def _dyn_articles(self, items, sid, lang):
        # make_articles usa el idioma del medio; para dinámicos usamos el de la edición de Google News
        arts = self.make_articles(items, sid, via="gnews")
        for a in arts:
            a["lang"] = lang
        return arts

    # ── fases ──
    def collect_urls(self) -> list[str]:
        urls: dict[str, None] = {}
        for sid in self.used:
            for f in self.cfg.sources[sid].feeds:
                urls[f.url] = None
        for c in self.conflicts:
            for e in c.sources:
                for f in e.feeds or []:
                    urls[f.url] = None
        if self.gn_on:
            for c in self.countries:
                if c.gnews:
                    urls[gnews_country_url(self.gn_base, c.hl, c.code, c.ceid)] = None
        return list(urls)

    def plan_wave2(self) -> list[str]:
        urls: dict[str, None] = {}
        if not self.gn_on:
            return []
        for sid in self.used:
            src = self.cfg.sources[sid]
            if src.gnews and not self.direct_items(sid) and src.domain:
                u = gnews_search_url(self.gn_base, f"site:{src.domain}", self.gn_window)
                self.fallback_url[sid] = u
                urls[u] = None
        min_items = int(self.gn.get("conflict_min_items", 8))
        for c in self.conflicts:
            if not c.query:
                continue
            for i, e in enumerate(c.sources):
                src = self.cfg.sources[e.source]
                raw = self.direct_items(e.source, e.feeds)
                n = sum(1 for it in raw if self.matches(c, it)) if e.filter else len(raw)
                if n < min_items and src.domain:
                    u = gnews_search_url(self.gn_base, f"site:{src.domain} ({c.query})", self.gn_window)
                    self.supplement_url[(c.id, i)] = u
                    urls[u] = None
        return list(urls)

    @staticmethod
    def matches(c: Conflict, it: dict) -> bool:
        hay = fold(" ".join([it["title"], it.get("summary", ""), " ".join(it.get("cats", []))]))
        if not any(fold(k) in hay for k in c.keywords):
            return False
        if c.require and not any(fold(k) in hay for k in c.require):
            return False
        return not any(fold(k) in hay for k in c.exclude)

    # ── dedupe / cap / cluster / rank ──
    def finalize(self, arts: list[dict], cap_total: int) -> list[dict]:
        # 1) duplicados (misma URL o mismo titular del mismo medio); se prefiere la fuente directa
        arts = sorted(arts, key=lambda a: (a.get("via") is not None, -a["ts"]))
        seen_u, seen_t, uniq = set(), set(), []
        for a in arts:
            ku, kt = canon_url(a["url"]), (a["source"], a.get("side"), fold(a["title"]))
            if ku in seen_u or kt in seen_t:
                continue
            seen_u.add(ku)
            seen_t.add(kt)
            uniq.append(a)
        # 2) tope por medio
        per = self._n("max_per_source", 30)
        count: dict[tuple, int] = defaultdict(int)
        capped = []
        for a in sorted(uniq, key=lambda a: -a["ts"]):
            k = (a["source"], a.get("side"))
            if count[k] < per:
                count[k] += 1
                capped.append(a)
        # 3) agrupar por suceso
        threshold = float(self.rank.get("cluster_threshold", 0.30))
        max_h = float(self.rank.get("max_cluster_hours", 72))
        labels = cluster_articles(capped, threshold=threshold, max_hours=max_h)
        groups: dict[int, list[dict]] = defaultdict(list)
        for a, lb in zip(capped, labels):
            groups[lb].append(a)
        half = float(self.rank.get("half_life_hours", 18))
        for g in groups.values():
            n_src = len({x["source"] for x in g})
            cid = min(g, key=lambda x: x["ts"])["id"]
            for x in g:
                if len(g) > 1:
                    x["cluster"], x["csize"] = cid, n_src
                x["score"] = relevance(n_sources=n_src, pos=x["pos"], age_hours=(self.now - x["ts"]) / 3600, half_life=half)
        capped.sort(key=lambda a: -a["score"])
        return capped[:cap_total]

    # ── salida pública ──
    def public(self, a: dict) -> dict:
        d = {"id": a["id"], "title": a["title"], "url": a["url"], "source": a["source"],
             "published": iso(a["ts"]), "category": a["category"], "score": a["score"], "lang": a["lang"]}
        if a.get("summary"):
            d["summary"] = a["summary"]
        if a.get("image"):
            d["image"] = a["image"]
        for k in ("cluster", "csize", "side", "via", "nodate"):
            if a.get(k):
                d[k] = a[k]
        return d

    def source_meta(self, sid: str, status: dict[str, str], n: int) -> dict:
        if sid in self.dynamic:
            m = dict(self.dynamic[sid])
            m["status"] = "ok"
        else:
            s = self.cfg.sources[sid]
            m = {"name": s.name, "kind": s.kind, "country": s.country, "lang": s.lang, "site": s.site,
                 "status": status.get(sid, "error")}
            if s.lean:
                m["lean"], m["lean_basis"] = s.lean, s.lean_basis
        m["n"] = n
        return m

    # ── ejecución ──
    def run(self) -> dict[str, object]:
        t0 = time.time()
        urls = self.collect_urls()
        self.log(f"→ Descargando {len(urls)} feeds ({len(self.used)} medios)…")
        self.results.update(self.fetcher.run(urls))
        wave2 = self.plan_wave2()
        if wave2:
            self.log(f"→ Red de seguridad Google News: {len(wave2)} búsquedas…")
            self.results.update(self.fetcher.run([u for u in wave2 if u not in self.results]))

        # estado por medio
        src_status: dict[str, str] = {}
        src_detail: dict[str, dict] = {}
        for sid in self.used:
            src = self.cfg.sources[sid]
            fr = [self.results.get(f.url) for f in src.feeds]
            fr = [r for r in fr if r]
            direct_ok = any(r.status == "ok" for r in fr)
            direct_stale = any(r.status == "stale" for r in fr)
            fb = self.results.get(self.fallback_url.get(sid, ""))
            if direct_ok:
                st = "ok"
            elif direct_stale:
                st = "stale"
            elif fb and fb.items:
                st = "fallback"
            elif any(r.status == "empty" for r in fr):
                st = "empty"
            else:
                st = "error"
            src_status[sid] = st
            feeds = [{"url": r.url, "status": r.status, "items": len(r.items), "error": r.error, "ms": r.ms} for r in fr]
            if fb:
                feeds.append({"url": fb.url, "status": fb.status, "items": len(fb.items), "error": fb.error, "ms": fb.ms,
                              "role": "google-news"})
            src_detail[sid] = {"feeds": feeds}

        outputs: dict[str, object] = {}
        gen = iso(self.now)
        all_ids: set[str] = set()
        idx_countries, shards_meta = [], {}
        country_cap = self._n("max_articles_country", 140)
        top_pool: list[dict] = []                      # candidatas a «Destacadas»: lo mejor de cada país y de la portada mundial
        pool_scope: dict[str, str] = {}                # id de noticia -> país en cuyo ámbito se vio (por si el medio no declara país)
        top_each = self._n("top_per_country", 15)

        # países
        for c in self.countries:
            arts: list[dict] = []
            for sid in c.sources:
                items, via = self.source_items(sid)
                arts += self.make_articles(items, sid, via=via)
            direct_n = len(arts)
            if self.gn_on and c.gnews:
                r = self.results.get(gnews_country_url(self.gn_base, c.hl, c.code, c.ceid))
                if r and r.items and direct_n < int(self.gn.get("country_min_items", 14)):
                    arts += self.resolve_gnews(r.items, c.hl.split("-")[0])
            arts = self.finalize(arts, country_cap)
            used_ids = {a["source"] for a in arts}
            counts = defaultdict(int)
            for a in arts:
                counts[a["source"]] += 1
            smeta = {sid: self.source_meta(sid, src_status, counts[sid]) for sid in dict.fromkeys(c.sources + sorted(used_ids))}
            outputs[f"countries/{c.code}.json"] = {
                "code": c.code, "name": c.name, "region": c.region, "generated": gen,
                "sources": smeta, "articles": [self.public(a) for a in arts]}
            all_ids.update(a["id"] for a in arts)
            for a in arts[:top_each]:
                top_pool.append(a)
                pool_scope.setdefault(a["id"], c.code)
            ok = sum(1 for sid in c.sources if src_status.get(sid) in ("ok", "stale", "fallback"))
            top = arts[0] if arts else None
            idx_countries.append({
                "code": c.code, "name": c.name, "region": c.region, "lang": c.lang,
                "tile": list(c.tile) if c.tile else None, "count": len(arts),
                "count24h": sum(1 for a in arts if self.now - a["ts"] < 86400),
                "sources": len(c.sources), "sources_ok": ok,
                "conflicts": [k.id for k in self.cfg.conflicts.values() if c.code in k.countries],
                "top": self._brief(top, smeta) if top else None})

        # mundo
        world_info, world_top = None, []
        if self.do_world:
            arts = []
            for sid in self.cfg.world_sources:
                items, via = self.source_items(sid)
                arts += self.make_articles(items, sid, via=via, default_cat="internacional")
            arts = self.finalize(arts, self._n("max_articles_world", 180))
            counts = defaultdict(int)
            for a in arts:
                counts[a["source"]] += 1
            smeta = {sid: self.source_meta(sid, src_status, counts[sid]) for sid in self.cfg.world_sources}
            outputs["world.json"] = {"code": "WORLD", "name": self.cfg.world_name, "region": "", "generated": gen,
                                     "sources": smeta, "articles": [self.public(a) for a in arts]}
            all_ids.update(a["id"] for a in arts)
            top_pool += arts
            world_info = {"count": len(arts), "sources": len(self.cfg.world_sources),
                          "sources_ok": sum(1 for s in self.cfg.world_sources if src_status.get(s) in ("ok", "stale", "fallback"))}
            lang_pref = [a for a in arts if a["lang"] in ("es", "en")]
            world_top = [dict(self.public(a), source_name=smeta[a["source"]]["name"], source_kind=smeta[a["source"]]["kind"])
                         for a in lang_pref[:10]]

        # destacadas: los sucesos más importantes de todos los países juntos (solo en ejecuciones completas)
        top_info = None
        if not self.only and top_pool:
            def country_of(a: dict) -> str:
                sid = a["source"]
                src = self.cfg.sources.get(sid)
                return (src.country if src else self.dynamic.get(sid, {}).get("country")) or pool_scope.get(a["id"], "")
            tarts, tstats = build_top(
                top_pool, now=self.now, country_of=country_of,
                threshold=float(self.rank.get("cluster_threshold", 0.30)), max_hours=float(self.rank.get("max_cluster_hours", 72)),
                half_life=float(self.rank.get("half_life_hours", 18)), min_countries=self._n("top_min_countries", 2),
                min_items=self._n("top_min_events", 30), max_events=self._n("top_max_events", 120))
            if tarts:
                counts = defaultdict(int)
                for a in tarts:
                    counts[a["source"]] += 1
                smeta = {sid: self.source_meta(sid, src_status, n) for sid, n in counts.items()}
                outputs["top.json"] = {"code": "TOP", "name": "Destacadas", "region": "", "generated": gen,
                                       "sources": smeta, "articles": [self.public(a) for a in tarts]}
                top_info = {"count": len(tarts), **tstats}

        # conflictos
        idx_conflicts = []
        per_side = self._n("max_per_side", 90)
        for c in self.conflicts:
            arts: list[dict] = []
            for i, e in enumerate(c.sources):
                if e.feeds is not None:
                    items, via = self.direct_items(e.source, e.feeds), None
                else:
                    items, via = self.source_items(e.source)
                if e.filter:
                    items = [it for it in items if self.matches(c, it)]
                sup = self.results.get(self.supplement_url.get((c.id, i), ""))
                sup_items = []
                if sup and sup.items:
                    sup_items = [it for it in sup.items
                                 if not any(fold(k) in fold(it["title"]) for k in c.exclude)]
                arts += self.make_articles(items, e.source, side=e.side, via=via)
                arts += self.make_articles(sup_items, e.source, side=e.side, via="gnews")
            arts = self.finalize(arts, 10_000)
            kept: list[dict] = []
            for s in c.sides:
                kept += [a for a in arts if a.get("side") == s.id][:per_side]
            kept.sort(key=lambda a: -a["score"])
            counts = defaultdict(int)
            for a in kept:
                counts[a["source"]] += 1
            smeta = {e.source: self.source_meta(e.source, src_status, counts[e.source]) for e in c.sources}
            outputs[f"conflicts/{c.id}.json"] = {
                "id": c.id, "name": c.name, "since": c.since, "region": c.region, "summary": c.summary,
                "note": c.note, "countries": c.countries, "generated": gen,
                "sides": [{"id": s.id, "label": s.label, "color": s.color, "note": s.note, "neutral": s.neutral} for s in c.sides],
                "sources": smeta, "articles": [self.public(a) for a in kept]}
            all_ids.update(a["id"] for a in kept)
            neutral = {s.id for s in c.sides if s.neutral}
            by_cluster: dict[str, set[str]] = defaultdict(set)
            for a in kept:
                if a.get("cluster") and a["side"] not in neutral:
                    by_cluster[a["cluster"]].add(a["side"])
            sides_idx = []
            for s in c.sides:
                mine = [a for a in kept if a["side"] == s.id]
                ids = [e.source for e in c.sources if e.side == s.id]
                latest = max(mine, key=lambda a: a["ts"]) if mine else None
                sides_idx.append({
                    "id": s.id, "label": s.label, "color": s.color, "neutral": s.neutral, "note": s.note,
                    "count": len(mine), "sources": len(ids),
                    "sources_ok": sum(1 for sid in ids if src_status.get(sid) in ("ok", "stale", "fallback")),
                    "latest": self._brief(latest, smeta) if latest else None})
            idx_conflicts.append({
                "id": c.id, "name": c.name, "since": c.since, "region": c.region, "summary": c.summary,
                "note": c.note, "countries": c.countries, "count": len(kept),
                "cross": sum(1 for v in by_cluster.values() if len(v) >= 2), "sides": sides_idx})

        if not all_ids:
            raise BuildError("No se obtuvo ninguna noticia: revisa la conexión o las URLs de los feeds.")

        # fuentes (panel de estado)
        used_in: dict[str, list[str]] = defaultdict(list)
        for c in self.countries:
            for sid in c.sources:
                used_in[sid].append(c.code)
        if self.do_world:
            for sid in self.cfg.world_sources:
                used_in[sid].append("WORLD")
        for c in self.conflicts:
            for e in c.sources:
                if c.id not in used_in[e.source]:
                    used_in[e.source].append(c.id)
        summary = defaultdict(int)
        sources_out = []
        for sid in self.used:
            s = self.cfg.sources[sid]
            summary[src_status[sid]] += 1
            entry = {"id": sid, "name": s.name, "kind": s.kind, "country": s.country, "lang": s.lang,
                     "site": s.site, "status": src_status[sid], "used_in": used_in.get(sid, []),
                     **src_detail[sid]}
            if s.lean:
                entry["lean"], entry["lean_basis"] = s.lean, s.lean_basis
            sources_out.append(entry)
        outputs["sources.json"] = {"generated": gen, "summary": dict(summary), "sources": sources_out}

        outputs["index.json"] = {
            "version": SCHEMA_VERSION, "generated": gen, "builder": __version__,
            "site": {"name": self.cfg.settings.get("site", {}).get("name", "Atlas"),
                     "tagline": self.cfg.settings.get("site", {}).get("tagline", ""),
                     "demo": bool(self.cfg.settings.get("site", {}).get("demo", False))},
            "stats": {"countries": len(idx_countries), "conflicts": len(idx_conflicts), "sources": len(self.used),
                      "sources_ok": sum(v for k, v in summary.items() if k in ("ok", "stale", "fallback")),
                      "sources_failed": summary.get("error", 0) + summary.get("empty", 0),
                      "articles": len(all_ids)},
            "regions": self.cfg.regions, "countries": idx_countries, "world": world_info,
            "conflicts": idx_conflicts, "world_top": world_top, "top": top_info}
        self.log(f"✓ {len(all_ids)} noticias únicas en {time.time() - t0:.0f} s · "
                 f"medios: {dict(summary)}")
        return outputs

    @staticmethod
    def _brief(a: dict, smeta: dict) -> dict:
        m = smeta.get(a["source"], {})
        d = {"id": a["id"], "title": a["title"], "url": a["url"], "published": iso(a["ts"]),
             "source": m.get("name", a["source"]), "kind": m.get("kind", "unknown")}
        if a.get("image"):
            d["image"] = a["image"]
        return d


# ───────────────────────────── Escritura ─────────────────────────────

def write_outputs(outputs: dict[str, object], out_dir: str | Path, partial: bool = False) -> None:
    out = Path(out_dir)
    tmp = out.parent / (out.name + ".tmp")
    shutil.rmtree(tmp, ignore_errors=True)
    for rel, obj in outputs.items():
        p = tmp / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), "utf-8")
    if partial and out.exists():
        shutil.copytree(tmp, out, dirs_exist_ok=True)
        shutil.rmtree(tmp, ignore_errors=True)
        return
    shutil.rmtree(out, ignore_errors=True)
    tmp.rename(out)


def markdown_summary(outputs: dict[str, object]) -> str:
    idx = outputs["index.json"]
    src = outputs["sources.json"]
    st = idx["stats"]
    lines = [
        "## Atlas · resumen de la actualización", "",
        f"- Generado: `{idx['generated']}`",
        f"- Noticias únicas: **{st['articles']}** · países: {st['countries']} · conflictos: {st['conflicts']}",
        f"- Medios con datos: **{st['sources_ok']}** de {st['sources']} · sin datos: **{st['sources_failed']}**",
        f"- Estado: {src['summary']}", ""]
    bad = [s for s in src["sources"] if s["status"] in ("error", "empty", "fallback", "stale")]
    if bad:
        lines += ["### Medios con problemas (corrige estas URLs en `config/sources.toml`)", "",
                  "| Medio | Estado | Detalle |", "|---|---|---|"]
        for s in bad[:120]:
            det = "; ".join(f"{f['status']}: {f['error'] or str(f['items']) + ' ítems'} ({f['url'][:70]})" for f in s["feeds"][:2])
            lines.append(f"| {s['name']} (`{s['id']}`) | {s['status']} | {det.replace('|', '/')} |")
    return "\n".join(lines) + "\n"
