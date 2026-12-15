#!/usr/bin/env python3
"""Descarga, agrupa y puntúa las noticias y escribe los JSON que lee la web.

Uso habitual:
    python scripts/fetch_news.py                  # actualización real (lo que hace GitHub Actions)
    python scripts/fetch_news.py --demo           # datos de ejemplo (sin red) para probar la interfaz
    python scripts/fetch_news.py --check-config   # solo valida config/*.toml
    python scripts/fetch_news.py --only ES UA ucrania-rusia WORLD -v
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))  # funciona también con `python -I`

from atlas import config as config_mod  # noqa: E402
from atlas.build import BuildError, Pipeline, markdown_summary, write_outputs  # noqa: E402
from atlas.config import ConfigError  # noqa: E402


def say(msg: str) -> None:
    print(msg, flush=True)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Recolector de noticias de Atlas")
    ap.add_argument("--config", default=str(ROOT / "config"), help="carpeta con los .toml")
    ap.add_argument("--out", default=str(ROOT / "site" / "data"), help="carpeta de salida (JSON)")
    ap.add_argument("--cache-dir", default=str(ROOT / ".cache" / "feeds"), help="caché de feeds (si falla un feed se usa la última copia)")
    ap.add_argument("--only", nargs="*", default=[], metavar="ID", help="solo estos países (ES), conflictos (gaza-israel) o WORLD")
    ap.add_argument("--demo", action="store_true", help="genera datos de ejemplo sin tocar la red")
    ap.add_argument("--summary", help="añade un resumen en Markdown a este fichero (p. ej. $GITHUB_STEP_SUMMARY)")
    ap.add_argument("--check-config", action="store_true", help="valida la configuración y sale")
    ap.add_argument("-v", "--verbose", action="store_true", help="lista cada medio con problemas")
    args = ap.parse_args(argv)

    try:
        cfg = config_mod.load(args.config)
    except ConfigError as exc:
        say(f"✗ {exc}")
        return 2

    if args.check_config:
        say(f"✓ Configuración correcta: {len(cfg.sources)} medios, {len(cfg.countries)} países, "
            f"{len(cfg.conflicts)} conflictos.")
        used = {s for c in cfg.countries.values() for s in c.sources} | set(cfg.world_sources) \
            | {e.source for c in cfg.conflicts.values() for e in c.sources}
        unused = sorted(set(cfg.sources) - used)
        if unused:
            say(f"  Aviso: medios sin usar: {', '.join(unused)}")
        return 0

    kwargs: dict = {"only": set(args.only), "log": say}
    if args.demo:
        from atlas.demo import make_getter
        cfg.settings.setdefault("site", {})["demo"] = True
        now = time.time()
        kwargs.update(getter=make_getter(cfg, now), now=now, cache_dir=None)
        say("⚠ Modo DEMO: datos de ejemplo, sin acceso a la red.")
    else:
        kwargs["cache_dir"] = args.cache_dir

    t0 = time.time()
    try:
        outputs = Pipeline(cfg, **kwargs).run()
    except BuildError as exc:
        say(f"✗ {exc}")
        return 1

    write_outputs(outputs, args.out)
    stats = outputs["index.json"]["stats"]
    say(f"✓ Escrito en {args.out} ({len(outputs)} ficheros, {time.time() - t0:.0f} s)")

    sources = outputs["sources.json"]["sources"]
    bad = [s for s in sources if s["status"] in ("error", "empty")]
    if args.verbose:
        for s in bad:
            f = s["feeds"][0] if s["feeds"] else {}
            say(f"  ✗ {s['id']:<22} {s['status']:<6} {f.get('error', '') or 'sin elementos'}  {f.get('url', '')}")
    if stats["sources"] and len(bad) / stats["sources"] > 0.4:
        say(f"::warning::{len(bad)} de {stats['sources']} medios no devolvieron datos; revisa la conexión o las URLs.")

    if args.summary:
        try:
            with open(args.summary, "a", encoding="utf-8") as fh:
                fh.write(markdown_summary(outputs))
        except OSError as exc:
            say(f"Aviso: no se pudo escribir el resumen: {exc}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
