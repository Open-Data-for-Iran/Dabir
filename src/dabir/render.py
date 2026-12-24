"""The render check (docs/design/as-seen.md §9, phase 6): does the extracted text draw the page?

As-seen text is defined as the string that, drawn with the same font, looks like the page. For lines
whose fonts are identified this can be tested without OCR. For each segment of a line:

1. **Bidi.** The segment's logical text is laid out with the Unicode bidi algorithm (python-bidi,
   paragraph direction from the line), giving every character an embedding level and a place in
   visual order. A number with separators inside it is laid out as one number, left to right
   (`text.one_number`).
2. **Shaping.** Runs of one level and one bank font are shaped with HarfBuzz using the bank font's
   own file, with the whole segment as context (so joining across a font change is right). RTL
   runs come back in visual order, with brackets mirrored, as a renderer draws them.
3. **Comparison.** The shaped glyphs, laid out left to right, are compared with the segment's glyph
   records sorted by position: the same outline keys in the same order (blank glyphs, spaces and
   ZWNJs left out), and, between neighbours of one word and one run, the same distance from origin
   to origin within `TOLERANCE_EM` wherever the font itself moves a glyph (mark offsets, kerning,
   cursive attachment), taking the left glyph's width from the PDF. Where the font simply puts the
   next glyph after the previous one, a gap on the page is layout, not text: justification spreads
   the letters of a word where they do not join, and producers round widths to their device. Those
   gaps are counted (`spaced`), not failed; gaps between words are recorded by §7.1, §7.2.

A segment is `verified` when everything agrees; `failed` names the first glyph that differs and why
(`glyph`: another shape is drawn there; `count`: one side has more glyphs; `position`: the shapes
agree but the font places a glyph (a mark, a kerned pair) elsewhere than the page does); `skipped`
when a font is not identified, or the bank font's file is not on this machine. A line is
`verified` when all its segments are, `failed` when any fails, else `skipped`.

A glyph mismatch points to a wrong proposal or mapping, a missed or extra ZWNJ (a joining form changes),
or a wrong order.
"""

from __future__ import annotations

import io
import math
from dataclasses import dataclass
from typing import Any

import polars as pl
import uharfbuzz as hb
from fontTools.ttLib import TTFont

from .bank import Bank
from .text import Lines, Token, bidi_layout, one_number

TOLERANCE_EM = 0.02  # where the font places a glyph, the page's origin must be within this of shaping's

CHECK_SCHEMA = {
    "page": pl.Int32,
    "line": pl.Int32,
    "segment": pl.Int32,
    "check": pl.String,  # verified, failed, skipped
    "reason": pl.String,  # glyph, count, position; for skipped: unidentified, no-font-file
    "glyphs": pl.Int32,  # glyphs compared
    "spaced": pl.Int32,  # gaps inside words that the PDF adds and the font does not (justification)
    "seq": pl.Int32,  # the first PDF glyph that differs
    "expected": pl.String,  # what shaping the text draws there (glyph name in the bank font, or offset)
    "found": pl.String,  # what the page draws there
    "detail": pl.String,  # more about a failure or skip (e.g. the missing font)
}


@dataclass
class Shaped:
    key: str | None
    name: str
    x: float  # origin, in em, left to right
    y: float
    advance: float  # in em
    word: int  # increases at every space or ZWNJ, in logical order
    run: int
    char: str  # the text of the token it came from


# --- fonts ---------------------------------------------------------------------------------


class Shaper:
    """HarfBuzz fonts for bank fonts, loaded once from the bank's collections."""

    def __init__(self, bank: Bank) -> None:
        self.bank = bank
        self._fonts: dict[str, tuple[hb.Font, int, list[str]] | None] = {}

    def font(self, fid: str) -> tuple[hb.Font, int, list[str]] | None:
        """(HarfBuzz font at its own units, units per em, glyph names), or None without its file."""
        if fid not in self._fonts:
            try:
                data, index = self.bank.font_file(fid)
            except (FileNotFoundError, KeyError):
                self._fonts[fid] = None
            else:
                face = hb.Face(hb.Blob(data), index)
                font = hb.Font(face)
                names = TTFont(io.BytesIO(data), fontNumber=index, lazy=True).getGlyphOrder()
                self._fonts[fid] = (font, face.upem, names)
        return self._fonts[fid]


# --- the check -----------------------------------------------------------------------------


def check_lines(lines: Lines, chars: pl.DataFrame, fonts: pl.DataFrame, bank: Bank) -> pl.DataFrame:
    """One row per segment of every line in `lines` (CHECK_SCHEMA)."""
    shaper = Shaper(bank)
    identified = set(fonts.filter(pl.col("status") == "identified")["font"])
    glyph = {
        (r["page"], r["seq"]): r
        for r in chars.select(
            "page", "seq", "font", "key", "origin_x", "origin_y", "size", "displacement", "bank_font", "char"
        ).iter_rows(named=True)
    }
    rows: list[dict[str, Any]] = []
    for ln in lines.lines.iter_rows(named=True):
        page, li = ln["page"], ln["line"]
        th = math.radians(ln["angle"])
        for si, seg in enumerate(lines.tokens.get((page, li), [])):
            row = check_segment(seg, page, ln["direction"] == "rtl", th, glyph, identified, shaper)
            rows.append({"page": page, "line": li, "segment": si, **row})
    return pl.DataFrame(rows, schema=CHECK_SCHEMA, orient="row")


def line_checks(checks: pl.DataFrame) -> pl.DataFrame:
    """page, line, check: verified when every segment is, failed when any is, else skipped."""
    return checks.group_by("page", "line").agg(
        pl.when((pl.col("check") == "failed").any())
        .then(pl.lit("failed"))
        .when((pl.col("check") == "verified").all())
        .then(pl.lit("verified"))
        .otherwise(pl.lit("skipped"))
        .alias("check")
    )


def check_segment(
    seg: list[Token],
    page: int,
    rtl: bool,
    th: float,
    glyph: dict[tuple[int, int], dict[str, Any]],
    identified: set[int],
    shaper: Shaper,
) -> dict[str, Any]:
    out: dict[str, Any] = {"check": "skipped", "glyphs": 0}
    recs = [glyph[(page, t.seq)] for t in seg if t.seq is not None]
    if any(r["font"] not in identified or r["bank_font"] is None for r in recs):
        return {**out, "reason": "unidentified"}
    # characters, with the token and bank font of each
    text: list[int] = []
    tok_of: list[int] = []
    font_of: list[str] = []
    last_font = recs[0]["bank_font"] if recs else ""  # a space or ZWNJ takes the font before it
    for ti, t in enumerate(seg):
        fid = glyph[(page, t.seq)]["bank_font"] if t.seq is not None else last_font
        last_font = fid
        for ch in t.text:
            text.append(ord(ch))
            tok_of.append(ti)
            font_of.append(fid)
    if not text:
        return out
    levels, order = bidi_layout(one_number("".join(map(chr, text))), rtl)
    # runs in logical order: one level, one font
    runs: list[tuple[int, int]] = []
    start = 0
    for i in range(1, len(text) + 1):
        if i == len(text) or levels[i] != levels[start] or font_of[i] != font_of[start]:
            runs.append((start, i))
            start = i
    place = {ci: vi for vi, ci in enumerate(order)}
    visual_runs = sorted(
        range(len(runs)),
        key=lambda r: min((place[i] for i in range(*runs[r]) if i in place), default=runs[r][0]),
    )
    word_of: list[int] = []
    w = 0
    for t in seg:
        if t.kind != "glyph":
            w += 1
        word_of.append(w)
    shaped: list[Shaped] = []
    pen = 0.0
    for r in visual_runs:
        a, b = runs[r]
        loaded = shaper.font(font_of[a])
        if loaded is None:
            return {**out, "reason": "no-font-file", "detail": font_of[a]}
        font, upem, names = loaded
        keys = shaper.bank.glyph_keys(font_of[a])
        buf = hb.Buffer()
        buf.add_codepoints(text, a, b - a)
        buf.direction = "rtl" if levels[a] % 2 else "ltr"
        buf.guess_segment_properties()
        hb.shape(font, buf, {})
        for info, pos in zip(buf.glyph_infos, buf.glyph_positions, strict=True):
            ti = tok_of[info.cluster]
            if seg[ti].kind == "glyph" and keys.get(info.codepoint) is not None:
                shaped.append(
                    Shaped(
                        key=keys[info.codepoint],
                        name=names[info.codepoint] if info.codepoint < len(names) else str(info.codepoint),
                        x=(pen + pos.x_offset) / upem,
                        y=pos.y_offset / upem,
                        advance=pos.x_advance / upem,
                        word=word_of[ti],
                        run=r,
                        char=seg[ti].text,
                    )
                )
            pen += pos.x_advance
    shaped.sort(key=lambda s: s.x)
    c, s = math.cos(th), math.sin(th)
    page_glyphs = sorted(
        (
            {
                **r,
                "_x": r["origin_x"] * c + r["origin_y"] * s,
                "_y": -r["origin_x"] * s + r["origin_y"] * c,
            }
            for r in recs
            if r["key"] is not None
        ),
        key=lambda r: (r["_x"], r["seq"]),
    )
    n = min(len(shaped), len(page_glyphs))
    for i in range(n):
        want, got = shaped[i], page_glyphs[i]
        if want.key != got["key"]:
            return {
                "check": "failed",
                "reason": "glyph",
                "glyphs": n,
                "seq": got["seq"],
                "expected": f"{want.name} ({want.char})",
                "found": f"{got['char']}",
                "detail": f"glyph {i + 1} of {len(page_glyphs)} from the left",
            }
    if len(shaped) != len(page_glyphs):
        extra = page_glyphs[n] if len(page_glyphs) > n else None
        return {
            "check": "failed",
            "reason": "count",
            "glyphs": n,
            "seq": extra["seq"] if extra else None,
            "expected": f"{len(shaped)} glyphs",
            "found": f"{len(page_glyphs)} glyphs",
            "detail": None if extra else f"shaping also draws {shaped[n].name} ({shaped[n].char})",
        }
    spaced = 0
    for i in range(1, n):
        a, b = shaped[i - 1], shaped[i]
        if a.word != b.word or a.run != b.run:
            continue
        pa, pb = page_glyphs[i - 1], page_glyphs[i]
        size = pb["size"] or 1.0
        # beyond the left glyph's width (the PDF's own, so layout widths rounded to a device or
        # letter spacing do not count): the font's offset (marks, kerning) and the page's
        font_gap = b.x - a.x - a.advance
        page_gap = (pb["_x"] - pa["_x"]) / size - (pa["displacement"] or 0.0) / (pa["size"] or 1.0)
        dy = (pb["_y"] - pa["_y"]) / size - (b.y - a.y)
        if abs(font_gap) <= TOLERANCE_EM and abs(dy) <= TOLERANCE_EM:
            # the font puts b right after a: a gap on the page is layout (justification spreads
            # letters that do not join), not text
            spaced += abs(page_gap) > TOLERANCE_EM
            continue
        if abs(page_gap - font_gap) > TOLERANCE_EM or abs(dy) > TOLERANCE_EM:
            return {
                "check": "failed",
                "reason": "position",
                "glyphs": n,
                "spaced": spaced,
                "seq": pb["seq"],
                "expected": f"offset {font_gap:+.3f}, {b.y - a.y:+.3f} em from the glyph on its left",
                "found": f"{page_gap:+.3f}, {(pb['_y'] - pa['_y']) / size:+.3f} em",
                "detail": f"off by {page_gap - font_gap:+.3f}, {dy:+.3f} em",
            }
    return {"check": "verified", "reason": None, "glyphs": n, "spaced": spaced}


def format_checks(checks: pl.DataFrame) -> str:
    """A summary: segments by result, and the first failures."""
    lines = [
        "segments: "
        + ", ".join(f"{n} {c}" for c, n in checks.group_by("check").len().sort("check").iter_rows())
    ]
    reasons = (
        checks.filter(pl.col("check") != "verified")
        .group_by("check", "reason")
        .len()
        .sort("len", descending=True)
    )
    for c, r, n in reasons.iter_rows():
        lines.append(f"  {c} ({r}): {n}")
    return "\n".join(lines)
