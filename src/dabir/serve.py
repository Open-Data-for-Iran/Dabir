"""``dabir serve``: a local viewer for what Dabir reads out of a PDF.

Six pages, all static HTML under ``static/`` that read JSON from this module:

- ``/``: upload a PDF; the documents uploaded since the server started; what the bank holds;
- ``/bank?font=ID``: the font bank: its sources, every font, and each font's glyphs with the
  characters they stand for (drawn when the font files are on this machine);
- ``/manual?page=PATH``: the documentation (``docs/``), when Dabir runs from its repository;
- ``/doc?doc=ID``: the document at a glance: its fonts and their verdicts, how its characters were
  decided, its text, and one row per page;
- ``/pages?doc=ID&page=N``: a page with a box over every glyph, word or line Dabir found; click one
  for its record (the page itself is drawn by pdf.js in the browser);
- ``/fonts?doc=ID&font=OBJ``: every font of the document, which bank font it is, and each glyph it
  draws, shown from the embedded program, with the character Dabir reads for it.

API:

- ``POST /api/docs`` (body: the PDF bytes, header ``X-Filename``) -> ``{id, name, pages}``
- ``GET  /api/docs`` -> the uploaded documents
- ``GET  /api/samples`` -> the sample documents that ship with Dabir
- ``POST /api/samples/{file}`` -> open a sample as if uploaded -> ``{id, name, pages}``
- ``GET  /api/docs/{id}`` -> ``{id, name, pages}``
- ``GET  /api/docs/{id}/pdf`` -> the PDF, for pdf.js
- ``GET  /api/docs/{id}/pages/{n}`` -> the page's glyphs, fonts, drawn rules and table cells, ``n``
  from 0; with a bank, also each glyph's character and the page's lines, words and blocks
- ``GET  /api/docs/{id}/overview`` -> the document at a glance: counts of fonts by status and
  verdict, of characters by status, of lines, words and blocks, and one row per page
- ``GET  /api/docs/{id}/fonts`` -> every font of the document, identified in the bank
- ``GET  /api/docs/{id}/fonts/{font}`` -> the glyphs one font draws, with outlines and characters
- ``GET  /api/bank/keys/{key}`` -> bank glyphs with this outline key
- ``GET  /api/mapping`` -> the glyphs mapped by hand: where they are saved, and every entry
- ``POST /api/mapping`` (body: ``{key, char, note, font, glyph}``) -> map a glyph shape to a
  character (an empty ``char`` removes it); saved at once, and every document's characters redone
- ``GET  /api/mapping.csv`` -> the mapping as a CSV file, for ``--map``
- ``GET  /api/bank`` -> what the bank holds: counts, and its sources
- ``GET  /api/bank/fonts`` -> every bank font
- ``GET  /api/bank/fonts/{id}`` -> one bank font and its glyphs, with outlines when its file is here
- ``GET  /api/manual/{path}`` -> a documentation page's Markdown (``docs/index.md`` without a path)
  and the documentation's sections

The font views read the whole document once (in a worker thread) and keep the result. Uploads live
in a temporary folder for the life of the server. Needs the ``viz`` extra (``uv sync --extra viz``).
"""

from __future__ import annotations

import csv
import io
import math
import re
import tempfile
import threading
import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field
from importlib.resources import files
from pathlib import Path
from typing import Any

import playa
import polars as pl

from .bank import Bank, is_placeholder
from .mapping import Mapping
from .pdf import Document, read_pdf

MAX_UPLOAD = 200 * 1024 * 1024  # largest PDF the viewer accepts, in bytes
STATIC = Path(str(files("dabir").joinpath("static")))
SAMPLES = Path(str(files("dabir").joinpath("samples")))  # sample PDFs, listed in samples.csv
PAGES = {
    "/": "index.html",
    "/doc": "doc.html",
    "/pages": "page.html",
    "/fonts": "fonts.html",
    "/bank": "bank.html",
    "/manual": "manual.html",
}


@dataclass
class Upload:
    id: str
    name: str
    path: Path
    pages: int
    boxes: list[dict[str, Any]]  # per page: media box and rotation
    cache: dict[int, dict[str, Any]] = field(default_factory=dict)  # page JSON by page index
    whole: dict[str, Any] | None = None  # the whole-document reading, for the font views
    lock: threading.Lock = field(default_factory=threading.Lock)

    def summary(self) -> dict[str, Any]:
        return {"id": self.id, "name": self.name, "pages": self.pages}


def _clean(v: Any) -> Any:
    """JSON-safe values: NaN and infinities become null."""
    if isinstance(v, float) and not math.isfinite(v):
        return None
    if isinstance(v, list):
        return [_clean(x) for x in v]
    if isinstance(v, dict):
        return {k: _clean(x) for k, x in v.items()}
    return v


def _rows(df: pl.DataFrame) -> list[dict[str, Any]]:
    return [{k: _clean(v) for k, v in r.items()} for r in df.iter_rows(named=True)]


def _page_boxes(path: Path) -> list[dict[str, Any]]:
    out = []
    with playa.open(path, space="page") as pdf:
        for page in pdf.pages:
            out.append({"mediabox": [float(v) for v in page.mediabox], "rotate": int(page.rotate or 0)})
    return out


# --- one page --------------------------------------------------------------------------------


def page_json(up: Upload, n: int, bank: Bank | None = None, mapping: Mapping | None = None) -> dict[str, Any]:
    """The page's glyph records and the fonts they use; with a bank, also the character of each
    glyph and the page's lines, words and blocks (null without one: they need the characters)."""
    if n in up.cache:
        return up.cache[n]
    from .cells import page_cells

    doc = read_pdf(up.path, pages=[n])
    glyphs, text, segments = doc.glyphs, None, None
    if bank is not None:
        from .blocks import page_blocks
        from .chars import glyph_chars
        from .identify import identify_fonts
        from .text import page_lines

        fonts = identify_fonts(doc, bank)
        glyphs = glyph_chars(doc, bank, fonts, mapping=mapping)
        lines = page_lines(doc, bank, fonts, glyphs)
        blocks = page_blocks(lines, doc.rules)
        segments = blocks.segments
    cells = page_cells(doc.rules, segments)
    if segments is not None:
        segments = segments.join(cells.segments, on=["page", "line", "segment"], how="left")
        text = {
            "lines": _rows(lines.lines.sort("line")),
            "segments": _rows(segments.sort("line", "segment")),
            "words": _rows(lines.words.sort("line", "word")),
            "blocks": _rows(blocks.blocks.sort("block")),
        }
    out = {
        "page": n,
        **up.boxes[n],
        "ctm": doc.page_info["ctm"][0].to_list(),  # PDF user space -> the page space of every box here
        "fonts": _rows(doc.fonts),
        "glyphs": _rows(glyphs.drop("_has_map", strict=False).sort("seq")),
        "rules": _rows(doc.rules.drop("page")),
        "cells": _rows(cells.cells.drop("page")),
        "text": text,
    }
    up.cache[n] = out
    return out


# --- the whole document ----------------------------------------------------------------------


def _glyph_paths(data: bytes, kind: str, gids: set[int]) -> dict[int, str]:
    """SVG path data for these glyph ids of a font program, in font units, y up."""
    from fontTools.cffLib import CFFFontSet
    from fontTools.ttLib import TTFont

    if kind in ("TrueType", "OpenType"):
        tt = TTFont(io.BytesIO(data))
        order, glyphset = tt.getGlyphOrder(), tt.getGlyphSet()
    elif kind == "CFF":
        cff = CFFFontSet()
        cff.decompile(io.BytesIO(data), None)
        top = cff[cff.fontNames[0]]
        order, glyphset = list(top.charset), top.CharStrings
    else:
        return {}
    return _outline_paths(order, glyphset, gids)


def _outline_paths(order: list[str], glyphset: Any, gids: Iterable[int]) -> dict[int, str]:
    """SVG path data for these glyph ids of a glyph set, in font units, y up."""
    from fontTools.pens.svgPathPen import SVGPathPen

    out = {}
    for gid in gids:
        if not 0 <= gid < len(order):
            continue
        try:
            pen = SVGPathPen(glyphset)
            glyphset[order[gid]].draw(pen)
            out[gid] = pen.getCommands()
        except Exception:
            continue
    return out


def _read_whole(up: Upload, bank: Bank | None, mapping: Mapping | None = None) -> dict[str, Any]:
    """Read every page once; identify the fonts and the characters when there is a bank."""
    with up.lock:
        if up.whole is not None:
            return up.whole
        doc: Document = read_pdf(up.path)
        glyphs = doc.glyphs
        ident = report = entries = None
        if bank is not None:
            from .chars import glyph_chars
            from .identify import identify_fonts
            from .triage import font_report, map_entries

            ident = identify_fonts(doc, bank)
            report = font_report(doc, bank, ident)
            entries = map_entries(doc, bank, ident)
            glyphs = glyph_chars(doc, bank, ident, mapping=mapping, report=report)
        up.whole = {
            "doc": doc,
            "glyphs": glyphs,
            "ident": ident,
            "report": report,
            "entries": entries,
            "paths_by_sha": {},
        }
        return up.whole


def refresh_chars(up: Upload, bank: Bank | None, mapping: Mapping | None) -> None:
    """Recompute the characters of a document after the mapping changed: the glyph records, fonts
    and triage stay; characters, lines and blocks are redone on next use."""
    up.cache.clear()
    with up.lock:
        whole = up.whole
        if whole is None or bank is None:
            return
        from .chars import glyph_chars

        whole["glyphs"] = glyph_chars(
            whole["doc"], bank, whole["ident"], mapping=mapping, report=whole["report"]
        )
        whole.pop("lines", None)
        whole.pop("blocks", None)


def mapping_json(mapping: Mapping) -> dict[str, Any]:
    """The mapping: where it is saved, and its entries."""
    return {
        "path": str(mapping.path) if mapping.path else None,
        "count": len(mapping),
        "entries": mapping.rows(),
    }


def fonts_json(up: Upload, bank: Bank | None, mapping: Mapping | None = None) -> dict[str, Any]:
    whole = _read_whole(up, bank, mapping)
    doc, glyphs, ident = whole["doc"], whole["glyphs"], whole["ident"]
    use = glyphs.group_by("font").agg(
        pl.len().alias("uses"),
        pl.col("gid").n_unique().alias("distinct"),
        pl.col("page").unique().sort().alias("pages"),
    )
    fonts = doc.fonts.join(use, on="font", how="left")
    if ident is not None:
        fonts = fonts.join(ident.drop("base_font", "program"), on="font", how="left")
        problems = glyphs.group_by("font").agg(
            (pl.col("tounicode_check") == "wrong").sum().alias("tounicode_wrong"),
            pl.col("char_status").is_in(["unverified"]).sum().alias("unverified"),
        )
        fonts = fonts.join(problems, on="font", how="left")
        verdicts = whole["report"].select(
            "font",
            "verdict",
            pl.col("entries").alias("map_entries"),
            pl.col("checked").alias("map_checked"),
            pl.col("wrong").alias("map_wrong"),
        )
        fonts = fonts.join(verdicts, on="font", how="left")
    return {
        **up.summary(),
        "bank": bank is not None,
        "repaired": doc.repaired,
        "warnings": doc.warnings[:20],
        "fonts": _rows(fonts.sort("uses", descending=True, nulls_last=True)),
    }


def _counts(df: pl.DataFrame, col: str) -> dict[str, int]:
    """How many rows have each value of `col` (nulls left out), most first."""
    if col not in df.columns:
        return {}
    return dict(df.drop_nulls(col).group_by(col).len().sort("len", descending=True).iter_rows())


def overview_json(up: Upload, bank: Bank | None, mapping: Mapping | None = None) -> dict[str, Any]:
    """The whole document at a glance: the file, its fonts and their verdicts, how its characters
    were decided, its text (lines, words, blocks), and one row per page."""
    whole = _read_whole(up, bank, mapping)
    doc, glyphs, ident, report = whole["doc"], whole["glyphs"], whole["ident"], whole["report"]
    with up.lock:
        if bank is not None and "lines" not in whole:
            from .blocks import page_blocks
            from .text import page_lines

            whole["lines"] = page_lines(doc, bank, ident, glyphs)
            whole["blocks"] = page_blocks(whole["lines"], doc.rules)
    lines, blocks = whole.get("lines"), whole.get("blocks")
    shown = glyphs.filter(pl.col("visible") & pl.col("duplicate_of").is_null())

    per_page = doc.page_info.select("page", "width", "height", "rotate").join(
        glyphs.group_by("page").agg(
            pl.len().alias("glyphs"),
            (pl.col("visible") & pl.col("duplicate_of").is_null()).sum().alias("shown"),
            pl.col("font").n_unique().alias("fonts"),
            *(
                [
                    (pl.col("visible") & pl.col("char_status").is_in(["proposed", "unverified"]))
                    .sum()
                    .alias("unsure"),
                    (pl.col("visible") & (pl.col("char_status") == "unverified")).sum().alias("unverified"),
                    (pl.col("tounicode_check") == "wrong").sum().alias("tounicode_wrong"),
                ]
                if "char_status" in glyphs.columns
                else []
            ),
        ),
        on="page",
        how="left",
    )
    text: dict[str, Any] | None = None
    if lines is not None and blocks is not None:
        per_page = (
            per_page.join(lines.lines.group_by("page").len("lines"), on="page", how="left")
            .join(lines.words.group_by("page").len("words"), on="page", how="left")
            .join(blocks.blocks.group_by("page").len("blocks"), on="page", how="left")
        )
        text = {
            "lines": lines.lines.height,
            "words": lines.words.height,
            "blocks": blocks.blocks.height,
            "zwnj": int(lines.words["zwnj"].sum() or 0),
            "rtl_lines": int((lines.lines["direction"] == "rtl").sum()),
            "first_lines": lines.page_text(int(per_page["page"].min())).splitlines()[:8]
            if per_page.height
            else [],
        }

    fonts: dict[str, Any] = {"total": doc.fonts.height, "kinds": _counts(doc.fonts, "program")}
    if ident is not None and report is not None:
        uses = dict(glyphs.group_by("font").len().iter_rows())
        fonts |= {
            "status": _counts(ident, "status"),
            "verdict": _counts(report, "verdict"),
            # the fonts to look at first: broken or suspect maps, and unidentified fonts that draw much
            "attention": _rows(
                report.join(ident.select("font", "share"), on="font", how="left")
                .with_columns(pl.col("font").replace_strict(uses, default=0).alias("uses"))
                .filter(pl.col("verdict").is_in(["broken", "suspect"]) | (pl.col("status") == "unidentified"))
                .select(
                    "font", "base_font", "status", "verdict", "wrong", "checked", "uses", "family", "style"
                )
                .sort("uses", descending=True)
                .head(12)
            ),
        }
    return {
        **up.summary(),
        "bank": bank is not None,
        "repaired": doc.repaired,
        "warnings": doc.warnings[:20],
        "size": up.path.stat().st_size,
        "glyphs": {
            "total": glyphs.height,
            "shown": shown.height,
            "hidden": int((~glyphs["visible"]).sum()),
            "duplicates": int(glyphs["duplicate_of"].is_not_null().sum()),
            "outline": _counts(glyphs, "outline"),
        },
        "chars": _counts(shown, "char_status"),
        "tounicode": _counts(shown.filter(pl.col("tounicode_check") != ""), "tounicode_check")
        if "tounicode_check" in shown.columns
        else {},
        "fonts": fonts,
        "text": text,
        "rules": doc.rules.height,
        "pages": _rows(per_page.sort("page")),
    }


def font_json(
    up: Upload, bank: Bank | None, font: int, mapping: Mapping | None = None
) -> dict[str, Any] | None:
    """The distinct glyphs one font draws: how often, where, and what Dabir reads for each; with a
    bank, also the font's triage report, what its ToUnicode map says for each glyph and how that
    compares with the bank (`map`), and the inked glyphs the map covers that are never drawn."""
    whole = _read_whole(up, bank, mapping)
    doc, glyphs = whole["doc"], whole["glyphs"]
    info = doc.fonts.filter(pl.col("font") == font)
    if info.height == 0:
        return None
    g = glyphs.filter(pl.col("font") == font).sort("page", "seq")
    extra = [c for c in ("char", "char_status", "rule", "form", "tounicode_check") if c in g.columns]
    lists = [c for c in ("candidates", "bank_gids") if c in g.columns]
    per = (
        g.group_by("gid", maintain_order=True)
        .agg(
            pl.len().alias("uses"),
            pl.col("code").unique().sort().alias("codes"),
            pl.col("key").first(),
            pl.col("outline").first(),
            pl.col("advance").first(),
            pl.col("tounicode").unique().sort().alias("tounicode"),
            pl.col("actual_text").drop_nulls().unique().alias("actual_text"),
            pl.col("page").unique().sort().alias("pages"),
            pl.struct("page", "seq").head(12).alias("where"),
            *(pl.col(c).first() for c in extra + lists),
        )
        .sort("gid", nulls_last=True)
    )
    row = info.row(0, named=True)
    sha = row["program_sha256"]
    prog = doc.programs.get(sha) if sha else None
    ident = report = None
    if whole["ident"] is not None:
        rows = whole["ident"].filter(pl.col("font") == font)
        ident = _rows(rows)[0] if rows.height else None
    out_glyphs = _rows(per)
    if whole["report"] is not None:
        rows = whole["report"].filter(pl.col("font") == font)
        report = _rows(rows)[0] if rows.height else None
        out_glyphs = _with_map(out_glyphs, whole["entries"].filter(pl.col("font") == font))
    paths: dict[int, str | None] = {}
    if prog is not None and not prog.error:
        paths = whole["paths_by_sha"].setdefault(sha, {})
        missing = {g["gid"] for g in out_glyphs if g["gid"] is not None} - set(paths)
        if missing:
            found = _glyph_paths(prog.data, prog.kind, missing)
            paths.update({gid: found.get(gid) for gid in missing})
    for r in out_glyphs:
        said = mapping.get(r.get("key")) if mapping is not None else None
        r["manual"] = {"char": said[0], "note": said[1]} if said else None
        r["path"] = paths.get(r["gid"]) if r["gid"] is not None else None
        if prog is not None and r["gid"] is not None and 0 <= r["gid"] < len(prog.names):
            r["name"] = prog.names[r["gid"]]
            b = prog.bounds[r["gid"]]
            r["bounds"] = list(b) if b else None
    return {
        **up.summary(),
        "font": _clean(dict(row)),
        "ident": ident,
        "report": report,
        "units_per_em": prog.units_per_em if prog else 1000,
        "glyphs": out_glyphs,
    }


def _with_map(glyphs: list[dict[str, Any]], entries: pl.DataFrame) -> list[dict[str, Any]]:
    """The drawn glyphs, each with what the font's ToUnicode map says for it (`map`: each code's
    text and check), then the inked glyphs the map covers that are never drawn (`uses` 0)."""
    by_gid: dict[int, list[dict[str, Any]]] = {}
    for e in _rows(entries.filter(pl.col("gid").is_not_null()).sort("code")):
        by_gid.setdefault(e["gid"], []).append(e)

    def said(es: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [{"code": e["code"], "text": e["tounicode"], "check": e["check"]} for e in es]

    drawn = set()
    for g in glyphs:
        drawn.add(g["gid"])
        g["map"] = said(by_gid.get(g["gid"], []))
    for gid, es in sorted(by_gid.items()):
        if gid in drawn or all(e["check"] in ("blank", "no glyph") for e in es):
            continue
        glyphs.append(
            {
                "gid": gid,
                "key": es[0]["key"],
                "uses": 0,
                "codes": [e["code"] for e in es],
                "tounicode": sorted({e["tounicode"] for e in es}),
                "candidates": es[0]["candidates"],
                "pages": [],
                "where": [],
                "map": said(es),
            }
        )
    return glyphs


# --- the bank --------------------------------------------------------------------------------


def bank_key_json(bank: Bank | None, key: str) -> list[dict[str, Any]]:
    if bank is None:
        return []
    hits = bank.lookup(key).join(bank.fonts.select("font_id", "family", "style"), on="font_id", how="left")
    hits = hits.join(bank.glyphs.select("font_id", "gid", "origins"), on=["font_id", "gid"], how="left")
    rows = []
    for r in hits.sort("family", "style").head(200).iter_rows(named=True):
        if is_placeholder(r["name"]):
            continue
        rows.append(
            {
                "font_id": r["font_id"],
                "family": r["family"],
                "style": r["style"],
                "gid": r["gid"],
                "name": r["name"],
                "advance": r["advance"],
                "origins": r["origins"] or [],
            }
        )
    return rows


def bank_json(bank: Bank | None) -> dict[str, Any]:
    """What the bank holds: counts, and each source with where it came from (`sources.csv`)."""
    if bank is None:
        return {"bank": False}
    from .bank import find_sources, read_sources

    built = dict(bank.fonts.group_by("source").len().iter_rows())
    here = {s.name for s in find_sources(bank.dir / "fonts")}
    sources = [
        {
            **{k: r.get(k, "") for k in ("source", "in_bank", "page", "download", "retrieved", "notes")},
            "fonts": built.get(r.get("source"), 0),
            "files_here": r.get("source") in here,  # the font files are on this machine
        }
        for r in read_sources(bank.dir / "sources.csv")
    ]
    manifest = bank.dir / "fonts.csv"  # the fonts that ship with Dabir: one source per folder
    if manifest.is_file():
        with open(manifest, newline="", encoding="utf-8") as f:
            listed = list(csv.DictReader(f))
        for name in sorted({r["source"] for r in listed}):
            rows = [r for r in listed if r["source"] == name]
            sources.append(
                {
                    "source": name,
                    "in_bank": "ships with Dabir",
                    "page": rows[0].get("page", ""),
                    "download": "",
                    "retrieved": "",
                    "notes": f"{len(rows)} font files in dabir/fonts/{name}/, "
                    f"licence {rows[0].get('licence', '?')}.",
                    "fonts": built.get(name, 0),
                    "files_here": True,
                }
            )
    if bank.supplied:
        sources.append(
            {
                "source": "user",
                "in_bank": "supplied",
                "page": "",
                "download": "",
                "retrieved": "",
                "notes": "Fonts supplied with --fonts, tried before the bank's own: "
                f"{len(bank.supplied)} in all, {built.get('user', 0)} of them new to the bank.",
                "fonts": built.get("user", 0),
                "files_here": True,
            }
        )
    return {
        "bank": True,
        "fonts": bank.fonts.height,
        "families": bank.fonts["family"].n_unique(),
        "glyphs": bank.glyphs.height,
        "keys": bank.glyphs["key"].n_unique(),
        "sources": sources,
    }


def bank_fonts_json(bank: Bank | None) -> list[dict[str, Any]]:
    """Every bank font, one row each, for the bank page's list."""
    if bank is None:
        return []
    cols = ["font_id", "family", "style", "version", "glyphs", "outlines", "created", "source", "file"]
    return _rows(
        bank.fonts.select(cols).with_columns(pl.col("created").cast(pl.String)).sort("family", "style")
    )


def bank_font_json(bank: Bank | None, fid: str, cache: dict[str, Any]) -> dict[str, Any] | None:
    """One bank font: its row of fonts.parquet, and every glyph with its characters; with the font
    file on this machine, each glyph's outline and box as well (`cache` keeps them per font)."""
    if bank is None:
        return None
    try:
        meta = bank.font(fid)
    except KeyError:
        return None
    glyphs = _rows(bank.glyph_table(fid))
    if fid not in cache:
        cache[fid] = _bank_outlines(bank, fid, len(glyphs))
    shapes = cache[fid]
    for g in glyphs:
        g["path"], g["bounds"] = shapes["paths"].get(g["gid"]), shapes["bounds"].get(g["gid"])
    meta = {k: (str(v) if k in ("created", "modified") and v is not None else v) for k, v in meta.items()}
    return {"font": _clean(meta), "file": shapes["file"], "glyphs": glyphs}


def _bank_outlines(bank: Bank, fid: str, n: int) -> dict[str, Any]:
    from fontTools.pens.boundsPen import BoundsPen
    from fontTools.ttLib import TTFont

    try:
        data, index = bank.font_file(fid)
    except (FileNotFoundError, KeyError):
        return {"file": False, "paths": {}, "bounds": {}}
    tt = TTFont(io.BytesIO(data), fontNumber=index)
    order, glyphset = tt.getGlyphOrder(), tt.getGlyphSet()
    bounds = {}
    for gid, name in enumerate(order[:n]):
        try:
            bp = BoundsPen(glyphset)
            glyphset[name].draw(bp)
            bounds[gid] = list(bp.bounds) if bp.bounds else None
        except Exception:
            bounds[gid] = None
    return {
        "file": True,
        "paths": _outline_paths(order, glyphset, range(min(n, len(order)))),
        "bounds": bounds,
    }


def samples_json() -> list[dict[str, Any]]:
    """The sample documents that ship with Dabir (`dabir/samples/samples.csv`)."""
    listing = SAMPLES / "samples.csv"
    if not listing.is_file():
        return []
    with open(listing, newline="", encoding="utf-8") as f:
        return [
            {**r, "pages": int(r["pages"]), "bytes": (SAMPLES / r["file"]).stat().st_size}
            for r in csv.DictReader(f)
            if (SAMPLES / r["file"]).is_file()
        ]


# --- the documentation -----------------------------------------------------------------------

# Markdown files outside docs/ that the documentation links to, shown in the viewer as well.
MANUAL_EXTRA = (
    "README.md",
    "CONTRIBUTING.md",
    "CHANGELOG.md",
    "corpus/README.md",
)
MANUAL_ASSETS = {".svg": "image/svg+xml", ".png": "image/png", ".ico": "image/x-icon"}


def manual_root() -> Path | None:
    """The repository holding docs/, when Dabir runs from a checkout (the docs are not packaged)."""
    root = Path(__file__).resolve().parents[2]
    return root if (root / "docs" / "index.md").is_file() else None


def manual_file(root: Path, path: str, suffixes: Iterable[str] = (".md",)) -> Path | None:
    """The file a documentation path names: under docs/, or one of MANUAL_EXTRA; else None."""
    path = path.replace("\\", "/").lstrip("/")
    if not path.lower().endswith(tuple(suffixes)):
        return None
    target = (root / path).resolve()
    docs = (root / "docs").resolve()
    inside = target.is_relative_to(docs) or path in MANUAL_EXTRA
    return target if inside and target.is_file() else None


def manual_nav(root: Path) -> list[dict[str, Any]]:
    """The documentation's sections and pages, read from the links in docs/index.md."""
    sections: list[dict[str, Any]] = [
        {"title": "Start", "pages": [{"title": "Overview", "path": "docs/index.md"}]}
    ]
    for line in (root / "docs" / "index.md").read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            sections.append({"title": line[3:].strip(), "pages": []})
        for title, href in re.findall(r"\[([^\]]+)\]\(([^)#]+\.md)\)", line):
            path = (Path("docs") / href).as_posix()
            norm = re.sub(r"[^/]+/\.\./", "", path)  # docs/../corpus/README.md -> corpus/README.md
            if manual_file(root, norm):
                sections[-1]["pages"].append({"title": title, "path": norm})
    return [s for s in sections if s["pages"]]


# --- the app ---------------------------------------------------------------------------------


def make_app(
    bank_dir: Path | None = None,
    docs_root: Path | bool | None = True,
    fonts_dir: Path | None = None,
    map_file: Path | None = None,
) -> Any:
    """The viewer's web app. `docs_root` is the folder holding docs/ (True: the repository Dabir
    runs from, if it does; None or False: no documentation pages). `fonts_dir` is a folder of font
    files to use with the bank (`Bank.with_fonts`). `map_file` is the CSV of glyphs mapped by hand
    that the Fonts page reads and writes (created on the first entry); without one, entries go to a
    file in the upload folder, and can be downloaded."""
    from starlette.applications import Starlette
    from starlette.concurrency import run_in_threadpool
    from starlette.middleware import Middleware
    from starlette.middleware.gzip import GZipMiddleware
    from starlette.requests import Request
    from starlette.responses import FileResponse, JSONResponse, Response
    from starlette.routing import Mount, Route
    from starlette.staticfiles import StaticFiles

    from .bank import has_bank

    # without a bank folder, the fonts that ship with Dabir
    bank = Bank.default() if bank_dir is None else (Bank(bank_dir) if has_bank(bank_dir) else None)
    if bank is not None and fonts_dir is not None:
        bank = bank.with_fonts(fonts_dir)
    tmp = Path(tempfile.mkdtemp(prefix="dabir-serve-"))
    uploads: dict[str, Upload] = {}
    root = manual_root() if docs_root is True else (docs_root or None)
    bank_shapes: dict[str, Any] = {}  # bank font id -> its outlines, read once
    # glyphs mapped by hand: the file given (`--map`, created on the first entry) or one in the
    # upload folder, for the life of the server
    mapping = Mapping.load(map_file) if map_file is not None else Mapping(path=tmp / "mapping.csv")
    mapping_lock = threading.Lock()

    def missing() -> Response:
        return JSONResponse({"error": "no such document (uploads are gone when the server restarts)"}, 404)

    def html(name: str) -> Any:
        async def endpoint(request: Request) -> Response:
            return FileResponse(STATIC / name, media_type="text/html", headers={"Cache-Control": "no-cache"})

        return endpoint

    async def info(request: Request) -> Response:
        return JSONResponse({"bank": None if bank is None else {"fonts": bank.fonts.height}})

    def add_document(data: bytes, name: str) -> Response:
        """Keep a PDF in the upload folder and open it: the document's summary, or an error."""
        if not data.startswith(b"%PDF"):
            return JSONResponse({"error": "not a PDF"}, status_code=400)
        if len(data) > MAX_UPLOAD:
            return JSONResponse({"error": "file too large"}, status_code=413)
        doc_id = uuid.uuid4().hex[:12]
        path = tmp / f"{doc_id}.pdf"
        path.write_bytes(data)
        try:
            boxes = _page_boxes(path)
        except Exception as e:
            path.unlink(missing_ok=True)
            return JSONResponse({"error": f"could not open: {type(e).__name__}: {e}"}, status_code=400)
        up = Upload(id=doc_id, name=name, path=path, pages=len(boxes), boxes=boxes)
        uploads[doc_id] = up
        return JSONResponse(up.summary())

    async def upload(request: Request) -> Response:
        return add_document(await request.body(), request.headers.get("x-filename", "upload.pdf"))

    async def samples(request: Request) -> Response:
        return JSONResponse(samples_json())

    async def open_sample(request: Request) -> Response:
        """Open a sample document as if it were uploaded (once: opening it again gives the same one)."""
        file = request.path_params["file"]
        if file not in {s["file"] for s in samples_json()}:
            return JSONResponse({"error": f"no sample {file}"}, status_code=404)
        opened = next((u for u in uploads.values() if u.name == file), None)
        if opened is not None:
            return JSONResponse(opened.summary())
        return add_document((SAMPLES / file).read_bytes(), file)

    async def docs(request: Request) -> Response:
        return JSONResponse([u.summary() for u in reversed(uploads.values())])

    async def doc(request: Request) -> Response:
        up = uploads.get(request.path_params["doc"])
        return missing() if up is None else JSONResponse(up.summary())

    async def pdf(request: Request) -> Response:
        up = uploads.get(request.path_params["doc"])
        return missing() if up is None else FileResponse(up.path, media_type="application/pdf")

    async def page(request: Request) -> Response:
        up = uploads.get(request.path_params["doc"])
        n = request.path_params["n"]
        if up is None:
            return missing()
        if not 0 <= n < up.pages:
            return JSONResponse({"error": f"{up.name} has {up.pages} pages"}, status_code=404)
        try:
            return JSONResponse(await run_in_threadpool(page_json, up, n, bank, mapping))
        except Exception as e:
            return JSONResponse({"error": f"{type(e).__name__}: {e}"}, status_code=500)

    async def overview(request: Request) -> Response:
        up = uploads.get(request.path_params["doc"])
        if up is None:
            return missing()
        try:
            return JSONResponse(await run_in_threadpool(overview_json, up, bank, mapping))
        except Exception as e:
            return JSONResponse({"error": f"{type(e).__name__}: {e}"}, status_code=500)

    async def fonts(request: Request) -> Response:
        up = uploads.get(request.path_params["doc"])
        if up is None:
            return missing()
        try:
            return JSONResponse(await run_in_threadpool(fonts_json, up, bank, mapping))
        except Exception as e:
            return JSONResponse({"error": f"{type(e).__name__}: {e}"}, status_code=500)

    async def font(request: Request) -> Response:
        up = uploads.get(request.path_params["doc"])
        if up is None:
            return missing()
        try:
            out = await run_in_threadpool(font_json, up, bank, request.path_params["font"], mapping)
        except Exception as e:
            return JSONResponse({"error": f"{type(e).__name__}: {e}"}, status_code=500)
        return JSONResponse(out) if out else JSONResponse({"error": "no such font"}, status_code=404)

    async def mapping_get(request: Request) -> Response:
        return JSONResponse(mapping_json(mapping))

    async def mapping_set(request: Request) -> Response:
        try:
            body = await request.json()
            key = str(body["key"]).strip()
        except Exception:
            return JSONResponse({"error": "send {key, char, note, font, glyph} as JSON"}, status_code=400)
        if not re.fullmatch(r"[0-9a-f]{16}", key):
            return JSONResponse({"error": "key: an outline key, 16 hex digits"}, status_code=400)

        def change() -> dict[str, Any]:
            with mapping_lock:
                mapping.set(
                    key,
                    str(body.get("char") or ""),
                    str(body.get("note") or ""),
                    str(body.get("font") or ""),
                    str(body.get("glyph") if body.get("glyph") is not None else ""),
                )
                mapping.save()
            for up in list(uploads.values()):
                refresh_chars(up, bank, mapping)
            return mapping_json(mapping)

        return JSONResponse(await run_in_threadpool(change))

    async def mapping_csv(request: Request) -> Response:
        with mapping_lock:
            mapping.save()
        return FileResponse(
            mapping.path, media_type="text/csv", filename="mapping.csv", headers={"Cache-Control": "no-cache"}
        )

    async def bank_key(request: Request) -> Response:
        return JSONResponse(bank_key_json(bank, request.path_params["key"]))

    async def bank_info(request: Request) -> Response:
        return JSONResponse(await run_in_threadpool(bank_json, bank))

    async def bank_fonts(request: Request) -> Response:
        return JSONResponse(await run_in_threadpool(bank_fonts_json, bank))

    async def bank_font(request: Request) -> Response:
        out = await run_in_threadpool(bank_font_json, bank, request.path_params["fid"], bank_shapes)
        return JSONResponse(out) if out else JSONResponse({"error": "no such bank font"}, status_code=404)

    async def manual(request: Request) -> Response:
        if root is None:
            return JSONResponse(
                {"error": "the documentation is not here (run Dabir from its repository)"}, 404
            )
        path = request.path_params.get("path") or "docs/index.md"
        target = manual_file(root, path)
        if target is None:
            return JSONResponse({"error": f"no documentation page {path}"}, status_code=404)
        return JSONResponse(
            {"path": path, "markdown": target.read_text(encoding="utf-8"), "nav": manual_nav(root)}
        )

    async def manual_asset(request: Request) -> Response:
        target = manual_file(root, request.path_params["path"], MANUAL_ASSETS) if root else None
        if target is None:
            return JSONResponse({"error": "no such file"}, status_code=404)
        return FileResponse(target, media_type=MANUAL_ASSETS[target.suffix.lower()])

    return Starlette(
        routes=[
            *(Route(route, html(name)) for route, name in PAGES.items()),
            Route("/api/info", info),
            Route("/api/docs", upload, methods=["POST"]),
            Route("/api/samples", samples),
            Route("/api/samples/{file}", open_sample, methods=["POST"]),
            Route("/api/docs", docs),
            Route("/api/docs/{doc}", doc),
            Route("/api/docs/{doc}/pdf", pdf),
            Route("/api/docs/{doc}/pages/{n:int}", page),
            Route("/api/docs/{doc}/overview", overview),
            Route("/api/docs/{doc}/fonts", fonts),
            Route("/api/docs/{doc}/fonts/{font:int}", font),
            Route("/api/mapping", mapping_get),
            Route("/api/mapping", mapping_set, methods=["POST"]),
            Route("/api/mapping.csv", mapping_csv),
            Route("/api/bank/keys/{key}", bank_key),
            Route("/api/bank", bank_info),
            Route("/api/bank/fonts", bank_fonts),
            Route("/api/bank/fonts/{fid}", bank_font),
            Route("/api/manual", manual),
            Route("/api/manual/{path:path}", manual),
            Route("/manual-files/{path:path}", manual_asset),
            Mount("/static", StaticFiles(directory=STATIC)),
        ],
        middleware=[Middleware(GZipMiddleware, minimum_size=2048)],
    )


def run(
    host: str = "127.0.0.1",
    port: int = 8765,
    bank_dir: Path | None = None,
    fonts_dir: Path | None = None,
    map_file: Path | None = None,
) -> None:
    import uvicorn

    print(f"dabir viewer at http://{host}:{port}")
    uvicorn.run(
        make_app(bank_dir, fonts_dir=fonts_dir, map_file=map_file), host=host, port=port, log_level="warning"
    )
