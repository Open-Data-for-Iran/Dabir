"""The font bank: reference fonts described glyph by glyph, for identifying the fonts in a PDF.

Layout (docs/design/as-seen.md §5.4)::

    bank/
      sources.csv          where each folder under fonts/ came from (people)
      fonts/<source>/      the font files themselves (private, not in git)
      fonts.parquet        one row per font file (written by `dabir bank build`)
      glyphs.parquet       one row per glyph (written by `dabir bank build`)

For each glyph the bank records its outline key (outline.py), its advance, and every character it
can stand for: from the font's cmap (read backwards) and from its GSUB substitutions (walked
backwards, for letter forms and ligatures). No outlines, font files, copyright or trademark text
are stored.
"""

from __future__ import annotations

import csv
import datetime
import hashlib
import io
import logging
import re
import unicodedata
from collections import defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import polars as pl
from fontTools.ttLib import TTCollection, TTFont

from .outline import UNITS, outline_key

logging.getLogger("fontTools").setLevel(logging.CRITICAL)  # many old fonts have harmless quirks

FONT_SUFFIXES = (".ttf", ".otf", ".ttc")
# The version of what describing a font records (outline keys, origins, columns). Bump it whenever
# outline.py or describe() changes what they give: cached descriptions and built tables are redone.
DESCRIBE_VERSION = 1
TABLES_KEY = "dabir.bank"  # the tables' Parquet metadata: what they were built from
FORM_FEATURES = {"init": "initial", "medi": "medial", "fina": "final", "isol": "isolated"}
_FORM_WORDS = ("INITIAL", "MEDIAL", "FINAL", "ISOLATED")

# one way to reach a glyph: the characters (presentation forms as base letters), the letter form
# (isolated, initial, medial, final or ""), and the route (cmap, cmap-symbol, gsub:<feature>)
ORIGIN = pl.Struct({"chars": pl.String, "form": pl.String, "via": pl.String})
FONT_SCHEMA = {
    "font_id": pl.String,  # first 12 hex digits of the file's SHA-256 (-<n> for the n-th font of a .ttc)
    "family": pl.String,  # from the name table
    "style": pl.String,
    "version": pl.String,
    "vendor": pl.String,  # from the OS/2 table
    "created": pl.Date,  # from the head table
    "modified": pl.Date,
    "units_per_em": pl.Int32,
    "glyphs": pl.Int32,
    "space_advance": pl.Int32,  # in 1000 units per em
    "ascent": pl.Int32,
    "descent": pl.Int32,
    "weight": pl.Int32,
    "outlines": pl.String,  # glyf (TrueType) or CFF
    "cmap_subtables": pl.List(pl.String),  # platform,encoding/format, e.g. 3,1/4
    "gsub_features": pl.List(pl.String),  # e.g. init, medi, fina, liga
    "shape_digest": pl.String,  # hash of every (outline key, advance) pair: equal only when every glyph is
    "sha256": pl.String,  # of the file
    "source": pl.String,  # the source in sources.csv
    "file": pl.String,  # <source>/<path in the source>
}
GLYPH_SCHEMA = {
    "font_id": pl.String,
    "gid": pl.Int32,  # glyph id in the font
    "name": pl.String,  # glyph name in the font: a hint only
    "key": pl.String,  # outline key (outline.py); null for blank glyphs
    "advance": pl.Int32,  # in 1000 units per em
    "cmap": pl.List(pl.UInt32),  # every code point the font's cmap maps to this glyph
    "symbol": pl.List(pl.UInt32),  # codes from a symbol (3,0) cmap, for legacy fonts
    "origins": pl.List(ORIGIN),  # every way to reach the glyph: characters, letter form, route
}


@dataclass(frozen=True, order=True)
class Origin:
    """One way to reach a glyph: the characters typed, the letter form, and the route."""

    chars: str
    form: str  # isolated, initial, medial, final, or "" when the code point says nothing
    via: str  # "cmap", "cmap-symbol" or "gsub:<feature>"


@dataclass
class GlyphInfo:
    gid: int
    name: str
    key: str | None
    advance: int  # in 1000 units per em
    cmap: list[int] = field(default_factory=list)
    symbol: list[int] = field(default_factory=list)
    origins: set[Origin] = field(default_factory=set)

    def row(self, font_id: str) -> dict[str, Any]:
        return {
            "font_id": font_id,
            "gid": self.gid,
            "name": self.name,
            "key": self.key,
            "advance": self.advance,
            "cmap": self.cmap,
            "symbol": self.symbol,
            "origins": [{"chars": o.chars, "form": o.form, "via": o.via} for o in sorted(self.origins)],
        }


# --- characters from a code point ----------------------------------------------------------


def readable(text: str) -> str:
    """Text for display: invisible, private-use and unassigned characters, and the space itself,
    are written as U+XXXX."""
    out = []
    for c in text:
        cat = unicodedata.category(c)
        if c.isspace() or cat in ("Cc", "Cf", "Co", "Cn", "Cs"):
            out.append(f"U+{ord(c):04X}")
        else:
            out.append(c)
    return "".join(out)


def code_origin(code: int, via: str = "cmap") -> Origin:
    """A cmap code point as characters and form: presentation forms become their base letters."""
    ch = chr(code)
    name = unicodedata.name(ch, "")
    form = next((w.lower() for w in _FORM_WORDS if w in name), "") if name.startswith("ARABIC") else ""
    if 0xFB50 <= code <= 0xFDFF or 0xFE70 <= code <= 0xFEFF:
        base = unicodedata.normalize("NFKC", ch)
        if base and base != ch:
            return Origin(base, form, via)
    return Origin(ch, form, via)


# --- GSUB walked backwards -----------------------------------------------------------------


def _nested_lookups(obj: Any, seen: set[int] | None = None) -> Iterator[int]:
    """Lookup indices referenced by a contextual subtable (any format)."""
    seen = seen if seen is not None else set()
    if id(obj) in seen:
        return
    seen.add(id(obj))
    if isinstance(obj, list):
        for x in obj:
            yield from _nested_lookups(x, seen)
        return
    if not hasattr(obj, "__dict__"):
        return
    if hasattr(obj, "LookupListIndex") and hasattr(obj, "SequenceIndex"):
        yield obj.LookupListIndex
        return
    for v in vars(obj).values():
        if isinstance(v, list) or hasattr(v, "__dict__"):
            yield from _nested_lookups(v, seen)


def _subtables(lookup: Any) -> Iterator[tuple[int, Any]]:
    for st in lookup.SubTable:
        if lookup.LookupType == 7:
            yield st.ExtensionLookupType, st.ExtSubTable
        else:
            yield lookup.LookupType, st


def gsub_edges(tt: TTFont) -> list[tuple[str, list[str], str]]:
    """Every substitution as (feature, input glyphs, output glyph)."""
    if "GSUB" not in tt or tt["GSUB"].table.LookupList is None:
        return []
    table = tt["GSUB"].table
    lookups = table.LookupList.Lookup
    tags: dict[int, set[str]] = defaultdict(set)
    if table.FeatureList is not None:
        for fr in table.FeatureList.FeatureRecord:
            for li in fr.Feature.LookupListIndex:
                tags[li].add(fr.FeatureTag)
    changed = True
    while changed:  # contextual lookups lend their feature to the lookups they call
        changed = False
        for li, lookup in enumerate(lookups):
            for kind, st in _subtables(lookup):
                if kind in (5, 6):
                    for nested in _nested_lookups(st):
                        if 0 <= nested < len(lookups) and not tags[li] <= tags[nested]:
                            tags[nested] |= tags[li]
                            changed = True
    edges: list[tuple[str, list[str], str]] = []
    for li, lookup in enumerate(lookups):
        feats = sorted(tags[li]) or ["?"]
        for kind, st in _subtables(lookup):
            for feat in feats:
                if kind == 1:
                    edges += [(feat, [a], b) for a, b in st.mapping.items()]
                elif kind == 2:
                    edges += [(feat, [a], b) for a, outs in st.mapping.items() for b in outs]
                elif kind == 3:
                    edges += [(feat, [a], b) for a, alts in st.alternates.items() for b in alts]
                elif kind == 4:
                    for first, ligs in st.ligatures.items():
                        edges += [(feat, [first, *lig.Component], lig.LigGlyph) for lig in ligs]
    return edges


def glyph_origins(
    cmap: dict[str, list[int]],
    symbol: dict[str, list[int]],
    edges: list[tuple[str, list[str], str]],
    passes: int = 6,
) -> dict[str, set[Origin]]:
    """glyph name -> every (characters, form, route) that reaches it."""
    origins: dict[str, set[Origin]] = defaultdict(set)
    for g, codes in cmap.items():
        origins[g] |= {code_origin(c) for c in codes}
    for g, codes in symbol.items():
        if g not in cmap:
            origins[g] |= {Origin(chr(c), "", "cmap-symbol") for c in codes}
    for _ in range(passes):
        added = False
        for feat, inputs, out in edges:
            if not all(origins.get(g) for g in inputs):
                continue
            form = FORM_FEATURES.get(feat)
            # one representative origin per input glyph, the plainest first
            reps = [
                min(origins[g], key=lambda o: (o.via != "cmap", o.form != "", len(o.chars), o.chars))
                for g in inputs
            ]
            chars = "".join(o.chars for o in reps)
            if len(inputs) == 1:
                new = {
                    Origin(o.chars, form or o.form, f"gsub:{feat}")
                    for o in origins[inputs[0]]
                    if not o.via.startswith("cmap-symbol")
                }
            else:
                new = {Origin(chars, form or "", f"gsub:{feat}")}
            if not new <= origins[out]:
                origins[out] |= new
                added = True
        if not added:
            break
    return origins


# --- one font ------------------------------------------------------------------------------


def _name(tt: TTFont, i: int) -> str:
    if "name" not in tt:
        return ""
    for plat, enc in ((3, 1), (3, 0), (3, 10), (1, 0), (0, 3), (0, 4)):
        rec = tt["name"].getName(i, plat, enc)
        if rec is not None:
            try:
                return rec.toUnicode().strip()
            except Exception:
                continue
    return ""


def _date(v: int) -> datetime.date | None:
    try:
        return (datetime.datetime(1904, 1, 1) + datetime.timedelta(seconds=int(v))).date()
    except (OverflowError, ValueError):
        return None


def _text(v: Any) -> str:
    """A table field as clean text (some old fonts store vendor ids as raw bytes)."""
    if isinstance(v, bytes):
        v = v.decode("latin-1")
    return "".join(c for c in str(v or "") if c.isprintable()).strip()


_CONTACT = re.compile(r"@|\b(?:mob|tel|phone|email)\b|\+?\d[\d ]{9,}\d", re.IGNORECASE)


def no_contact(text: str) -> str:
    """The text, or "" when it carries contact details. Repackagers put their email and phone
    number into name fields; the bank must not republish them."""
    return "" if _CONTACT.search(text) else text


@dataclass
class FontRecord:
    meta: dict[str, Any]
    glyphs: list[GlyphInfo]

    @property
    def id(self) -> str:
        return self.meta["font_id"]


def font_id(sha256: str, index: int | None = None) -> str:
    """A font's id: the first 12 hex digits of its file's SHA-256 (plus the index in a collection)."""
    return sha256[:12] if index is None else f"{sha256[:12]}-{index}"


def describe(tt: TTFont, *, sha256: str, file: str, source: str, index: int | None = None) -> FontRecord:
    """Everything the bank keeps about one font."""
    upem = tt["head"].unitsPerEm
    order = tt.getGlyphOrder()
    glyphset = tt.getGlyphSet()
    hmtx = tt["hmtx"].metrics if "hmtx" in tt else {}
    cmap: dict[str, list[int]] = defaultdict(list)
    symbol: dict[str, list[int]] = defaultdict(list)
    subtables = []
    if "cmap" in tt:
        for t in tt["cmap"].tables:
            subtables.append(f"{t.platformID},{t.platEncID}/{t.format}")
            is_unicode = t.platformID == 0 or (t.platformID == 3 and t.platEncID in (1, 10))
            is_symbol = t.platformID == 3 and t.platEncID == 0
            for code, g in t.cmap.items():
                target = cmap if is_unicode else symbol if is_symbol else None
                if target is not None and code not in target[g]:
                    target[g].append(code)
    origins = glyph_origins(cmap, symbol, gsub_edges(tt))
    glyphs = []
    for gid, name in enumerate(order):
        try:
            key = outline_key(glyphset, name, upem)
        except Exception:
            key = None
        glyphs.append(
            GlyphInfo(
                gid=gid,
                name=name,
                key=key,
                advance=round(hmtx.get(name, (0, 0))[0] * UNITS / upem),
                cmap=sorted(cmap.get(name, [])),
                symbol=sorted(symbol.get(name, [])),
                origins=origins.get(name, set()),
            )
        )
    space = next((g.advance for g in glyphs if 0x20 in g.cmap), None)
    digest = hashlib.sha1(
        repr(sorted((g.key or "", g.advance) for g in glyphs if g.key)).encode()
    ).hexdigest()[:16]
    os2 = tt.get("OS/2")
    hhea = tt.get("hhea")
    gsub = tt.get("GSUB")
    meta = {
        "font_id": font_id(sha256, index),
        "family": no_contact(_name(tt, 1)),
        "style": no_contact(_name(tt, 2)),
        "version": no_contact(_name(tt, 5)),
        "vendor": _text(getattr(os2, "achVendID", "")) if os2 else "",
        "created": _date(tt["head"].created),
        "modified": _date(tt["head"].modified),
        "units_per_em": upem,
        "glyphs": len(order),
        "space_advance": space,
        "ascent": getattr(hhea, "ascent", None),
        "descent": getattr(hhea, "descent", None),
        "weight": getattr(os2, "usWeightClass", None) if os2 else None,
        "outlines": "glyf" if "glyf" in tt else "CFF" if "CFF " in tt else "",
        "cmap_subtables": subtables,
        "gsub_features": sorted({fr.FeatureTag for fr in gsub.table.FeatureList.FeatureRecord})
        if gsub is not None and gsub.table.FeatureList
        else [],
        "shape_digest": digest,
        "sha256": sha256,
        "source": source,
        "file": file,
    }
    return FontRecord(meta, glyphs)


def read_font_bytes(data: bytes, *, file: str, source: str) -> Iterator[FontRecord]:
    """The font records in one font file's bytes (several for a .ttc collection file)."""
    sha = hashlib.sha256(data).hexdigest()
    if data[:4] == b"ttcf":
        for i, tt in enumerate(TTCollection(io.BytesIO(data)).fonts):
            yield describe(tt, sha256=sha, file=f"{file}#{i}", source=source, index=i)
    else:
        yield describe(TTFont(io.BytesIO(data)), sha256=sha, file=file, source=source)


def read_fonts(path: Path, *, root: Path) -> Iterator[FontRecord]:
    """The font records in one file under `root` (the first folder below `root` is the source)."""
    rel = path.relative_to(root).as_posix()
    yield from read_font_bytes(path.read_bytes(), file=rel, source=rel.split("/", 1)[0])


# --- the bank ------------------------------------------------------------------------------


def font_files(fonts_dir: Path) -> list[Path]:
    return sorted(p for p in fonts_dir.rglob("*") if p.is_file() and p.suffix.lower() in FONT_SUFFIXES)


SOURCE_COLUMNS = [
    "source",
    "in_bank",  # yes: part of the default bank; no: kept, but not built into the tables
    "collection",  # the collection file under bank/fonts/
    "collection_sha256",
    "page",
    "download",
    "archive",
    "archive_sha256",
    "fonts",
    "retrieved",
    "notes",
]


@dataclass(frozen=True)
class Source:
    """One source under bank/fonts/: a collection file (`kind` collection) or a folder of fonts."""

    name: str
    kind: str
    path: Path


def find_sources(fonts_dir: Path) -> list[Source]:
    """The sources under bank/fonts/: collection files (named by their metadata) and folders."""
    from .collection import collection_info

    out: list[Source] = []
    if not fonts_dir.is_dir():
        return out
    for p in sorted(fonts_dir.iterdir()):
        if p.is_file() and p.suffix == ".parquet":
            out.append(Source(collection_info(p).get("source") or p.stem, "collection", p))
        elif p.is_dir():
            out.append(Source(p.name, "folder", p))
    return out


def read_sources(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def write_sources(path: Path, rows: list[dict[str, str]]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=SOURCE_COLUMNS, lineterminator="\n", extrasaction="ignore")
        w.writeheader()
        w.writerows({k: r.get(k, "") for k in SOURCE_COLUMNS} for r in rows)


def in_bank(sources: list[Source], rows: list[dict[str, str]]) -> tuple[list[Source], list[Source]]:
    """(built, left out): with an `in_bank` column in sources.csv, only sources marked yes are
    built; without one (or without sources.csv), every source is."""
    if not rows or "in_bank" not in rows[0]:
        return sources, []
    yes = ("yes", "y", "true", "1")
    wanted = {r["source"] for r in rows if (r.get("in_bank") or "").strip().lower() in yes}
    return [s for s in sources if s.name in wanted], [s for s in sources if s.name not in wanted]


def source_files(src: Source) -> Iterator[tuple[str, bytes]]:
    """(file as recorded in fonts.parquet, i.e. source/path, and its bytes) for a source."""
    from .collection import iter_files

    if src.kind == "collection":
        for _, rel, data in iter_files(src.path):
            yield f"{src.name}/{rel}", data
    else:
        for p in font_files(src.path):
            yield f"{src.name}/{p.relative_to(src.path).as_posix()}", p.read_bytes()


@dataclass
class BuildReport:
    fonts: int = 0
    files: int = 0
    duplicates: list[str] = field(default_factory=list)
    errors: list[tuple[str, str]] = field(default_factory=list)
    added: list[str] = field(default_factory=list)  # font ids new since the last build
    removed: list[str] = field(default_factory=list)  # font ids gone since the last build
    glyphs_changed: int = 0  # glyph rows of kept fonts that differ from the last build
    sources: list[str] = field(default_factory=list)  # sources built into the tables
    left_out: list[str] = field(default_factory=list)  # sources present but not in the bank


def tables(records: Iterable[FontRecord]) -> tuple[pl.DataFrame, pl.DataFrame]:
    """The fonts and glyphs tables for these records, sorted."""
    recs = sorted(records, key=lambda r: r.id)
    fonts = pl.DataFrame([r.meta for r in recs], schema=FONT_SCHEMA, orient="row")
    glyphs = pl.DataFrame([g.row(r.id) for r in recs for g in r.glyphs], schema=GLYPH_SCHEMA, orient="row")
    return fonts, glyphs


def _compare(old_dir: Path, fonts: pl.DataFrame, glyphs: pl.DataFrame, report: BuildReport) -> None:
    old_fonts, old_glyphs = old_dir / "fonts.parquet", old_dir / "glyphs.parquet"
    if not (old_fonts.exists() and old_glyphs.exists()):
        report.added = fonts["font_id"].to_list()
        return
    before = set(pl.read_parquet(old_fonts, columns=["font_id"])["font_id"])
    now = set(fonts["font_id"])
    report.added, report.removed = sorted(now - before), sorted(before - now)
    kept = sorted(now & before)
    cols = ["font_id", "gid", "name", "key", "advance", "cmap", "symbol", "origins"]
    a = pl.read_parquet(old_glyphs, columns=cols).filter(pl.col("font_id").is_in(kept))
    b = glyphs.select(cols).filter(pl.col("font_id").is_in(kept))
    report.glyphs_changed = b.join(a, on=cols, how="anti", nulls_equal=True).height + max(
        0, a.height - b.height
    )


def _describe_sources(
    sources: list[Source], report: BuildReport, known: set[str] | None = None, cache: Path | None = None
) -> tuple[pl.DataFrame, pl.DataFrame, list[str]]:
    """The fonts and glyphs rows of every file of these sources whose hash is not in `known` (each
    hash once), and the SHA-256 of every file looked at. Each file is described once and cached by
    its hash (`user_cache_dir()`), so a rebuild only describes files it has not seen."""
    cache = cache or user_cache_dir()
    fonts_parts, glyph_parts, shas = [], [], []
    seen = set(known or ())
    for src in sources:
        for file, data in source_files(src):
            report.files += 1
            sha = hashlib.sha256(data).hexdigest()
            shas.append(sha)
            if sha in seen:
                report.duplicates.append(file)
                continue
            seen.add(sha)
            try:
                f, g = _described(data, sha, file, cache, source=src.name)
            except Exception as e:
                report.errors.append((file, f"{type(e).__name__}: {e}"[:200]))
                continue
            fonts_parts.append(f)
            glyph_parts.append(g)
    if not fonts_parts:
        return pl.DataFrame(schema=FONT_SCHEMA), pl.DataFrame(schema=GLYPH_SCHEMA), shas
    fonts = pl.concat(fonts_parts, how="vertical_relaxed").unique("font_id", keep="first").sort("font_id")
    glyphs = (
        pl.concat(glyph_parts, how="vertical_relaxed")
        .filter(pl.col("font_id").is_in(fonts["font_id"].implode()))
        .unique(["font_id", "gid"], keep="first", maintain_order=True)
        .sort("font_id", "gid")
    )
    return fonts, glyphs, shas


def build(fonts_dir: Path, bank_dir: Path) -> BuildReport:
    """Describe the bank's sources (collection files and folders under fonts_dir; with an in_bank
    column in bank_dir/sources.csv, only those marked yes) into fonts.parquet and glyphs.parquet.

    The tables are a cache of the sources: `Bank` builds them itself when they are missing or no
    longer match the sources (`tables_current`), so running this by hand is never required."""
    report = BuildReport()
    built, left_out = in_bank(find_sources(fonts_dir), read_sources(bank_dir / "sources.csv"))
    report.sources, report.left_out = [s.name for s in built], [s.name for s in left_out]
    fonts, glyphs, shas = _describe_sources(built, report)
    _compare(bank_dir, fonts, glyphs, report)
    _write(fonts, glyphs, bank_dir, shas)
    report.fonts = fonts.height
    return report


def _write(fonts: pl.DataFrame, glyphs: pl.DataFrame, bank_dir: Path, shas: Iterable[str]) -> None:
    """Write the tables, recording in their metadata what they were built from: the description
    version and every source file's hash, which `tables_current` compares."""
    import json

    bank_dir.mkdir(parents=True, exist_ok=True)
    meta = {TABLES_KEY: json.dumps({"version": DESCRIBE_VERSION, "files": sorted(set(shas))})}
    fonts.write_parquet(bank_dir / "fonts.parquet", compression="zstd", compression_level=19, metadata=meta)
    glyphs.write_parquet(bank_dir / "glyphs.parquet", compression="zstd", compression_level=19, metadata=meta)


def _source_shas(fonts_dir: Path, bank_dir: Path) -> set[str]:
    """The SHA-256 of every file of the sources in the bank: for a collection, read from its
    `sha256` column; for a folder, hashed."""

    built, _ = in_bank(find_sources(fonts_dir), read_sources(bank_dir / "sources.csv"))
    shas: set[str] = set()
    for src in built:
        if src.kind == "collection":
            shas |= set(pl.read_parquet(src.path, columns=["sha256"])["sha256"])
        else:
            shas |= {hashlib.sha256(p.read_bytes()).hexdigest() for p in font_files(src.path)}
    return shas


def tables_current(bank_dir: Path) -> bool:
    """Whether bank_dir's tables match its sources: built by this description version, from
    exactly the files the sources in the bank hold now."""
    import json

    fonts_path, glyphs_path = bank_dir / "fonts.parquet", bank_dir / "glyphs.parquet"
    if not (fonts_path.is_file() and glyphs_path.is_file()):
        return False
    if not (bank_dir / "fonts").is_dir():
        return True  # tables without their sources (copied on their own): nothing to compare
    raw = pl.read_parquet_metadata(fonts_path).get(TABLES_KEY)
    if not raw:
        return False
    meta = json.loads(raw)
    return meta.get("version") == DESCRIBE_VERSION and set(meta.get("files", [])) == _source_shas(
        bank_dir / "fonts", bank_dir
    )


def has_bank(bank_dir: Path) -> bool:
    """Whether bank_dir holds a bank: its tables, or sources to build them from."""
    return (bank_dir / "glyphs.parquet").is_file() or any(find_sources(bank_dir / "fonts"))


def ensure_tables(bank_dir: Path) -> BuildReport | None:
    """Build bank_dir's tables when they are missing or out of date; the build report, or None when
    they were current. Raises FileNotFoundError when there is no bank there."""
    if tables_current(bank_dir):
        return None
    if not any(find_sources(bank_dir / "fonts")):
        raise FileNotFoundError(f"no bank at {bank_dir}: no fonts.parquet and no sources under fonts/")
    return build(bank_dir / "fonts", bank_dir)


@dataclass
class AddReport:
    source: str
    collection: Path | None = None  # the collection file written under bank/fonts/
    found: int = 0  # font files packed into the collection
    added: list[str] = field(default_factory=list)  # files (source/path) new to the bank's tables
    fonts: int = 0  # fonts those files hold (a collection file holds several)
    duplicates: list[str] = field(default_factory=list)  # files the bank already has (same bytes)
    errors: list[tuple[str, str]] = field(default_factory=list)  # files that are not readable fonts


def add_directory(
    folder: Path,
    bank_dir: Path,
    source: str,
    *,
    page: str = "",
    download: str = "",
    notes: str = "",
    archive: str = "",
    archive_sha256: str = "",
    extracted_with: str = "",
    include: bool = True,
) -> AddReport:
    """Pack every font file under `folder` (any depth) into a new collection,
    `bank/fonts/<source>.parquet`, and record it in `bank/sources.csv`.

    With `include` (the default) the source is part of the bank: its fonts the bank does not hold
    yet (by file hash) are added to the tables in place, which gives the same tables as a full
    `build`. Without it the collection is kept, marked `in_bank: no`, and the tables are unchanged.
    """
    from .collection import pack

    if not re.fullmatch(r"[0-9A-Za-z][0-9A-Za-z._-]*", source):
        raise ValueError(f"source name {source!r}: use letters, digits, '.', '_' and '-'")
    fonts_dir = bank_dir / "fonts"
    out = fonts_dir / f"{source}.parquet"
    rows = read_sources(bank_dir / "sources.csv")
    if out.exists() or (fonts_dir / source).exists() or any(r.get("source") == source for r in rows):
        raise ValueError(f"source {source!r} exists already; choose another name")
    report = AddReport(source=source, collection=out)
    packed = pack(
        folder,
        out,
        source,
        page=page,
        download=download,
        archive=archive,
        archive_sha256=archive_sha256,
        extracted_with=extracted_with,
        notes=notes,
    )
    report.found, report.errors = packed.files, list(packed.errors)
    if include:
        fonts_path = bank_dir / "fonts.parquet"
        old = pl.read_parquet(fonts_path, columns=["sha256"]) if fonts_path.exists() else None
        br = BuildReport()
        new_fonts, _, _ = _describe_sources(
            [Source(source, "collection", out)], br, known=set(old["sha256"]) if old is not None else set()
        )
        report.duplicates = br.duplicates
        report.errors += br.errors
        report.added = sorted({f.split("#", 1)[0] for f in new_fonts["file"]})
        report.fonts = new_fonts.height
    if not rows or "in_bank" not in rows[0]:
        # no sources.csv, or an older one: every source in the folder was in the bank, and stays so
        for r in rows:
            r["in_bank"] = "yes"
        listed = {r.get("source") for r in rows}
        for src in find_sources(fonts_dir):
            if src.name not in listed and src.name != source:
                coll = src.path.name if src.kind == "collection" else ""
                rows.append({"source": src.name, "in_bank": "yes", "collection": coll})
    rows.append(
        {
            "source": source,
            "in_bank": "yes" if include else "no",
            "collection": out.name,
            "collection_sha256": hashlib.sha256(out.read_bytes()).hexdigest(),
            "page": page,
            "download": download,
            "archive": archive,
            "archive_sha256": archive_sha256,
            "fonts": str(packed.files),
            "retrieved": datetime.date.today().isoformat(),
            "notes": notes,
        }
    )
    write_sources(bank_dir / "sources.csv", rows)
    if include and report.fonts:
        build(fonts_dir, bank_dir)  # the tables, now with the new source (its files are cached)
    return report


# --- identifying an embedded font ----------------------------------------------------------


def is_placeholder(glyph_name: str) -> bool:
    """`.notdef` (and subsetters' `.notdef.N` copies): a box drawn for missing characters. Its
    plain shape exists in many unrelated fonts, so it is no evidence of which font this is."""
    return glyph_name.startswith(".notdef")


def font_pairs(tt: TTFont) -> list[tuple[str, int]]:
    """(outline key, advance in 1000 units) for every glyph of a font program that can serve as
    evidence: placeholders and blank glyphs are left out."""
    upem = tt["head"].unitsPerEm
    glyphset = tt.getGlyphSet()
    hmtx = tt["hmtx"].metrics if "hmtx" in tt else {}
    pairs = []
    for name in tt.getGlyphOrder():
        if is_placeholder(name):
            continue
        try:
            key = outline_key(glyphset, name, upem)
        except Exception:
            continue
        if key:
            pairs.append((key, round(hmtx.get(name, (0, 0))[0] * UNITS / upem)))
    return pairs


_SUBSET_PREFIX = re.compile(r"^[A-Z]{6}\+")
_STYLE_NOISE = re.compile(r"(regular|normal|book|plain|psmt|mt)$")


def name_key(name: str) -> str:
    """A font name reduced for comparison: no subset prefix (ABCDEE+), case, spaces or
    punctuation, and no trailing 'regular'. 'ABCDEE+B Nazanin,Bold' -> 'bnazaninbold'."""
    s = _SUBSET_PREFIX.sub("", name.lstrip("/"))
    s = re.sub(r"[^0-9a-z]", "", s.lower())
    return _STYLE_NOISE.sub("", s)


def name_similarity(pdf_name: str, family: str, style: str) -> float:
    """How alike a PDF's font name and a bank font's family + style are, from 0 to 1."""
    from difflib import SequenceMatcher

    a, b = name_key(pdf_name), name_key(f"{family} {style}")
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, a, b).ratio()


@dataclass(frozen=True)
class Identification:
    """Which bank font an embedded font is."""

    font_id: str  # the chosen font: of the group, the one whose name is most like the PDF's
    group: tuple[str, ...]  # every bank font with the top score, i.e. the same shapes for this subset
    hits: int  # glyphs matched by outline and advance
    total: int  # glyphs that could be compared (placeholders and blank glyphs left out)
    name_score: float  # similarity of the chosen font's name to the PDF's font name (0 if none given)
    # runners-up: other bank fonts matching at least `close_share` of the glyphs, best first. A PDF
    # can embed a build the bank lacks, sharing almost every glyph with two banked builds; a glyph
    # missing from the chosen font is then looked for in these.
    close: tuple[str, ...] = ()
    # where the chosen font came from: "supplied" (a font the caller gave, `Bank.with_fonts`) or
    # "default" (the bank's own)
    layer: str = "default"

    @property
    def share(self) -> float:
        return self.hits / self.total if self.total else 0.0


# --- fonts the caller supplies, and the fonts that ship with Dabir ---------------------------


def default_fonts_dir() -> Path:
    """The folder of fonts that ship with Dabir: `dabir/fonts/` in the package, one folder per
    source, every file listed in its `fonts.csv`."""
    from importlib.resources import files

    return Path(str(files("dabir").joinpath("fonts")))


def _folder_tables(
    folder: Path, cache: Path, source: str | None, known: dict[str, str] | None = None
) -> tuple[pl.DataFrame, pl.DataFrame, dict[str, tuple[Path, int]]]:
    """The fonts and glyphs rows of every font file under `folder`, and each font's file. `source`
    names them all ("user"), or None to name each by the folder it sits in. A file whose hash is in
    `known` (hash -> font id) adds no rows, only its file."""
    known = dict(known or {})
    fonts_parts, glyph_parts = [], []
    files: dict[str, tuple[Path, int]] = {}
    for path in font_files(folder):
        data = path.read_bytes()
        sha = hashlib.sha256(data).hexdigest()
        rel = path.relative_to(folder).as_posix()
        if sha in known:
            files[known[sha]] = (path, 0)
            continue
        name = source or (rel.split("/", 1)[0] if "/" in rel else folder.name)
        prefix = "user" if source == "user" else folder.name
        try:
            fonts, glyphs = _described(data, sha, f"{prefix}/{rel}", cache, source=name)
        except Exception:
            continue  # not a readable font: left out, as `bank build` does
        for i, fid in enumerate(fonts["font_id"]):
            files[fid] = (path, i if data[:4] == b"ttcf" else 0)
        fonts_parts.append(fonts)
        glyph_parts.append(glyphs)
        known[sha] = fonts["font_id"][0]
    if not fonts_parts:
        return pl.DataFrame(schema=FONT_SCHEMA), pl.DataFrame(schema=GLYPH_SCHEMA), files
    return (
        pl.concat(fonts_parts, how="vertical_relaxed").sort("font_id"),
        pl.concat(glyph_parts, how="vertical_relaxed").sort("font_id", "gid"),
        files,
    )


def user_cache_dir() -> Path:
    """Where descriptions of supplied fonts are cached: `DABIR_CACHE`, else the system's cache
    folder (`%LOCALAPPDATA%` on Windows, `$XDG_CACHE_HOME` or `~/.cache` elsewhere), `dabir/fonts`."""
    import os

    if os.environ.get("DABIR_CACHE"):
        return Path(os.environ["DABIR_CACHE"])
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache"
    return Path(base) / "dabir" / "fonts"


def _described(
    data: bytes, sha: str, file: str, cache: Path, source: str = "user"
) -> tuple[pl.DataFrame, pl.DataFrame]:
    """The fonts and glyphs rows of one font file, from the cache or described now and cached.
    Cached rows keep the file name and source they were first described under; both are set here."""
    stem = f"{sha}.v{DESCRIBE_VERSION}"
    fonts_path, glyphs_path = cache / f"{stem}.fonts.parquet", cache / f"{stem}.glyphs.parquet"
    if fonts_path.is_file() and glyphs_path.is_file():
        fonts, glyphs = pl.read_parquet(fonts_path), pl.read_parquet(glyphs_path)
    else:
        fonts, glyphs = tables(read_font_bytes(data, file=file, source="user"))
        try:
            cache.mkdir(parents=True, exist_ok=True)
            fonts.write_parquet(fonts_path)
            glyphs.write_parquet(glyphs_path)
        except OSError:
            pass  # a read-only cache: describe again next time
    index = pl.col("file").str.extract(r"(#\d+)$").fill_null("")
    return fonts.with_columns(source=pl.lit(source), file=pl.lit(file) + index), glyphs


# --- reading the bank back -----------------------------------------------------------------


class Bank:
    """The bank, loaded for lookups. `Bank.default()` is the fonts that ship with Dabir
    (`dabir/fonts/`); `Bank(folder)` is a bank folder with tables or sources (`bank/` in the
    repository); `with_fonts` adds the fonts a caller supplies, which are tried first."""

    def __init__(
        self,
        bank_dir: Path,
        fonts: pl.DataFrame | None = None,
        glyphs: pl.DataFrame | None = None,
        files: dict[str, tuple[Path, int]] | None = None,
        supplied: Iterable[str] = (),
    ) -> None:
        self.dir = Path(bank_dir)
        if fonts is None and glyphs is None:
            ensure_tables(self.dir)  # a fresh checkout, or sources changed: build the tables first
        self.fonts = pl.read_parquet(self.dir / "fonts.parquet") if fonts is None else fonts
        self.glyphs = pl.read_parquet(self.dir / "glyphs.parquet") if glyphs is None else glyphs
        # font id -> (file on disk, index in it), for fonts whose file is a plain file (the default
        # fonts, supplied fonts): read from there rather than from a collection
        self.files: dict[str, tuple[Path, int]] = dict(files or {})
        self.supplied: frozenset[str] = frozenset(supplied)  # font ids the caller supplied
        self._keyed = self.glyphs.filter(
            pl.col("key").is_not_null() & ~pl.col("name").str.starts_with(".notdef")
        ).select("font_id", "gid", "name", "key", "advance")

    @classmethod
    def default(cls, cache_dir: Path | None = None) -> Bank:
        """The fonts that ship with Dabir (`default_fonts_dir()`, listed in its `fonts.csv`),
        described once and cached by file hash."""
        return cls.from_folder(default_fonts_dir(), cache_dir=cache_dir)

    @classmethod
    def from_folder(cls, folder: Path | str, cache_dir: Path | None = None) -> Bank:
        """A bank of every font file under `folder` (any depth); each font's `source` is the
        folder it sits in."""
        folder = Path(folder)
        if not folder.is_dir():
            raise FileNotFoundError(f"no fonts folder {folder}")
        fonts, glyphs, files = _folder_tables(folder, cache_dir or user_cache_dir(), source=None)
        return cls(folder, fonts, glyphs, files)

    def with_fonts(self, folder: Path | str, cache_dir: Path | None = None) -> Bank:
        """This bank plus every font file under `folder` (any depth): the fonts a PDF was set with.
        They are tried before the bank's own (`identify`), and their files serve the render check.

        Each file is described once and cached by its SHA-256 in `cache_dir` (default:
        `user_cache_dir()`). A file the bank holds already (same bytes) adds no rows; that font
        counts as supplied. Supplied fonts have `source` "user" and `file` "user/<path>"."""
        folder = Path(folder)
        if not folder.is_dir():
            raise FileNotFoundError(f"no fonts folder {folder}")
        known = dict(zip(self.fonts["sha256"], self.fonts["font_id"], strict=True))
        fonts, glyphs, files = _folder_tables(
            folder, cache_dir or user_cache_dir(), source="user", known=known
        )
        supplied = set(self.supplied) | set(files)
        return Bank(
            self.dir,
            pl.concat([self.fonts, fonts], how="vertical_relaxed") if fonts.height else self.fonts,
            pl.concat([self.glyphs, glyphs], how="vertical_relaxed") if glyphs.height else self.glyphs,
            {**self.files, **files},
            supplied,
        )

    def layer(self, fid: str) -> str:
        """ "supplied" for a font the caller gave (`with_fonts`; a bank font whose file was given
        counts too), "default" for the bank's own."""
        return "supplied" if fid in self.supplied else "default"

    def identify(
        self,
        pairs: Iterable[tuple[str | None, int]],
        pdf_name: str = "",
        close_share: float = 0.9,
        prefer_share: float = 0.95,
    ) -> Identification | None:
        """The bank font that drew these (key, advance) pairs, or None when no glyph matches.

        Supplied fonts come first: when one of them matches at least `prefer_share` of the glyphs,
        the font is chosen among the supplied fonts only, whatever the default bank holds. Otherwise
        every font competes on its score, a supplied font winning a tie; with no fonts supplied, the
        default bank alone decides.

        Every font tied at the top score (in the layer chosen from) is kept in `group`: for this
        subset they draw the same shapes. The one reported as `font_id` is the group member whose
        family + style is most like the PDF's font name (`/BaseFont`); without a usable name, the
        first by family and version.
        """
        ranked = self.rank_fonts(pairs)
        if not ranked:
            return None
        supplied = [x for x in ranked if self.layer(x[0]) == "supplied"]
        pool = supplied if supplied and supplied[0][1] >= prefer_share * supplied[0][2] else ranked
        top = pool[0][1]
        group = [f for f, n, _ in pool if n == top]
        info = {
            r["font_id"]: r for r in self.fonts.filter(pl.col("font_id").is_in(group)).iter_rows(named=True)
        }

        def score(fid: str) -> tuple[bool, float, bool, str, str]:
            r = info[fid]
            sim = name_similarity(pdf_name, r["family"], r["style"]) if pdf_name else 0.0
            return (
                self.layer(fid) != "supplied",
                -sim,
                not r["version"],
                f"{r['family']} {r['style']}".lower(),
                fid,
            )

        chosen = min(group, key=score)
        total = ranked[0][2]
        # runners-up from both layers, supplied ones first: a glyph the chosen font lacks is looked
        # for in these, in this order
        close = tuple(
            f
            for f, n, _ in sorted(ranked, key=lambda x: (self.layer(x[0]) != "supplied", -x[1], x[0]))
            if f != chosen and n >= close_share * total
        )
        return Identification(
            font_id=chosen,
            group=tuple(sorted(group)),
            hits=top,
            total=total,
            name_score=-score(chosen)[1],
            close=close,
            layer=self.layer(chosen),
        )

    def font(self, fid: str) -> dict[str, Any]:
        """The bank font's row of `fonts.parquet`, as a dict. Raises KeyError for an unknown id."""
        rows = self.fonts.filter(pl.col("font_id") == fid).to_dicts()
        if not rows:
            raise KeyError(fid)
        return rows[0]

    def font_file(self, fid: str) -> tuple[bytes, int]:
        """The bank font's file (from its collection, or its folder under bank/fonts/) and the
        font's index in it (non-zero only inside a .ttc). Raises FileNotFoundError when the
        source is not on this machine (font files are private and not in git)."""
        from .collection import font_bytes

        if fid in self.files:
            path, index = self.files[fid]
            return path.read_bytes(), index
        r = self.font(fid)
        if not hasattr(self, "_sources"):
            self._sources = {s.name: s for s in find_sources(self.dir / "fonts")}
        src = self._sources.get(r["source"])
        if src is None:
            raise FileNotFoundError(f"source {r['source']!r} of font {fid} is not under {self.dir / 'fonts'}")
        file, _, index = r["file"].partition("#")
        if src.kind == "collection":
            return font_bytes(src.path, r["sha256"]), int(index or 0)
        return (src.path / file.split("/", 1)[1]).read_bytes(), int(index or 0)

    def glyph_keys(self, fid: str) -> dict[int, str | None]:
        """gid -> outline key, for one bank font."""
        if not hasattr(self, "_keys"):
            self._keys: dict[str, dict[int, str | None]] = {}
        if fid not in self._keys:
            g = self.glyphs.filter(pl.col("font_id") == fid)
            self._keys[fid] = dict(zip(g["gid"], g["key"], strict=True))
        return self._keys[fid]

    def lookup(self, key: str) -> pl.DataFrame:
        """Every bank glyph with this outline key."""
        return self._keyed.filter(pl.col("key") == key)

    def rank_fonts(self, glyphs: Iterable[tuple[str | None, int]]) -> list[tuple[str, int, int]]:
        """For (key, advance) pairs drawn by one embedded font: (bank font id, glyphs matched by
        outline and advance, glyphs given), best first."""
        pairs = [(k, a) for k, a in glyphs if k]
        if not pairs:
            return []
        drawn = pl.DataFrame(
            {"i": range(len(pairs)), "key": [k for k, _ in pairs], "drawn_advance": [a for _, a in pairs]},
            schema={"i": pl.Int64, "key": pl.String, "drawn_advance": pl.Int32},
        )
        hits = (
            drawn.join(self._keyed, on="key")
            .filter((pl.col("advance") - pl.col("drawn_advance")).abs() <= 1)
            .group_by("font_id")
            .agg(pl.col("i").n_unique().alias("hits"))
            .sort(["hits", "font_id"], descending=[True, False])
        )
        return [(f, n, len(pairs)) for f, n in hits.iter_rows()]

    def find(self, query: str) -> pl.DataFrame:
        """Fonts whose id starts with the query, or whose family, family + style, or file contains it."""
        q = query.lower()
        full = (pl.col("family") + " " + pl.col("style")).str.to_lowercase()
        return self.fonts.filter(
            pl.col("font_id").str.starts_with(q)
            | full.str.contains(q, literal=True)
            | pl.col("file").str.to_lowercase().str.contains(q, literal=True)
        ).sort("family", "style", "created")

    def glyph_table(self, fid: str) -> pl.DataFrame:
        """The bank font's rows of `glyphs.parquet`, by glyph id."""
        return self.glyphs.filter(pl.col("font_id") == fid).sort("gid")


def format_glyphs(glyphs: pl.DataFrame) -> str:
    """A font's glyphs as aligned text, one line per glyph."""
    lines = [f"{'gid':>5}  {'name':<20} {'key':<16} {'adv':>5}  {'cmap':<28} chars / forms / via"]
    for r in glyphs.iter_rows(named=True):
        cmap = " ".join(f"U+{c:04X}" for c in r["cmap"]) + (
            " sym " + " ".join(f"{c:04X}" for c in r["symbol"]) if r["symbol"] else ""
        )
        orig = r["origins"] or []
        chars = " ".join(sorted({readable(o["chars"]) for o in orig}))
        forms = " ".join(sorted({o["form"] for o in orig if o["form"]}))
        via = " ".join(sorted({o["via"] for o in orig}))
        lines.append(
            f"{r['gid']:>5}  {r['name'][:20]:<20} {r['key'] or '-':<16} {r['advance']:>5}  {cmap[:28]:<28} "
            f"{chars} / {forms or '-'} / {via or '-'}"
        )
    return "\n".join(lines)
