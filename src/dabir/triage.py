"""Font triage: one verdict per font of a PDF, before any glyph is read (docs/design/as-seen.md §5.6).

A PDF's text breaks font by font: a producer writes one wrong ToUnicode map, and every glyph drawn
with that font comes out wrong. So the fonts are judged first, once each, and every glyph then
follows its font's verdict.

`font_report(doc, bank, fonts)` checks every entry of each font's own ToUnicode map (`Document.maps`),
whether or not its code is drawn: the code's glyph is matched to the bank glyph with the same outline
key and advance (in the bank font chosen by `identify_fonts`, or a close runner-up), and the map's
text is compared with the characters that bank glyph stands for. An entry:

- `agrees`: the map names one of them;
- `variant`: the map names another form of the same letter or digit (Arabic yeh for a glyph the bank
  knows as Farsi yeh, an Arabic-Indic digit for a Persian one): what a reader sees is the same;
- `wrong`: the map names something else. The broken map caught in the act: the 1399 B Nazanin Bold
  glyph drawn as ﺨ that ToUnicode calls و;
- `unchecked`: no bank glyph to compare with (the font is not identified, or lacks this glyph);
- `empty`: the map gives no text; `blank` / `no glyph`: the code draws an empty glyph or none.

The verdict:

| verdict | meaning |
|---|---|
| `sound` | entries were checked against the bank, and none is `wrong` |
| `broken` | at least `BROKEN_WRONG` checked entries name another character |
| `suspect` | nothing could be checked, and the map gives one character to several glyphs |
| `unchecked` | nothing could be checked, and nothing in the map looks wrong |
| `no map` | the font has no ToUnicode map of its own |

The report says nothing about what a glyph *is* (that is `chars.py`); it says how far the PDF's own
text can be trusted, font by font. `glyph_chars` uses it: a glyph nothing else decides takes its
ToUnicode text only from a `sound` or `unchecked` font.
"""

from __future__ import annotations

from typing import Any

import polars as pl

from .bank import Bank
from .chars import base_text, same_reading
from .identify import bank_candidates, match_bank
from .pdf import Document

BROKEN_WRONG = 1  # a font's map is broken when at least this many checked entries name another character
EXAMPLES = 8  # wrong entries kept per font, as examples

ENTRY_CHECKS = ("agrees", "variant", "wrong", "unchecked", "empty", "blank", "no glyph")
VERDICTS = ("sound", "broken", "suspect", "unchecked", "no map")

EXAMPLE = pl.Struct({"code": pl.Int64, "gid": pl.Int32, "tounicode": pl.String, "expected": pl.String})
REPORT_SCHEMA = {
    "font": pl.Int64,  # the PDF font: `font` in the fonts table
    "base_font": pl.String,  # the PDF's /BaseFont
    "status": pl.String,  # from identify_fonts: identified, partial, unidentified, no outlines...
    "bank_font": pl.String,  # the bank font chosen for it, if any
    "family": pl.String,  # of the bank font
    "style": pl.String,
    "tounicode": pl.Boolean,  # the font has a ToUnicode map of its own
    "entries": pl.Int32,  # map entries whose code draws an inked glyph
    "checked": pl.Int32,  # of those, the ones compared with the bank (agrees + variant + wrong)
    "agrees": pl.Int32,  # the map names a character the bank glyph stands for
    "variant": pl.Int32,  # the map names another form of the same letter or digit
    "wrong": pl.Int32,  # the map names something else
    "unchecked": pl.Int32,  # no bank glyph to compare with
    "duplicates": pl.Int32,  # characters the map gives to more than one glyph (spaces left out)
    "drawn": pl.Int32,  # glyphs the document draws with the font
    "verdict": pl.String,  # sound, broken, suspect, unchecked or no map
    "examples": pl.List(EXAMPLE),  # up to EXAMPLES wrong entries: code, glyph, map text, bank characters
}
ENTRY_SCHEMA = {
    "font": pl.Int64,  # the PDF font
    "code": pl.Int64,  # the character code (the CID for Type0 fonts)
    "gid": pl.Int32,  # the glyph it draws
    "key": pl.String,  # that glyph's outline key
    "tounicode": pl.String,  # the map's text for it
    "candidates": pl.List(pl.String),  # what the bank glyph stands for (null without one)
    "check": pl.String,  # agrees, variant, wrong, unchecked, empty, blank or no glyph
}


def entry_check(tounicode: str | None, outline: str | None, candidates: list[str] | None) -> str:
    """How one map entry compares with the bank: see ENTRY_CHECKS."""
    if outline != "ink":
        return "blank" if outline == "blank" else "no glyph"
    text = base_text(tounicode or "").replace("�", "")
    if not text.strip():
        return "empty"
    if not candidates:
        return "unchecked"
    if text in candidates:
        return "agrees"
    if any(same_reading(text, c) for c in candidates):
        return "variant"
    return "wrong"


def map_entries(doc: Document, bank: Bank, fonts: pl.DataFrame) -> pl.DataFrame:
    """Every ToUnicode map entry of the document, checked against the bank (ENTRY_SCHEMA)."""
    if doc.maps.height == 0:
        return pl.DataFrame(schema=ENTRY_SCHEMA)
    m = bank_candidates(match_bank(doc.maps, bank, fonts), bank)
    checks = [
        entry_check(t, o, c)
        for t, o, c in zip(m["tounicode"], m["outline"], m["candidates"].to_list(), strict=True)
    ]
    return m.with_columns(check=pl.Series(checks, dtype=pl.String)).select(list(ENTRY_SCHEMA))


def _verdict(r: dict[str, Any]) -> str:
    if not r["tounicode"]:
        return "no map"
    if r["wrong"] >= BROKEN_WRONG:
        return "broken"
    if r["checked"]:
        return "sound"
    return "suspect" if r["duplicates"] else "unchecked"


def font_report(doc: Document, bank: Bank, fonts: pl.DataFrame) -> pl.DataFrame:
    """One row per font of the document: how far its ToUnicode map can be trusted (REPORT_SCHEMA)."""
    entries = map_entries(doc, bank, fonts)
    counts = {
        r["font"]: r
        for r in entries.group_by("font")
        .agg(
            (pl.col("check").is_in(["agrees", "variant", "wrong", "unchecked", "empty"]))
            .sum()
            .alias("entries"),
            pl.col("check").is_in(["agrees", "variant", "wrong"]).sum().alias("checked"),
            *((pl.col("check") == c).sum().alias(c) for c in ("agrees", "variant", "wrong", "unchecked")),
        )
        .iter_rows(named=True)
    }
    # a character given to several glyphs (by glyph id, or code when there is no program)
    who = pl.coalesce(pl.col("gid").cast(pl.Int64), pl.col("code"))
    dups = dict(
        doc.maps.filter(pl.col("tounicode").str.strip_chars() != "")
        .group_by("font", "tounicode")
        .agg(who.n_unique().alias("n"))
        .group_by("font")
        .agg((pl.col("n") > 1).sum().alias("d"))
        .iter_rows()
    )
    examples: dict[int, list[dict[str, Any]]] = {}
    for r in entries.filter(pl.col("check") == "wrong").sort("font", "code").iter_rows(named=True):
        ex = examples.setdefault(r["font"], [])
        if len(ex) < EXAMPLES:
            ex.append(
                {
                    "code": r["code"],
                    "gid": r["gid"],
                    "tounicode": r["tounicode"],
                    "expected": " ".join(r["candidates"] or []),
                }
            )
    drawn = dict(doc.glyphs.group_by("font").len().iter_rows())
    ident = {r["font"]: r for r in fonts.iter_rows(named=True)}
    rows = []
    for f in doc.fonts.iter_rows(named=True):
        fid = f["font"]
        c = counts.get(fid, {})
        i = ident.get(fid, {})
        row = {
            "font": fid,
            "base_font": f["base_font"],
            "status": i.get("status"),
            "bank_font": i.get("bank_font"),
            "family": i.get("family"),
            "style": i.get("style"),
            "tounicode": f["tounicode"],
            **{k: c.get(k, 0) for k in ("entries", "checked", "agrees", "variant", "wrong", "unchecked")},
            "duplicates": dups.get(fid, 0),
            "drawn": drawn.get(fid, 0),
            "examples": examples.get(fid, []),
        }
        row["verdict"] = _verdict(row)
        rows.append(row)
    return pl.DataFrame(rows, schema=REPORT_SCHEMA, orient="row")


def format_report(report: pl.DataFrame, examples: bool = False) -> str:
    """The triage report as aligned text: one line per font, then counts by verdict; with
    `examples`, each broken font's wrong entries."""
    from .bank import readable

    order = {v: i for i, v in enumerate(("broken", "suspect", "unchecked", "no map", "sound"))}
    lines = [f"{'font':>7}  {'PDF font':<32} {'verdict':<10} {'checked':>9} {'wrong':>6}  bank font"]
    rows = sorted(report.iter_rows(named=True), key=lambda r: (order.get(r["verdict"], 9), r["base_font"]))
    for r in rows:
        checked = f"{r['checked']}/{r['entries']}" if r["tounicode"] else ""
        wrong = str(r["wrong"]) if r["tounicode"] else ""
        bank = f"{r['family']} {r['style']} [{r['bank_font']}]" if r["bank_font"] else (r["status"] or "")
        lines.append(
            f"{r['font']:>7}  {r['base_font'][:32]:<32} {r['verdict']:<10} {checked:>9} {wrong:>6}  {bank}"
        )
        if examples and r["examples"]:
            for e in r["examples"]:
                expected = " or ".join(readable(c) for c in e["expected"].split(" "))
                lines.append(
                    f"{'':>9}code {e['code']:<6} glyph {e['gid'] if e['gid'] is not None else '-':<5} "
                    f"map says {readable(e['tounicode'] or ''):<8} bank glyph is {expected}"
                )
    counts = report.group_by("verdict").len().sort("len", descending=True)
    lines.append("")
    lines.append("ToUnicode maps: " + ", ".join(f"{n} {v}" for v, n in counts.iter_rows()))
    return "\n".join(lines)
