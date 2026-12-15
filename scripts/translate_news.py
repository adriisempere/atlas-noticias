#!/usr/bin/env python3
"""Traduce los titulares y resúmenes ya generados (site/data) a los idiomas de la interfaz.

Se ejecuta después de scripts/fetch_news.py. Nunca debe impedir publicar la web: si falta el modelo o algo falla,
termina con código 0 y deja las traducciones que ya estuvieran en caché.

    python scripts/translate_news.py                      # lo que hace GitHub Actions
    python scripts/translate_news.py --engine fake        # ensayo local sin modelo (antepone «[es] » al texto)
    python scripts/translate_news.py --budget 60 -v
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

from atlas import config as config_mod  # noqa: E402
from atlas import translate as tr  # noqa: E402
from atlas.config import ConfigError  # noqa: E402


def say(msg: str) -> None:
    print(msg, flush=True)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Traducción de titulares y resúmenes de Atlas")
    ap.add_argument("--config", default=str(ROOT / "config"), help="carpeta con los .toml")
    ap.add_argument("--data", default=str(ROOT / "site" / "data"), help="carpeta con los JSON generados")
    ap.add_argument("--cache", default=str(ROOT / ".cache" / "translations.json"), help="caché de traducciones")
    ap.add_argument("--engine", choices=["config", "fake"], default="config", help="«fake» ensaya el proceso sin modelo")
    ap.add_argument("--budget", type=float, help="segundos máximos de traducción (por defecto, [translate].time_budget_seconds)")
    ap.add_argument("--summary", help="añade un resumen en Markdown a este fichero (p. ej. $GITHUB_STEP_SUMMARY)")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args(argv)

    try:
        cfg = config_mod.load(args.config)
    except ConfigError as exc:
        say(f"✗ {exc}")
        return 2
    settings = cfg.settings
    tcfg = settings.get("translate", {}) or {}
    if args.engine == "fake":
        settings.setdefault("translate", {})["provider"] = "fake"
        tcfg = settings["translate"]

    t0 = time.time()
    try:
        engine, reason = tr.make_engine(tcfg, ROOT, say) if tcfg.get("provider") else (None, "")
        if tcfg.get("provider") and engine is None:
            say(f"::warning::Traducción sin motor: {reason}")
        res = tr.run(args.data, settings, root=ROOT, cache_path=args.cache, engine=engine, reason=reason, budget=args.budget, log=say)
    except Exception as exc:                      # noqa: BLE001 — la traducción es un extra: jamás debe impedir publicar
        say(f"::warning::La traducción falló y se omite: {exc}")
        return 0

    if res.get("enabled") and not res.get("error"):
        per = res.get("per_lang", {})
        say(f"✓ Traducción ({res.get('engine') or 'solo caché'}): {res.get('new', 0)} nuevas, {res.get('cached', 0)} en caché, "
            f"{res.get('rejected', 0)} rechazadas, {res.get('pending', 0)} pendientes, {res.get('seconds', 0)} s"
            + (f" · parada: {res['stopped']}" if res.get("stopped") else "") + f" · total {time.time() - t0:.0f} s")
        say("  titulares/resúmenes por idioma: " + ", ".join(f"{k} {v['titles']}/{v['summaries']}" for k, v in per.items()))
        if args.verbose and res.get("skipped_langs"):
            say("  idiomas de origen sin soporte: " + str(res["skipped_langs"]))
    if args.summary:
        try:
            with open(args.summary, "a", encoding="utf-8") as fh:
                fh.write(tr.summary_markdown(res))
        except OSError as exc:
            say(f"Aviso: no se pudo escribir el resumen: {exc}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
