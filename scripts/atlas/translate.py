"""Traducción de titulares y resúmenes a los idiomas de la interfaz, durante la actualización.

Se ejecuta en un paso aparte (scripts/translate_news.py) DESPUÉS de generar los datos, con un modelo abierto
(M2M100 418M, licencia MIT) convertido a CTranslate2 y ejecutado en CPU en el propio GitHub Actions: sin cuentas,
sin claves y sin cuotas. Lo que produce son «fragmentos» que la web lee según el idioma elegido:

    site/data/tr/<idioma>/countries/ES.json    {"lang", "scope", "generated", "engine", "items": {id: [titular, resumen]}}
    site/data/tr/<idioma>/world.json
    site/data/tr/<idioma>/conflicts/<id>.json

y un bloque `tr` en index.json (idiomas disponibles) con las traducciones de la portada incluidas en línea.

Reglas que protegen la publicación y el tiempo de ejecución:

  · Nunca rompe nada: si no hay modelo o falla, se publican igualmente las traducciones ya guardadas en caché.
  · Orden por relevancia: primero los titulares más relevantes (en todos los idiomas), después los resúmenes.
  · Tiempo máximo por ejecución (`time_budget_seconds`): lo que no da tiempo se hace en la siguiente actualización.
  · Cada texto se traduce una sola vez por idioma: la caché (.cache/translations.json) se conserva entre ejecuciones
    y olvida lo que lleva `cache_days` días sin aparecer en las noticias.
  · Se descartan las salidas vacías, desmesuradas o con bucles de repetición (típicas fallas de un modelo pequeño).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_TARGETS = ("es", "en", "fr", "de", "pt", "it")

# Los 100 idiomas que conoce M2M100. Un titular en otro idioma se deja sin traducir en el servidor.
M2M100_LANGS = frozenset(
    "af am ar ast az ba be bg bn br bs ca ceb cs cy da de el en es et fa ff fi fr fy ga gd gl gu ha he hi hr ht hu hy id ig "
    "ilo is it ja jv ka kk km kn ko lb lg ln lo lt lv mg mk ml mn mr ms my ne nl no ns oc or pa pl ps pt ro ru sd si sk sl so "
    "sq sr ss su sv sw ta th tl tn tr uk ur uz vi wo xh yi yo zh zu".split())
_LANG_ALIAS = {"iw": "he", "in": "id", "nb": "no", "nn": "no", "fil": "tl", "jw": "jv"}


def norm_lang(code: str | None) -> str:
    c = (code or "").strip().lower().replace("_", "-").split("-")[0]
    return _LANG_ALIAS.get(c, c)


class EngineError(Exception):
    """El motor de traducción no está disponible o falló: se sigue con lo que haya en caché."""


# ───────────────────────────── Partir textos en frases ─────────────────────────────

# Corta tras . ! ? … solo si lo que precede es minúscula/cifra/cierre (así no se parte «U.S. Navy» ni «J. R. Smith»).
_SENT = re.compile(r"(?<=[a-zà-öø-ÿа-яёіїєґ0-9)\"”»’][.!?…])\s+|(?<=[。！？])\s*")


def split_text(text: str, max_chars: int = 220) -> list[str]:
    """Divide un resumen en trozos de como mucho `max_chars` caracteres (por frases; si una frase es larga, por palabras)."""
    text = " ".join((text or "").split())
    if not text:
        return []
    if len(text) <= max_chars:
        return [text]
    pieces: list[str] = []
    for sent in (s for s in _SENT.split(text) if s and s.strip()):
        while len(sent) > max_chars:                       # frase larguísima: se corta por el último espacio
            cut = sent.rfind(" ", 0, max_chars)
            cut = cut if cut > max_chars // 3 else max_chars
            pieces.append(sent[:cut].strip())
            sent = sent[cut:].strip()
        if sent:
            pieces.append(sent)
    out: list[str] = []
    for p in pieces:                                       # se juntan frases cortas para no hacer miles de llamadas minúsculas
        if out and len(out[-1]) + 1 + len(p) <= max_chars:
            out[-1] += " " + p
        else:
            out.append(p)
    return out


# ───────────────────────────── Motores ─────────────────────────────

class FakeEngine:
    """Motor de pruebas y de ensayo local: antepone el idioma de destino. No traduce de verdad."""
    name = "fake"
    label = "fake (solo pruebas)"

    def __init__(self) -> None:
        self.calls = 0
        self.items = 0

    def selftest(self) -> None:
        pass

    def translate(self, items: list[tuple[str, str, str]]) -> list[str]:
        self.calls += 1
        self.items += len(items)
        return [f"[{tgt}] {text}" for text, _src, tgt in items]


class M2M100Engine:
    """M2M100 418M convertido a CTranslate2 (int8, CPU). Las librerías se importan al crear el motor, no antes."""
    name = "m2m100-418m-int8"
    label = "M2M100 418M · CTranslate2 int8"

    def __init__(self, model_dir: str | Path, *, threads: int = 0, beam_size: int = 2, max_batch_tokens: int = 2048,
                 max_input_tokens: int = 200, max_decoding_length: int = 160, repetition_penalty: float = 1.05) -> None:
        model_dir = Path(model_dir)
        if not (model_dir / "model.bin").exists():
            raise EngineError(f"no existe el modelo convertido en {model_dir} (falta model.bin)")
        try:
            import ctranslate2                      # noqa: PLC0415
            import transformers                     # noqa: PLC0415
        except ImportError as exc:
            raise EngineError(f"faltan librerías ({exc}); instala ctranslate2, transformers y sentencepiece") from None
        try:
            try:
                self.tok = transformers.M2M100Tokenizer.from_pretrained(str(model_dir))
            except Exception:                       # noqa: BLE001 — respaldo por si cambia el nombre de la clase
                self.tok = transformers.AutoTokenizer.from_pretrained(str(model_dir))
            self.translator = ctranslate2.Translator(str(model_dir), device="cpu", compute_type="int8",
                                                     inter_threads=1, intra_threads=threads or (os.cpu_count() or 2))
        except Exception as exc:                    # noqa: BLE001 — cualquier fallo de carga significa «sin motor»
            raise EngineError(f"no se pudo cargar el modelo: {exc}") from None
        self.beam_size, self.max_batch_tokens = beam_size, max_batch_tokens
        self.max_input_tokens, self.max_decoding_length = max_input_tokens, max_decoding_length
        self.repetition_penalty = repetition_penalty
        self._lang_tokens: dict[str, str] = {}

    def _lang_token(self, lang: str) -> str:
        if lang not in self._lang_tokens:
            tok = None
            getter = getattr(self.tok, "get_lang_token", None)
            if callable(getter):
                try:
                    tok = getter(lang)
                except Exception:                   # noqa: BLE001
                    tok = None
            tok = tok or getattr(self.tok, "lang_code_to_token", {}).get(lang) or f"__{lang}__"
            self._lang_tokens[lang] = tok
        return self._lang_tokens[lang]

    def selftest(self) -> None:
        out = self.translate([("Good morning, how are you?", "en", "es")])[0]
        if not out.strip() or out.strip().lower() == "good morning, how are you?":
            raise EngineError(f"la prueba de traducción no devolvió texto traducido ({out!r})")

    def translate(self, items: list[tuple[str, str, str]]) -> list[str]:
        sources, prefixes = [], []
        for text, src, tgt in items:
            self.tok.src_lang = src
            ids = self.tok.encode(text, truncation=True, max_length=self.max_input_tokens)
            sources.append(self.tok.convert_ids_to_tokens(ids))
            prefixes.append([self._lang_token(tgt)])
        results = self.translator.translate_batch(
            sources, target_prefix=prefixes, beam_size=self.beam_size, max_batch_size=self.max_batch_tokens,
            batch_type="tokens", max_decoding_length=self.max_decoding_length, repetition_penalty=self.repetition_penalty)
        out = []
        for r in results:
            toks = r.hypotheses[0][1:]              # el primer token es el idioma de destino
            out.append(self.tok.decode(self.tok.convert_tokens_to_ids(toks), skip_special_tokens=True))
        return out


def make_engine(cfg: dict, root: Path, log=print):
    """Motor según [translate].provider. Devuelve (motor | None, motivo)."""
    provider = str(cfg.get("provider") or "").lower()
    if not provider:
        return None, "traducción desactivada ([translate].provider vacío)"
    if provider == "fake":
        return FakeEngine(), ""
    if provider != "m2m100":
        return None, f"proveedor desconocido «{provider}» (usa m2m100 o déjalo vacío)"
    model_dir = Path(str(cfg.get("model_dir") or ".models/m2m100_418m_int8"))
    if not model_dir.is_absolute():
        model_dir = root / model_dir
    try:
        eng = M2M100Engine(model_dir, beam_size=int(cfg.get("beam_size", 2)))
        eng.selftest()
    except EngineError as exc:
        return None, str(exc)
    return eng, ""


# ───────────────────────────── Caché ─────────────────────────────

CACHE_VERSION = 2


def _today(now: float) -> int:
    return int(now // 86400)


class Cache:
    """texto traducido por (motor, origen, destino, texto). Cada entrada recuerda el último día que se vio en las noticias."""

    def __init__(self, path: str | Path | None, engine_name: str, *, keep_days: int = 5, now: float | None = None,
                 max_items: int = 60000) -> None:
        self.path = Path(path) if path else None
        self.engine = engine_name
        self.keep_days = keep_days
        self.max_items = max_items
        self.day = _today(now if now is not None else time.time())
        self.items: dict[str, list] = {}
        self.dirty = False
        self._load()

    def key(self, text: str, src: str, tgt: str) -> str:
        return hashlib.sha1(f"{self.engine}|{src}|{tgt}|{text}".encode("utf-8")).hexdigest()[:20]

    def _load(self) -> None:
        if not self.path or not self.path.exists():
            return
        try:
            data = json.loads(self.path.read_text("utf-8"))
        except (OSError, ValueError):
            return
        if data.get("version") != CACHE_VERSION:
            return
        self.items = {k: v for k, v in (data.get("items") or {}).items()
                      if isinstance(v, list) and len(v) == 2 and isinstance(v[0], str) and isinstance(v[1], int)}

    def get(self, text: str, src: str, tgt: str) -> str | None:
        e = self.items.get(self.key(text, src, tgt))
        if e is None:
            return None
        if e[1] != self.day:                                   # visto hoy: no se olvida
            e[1] = self.day
            self.dirty = True
        return e[0]

    def put(self, text: str, src: str, tgt: str, out: str) -> None:
        self.items[self.key(text, src, tgt)] = [out, self.day]
        self.dirty = True

    def save(self) -> None:
        if not self.path:
            return
        keep = {k: v for k, v in self.items.items() if self.day - v[1] <= self.keep_days}
        if len(keep) > self.max_items:                         # tope duro: se conservan las vistas más recientemente
            newest = sorted(keep.items(), key=lambda kv: -kv[1][1])[:self.max_items]
            keep = dict(newest)
        try:
            atomic_write_json(self.path, {"version": CACHE_VERSION, "engine": self.engine, "items": keep})
            self.items, self.dirty = keep, False
        except OSError:
            pass


def atomic_write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), "utf-8")
    tmp.replace(path)


# ───────────────────────────── Selección de trabajo ─────────────────────────────

def load_scopes(data_dir: Path) -> dict[str, list[dict]]:
    """{ámbito: [noticias]} a partir de los JSON ya generados. Ámbitos: countries/ES, world, top, conflicts/<id>."""
    scopes: dict[str, list[dict]] = {}
    for rel in sorted(p.relative_to(data_dir).as_posix() for p in data_dir.rglob("*.json")):
        if rel in ("world.json", "top.json") or rel.startswith(("countries/", "conflicts/")):
            try:
                obj = json.loads((data_dir / rel).read_text("utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(obj.get("articles"), list):
                scopes[rel[:-5]] = obj["articles"]
    return scopes


class Job:
    __slots__ = ("text", "src", "tgt", "kind", "score", "parts", "out")

    def __init__(self, text: str, src: str, tgt: str, kind: str, score: float, parts: list[str]) -> None:
        self.text, self.src, self.tgt, self.kind, self.score, self.parts = text, src, tgt, kind, score, parts
        self.out: str | None = None


def plan_jobs(scopes: dict[str, list[dict]], targets, cfg: dict) -> tuple[list[Job], dict]:
    """Lista de textos por traducir (sin duplicados), por orden de relevancia: titulares primero, luego resúmenes."""
    per_scope = int(cfg.get("per_scope", 40))
    per_scope_sum = int(cfg.get("summaries_per_scope", 20))
    max_chars = int(cfg.get("max_segment_chars", 220))
    titles: dict[tuple[str, str, str], Job] = {}
    sums: dict[tuple[str, str, str], Job] = {}
    skipped_lang: dict[str, int] = {}
    for scope, arts in scopes.items():
        # «Destacadas» agrupa varias versiones de cada suceso: se necesitan más noticias para cubrir los sucesos principales
        n_t, n_s = (int(cfg.get("per_scope_top", 150)), int(cfg.get("summaries_per_scope_top", 60))) if scope == "top" else (per_scope, per_scope_sum)
        ranked = sorted((a for a in arts if a.get("title")), key=lambda a: -float(a.get("score") or 0))[:max(n_t, n_s)]
        for i, a in enumerate(ranked):
            src = norm_lang(a.get("lang"))
            if not src:
                continue
            if src not in M2M100_LANGS:
                skipped_lang[src] = skipped_lang.get(src, 0) + 1
                continue
            score = float(a.get("score") or 0)
            for tgt in targets:
                if tgt == src:
                    continue
                if i < n_t:
                    k = (a["title"].strip(), src, tgt)
                    old = titles.get(k)
                    if old is None:
                        titles[k] = Job(k[0], src, tgt, "t", score, [k[0]])
                    elif score > old.score:
                        old.score = score
                s = (a.get("summary") or "").strip()
                if s and i < n_s:
                    k = (s, src, tgt)
                    old = sums.get(k)
                    if old is None:
                        parts = split_text(s, max_chars)
                        if parts:
                            sums[k] = Job(s, src, tgt, "s", score, parts)
                    elif score > old.score:
                        old.score = score
    order = {t: i for i, t in enumerate(targets)}
    key = lambda j: (-j.score, order.get(j.tgt, 99), j.text)           # noqa: E731
    jobs = sorted(titles.values(), key=key) + sorted(sums.values(), key=key)
    return jobs, {"skipped_langs": skipped_lang, "titles": len(titles), "summaries": len(sums)}


_REPEAT = re.compile(r"\b(\w{2,})(?:\W+\1\b){4,}", re.IGNORECASE)


def plausible(src: str, out: str) -> bool:
    """Descarta salidas vacías, desmesuradas o con bucles de repetición."""
    out = (out or "").strip()
    if not out or "�" in out:
        return False
    if len(out) > 3 * len(src) + 40:
        return False
    if _REPEAT.search(out):
        return False
    return True


# ───────────────────────────── Ejecución ─────────────────────────────

def translate_jobs(jobs: list[Job], engine, cache: Cache, *, deadline: float, clock=time.monotonic, chunk: int = 48,
                   save_every: float = 120.0, on_progress=None, log=print) -> dict:
    """Traduce lo que falta en `jobs` hasta agotar el tiempo. Rellena la caché; devuelve estadísticas."""
    stats = {"cached": 0, "new": 0, "rejected": 0, "pending": 0, "stopped": "", "segments": 0, "seconds": 0.0}
    todo: list[Job] = []
    for j in jobs:                                           # lo que ya está en caché no se vuelve a traducir
        if cache.get(j.text, j.src, j.tgt) is not None:
            stats["cached"] += 1
        else:
            todo.append(j)
    t0 = last_save = clock()
    stop = False
    for i in range(0, len(todo), chunk * 4):
        window = sorted(todo[i:i + chunk * 4], key=lambda j: max(len(p) for p in j.parts))   # por longitud: menos relleno
        for w in range(0, len(window), chunk):
            if clock() >= deadline:
                stats["stopped"], stop = "tiempo", True
                break
            batch = window[w:w + chunk]
            flat = [(p, j.src, j.tgt) for j in batch for p in j.parts]
            try:
                outs = engine.translate(flat)
            except Exception as exc:                          # noqa: BLE001 — un fallo del motor no debe tumbar la publicación
                stats["stopped"], stop = f"error del motor: {exc}", True
                log(f"! [translate] error del motor, se detiene la traducción: {exc}")
                break
            if len(outs) != len(flat):
                stats["stopped"], stop = "respuesta inesperada del motor", True
                log("! [translate] el motor devolvió un número de textos distinto al enviado")
                break
            stats["segments"] += len(flat)
            pos = 0
            for j in batch:
                seg = outs[pos:pos + len(j.parts)]
                pos += len(j.parts)
                joined = " ".join(str(x).strip() for x in seg)
                if all(plausible(p, o) for p, o in zip(j.parts, seg)) and plausible(j.text, joined):
                    j.out = joined
                    cache.put(j.text, j.src, j.tgt, joined)
                    stats["new"] += 1
                else:
                    stats["rejected"] += 1
            if clock() - last_save >= save_every:
                last_save = clock()
                cache.save()
                if on_progress:
                    on_progress()
        if stop:
            break
    stats["pending"] = max(0, len(todo) - stats["new"] - stats["rejected"])
    stats["seconds"] = round(clock() - t0, 1)
    return stats


# ───────────────────────────── Salida: fragmentos e índice ─────────────────────────────

def build_items(arts: list[dict], tgt: str, cache: Cache) -> dict[str, list[str]]:
    """{id: [titular, resumen]} con lo que ya está traducido (en caché) de las noticias de un ámbito."""
    items: dict[str, list[str]] = {}
    for a in arts:
        src = norm_lang(a.get("lang"))
        if not src or src == tgt or src not in M2M100_LANGS or not a.get("id"):
            continue
        title = cache.get((a.get("title") or "").strip(), src, tgt) if a.get("title") else None
        summ = (a.get("summary") or "").strip()
        s_out = cache.get(summ, src, tgt) if summ else None
        if title or s_out:
            items[a["id"]] = [title or "", s_out or ""]
    return items


def write_outputs(data_dir: Path, scopes: dict[str, list[dict]], targets, cache: Cache, *, engine_label: str, generated: str,
                  stats: dict, inline_world: int = 12) -> dict:
    """Escribe data/tr/**/*.json y actualiza index.json. Devuelve {idioma: (titulares, resúmenes)} traducidos."""
    root = data_dir / "tr"
    shutil.rmtree(root, ignore_errors=True)
    counts = {t: [0, 0] for t in targets}
    seen: dict[str, set] = {t: set() for t in targets}
    by_id: dict[str, dict] = {}
    for scope, arts in scopes.items():
        for a in arts:
            if a.get("id"):
                by_id.setdefault(a["id"], a)
        for tgt in targets:
            items = build_items(arts, tgt, cache)
            atomic_write_json(root / tgt / f"{scope}.json",
                              {"lang": tgt, "scope": scope, "generated": generated, "engine": engine_label, "items": items})
            for aid, (t, s) in items.items():
                if aid not in seen[tgt]:
                    seen[tgt].add(aid)
                    counts[tgt][0] += 1 if t else 0
                    counts[tgt][1] += 1 if s else 0
    # índice: idiomas disponibles + traducciones en línea de la portada (titulares del mundo y titular de cada país)
    idx_path = data_dir / "index.json"
    try:
        idx = json.loads(idx_path.read_text("utf-8"))
    except (OSError, ValueError):
        return {t: tuple(c) for t, c in counts.items()}
    idx["tr"] = {"langs": list(targets), "model": engine_label, "generated": generated, "stats": stats}
    for a in (idx.get("world_top") or [])[:inline_world]:
        src = norm_lang(a.get("lang"))
        tr = {}
        for tgt in targets:
            if tgt == src or src not in M2M100_LANGS:
                continue
            t = cache.get((a.get("title") or "").strip(), src, tgt)
            s = cache.get((a.get("summary") or "").strip(), src, tgt) if a.get("summary") else None
            if t or s:
                tr[tgt] = [t or "", s or ""]
        a.pop("tr", None)
        if tr:
            a["tr"] = tr
    for c in idx.get("countries") or []:
        top = c.get("top")
        if not top:
            continue
        top.pop("tr", None)
        src = norm_lang((by_id.get(top.get("id")) or {}).get("lang"))
        if not src or src not in M2M100_LANGS:
            continue
        tr = {}
        for tgt in targets:
            t = cache.get((top.get("title") or "").strip(), src, tgt) if tgt != src else None
            if t:
                tr[tgt] = t
        if tr:
            top["tr"] = tr
    atomic_write_json(idx_path, idx)
    return {t: tuple(c) for t, c in counts.items()}


def remove_outputs(data_dir: Path) -> None:
    """Sin traducción: se retira cualquier rastro anterior para que la web no pida fragmentos que no existen."""
    shutil.rmtree(data_dir / "tr", ignore_errors=True)
    idx_path = data_dir / "index.json"
    try:
        idx = json.loads(idx_path.read_text("utf-8"))
    except (OSError, ValueError):
        return
    if "tr" in idx:
        idx.pop("tr")
        atomic_write_json(idx_path, idx)


def run(data_dir: str | Path, settings: dict, *, root: Path, cache_path: str | Path | None, engine=None, reason: str = "",
        budget: float | None = None, now: float | None = None, clock=time.monotonic, log=print) -> dict:
    """Todo el proceso. `engine=None` publica solo lo que haya en caché (o nada si no hay caché)."""
    cfg = (settings or {}).get("translate", {}) or {}
    data_dir = Path(data_dir)
    now = now if now is not None else time.time()
    if not str(cfg.get("provider") or "").strip():
        remove_outputs(data_dir)
        log("· [translate] desactivada: no se genera ninguna traducción")
        return {"enabled": False}
    targets = tuple(norm_lang(t) for t in (cfg.get("targets") or DEFAULT_TARGETS))
    scopes = load_scopes(data_dir)
    if not scopes:
        log("! [translate] no hay datos en " + str(data_dir))
        return {"enabled": True, "error": "sin datos"}
    engine_name = engine.name if engine else str(cfg.get("cache_engine") or M2M100Engine.name)
    cache = Cache(cache_path, engine_name, keep_days=int(cfg.get("cache_days", 5)), now=now,
                  max_items=int(cfg.get("cache_max_items", 60000)))
    jobs, info = plan_jobs(scopes, targets, cfg)
    generated = datetime.fromtimestamp(now, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    label = engine.label if engine else M2M100Engine.label
    stats: dict = {"jobs": len(jobs), **info}

    def publish() -> dict:
        counts = write_outputs(data_dir, scopes, targets, cache, engine_label=label, generated=generated,
                               stats={k: v for k, v in stats.items() if k in ("jobs", "new", "cached", "pending", "seconds")})
        stats["per_lang"] = {t: {"titles": c[0], "summaries": c[1]} for t, c in counts.items()}
        return counts

    publish()                                                # primero lo que ya se sabe: pase lo que pase queda publicado
    if engine is None:
        log(f"! [translate] sin motor ({reason or 'no disponible'}): se publican solo las traducciones guardadas")
        stats.update({"engine": "", "reason": reason})
    else:
        budget = float(budget if budget is not None else cfg.get("time_budget_seconds", 420))
        res = translate_jobs(jobs, engine, cache, deadline=clock() + budget, clock=clock, chunk=max(1, int(cfg.get("batch_items", 48))),
                             on_progress=publish, log=log)
        stats.update(res)
        stats["engine"] = engine.name
        cache.save()
        publish()
    cache.save()
    return {"enabled": True, **stats}


def summary_markdown(res: dict) -> str:
    """Resumen para $GITHUB_STEP_SUMMARY."""
    if not res.get("enabled"):
        return "\n### Traducción\n\nDesactivada.\n"
    lines = ["", "### Traducción de titulares y resúmenes", ""]
    if res.get("error"):
        lines.append(f"Sin traducir: {res['error']}.")
        return "\n".join(lines) + "\n"
    eng = res.get("engine") or "sin motor"
    lines.append(f"Motor: **{eng}**" + (f" ({res['reason']})" if res.get("reason") else "") + f" · tareas: {res.get('jobs', 0)} "
                 f"(en caché {res.get('cached', 0)}, nuevas {res.get('new', 0)}, rechazadas {res.get('rejected', 0)}, "
                 f"pendientes {res.get('pending', 0)}) · {res.get('seconds', 0)} s" + (f" · parada: {res['stopped']}" if res.get("stopped") else ""))
    per = res.get("per_lang") or {}
    if per:
        lines += ["", "| Idioma | Titulares | Resúmenes |", "|---|---:|---:|"]
        lines += [f"| {t} | {v['titles']} | {v['summaries']} |" for t, v in per.items()]
    if res.get("skipped_langs"):
        lines += ["", "Idiomas de origen que el modelo no conoce (se dejan sin traducir): " +
                  ", ".join(f"{k} ({v})" for k, v in sorted(res["skipped_langs"].items()))]
    return "\n".join(lines) + "\n"
