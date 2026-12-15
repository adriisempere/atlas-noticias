"""Carga y validación de la configuración (config/*.toml)."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

KINDS = ("private", "public", "state", "agency", "independent")
# Orientación editorial (de izquierda a derecha) y base de cada etiqueta. Ver config/leans.toml.
LEANS = ("left", "center-left", "center", "center-right", "right")
LEAN_BASES = ("allsides", "mbfc", "editorial", "estimate")
SIDE_COLORS = ("a", "b", "c", "d", "n")


class ConfigError(Exception):
    """La configuración tiene errores (se listan todos a la vez)."""


@dataclass
class Feed:
    url: str
    category: str | None = None


@dataclass
class Source:
    id: str
    name: str
    country: str
    lang: str
    kind: str
    site: str
    feeds: list[Feed]
    gnews: bool = True  # red de seguridad con búsqueda site:dominio en Google News
    lean: str | None = None        # orientación editorial (ver LEANS) o None = sin clasificar
    lean_basis: str | None = None  # de dónde sale la etiqueta (ver LEAN_BASES)

    @property
    def domain(self) -> str:
        return domain_of(self.site)


@dataclass
class Country:
    code: str
    name: str
    region: str
    lang: str
    tile: tuple[int, int] | None
    sources: list[str]
    gnews: bool = True
    hl: str = "en"
    ceid: str = ""


@dataclass
class Side:
    id: str
    label: str
    color: str
    note: str = ""
    neutral: bool = False


@dataclass
class ConflictSource:
    source: str
    side: str
    filter: bool = True
    feeds: list[Feed] | None = None


@dataclass
class Conflict:
    id: str
    name: str
    since: int
    region: str
    summary: str
    countries: list[str]
    keywords: list[str]
    require: list[str]
    exclude: list[str]
    query: str
    note: str
    sides: list[Side]
    sources: list[ConflictSource]


@dataclass
class Config:
    settings: dict
    sources: dict[str, Source]
    countries: dict[str, Country]
    regions: list[str]
    world_name: str
    world_sources: list[str]
    conflicts: dict[str, Conflict] = field(default_factory=dict)


def domain_of(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def _feeds(raw, where: str, errors: list[str]) -> list[Feed]:
    out: list[Feed] = []
    for f in raw or []:
        if isinstance(f, str):
            url, cat = f, None
        elif isinstance(f, dict) and "url" in f:
            url, cat = f["url"], f.get("category")
        else:
            errors.append(f"{where}: feed no válido: {f!r}")
            continue
        if urlparse(url).scheme not in ("http", "https"):
            errors.append(f"{where}: la URL del feed debe ser http(s): {url}")
            continue
        out.append(Feed(url=url, category=cat))
    return out


def _load_toml(path: Path) -> dict:
    try:
        with path.open("rb") as fh:
            return tomllib.load(fh)
    except FileNotFoundError:
        raise ConfigError(f"Falta el fichero de configuración: {path}") from None
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"TOML inválido en {path}: {exc}") from None


def load(config_dir: str | Path) -> Config:
    d = Path(config_dir)
    errors: list[str] = []

    settings = _load_toml(d / "settings.toml")
    raw_sources = _load_toml(d / "sources.toml").get("sources", {})
    raw_countries = _load_toml(d / "countries.toml")
    raw_conflicts = _load_toml(d / "conflicts.toml").get("conflicts", {})
    # leans.toml es opcional: sin él ningún medio queda clasificado.
    raw_leans = _load_toml(d / "leans.toml").get("leans", {}) if (d / "leans.toml").exists() else {}

    # ── medios ──
    sources: dict[str, Source] = {}
    for sid, s in raw_sources.items():
        where = f"sources.{sid}"
        for req in ("name", "country", "lang", "kind", "site"):
            if not s.get(req):
                errors.append(f"{where}: falta «{req}»")
        if s.get("kind") and s["kind"] not in KINDS:
            errors.append(f"{where}: kind «{s['kind']}» no válido (usa {', '.join(KINDS)})")
        if s.get("site") and urlparse(s["site"]).scheme not in ("http", "https"):
            errors.append(f"{where}: site debe empezar por http(s)://")
        sources[sid] = Source(
            id=sid,
            name=s.get("name", sid),
            country=s.get("country", "INT"),
            lang=s.get("lang", "en"),
            kind=s.get("kind", "private"),
            site=s.get("site", ""),
            feeds=_feeds(s.get("feeds"), where, errors),
            gnews=bool(s.get("gnews", True)),
        )

    # ── orientación editorial ──
    for sid, entry in raw_leans.items():
        where = f"leans.{sid}"
        if sid not in sources:
            errors.append(f"{where}: el medio no existe en sources.toml")
            continue
        if not (isinstance(entry, list) and len(entry) == 2 and all(isinstance(x, str) for x in entry)):
            errors.append(f"{where}: usa el formato [\"lean\", \"base\"]")
            continue
        lean, basis = entry
        if lean not in LEANS:
            errors.append(f"{where}: «{lean}» no es una orientación válida (usa {', '.join(LEANS)})")
        elif basis not in LEAN_BASES:
            errors.append(f"{where}: «{basis}» no es una base válida (usa {', '.join(LEAN_BASES)})")
        elif sources[sid].kind == "state":
            errors.append(f"{where}: un medio estatal no se clasifica en izquierda/derecha")
        else:
            sources[sid].lean, sources[sid].lean_basis = lean, basis

    # ── países ──
    countries: dict[str, Country] = {}
    seen_tiles: dict[tuple[int, int], str] = {}
    for code, c in raw_countries.get("countries", {}).items():
        where = f"countries.{code}"
        if len(code) != 2 or not code.isupper():
            errors.append(f"{where}: el código debe ser ISO de 2 letras en mayúsculas")
        tile = tuple(c["tile"]) if c.get("tile") else None
        if tile:
            if tile in seen_tiles:
                errors.append(f"{where}: la casilla {list(tile)} ya la usa {seen_tiles[tile]}")
            seen_tiles[tile] = code
        for sid in c.get("sources", []):
            if sid not in sources:
                errors.append(f"{where}: el medio «{sid}» no existe en sources.toml")
        hl = c.get("hl") or c.get("lang", "en")
        countries[code] = Country(
            code=code,
            name=c.get("name", code),
            region=c.get("region", "Otros"),
            lang=c.get("lang", "en"),
            tile=tile,
            sources=list(c.get("sources", [])),
            gnews=bool(c.get("gnews", True)),
            hl=hl,
            ceid=c.get("ceid") or f"{code}:{hl}",
        )

    world = raw_countries.get("world", {})
    world_sources = list(world.get("sources", []))
    for sid in world_sources:
        if sid not in sources:
            errors.append(f"world: el medio «{sid}» no existe en sources.toml")

    regions = list(raw_countries.get("regions", []))
    for c in countries.values():
        if c.region not in regions:
            regions.append(c.region)

    # ── conflictos ──
    conflicts: dict[str, Conflict] = {}
    for cid, c in raw_conflicts.items():
        where = f"conflicts.{cid}"
        sides = []
        for s in c.get("sides", []):
            color = s.get("color", "n")
            if color not in SIDE_COLORS:
                errors.append(f"{where}: color de bando «{color}» no válido (usa {', '.join(SIDE_COLORS)})")
            sides.append(Side(id=s["id"], label=s.get("label", s["id"]), color=color,
                              note=s.get("note", ""), neutral=bool(s.get("neutral", False))))
        side_ids = {s.id for s in sides}
        if len(sides) < 2:
            errors.append(f"{where}: se necesitan al menos 2 bandos")
        csources: list[ConflictSource] = []
        for e in c.get("sources", []):
            if e.get("source") not in sources:
                errors.append(f"{where}: el medio «{e.get('source')}» no existe en sources.toml")
            if e.get("side") not in side_ids:
                errors.append(f"{where}: el bando «{e.get('side')}» no está definido")
            feeds = _feeds(e["feeds"], where, errors) if e.get("feeds") else None
            csources.append(ConflictSource(source=e.get("source", ""), side=e.get("side", ""),
                                           filter=bool(e.get("filter", True)), feeds=feeds))
        if not c.get("keywords"):
            errors.append(f"{where}: faltan palabras clave (keywords)")
        for code in c.get("countries", []):
            if code not in countries:
                errors.append(f"{where}: el país «{code}» no existe en countries.toml")
        conflicts[cid] = Conflict(
            id=cid,
            name=c.get("name", cid),
            since=int(c.get("since", 0) or 0),
            region=c.get("region", ""),
            summary=c.get("summary", ""),
            countries=list(c.get("countries", [])),
            keywords=[k.lower() for k in c.get("keywords", [])],
            require=[k.lower() for k in c.get("require", [])],
            exclude=[k.lower() for k in c.get("exclude", [])],
            query=c.get("query", ""),
            note=c.get("note", ""),
            sides=sides,
            sources=csources,
        )

    if errors:
        raise ConfigError("Errores de configuración:\n  - " + "\n  - ".join(errors))

    return Config(
        settings=settings,
        sources=sources,
        countries=countries,
        regions=regions,
        world_name=world.get("name", "Mundo"),
        world_sources=world_sources,
        conflicts=conflicts,
    )
