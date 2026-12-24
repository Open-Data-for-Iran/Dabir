"""Glyph records: every glyph a PDF draws, with what the PDF stores about it (docs/design/as-seen.md §4).

`read_pdf` returns two polars tables:

- **fonts**, one row per font object: its object number, `/BaseFont`, subtype, encoding, whether it
  has a ToUnicode map, and the embedded font program (kind, SHA-256, glyph count);
- **glyphs**, one row per drawn glyph, in content-stream order: page, font, code, glyph id, outline
  key and why it has none (`outline`: blank glyph, no program…), origin, size, text matrix, advance,
  ink box, visibility, ToUnicode text, `/ActualText`.

A third table, **pages**, gives each page's size, `/Rotate` and the matrix from PDF user space to
the page space used here.

Nothing here decides what a glyph means: ToUnicode is kept as evidence only. Coordinates are in page
space as displayed: points, `/Rotate` applied, origin at the lower left of the displayed page, y up
(playa's "page" space). Glyphs are read with playa-pdf, font programs with fontTools; each distinct
program is parsed once.
"""

from __future__ import annotations

import hashlib
import io
import logging
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import playa
import polars as pl
from fontTools.cffLib import CFFFontSet
from fontTools.pens.basePen import NullPen
from fontTools.pens.boundsPen import BoundsPen
from fontTools.ttLib import TTFont
from playa.content import TextObject, XObjectObject
from playa.parser import KWD

from .outline import UNITS, outline_key

logging.getLogger("fontTools").setLevel(logging.CRITICAL)
logging.getLogger("playa").setLevel(logging.ERROR)

# playa messages that mean it could not read the file as written; the file is then repaired with
# qpdf (pikepdf) and read again. 1393 and 1394 of the HIES questionnaires need this: playa cannot find
# two font dictionaries through their cross-reference table, qpdf can.
REPAIR_SIGNS = ("Invalid font dictionary", "not found at position", "Rebuilding xref")

DUPLICATE_EM = 0.05  # the same glyph drawn again this close (in em) is a duplicate (fake bold)

FONT_SCHEMA = {
    # the font dictionary's object number; negative for a font written inline (-1, -2, ...), one
    # number per distinct inline font
    "font": pl.Int64,
    "base_font": pl.String,  # the PDF's /BaseFont, with its subset prefix
    "subtype": pl.String,  # the font's kind as read: TrueTypeFont, Type0Font, Type1Font, Type3Font…
    "encoding": pl.String,  # the PDF's /Encoding (or the CID coding of a Type0 font)
    "tounicode": pl.Boolean,  # the PDF has its own /ToUnicode map for the font
    "program": pl.String,  # TrueType, OpenType, CFF, Type1, Type3 or "" (not embedded)
    "program_sha256": pl.String,  # of the embedded font program
    "program_glyphs": pl.Int32,  # glyphs in the embedded program
    "units_per_em": pl.Int32,  # of the embedded program
    "first_page": pl.Int32,  # the first page that uses the font, from 0
    "error": pl.String,  # why the embedded program could not be read, if it could not
}
PAGE_SCHEMA = {
    "page": pl.Int32,
    "width": pl.Float64,  # of the displayed page (media box, rotated), in points
    "height": pl.Float64,
    "rotate": pl.Int16,  # the page's /Rotate, in degrees
    "ctm": pl.List(pl.Float64),  # PDF user space -> page space as displayed
}
RULE_SCHEMA = {
    "page": pl.Int32,
    "orientation": pl.String,  # h (horizontal) or v (vertical), on the displayed page
    "x0": pl.Float64,
    "y0": pl.Float64,
    "x1": pl.Float64,
    "y1": pl.Float64,
}
MAP_SCHEMA = {
    "font": pl.Int64,  # the PDF font: `font` in the fonts table
    "code": pl.Int64,  # the character code (the CID for Type0 fonts)
    "gid": pl.Int32,  # the glyph the code draws in the embedded program
    "key": pl.String,  # that glyph's outline key
    "outline": pl.String,  # as in the glyphs table: ink, blank, unreadable, no glyph, no program
    "advance": pl.Int32,  # of that glyph, from the font program, in 1000 units per em
    "tounicode": pl.String,  # what the font's ToUnicode map gives for the code
}
RULE_THIN = 2.0  # a filled rectangle at most this thick (points) is a rule
RULE_LONG = 5.0  # and at least this long
RULE_JOIN = 1.0  # pieces of one line: centre lines this close, gaps along it at most this long
GLYPH_SCHEMA = {
    "page": pl.Int32,
    "seq": pl.Int32,  # position in the page's content order
    "font": pl.Int64,  # the PDF font: `font` in the fonts table
    "code": pl.Int64,  # the character code (the CID for Type0 fonts)
    "gid": pl.Int32,  # glyph id in the embedded program
    "key": pl.String,  # outline key of that glyph (outline.py)
    "outline": pl.String,  # why the key is what it is: see OUTLINE_STATES
    "origin_x": pl.Float64,  # pen position on the baseline, page space
    "origin_y": pl.Float64,  # pen position on the baseline, page space
    "size": pl.Float64,  # font size in points
    "matrix": pl.List(pl.Float64),  # text rendering matrix: glyph space (1 = 1 em) to page space
    "advance": pl.Int32,  # from the font program, in 1000 units per em
    "displacement": pl.Float64,  # the glyph's width in page space, from the PDF's widths (spacing left out)
    "ink_x0": pl.Float64,  # the outline's box in page space; null without an outline
    "ink_y0": pl.Float64,
    "ink_x1": pl.Float64,
    "ink_y1": pl.Float64,
    # false for render modes 3 and 7 (invisible), outside the crop box and wholly outside the clipping path
    "visible": pl.Boolean,
    "render_mode": pl.Int8,  # the PDF text render mode, 0 to 7
    "fill_white": pl.Boolean,  # drawn in white (recorded; does not make the glyph invisible)
    "duplicate_of": pl.Int32,  # seq of the glyph this one repeats, if any
    "tounicode": pl.String,  # what the PDF's ToUnicode map (or playa's guess) gives: evidence only
    "actual_text": pl.String,  # the /ActualText of an enclosing marked-content span
    "mcid": pl.Int32,  # marked-content id, for tagged PDFs
}

# The `outline` column. Only "ink" has a key; the others say why there is none. A blank glyph (a space,
# ZWNJ, NBSP) is drawn on purpose and has nothing to match: it is told apart by its advance, not shape.
OUTLINE_STATES = {
    "ink": "the glyph has an outline, and `key` is its outline key",
    "blank": "the glyph exists and its outline is empty (space, ZWNJ and the like)",
    "unreadable": "the glyph exists but its outline could not be read",
    "no glyph": "the font program is read, but the code maps to no glyph in it",
    "no program": "no font program to look in: not embedded, Type3, or a program that could not be read",
}


# --- font programs -------------------------------------------------------------------------


@dataclass
class Program:
    """One embedded font program, parsed once: per glyph id, its name, key, advance and ink box."""

    kind: str
    sha256: str
    units_per_em: int = 1000
    names: list[str] = field(default_factory=list)
    keys: list[str | None] = field(default_factory=list)
    outlines: list[str] = field(default_factory=list)  # per glyph id: "ink", "blank" or "unreadable"
    advances: list[int] = field(default_factory=list)  # 1000 units per em
    bounds: list[tuple[float, float, float, float] | None] = field(default_factory=list)  # font units
    cmaps: dict[tuple[int, int], dict[int, int]] = field(default_factory=dict)  # (platform, encoding)
    gid_by_name: dict[str, int] = field(default_factory=dict)
    cid_charset: bool = False  # a CID-keyed CFF: glyph names are "cidNNNNN"
    error: str = ""
    data: bytes = field(default=b"", repr=False)  # the program as embedded, for drawing its glyphs


def _describe_glyphs(prog: Program, glyphset: Any, order: list[str], widths: dict[str, int]) -> None:
    upem = prog.units_per_em
    prog.names = order
    prog.gid_by_name = {n: i for i, n in enumerate(order)}
    for name in order:
        try:
            key = outline_key(glyphset, name, upem)
            state = "ink" if key else "blank"
        except Exception:
            key, state = None, "unreadable"
        prog.keys.append(key)
        prog.outlines.append(state)
        bounds = None
        if key:
            try:
                bp = BoundsPen(glyphset)
                glyphset[name].draw(bp)
                bounds = bp.bounds
            except Exception:
                bounds = None
        prog.bounds.append(bounds)
        prog.advances.append(round(widths.get(name, 0) * UNITS / upem))


def parse_program(data: bytes, kind: str) -> Program:
    """Parse an embedded font program (FontFile2, or FontFile3 as OpenType or bare CFF)."""
    prog = Program(kind=kind, sha256=hashlib.sha256(data).hexdigest(), data=data)
    try:
        if kind in ("TrueType", "OpenType"):
            tt = TTFont(io.BytesIO(data))
            prog.units_per_em = tt["head"].unitsPerEm
            if "cmap" in tt:
                for t in tt["cmap"].tables:
                    order_index = {n: i for i, n in enumerate(tt.getGlyphOrder())}
                    prog.cmaps[(t.platformID, t.platEncID)] = {
                        c: order_index[g] for c, g in t.cmap.items() if g in order_index
                    }
            widths = {n: w for n, (w, _) in tt["hmtx"].metrics.items()} if "hmtx" in tt else {}
            _describe_glyphs(prog, tt.getGlyphSet(), tt.getGlyphOrder(), widths)
        elif kind == "CFF":
            cff = CFFFontSet()
            cff.decompile(io.BytesIO(data), None)
            top = cff[cff.fontNames[0]]
            matrix = getattr(top, "FontMatrix", [0.001])
            prog.units_per_em = round(1 / matrix[0]) if matrix and matrix[0] else 1000
            order = list(top.charset)
            prog.cid_charset = hasattr(top, "ROS")
            strings = top.CharStrings
            widths = {}
            for name in order:
                cs = strings[name]
                cs.draw(NullPen())  # running the charstring sets its width
                widths[name] = cs.width if getattr(cs, "width", None) is not None else 0
            _describe_glyphs(prog, strings, order, widths)
        else:
            prog.error = f"{kind} programs are not read"
    except Exception as e:
        prog.error = f"{type(e).__name__}: {e}"[:200]
    return prog


def _program_of(font: Any) -> tuple[bytes | None, str]:
    desc = getattr(font, "descriptor", None) or {}
    for key, kind in (("FontFile2", "TrueType"), ("FontFile3", "CFF"), ("FontFile", "Type1")):
        if key in desc:
            stream = playa.resolve(desc[key])
            if key == "FontFile3":
                sub = str(stream.attrs.get("Subtype", "")) if hasattr(stream, "attrs") else ""
                kind = "OpenType" if "OpenType" in sub else "CFF"
            try:
                return stream.buffer, kind
            except Exception:
                return None, kind
    return None, ""


# --- code -> glyph id ----------------------------------------------------------------------


@dataclass
class FontMaps:
    """What a font object maps codes with, read from playa once: its `cid2gid` and `encoding`
    are recomputed on every access (a CIDToGIDMap stream is parsed again each time)."""

    cid2gid: Any
    encoding: Any

    @classmethod
    def of(cls, font: Any) -> FontMaps:
        return cls(getattr(font, "cid2gid", None), getattr(font, "encoding", None) or {})


def _gid(maps: FontMaps, prog: Program | None, code: int) -> int | None:
    """The glyph id a code draws in the embedded program (PDF 32000-1 §9.6.6.4 and §9.7.4.2)."""
    if prog is None or not prog.names:
        return None
    c2g = maps.cid2gid
    if c2g is not None:  # Type0 with a TrueType CIDFont: CID -> GID through CIDToGIDMap
        gid = c2g.get(code, code) if hasattr(c2g, "get") else c2g[code]
        return gid if 0 <= gid < len(prog.names) else None
    if prog.cid_charset:  # Type0 with a CID-keyed CFF: the charset names glyphs by CID
        return prog.gid_by_name.get(f"cid{code:05d}", code if code < len(prog.names) else None)
    encoding = maps.encoding
    name = encoding.get(code) if hasattr(encoding, "get") else None
    if name and str(name) in prog.gid_by_name:  # /Encoding (or /Differences) names the glyph
        return prog.gid_by_name[str(name)]
    sym = prog.cmaps.get((3, 0))
    if sym:  # symbolic TrueType: (3,0) cmap at code, or at 0xF000 + code
        for c in (code, 0xF000 + code, 0xF100 + code, 0xF200 + code):
            if c in sym:
                return sym[c]
    mac = prog.cmaps.get((1, 0))
    if mac and code in mac:
        return mac[code]
    uni = prog.cmaps.get((3, 1))
    if uni and code in uni:
        return uni[code]
    if prog.kind == "CFF" and code < len(prog.names):
        return None
    return None


# --- the document --------------------------------------------------------------------------


def _text_string(v: Any) -> str | None:
    if v is None:
        return None
    if isinstance(v, bytes):
        if v[:2] in (b"\xfe\xff", b"\xff\xfe"):
            return v.decode("utf-16")
        return v.decode("latin-1")
    return str(v)


def _actual_text(glyph: Any) -> str | None:
    for mc in reversed(getattr(glyph, "mcstack", ()) or ()):
        props = getattr(mc, "props", None) or {}
        if "ActualText" in props:
            return _text_string(playa.resolve(props["ActualText"]))
    return None


def _is_white(color: Any) -> bool:
    values = tuple(getattr(color, "values", ()) or ())
    if len(values) in (1, 3):
        return all(v >= 0.99 for v in values)
    if len(values) == 4:  # CMYK
        return all(v <= 0.01 for v in values)
    return False


def _transform(m: tuple[float, ...], x: float, y: float) -> tuple[float, float]:
    a, b, c, d, e, f = m
    return a * x + c * y + e, b * x + d * y + f


# --- clipping ------------------------------------------------------------------------------

Box = tuple[float, float, float, float]


def _box_of(points: Iterable[tuple[float, float]]) -> Box:
    pts = list(points)
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def _narrow_clip(gstate: Any, box: Box) -> None:
    """Intersect the graphics state's clip box with `box`. An empty result has x0 > x1 or y0 > y1."""
    old = gstate.clipping_path
    if old is not None:
        box = (max(old[0], box[0]), max(old[1], box[1]), min(old[2], box[2]), min(old[3], box[3]))
    gstate.clipping_path = box


def _track_clip(interp: Any) -> Any:
    """Make a playa interpreter keep the clipping path, which playa reads past (W and W* do nothing).

    The graphics state's unused `clipping_path` gets the clip's bounding box in page space; playa then
    saves and restores it with q and Q and hands it to form XObjects, like the rest of the state."""

    def clip() -> None:
        ctm = interp.ctm
        pts = [_transform(ctm, *p) for seg in interp.curpath for p in seg.points]
        if pts:
            _narrow_clip(interp.graphicstate, _box_of(pts))

    interp._dispatch[KWD(b"W")] = interp._dispatch[KWD(b"W*")] = (clip, 0)
    return interp


def _glyphs(page: Any) -> Iterator[Any]:
    """The page's glyphs, as playa's `page.glyphs` gives them (form XObjects included), each with the
    clip in force in `gstate.clipping_path`: a box in page space, or None. A form's /BBox clips too."""
    wanted = {XObjectObject, TextObject}

    def walk(interp: Any, parents: frozenset[int]) -> Iterator[Any]:
        for obj in _track_clip(interp):
            if not isinstance(obj, XObjectObject):
                yield from obj
                continue
            stream_id = obj.stream.objid or 0
            if stream_id in parents:  # a form that draws itself
                continue
            inner = obj.interp(filter_classes=wanted)
            try:
                x0, y0, x1, y1 = (float(playa.resolve(v)) for v in playa.resolve(obj.stream["BBox"]))
            except (KeyError, TypeError, ValueError):
                pass  # no usable /BBox: nothing to clip to
            else:
                corners = [_transform(obj.ctm, x, y) for x in (x0, x1) for y in (y0, y1)]
                _narrow_clip(inner.graphicstate, _box_of(corners))
            yield from walk(inner, parents | {stream_id})

    yield from walk(page.interp(filter_classes=wanted), frozenset())


def _clipped_away(glyph: Any, ink: Box | None, outline: str, advance: int | None) -> bool:
    """Whether the clipping path hides the whole glyph.

    Only the clip's bounding box is known. The clip lies inside it, so a glyph wholly outside the box is
    certainly not seen; one that only a curved or slanted clip hides is still called visible, and so is
    a glyph with any part inside."""
    clip = glyph.gstate.clipping_path
    if clip is None:
        return False
    x0, y0, x1, y1 = clip
    if x0 > x1 or y0 > y1:  # clips that do not meet: nothing is drawn
        return True
    if ink is None:
        if type(glyph.font).__name__ == "Type3Font":  # drawn by its own procedure, at any size
            return False
        # no ink box: a blank glyph's place on the line, or, for an outline we cannot read, a box
        # larger than any glyph should be (in em)
        bx0, by0, bx1, by1 = (0, -0.25, (advance or 0) / UNITS, 1) if outline == "blank" else (-1, -1, 3, 2)
        ink = _box_of(_transform(glyph.matrix, x, y) for x in (bx0, bx1) for y in (by0, by1))
    pad = 0.0
    if glyph.gstate.render_mode in (1, 2, 5, 6):  # stroked: the line reaches past the outline
        a, b, c, d, _, _ = glyph.ctm
        pad = glyph.gstate.linewidth * max(abs(a) + abs(c), abs(b) + abs(d))
    return ink[2] + pad < x0 or ink[0] - pad > x1 or ink[3] + pad < y0 or ink[1] - pad > y1


@dataclass
class Document:
    """The glyph records of one PDF."""

    path: Path
    pages: int  # pages in the file, whether or not they were read
    fonts: pl.DataFrame  # one row per font object (FONT_SCHEMA)
    glyphs: pl.DataFrame  # one row per drawn glyph, in content-stream order (GLYPH_SCHEMA)
    page_info: pl.DataFrame  # one row per page read (PAGE_SCHEMA)
    repaired: bool = False  # read from a copy rewritten by qpdf (object numbers then differ)
    warnings: list[str] = field(default_factory=list)  # playa's messages about the file as written
    programs: dict[str, Program] = field(default_factory=dict, repr=False)  # by SHA-256, not written out
    # drawn rules (table borders, underlines): thin filled rectangles and stroked straight segments,
    # one row per rule (RULE_SCHEMA)
    rules: pl.DataFrame = field(default_factory=lambda: pl.DataFrame(schema=RULE_SCHEMA))
    # every entry of every font's own ToUnicode map, with the glyph its code draws (MAP_SCHEMA): the
    # evidence font triage checks, whether or not the code is drawn
    maps: pl.DataFrame = field(default_factory=lambda: pl.DataFrame(schema=MAP_SCHEMA))

    def write(self, out_dir: Path) -> None:
        """Write pages.parquet, fonts.parquet, glyphs.parquet, rules.parquet and maps.parquet into
        `out_dir`."""
        out_dir.mkdir(parents=True, exist_ok=True)
        self.page_info.write_parquet(out_dir / "pages.parquet", compression="zstd")
        self.fonts.write_parquet(out_dir / "fonts.parquet", compression="zstd")
        self.glyphs.write_parquet(out_dir / "glyphs.parquet", compression="zstd")
        self.rules.write_parquet(out_dir / "rules.parquet", compression="zstd")
        self.maps.write_parquet(out_dir / "maps.parquet", compression="zstd")


def _font_number(pdf: Any, font: Any) -> int:
    """The object number of a font playa loaded from an indirect object, or 0 for one written inline.

    playa keeps one font object per object number, wherever it is used (a page's resources, a form
    XObject's), so the number is found by identity in that cache."""
    cache = getattr(pdf, "_cached_fonts", None) or {}
    return next((objid for objid, f in cache.items() if f is font), 0)


_SUBTYPE_OF = {"CIDFont": "Type0", "TrueTypeFont": "TrueType", "Type1Font": "Type1", "Type3Font": "Type3"}


def _direct_fonts(resources: Any, depth: int = 0) -> list[Any]:
    """The font dictionaries written inline in a resource dictionary and in its form XObjects'."""
    out: list[Any] = []
    try:
        res = playa.resolve(resources) or {}
        fonts = playa.resolve(res.get("Font")) or {}
        out += [playa.resolve(v) for v in fonts.values() if not hasattr(v, "objid")]
        if depth < 8:
            for v in (playa.resolve(res.get("XObject")) or {}).values():
                xobj = playa.resolve(v)
                attrs = getattr(xobj, "attrs", None) or {}
                if str(attrs.get("Subtype", "")).strip("/'") == "Form" and "Resources" in attrs:
                    out += _direct_fonts(attrs["Resources"], depth + 1)
    except Exception:
        pass
    return [d for d in out if hasattr(d, "get")]


def _match_direct(font: Any, candidates: list[Any]) -> Any:
    """The inline font dictionary playa built `font` from: the one with its /BaseFont, else the only
    one of its subtype. {} when that is not clear (two inline fonts of one kind with no name)."""

    def name(d: Any) -> str:
        v = d.get("BaseFont")
        return str(getattr(v, "name", v)).strip("/'") if v is not None else ""

    fontname = str(getattr(font, "fontname", "") or "")
    named = [d for d in candidates if name(d) == fontname]
    if named:
        return named[0]
    subtype = _SUBTYPE_OF.get(type(font).__name__)
    kind = [d for d in candidates if str(d.get("Subtype", "")).strip("/'") == subtype]
    if len(kind) > 1:  # several of its kind: the one with its font descriptor (or, like it, none)
        desc = getattr(font, "descriptor", None) or {}

        def same(d: Any) -> bool:
            theirs = d.get("FontDescriptor")
            return playa.resolve(theirs) is desc if theirs is not None else not desc

        kind = [d for d in kind if same(d)]
    return kind[0] if len(kind) == 1 else {}


def _tounicode_entries(font: Any) -> dict[int, str]:
    """Every entry of the font's ToUnicode map: code (the CID for a Type0 font) -> text. Call only
    for a font whose PDF dictionary has a /ToUnicode (playa builds one for some fonts without)."""
    tu = getattr(font, "tounicode", None)
    entries = getattr(tu, "bytes2unicode", None) or {}
    cmap = getattr(font, "cmap", None)
    out: dict[int, str] = {}
    for raw, text in entries.items():
        if cmap is not None and hasattr(cmap, "decode"):
            try:
                for _, cid in cmap.decode(raw):
                    out[int(cid)] = text
            except Exception:
                continue
        else:
            out[int.from_bytes(raw, "big")] = text
    return out


def _base_font(font: Any, raw: Any) -> str:
    """The font's /BaseFont as written in the PDF (playa says 'unknown' for some simple fonts)."""
    name = raw.get("BaseFont") if hasattr(raw, "get") else None
    if name is not None:
        return str(getattr(name, "name", name)).strip("/'")
    return str(getattr(font, "basefont", "") or "")


def _encoding_name(font: Any, raw: Any) -> str:
    enc = raw.get("Encoding") if hasattr(raw, "get") else None
    enc = playa.resolve(enc) if enc is not None else None
    if enc is None:
        return ""
    if hasattr(enc, "get"):
        base = enc.get("BaseEncoding")
        diff = "Differences" in enc
        return f"{str(base).strip('/') if base else ''}{'+Differences' if diff else ''}" or "dictionary"
    return str(getattr(enc, "name", enc)).strip("/'")


def _rules(page: Any) -> list[dict[str, Any]]:
    """The rules a page draws: thin filled rectangles (each subpath of a filled path on its own), and
    straight stroked segments (closing edges of subpaths included, so every side of a stroked box),
    either one horizontal or vertical. Pieces of one line (a border drawn cell by cell) are merged
    first; a rule is then at most RULE_THIN thick and at least RULE_LONG long."""
    pieces: list[dict[str, Any]] = []

    def add(x0: float, y0: float, x1: float, y1: float) -> None:
        w, h = x1 - x0, y1 - y0
        if h <= RULE_THIN < w:
            pieces.append({"orientation": "h", "x0": x0, "y0": y0, "x1": x1, "y1": y1})
        elif w <= RULE_THIN < h:
            pieces.append({"orientation": "v", "x0": x0, "y0": y0, "x1": x1, "y1": y1})

    def edge(a: tuple[float, float], b: tuple[float, float]) -> None:
        (ax, ay), (bx, by) = a, b
        add(min(ax, bx), min(ay, by), max(ax, bx), max(ay, by))

    try:
        paths = list(page.paths)
    except Exception:
        return []
    for path in paths:
        if getattr(path, "fill", False):
            # each subpath on its own: one path can fill many thin rectangles (a whole table's
            # borders), whose box together is thick
            subpaths: list[list[tuple[float, float]]] = []
            for seg in getattr(path, "segments", []) or []:
                pts = [(float(p[0]), float(p[1])) for p in (getattr(seg, "points", ()) or ())]
                if seg.operator == "m" or not subpaths:
                    subpaths.append([])
                subpaths[-1] += pts
            if not any(subpaths):  # no segments to go by: the path's box
                subpaths = [
                    [(float(path.bbox[0]), float(path.bbox[1])), (float(path.bbox[2]), float(path.bbox[3]))]
                ]
            for sp in subpaths:
                if sp:
                    xs, ys = [p[0] for p in sp], [p[1] for p in sp]
                    add(min(xs), min(ys), max(xs), max(ys))
        if getattr(path, "stroke", False):
            last = start = None
            for seg in getattr(path, "segments", []) or []:
                pts = getattr(seg, "points", ()) or ()
                if seg.operator == "m" and pts:
                    start = pts[-1]
                elif seg.operator == "l" and last is not None and pts:
                    edge(last, pts[-1])
                elif seg.operator == "h" and last is not None and start is not None:
                    edge(last, start)  # closepath draws the edge back to the subpath's start
                    last = start
                if pts:
                    last = pts[-1]
    return [r for r in _merge_rules(pieces) if _rule_length(r) >= RULE_LONG]


def _rule_length(r: dict[str, Any]) -> float:
    return r["x1"] - r["x0"] if r["orientation"] == "h" else r["y1"] - r["y0"]


def _merge_rules(pieces: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Join pieces of one line: same orientation, centre lines within RULE_JOIN of each other
    across the line, and touching or overlapping along it (gaps up to RULE_JOIN). Each merged
    rule is the union of its pieces' boxes."""
    out: list[dict[str, Any]] = []
    axes = {"h": ("x0", "x1", "y0", "y1"), "v": ("y0", "y1", "x0", "x1")}  # along, then across
    for orientation, (lo, hi, across0, across1) in axes.items():
        group = sorted(
            (p for p in pieces if p["orientation"] == orientation),
            key=lambda p: (p[across0] + p[across1]) / 2,
        )
        # rows of pieces on one centre line (each centre within RULE_JOIN of the previous one)
        rows: list[list[dict[str, Any]]] = []
        prev = None
        for p in group:
            centre = (p[across0] + p[across1]) / 2
            if prev is None or centre - prev > RULE_JOIN:
                rows.append([])
            rows[-1].append(p)
            prev = centre
        for row in rows:
            cur: dict[str, Any] | None = None
            for p in sorted(row, key=lambda p: p[lo]):
                if cur is not None and p[lo] <= cur[hi] + RULE_JOIN:
                    cur[hi] = max(cur[hi], p[hi])
                    cur[across0] = min(cur[across0], p[across0])
                    cur[across1] = max(cur[across1], p[across1])
                else:
                    cur = dict(p)
                    out.append(cur)
    return out


def _box_in_page_space(box: Iterable[float], ctm: tuple[float, ...]) -> tuple[float, float, float, float]:
    """A box in PDF user space (media box, crop box) moved into page space as displayed."""
    x0, y0, x1, y1 = (float(v) for v in box)
    pts = [_transform(ctm, x, y) for x in (x0, x1) for y in (y0, y1)]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


class _Capture(logging.Handler):
    def __init__(self) -> None:
        super().__init__(logging.WARNING)
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.messages.append(record.getMessage().splitlines()[0][:200])


@contextmanager
def _playa_messages() -> Iterator[list[str]]:
    """Collect playa's warnings and errors instead of printing them."""
    log = logging.getLogger("playa")
    cap = _Capture()
    level, propagate = log.level, log.propagate
    log.setLevel(logging.WARNING)
    log.propagate = False
    log.addHandler(cap)
    try:
        yield cap.messages
    finally:
        log.removeHandler(cap)
        log.setLevel(level)
        log.propagate = propagate


def _repaired_copy(path: Path) -> bytes:
    """The PDF rewritten by qpdf, which rebuilds a damaged cross-reference table."""
    import pikepdf

    buf = io.BytesIO()
    with pikepdf.open(path) as pdf:
        pdf.save(buf)
    return buf.getvalue()


def read_pdf(path: Path | str, pages: Iterable[int] | None = None) -> Document:
    """The glyph records of a PDF (all pages, or the given 0-based page indices).

    If playa reports that it could not read the file as written (a damaged cross-reference table, a
    font dictionary it cannot load), the file is rewritten by qpdf and read again; the result then
    says `repaired` and keeps playa's messages in `warnings`.
    """
    path = Path(path)
    wanted = set(pages) if pages is not None else None
    with _playa_messages() as messages, playa.open(path, space="page") as pdf:
        doc = _collect(path, pdf, wanted)
    warnings = sorted(set(messages))
    if any(sign in m for m in warnings for sign in REPAIR_SIGNS):
        with _playa_messages() as again, playa.parse(_repaired_copy(path), space="page") as pdf:
            doc = _collect(path, pdf, wanted)
        doc.repaired = True
        warnings += [f"after repair: {m}" for m in sorted(set(again))]
    doc.warnings = warnings
    return doc


def _collect(path: Path, pdf: Any, wanted: set[int] | None) -> Document:
    """The glyph records of an open playa document."""
    programs: dict[str, Program] = {}  # by program SHA-256
    font_rows: dict[int, dict[str, Any]] = {}  # by font number
    map_rows: list[dict[str, Any]] = []
    # by id(font object). The objects are held in `held` so that no id is reused: playa makes new
    # objects for inline fonts on every page.
    font_num: dict[int, int] = {}
    font_program: dict[int, Program | None] = {}
    font_maps: dict[int, FontMaps] = {}
    held: list[Any] = []
    direct_numbers: dict[tuple[Any, ...], int] = {}  # an inline font's signature -> its number
    rows: list[dict[str, Any]] = []
    page_rows: list[dict[str, Any]] = []
    rule_rows: list[dict[str, Any]] = []
    n_pages = len(pdf.pages)
    for pi, page in enumerate(pdf.pages):
        if wanted is not None and pi not in wanted:
            continue
        direct: list[Any] | None = None  # the page's inline font dictionaries, read when needed
        ctm = tuple(float(v) for v in page.ctm)
        # playa gives the boxes in user space but the glyphs in page space (rotation applied)
        x0c, y0c, x1c, y1c = _box_in_page_space(page.cropbox, ctm)
        mx0, my0, mx1, my1 = _box_in_page_space(page.mediabox, ctm)
        page_rows.append(
            {
                "page": pi,
                "width": mx1 - mx0,
                "height": my1 - my0,
                "rotate": int(page.rotate or 0),
                "ctm": list(ctm),
            }
        )
        rule_rows += [{"page": pi, **r} for r in _rules(page)]
        # bucket -> seq, origin; of visible and hidden glyphs apart, so that a glyph that is seen is
        # never dropped as the copy of one that is not (the same text drawn under two clips)
        recent: dict[tuple[Any, ...], tuple[int, float, float]] = {}
        for seq, g in enumerate(_glyphs(page)):
            font = g.font
            fid = id(font)
            if fid not in font_num:
                held.append(font)
                objid = _font_number(pdf, font)
                if objid:
                    try:
                        raw = playa.resolve(pdf[objid])
                    except Exception:
                        raw = {}
                else:
                    if direct is None:
                        direct = _direct_fonts(page.resources)
                    raw = _match_direct(font, direct)
                data, kind = _program_of(font)
                prog = None
                if data is not None:
                    sha = hashlib.sha256(data).hexdigest()
                    prog = programs.get(sha) or programs.setdefault(sha, parse_program(data, kind))
                elif type(font).__name__ == "Type3Font":
                    kind = "Type3"
                maps = FontMaps.of(font)
                font_program[fid] = prog
                font_maps[fid] = maps
                # the PDF's own map only: playa builds one from the font's cmap when it is missing
                has_map = hasattr(raw, "get") and raw.get("ToUnicode") is not None
                entries = _tounicode_entries(font) if has_map else {}
                row = {
                    "base_font": _base_font(font, raw),
                    "subtype": type(font).__name__,
                    "encoding": _encoding_name(font, raw) or str(getattr(font, "cidcoding", "") or ""),
                    "tounicode": has_map,
                    "program": kind,
                    "program_sha256": prog.sha256 if prog else "",
                    "program_glyphs": len(prog.names) if prog else None,
                    "units_per_em": prog.units_per_em if prog else None,
                    "first_page": pi,
                    "error": prog.error if prog else "",
                }
                if objid:
                    number = objid
                else:  # inline: one number per distinct font, however many pages draw it
                    sig = (
                        *(row[k] for k in ("subtype", "base_font", "encoding", "program_sha256")),
                        has_map,
                        hash(frozenset(entries.items())),
                    )
                    number = direct_numbers.setdefault(sig, -(len(direct_numbers) + 1))
                font_num[fid] = number
                if number not in font_rows:
                    font_rows[number] = {"font": number, **row}
                    for code, text in sorted(entries.items()):
                        gid = _gid(maps, prog, code)
                        map_rows.append(
                            {
                                "font": number,
                                "code": code,
                                "gid": gid,
                                "key": prog.keys[gid] if prog is not None and gid is not None else None,
                                "outline": _outline_state(prog, gid),
                                "advance": prog.advances[gid]
                                if prog is not None and gid is not None
                                else None,
                                "tounicode": text,
                            }
                        )
            prog = font_program[fid]
            code = int(g.cid)
            gid = _gid(font_maps[fid], prog, code)
            key = prog.keys[gid] if prog is not None and gid is not None else None
            outline = _outline_state(prog, gid)
            advance = prog.advances[gid] if prog is not None and gid is not None else None
            m = tuple(float(v) for v in g.matrix)
            ink = (None, None, None, None)
            bounds = prog.bounds[gid] if prog is not None and gid is not None else None
            if bounds is not None and prog is not None:
                s = 1 / prog.units_per_em
                bx0, by0, bx1, by1 = bounds
                pts = [_transform(m, x * s, y * s) for x in (bx0, bx1) for y in (by0, by1)]
                xs, ys = [p[0] for p in pts], [p[1] for p in pts]
                ink = (min(xs), min(ys), max(xs), max(ys))
            gs = g.gstate
            mode = int(getattr(gs, "render_mode", 0) or 0)
            ox, oy = (float(v) for v in g.origin)
            inside = x0c - 1 <= ox <= x1c + 1 and y0c - 1 <= oy <= y1c + 1
            visible = (
                mode not in (3, 7)
                and inside
                and not _clipped_away(g, ink if bounds is not None else None, outline, advance)
            )
            size = float(g.size)
            tol = max(size * DUPLICATE_EM, 0.01)
            # the grid's spacing follows the size, so the size is part of the key: two glyphs of
            # different sizes far apart could otherwise fall in buckets with the same numbers
            bucket = (font_num[fid], gid, code, round(size, 3), visible, round(ox / tol), round(oy / tol))
            dup = None
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    b = (*bucket[:5], bucket[5] + dx, bucket[6] + dy)
                    hit = recent.get(b)
                    if hit is not None and abs(hit[1] - ox) <= tol and abs(hit[2] - oy) <= tol:
                        dup = hit[0]
                        break
                if dup is not None:
                    break
            if dup is None:
                recent[bucket] = (seq, ox, oy)
            disp = _width(g, m, gs, code)
            rows.append(
                {
                    "page": pi,
                    "seq": seq,
                    "font": font_num[fid],
                    "code": code,
                    "gid": gid,
                    "key": key,
                    "outline": outline,
                    "origin_x": ox,
                    "origin_y": oy,
                    "size": size,
                    "matrix": list(m),
                    "advance": advance,
                    "displacement": disp,
                    "ink_x0": ink[0],
                    "ink_y0": ink[1],
                    "ink_x1": ink[2],
                    "ink_y1": ink[3],
                    "visible": visible,
                    "render_mode": mode,
                    "fill_white": _is_white(getattr(gs, "ncolor", None)),
                    "duplicate_of": dup,
                    "tounicode": g.text or "",
                    "actual_text": _actual_text(g),
                    "mcid": g.mcid,
                }
            )
    fonts = pl.DataFrame(list(font_rows.values()), schema=FONT_SCHEMA, orient="row")
    glyphs = pl.DataFrame(rows, schema=GLYPH_SCHEMA, orient="row")
    page_info = pl.DataFrame(page_rows, schema=PAGE_SCHEMA, orient="row")
    rules = pl.DataFrame(rule_rows, schema=RULE_SCHEMA, orient="row")
    return Document(
        path=path,
        pages=n_pages,
        fonts=fonts,
        glyphs=glyphs,
        page_info=page_info,
        programs=programs,
        rules=rules,
        maps=pl.DataFrame(map_rows, schema=MAP_SCHEMA, orient="row"),
    )


def _width(g: Any, m: tuple[float, ...], gs: Any, code: int) -> float:
    """The glyph's width along its writing direction, in page space, from the PDF's widths: the
    pen's movement after it, less the character spacing (Tc) and, after a space, the word spacing
    (Tw). Some producers set right-to-left text with a negative Tc that moves the pen backwards;
    the movement then says nothing of the glyph's width, which is what gaps are measured from."""
    dx, dy = (float(v) for v in g.displacement)
    ux, uy = m[0], m[1]
    scale = (ux * ux + uy * uy) ** 0.5
    if scale == 0:
        return float((dx * dx + dy * dy) ** 0.5)
    along = (dx * ux + dy * uy) / scale  # signed: negative when the pen moves backwards
    tfs = float(getattr(gs, "fontsize", 0) or 0)
    if not tfs:
        return abs(along)
    spacing = float(getattr(gs, "charspace", 0) or 0)
    if code == 32:
        spacing += float(getattr(gs, "wordspace", 0) or 0)
    return max(along - spacing * scale / tfs, 0.0)


def _outline_state(prog: Program | None, gid: int | None) -> str:
    """The `outline` column: see OUTLINE_STATES."""
    if prog is None or not prog.names:
        return "no program"
    if gid is None:
        return "no glyph"
    return prog.outlines[gid]


def format_page(doc: Document, page: int, limit: int | None = None) -> str:
    """A page's glyph records as aligned text."""
    from .bank import readable

    g = doc.glyphs.filter(pl.col("page") == page).sort("seq")
    if limit:
        g = g.head(limit)
    lines = [
        f"{'seq':>5} {'font':>6} {'code':>6} {'gid':>5} {'key':<16} {'x':>8} {'y':>8} {'size':>6} "
        f"{'adv':>5} vis  tounicode"
    ]
    for r in g.iter_rows(named=True):
        flags = ("" if r["visible"] else "hidden ") + (
            f"dup:{r['duplicate_of']} " if r["duplicate_of"] is not None else ""
        )
        lines.append(
            f"{r['seq']:>5} {r['font']:>6} {r['code']:>6} {r['gid'] if r['gid'] is not None else '-':>5} "
            f"{r['key'] or '(' + r['outline'] + ')':<16} "
            f"{r['origin_x']:>8.2f} {r['origin_y']:>8.2f} {r['size']:>6.2f} "
            f"{r['advance'] if r['advance'] is not None else '-':>5} {'yes' if r['visible'] else 'no ':<4} "
            f"{readable(r['tounicode'])} {flags}".rstrip()
        )
    lines.append("")
    lines.append("fonts on this page:")
    used = set(g["font"])
    for r in doc.fonts.filter(pl.col("font").is_in(used)).iter_rows(named=True):
        lines.append(
            f"  {r['font']:>6}  {r['base_font']}  {r['subtype']}  {r['encoding'] or '-'}  "
            f"program {r['program'] or 'not embedded'}  {r['program_glyphs'] or 0} glyphs"
            f"{'  error: ' + r['error'] if r['error'] else ''}"
        )
    return "\n".join(lines)
