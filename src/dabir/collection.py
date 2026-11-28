"""Font collections: a source's font files, byte for byte, in one Parquet file.

One row per font file:

| column | meaning |
|---|---|
| `sha256` | the file's SHA-256: its identity, and the key `fonts.parquet` joins on |
| `path` | where the file sat in the source (forward slashes), so it can be exported as it was |
| `size` | bytes |
| `data` | the file, exactly as found (never re-saved: hashes stay meaningful) |
| `format` | `ttf`, `otf` or `ttc`, from the file's header |
| `family`, `style`, `version`, `created`, `glyphs`, `outlines` | for browsing (a .ttc's first font) |

Rows are sorted by `sha256` and written in small row groups with statistics, so one font can be read
without loading the rest. The collection's own facts (source name, where it came from, how it was
extracted, when and by which Dabir version it was packed) are in the Parquet file's key-value
metadata under `dabir.collection`, as JSON.

A collection is written once and never edited: a new or corrected source is a new file. Collections
hold commercial fonts and stay private (`bank/fonts/` is not in git).
"""

from __future__ import annotations

import datetime
import hashlib
import io
import json
import logging
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import polars as pl
from fontTools.ttLib import TTCollection, TTFont

from . import __version__

logging.getLogger("fontTools").setLevel(logging.CRITICAL)

FONT_SUFFIXES = (".ttf", ".otf", ".ttc")
METADATA_KEY = "dabir.collection"
ROW_GROUP = 4  # fonts per row group: reading one font touches a few hundred KB at most
COLLECTION_SCHEMA = {
    "sha256": pl.String,  # the file's SHA-256: its identity, and the key fonts.parquet joins on
    "path": pl.String,  # where the file sat in the source (forward slashes)
    "size": pl.Int64,  # bytes
    "data": pl.Binary,  # the file, exactly as found
    "format": pl.String,  # ttf, otf or ttc, from the file's header
    "family": pl.String,  # this and the rest: for browsing (a .ttc's first font)
    "style": pl.String,
    "version": pl.String,
    "created": pl.Date,
    "glyphs": pl.Int32,
    "outlines": pl.String,
}


def font_format(data: bytes) -> str | None:
    """ttf, otf or ttc from the file's first bytes, or None for anything else."""
    head = data[:4]
    if head in (b"\x00\x01\x00\x00", b"true"):
        return "ttf"
    if head == b"OTTO":
        return "otf"
    if head == b"ttcf":
        return "ttc"
    return None


def _name(tt: TTFont, i: int) -> str:
    if "name" not in tt:
        return ""
    for plat, enc in ((3, 1), (3, 0), (1, 0)):
        rec = tt["name"].getName(i, plat, enc)
        if rec is not None:
            try:
                return rec.toUnicode().strip()
            except Exception:
                continue
    return ""


def describe_file(data: bytes, fmt: str) -> dict[str, Any]:
    """Browsing columns for one font file (the first font of a collection). Raises if unreadable."""
    tt = TTCollection(io.BytesIO(data)).fonts[0] if fmt == "ttc" else TTFont(io.BytesIO(data))
    try:
        created = (datetime.datetime(1904, 1, 1) + datetime.timedelta(seconds=int(tt["head"].created))).date()
    except (OverflowError, ValueError):
        created = None
    return {
        "family": _name(tt, 1),
        "style": _name(tt, 2),
        "version": _name(tt, 5),
        "created": created,
        "glyphs": len(tt.getGlyphOrder()),
        "outlines": "glyf" if "glyf" in tt else "CFF" if ("CFF " in tt or "CFF2" in tt) else "",
    }


@dataclass
class PackReport:
    path: Path
    files: int = 0  # font files packed
    duplicates: list[str] = field(default_factory=list)  # same bytes as a file already packed
    errors: list[tuple[str, str]] = field(default_factory=list)  # not readable fonts, left out


def pack(folder: Path, out: Path, source: str, **provenance: Any) -> PackReport:
    """Pack every font file under `folder` (any depth, any letter case) into a collection file.

    `provenance` (page, download, archive, archive_sha256, extracted_with, notes, ...) is stored in
    the file's metadata with the source name, the pack date and the Dabir version."""
    report = PackReport(path=out)
    rows: dict[str, dict[str, Any]] = {}
    files = sorted(p for p in folder.rglob("*") if p.is_file() and p.suffix.lower() in FONT_SUFFIXES)
    for p in files:
        rel = p.relative_to(folder).as_posix()
        data = p.read_bytes()
        sha = hashlib.sha256(data).hexdigest()
        if sha in rows:
            report.duplicates.append(rel)
            continue
        fmt = font_format(data)
        if fmt is None:
            report.errors.append((rel, "not a TrueType, OpenType or collection file"))
            continue
        try:
            info = describe_file(data, fmt)
        except Exception as e:
            report.errors.append((rel, f"{type(e).__name__}: {e}"[:200]))
            continue
        rows[sha] = {"sha256": sha, "path": rel, "size": len(data), "data": data, "format": fmt, **info}
    report.files = len(rows)
    meta = {
        "source": source,
        **{k: v for k, v in provenance.items() if v not in (None, "")},
        "files": len(rows),
        "packed": datetime.date.today().isoformat(),
        "dabir": __version__,
    }
    table = pl.DataFrame([rows[k] for k in sorted(rows)], schema=COLLECTION_SCHEMA, orient="row")
    out.parent.mkdir(parents=True, exist_ok=True)
    table.write_parquet(
        out,
        compression="zstd",
        compression_level=19,
        row_group_size=ROW_GROUP,
        statistics=True,
        metadata={METADATA_KEY: json.dumps(meta, ensure_ascii=False, sort_keys=True)},
    )
    return report


def collection_info(path: Path) -> dict[str, Any]:
    """The collection's own facts (its `dabir.collection` metadata)."""
    raw = pl.read_parquet_metadata(path).get(METADATA_KEY)
    return json.loads(raw) if raw else {}


def read_collection(path: Path, *, with_data: bool = True) -> pl.DataFrame:
    """The collection's rows (without the file bytes when `with_data` is false)."""
    if with_data:
        return pl.read_parquet(path)
    return pl.read_parquet(path, columns=[c for c in COLLECTION_SCHEMA if c != "data"])


def font_bytes(path: Path, sha256: str) -> bytes:
    """One font file's bytes, read without loading the whole collection."""
    found = pl.scan_parquet(path).filter(pl.col("sha256") == sha256).select("data").collect()
    if found.height == 0:
        raise KeyError(sha256)
    return found["data"][0]


def iter_files(path: Path) -> Iterator[tuple[str, str, bytes]]:
    """(sha256, path, bytes) of every file in a collection."""
    yield from read_collection(path).select("sha256", "path", "data").iter_rows()


def export(path: Path, out_dir: Path) -> int:
    """Write a collection's files back to `out_dir`, at their original paths. Returns the count."""
    n = 0
    for _, rel, data in iter_files(path):
        target = out_dir / rel
        if not target.resolve().is_relative_to(out_dir.resolve()):
            raise ValueError(f"unsafe path in collection: {rel!r}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        n += 1
    return n
