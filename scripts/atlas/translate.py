"""Traducción opcional de titulares durante la actualización (DeepL o LibreTranslate).

Desactivada por defecto: solo actúa si [translate].provider está definido en config/settings.toml
y hay clave (o, para LibreTranslate, un endpoint). Reglas que protegen al usuario y al plan gratuito:

  · Solo se traducen los `per_scope` titulares más relevantes de cada país, conflicto y de la portada
    mundial, y solo los que no están ya en el idioma de destino.
  · Cada titular se traduce una sola vez: las traducciones se guardan en .cache/translations.json
    (el flujo de GitHub Actions conserva esa carpeta entre ejecuciones).
  · Hay un tope mensual de caracteres enviados (`monthly_chars`); al alcanzarlo se deja de traducir
    hasta el mes siguiente y se sigue sirviendo lo que ya está en caché.
  · Nunca rompe la actualización: ante cualquier error se avisa y se continúa sin traducir.

La clave NUNCA va en el repositorio: se lee de una variable de entorno (en GitHub, un «secret»).
"""

from __future__ import annotations

import hashlib
import json
import os
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

PROVIDERS = ("deepl", "libretranslate")
MAX_CACHE_ITEMS = 30000
_DEEPL_TARGET = {"en": "EN-GB", "pt": "PT-PT", "zh": "ZH"}   # DeepL exige variante regional en estos idiomas


class TranslateError(Exception):
    pass


class QuotaError(TranslateError):
    """El proveedor rechaza más peticiones (cuota o límite de ritmo)."""


def _post_json(url: str, payload: dict, headers: dict, timeout: float):
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"), method="POST",
        headers={"Content-Type": "application/json", "Accept": "application/json", **headers})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read(5_000_000).decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code in (403, 429, 456):          # 456 = cuota agotada en DeepL
            raise QuotaError(f"HTTP {exc.code}") from None
        raise TranslateError(f"HTTP {exc.code}") from None
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        raise TranslateError(str(getattr(exc, "reason", exc))) from None


def key_of(text: str, lang: str) -> str:
    return hashlib.sha1(f"{lang}\n{text}".encode("utf-8")).hexdigest()[:16]


class Translator:
    def __init__(self, settings: dict, *, cache_path: str | Path | None = None, env=None,
                 now: float | None = None, post=_post_json, log=print):
        cfg = (settings or {}).get("translate", {}) or {}
        env = os.environ if env is None else env
        self.provider = str(cfg.get("provider") or "").lower()
        self.target = str(cfg.get("target") or "es").lower()
        self.endpoint = str(cfg.get("endpoint") or "").rstrip("/")
        self.per_scope = int(cfg.get("per_scope", 12))
        self.monthly_chars = int(cfg.get("monthly_chars", 400000))
        self.batch_size = max(1, int(cfg.get("batch_size", 40)))
        self.timeout = float(cfg.get("timeout_seconds", 20))
        self.key = str(env.get(str(cfg.get("api_key_env") or "TRANSLATE_API_KEY"), "") or "")
        self.post, self.log = post, log
        self.cache_path = Path(cache_path) if cache_path else None
        self.month = datetime.fromtimestamp(now if now is not None else datetime.now(timezone.utc).timestamp(),
                                            tz=timezone.utc).strftime("%Y-%m")
        self.items: dict[str, str] = {}
        self.chars = 0
        self.sent_this_run = 0
        self.stopped = False
        self.warned = False
        if self.provider and self.provider not in PROVIDERS:
            self.log(f"! [translate] proveedor desconocido «{self.provider}» (usa {', '.join(PROVIDERS)}): no se traduce")
            self.provider = ""
        self._load()

    # ── estado ──
    @property
    def enabled(self) -> bool:
        if self.provider == "deepl":
            return bool(self.key)
        if self.provider == "libretranslate":
            return bool(self.endpoint)
        return False

    def _load(self) -> None:
        if not self.cache_path or not self.cache_path.exists():
            return
        try:
            data = json.loads(self.cache_path.read_text("utf-8"))
        except (OSError, ValueError):
            return
        if data.get("target") != self.target:        # cambió el idioma de destino: la caché ya no vale
            return
        self.items = {k: v for k, v in (data.get("items") or {}).items() if isinstance(v, str)}
        if data.get("month") == self.month:
            self.chars = int(data.get("chars", 0) or 0)

    def save(self) -> None:
        if not self.cache_path or not self.enabled:
            return
        items = dict(list(self.items.items())[-MAX_CACHE_ITEMS:])      # se conservan las más recientes
        tmp = self.cache_path.with_suffix(".tmp")
        try:
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            tmp.write_text(json.dumps({"version": 1, "target": self.target, "month": self.month,
                                       "chars": self.chars, "items": items}, ensure_ascii=False), "utf-8")
            tmp.replace(self.cache_path)
        except OSError as exc:
            self.log(f"! [translate] no se pudo guardar la caché: {exc}")

    @property
    def remaining(self) -> int:
        return max(0, self.monthly_chars - self.chars)

    # ── consulta ──
    def lookup(self, text: str, lang: str) -> str | None:
        return self.items.get(key_of(text, lang))

    # ── proveedores ──
    def _deepl(self, texts: list[str]) -> list[str]:
        base = self.endpoint or ("https://api-free.deepl.com" if self.key.endswith(":fx") else "https://api.deepl.com")
        target = _DEEPL_TARGET.get(self.target, self.target.upper())
        out = self.post(f"{base}/v2/translate", {"text": texts, "target_lang": target},
                        {"Authorization": f"DeepL-Auth-Key {self.key}"}, self.timeout)
        res = [t.get("text") for t in (out or {}).get("translations", [])]
        return res

    def _libre(self, texts: list[str]) -> list[str]:
        payload = {"q": texts, "source": "auto", "target": self.target, "format": "text"}
        if self.key:
            payload["api_key"] = self.key
        out = self.post(f"{self.endpoint}/translate", payload, {}, self.timeout)
        res = (out or {}).get("translatedText")
        return [res] if isinstance(res, str) else list(res or [])

    def _call(self, texts: list[str]) -> list[str]:
        res = self._deepl(texts) if self.provider == "deepl" else self._libre(texts)
        if len(res) != len(texts) or not all(isinstance(t, str) for t in res):
            raise TranslateError("la respuesta no coincide con lo enviado")
        return res

    # ── trabajo ──
    def translate_many(self, wanted: list[tuple[str, str]]) -> int:
        """Traduce [(titular, idioma)] por orden de prioridad. Devuelve cuántos se tradujeron en esta llamada."""
        if not self.enabled or self.stopped:
            return 0
        pending: list[tuple[str, str]] = []
        seen = set()
        for text, lang in wanted:
            text = (text or "").strip()
            k = key_of(text, lang)
            if not text or not lang or lang == self.target or k in self.items or k in seen:
                continue
            seen.add(k)
            pending.append((text, lang))
        # el tope mensual se aplica por orden de prioridad
        budget, take = self.remaining, []
        for text, lang in pending:
            if len(text) > budget:
                break
            budget -= len(text)
            take.append((text, lang))
        if len(take) < len(pending) and not self.warned:
            self.warned = True
            self.log(f"! [translate] tope mensual ({self.monthly_chars} caracteres): {len(pending) - len(take)} titulares sin traducir")
        done = 0
        for i in range(0, len(take), self.batch_size):
            batch = take[i:i + self.batch_size]
            try:
                res = self._call([t for t, _ in batch])
            except QuotaError as exc:
                self.stopped = True
                self.log(f"! [translate] el proveedor rechazó la petición ({exc}); se continúa sin traducir más")
                break
            except TranslateError as exc:
                self.stopped = True
                self.log(f"! [translate] error del proveedor: {exc}; se continúa sin traducir más")
                break
            for (text, lang), out in zip(batch, res):
                if out.strip():
                    self.items[key_of(text, lang)] = out.strip()
                    done += 1
            self.chars += sum(len(t) for t, _ in batch)
            self.sent_this_run += sum(len(t) for t, _ in batch)
        return done


def apply_to_outputs(tr: Translator, outputs: dict, log=print) -> int:
    """Añade `tr` a los titulares de cada país, conflicto y portada mundial y `tr_lang` a cada fichero."""
    if not tr or not tr.enabled:
        return 0
    scopes = [obj for rel, obj in outputs.items() if rel == "world.json" or rel.startswith(("countries/", "conflicts/"))]
    wanted: dict[tuple[str, str], float] = {}
    for obj in scopes:
        picked = 0
        for a in sorted(obj["articles"], key=lambda a: -a.get("score", 0)):
            if not a.get("lang") or a["lang"] == tr.target:
                continue
            k = (a["title"], a["lang"])
            wanted[k] = max(wanted.get(k, 0.0), a.get("score", 0))
            picked += 1
            if picked >= tr.per_scope:
                break
    new = tr.translate_many(sorted(wanted, key=lambda k: -wanted[k]))
    applied = 0
    for obj in scopes:
        obj["tr_lang"] = tr.target
        for a in obj["articles"]:
            if a.get("lang") and a["lang"] != tr.target:
                t = tr.lookup(a["title"], a["lang"])
                if t:
                    a["tr"] = t
                    applied += 1
    tr.save()
    log(f"✓ Traducción ({tr.provider}): {new} nuevos, {applied} titulares traducidos en los datos, "
        f"{tr.sent_this_run} caracteres enviados (acumulado del mes: {tr.chars}/{tr.monthly_chars})")
    return applied
