"""Font identification: which bank font drew each font of a PDF (docs/design/as-seen.md §5, phase 2).

`identify_fonts` gives one row per font object of a document. Its embedded program's glyphs, as
(outline key, advance) pairs without placeholders and blank glyphs, are matched against the bank;
the fonts tied at the top score form the `group` (for this subset they draw the same shapes) and
the member whose name is most like the PDF's `/BaseFont` is the one reported.

`bank_glyphs` then gives, for every glyph record, the bank glyph it is: same outline key and
advance, in the font chosen for its PDF font (a list, since a font can hold the same outline under
two glyph ids). That is what phase 3 turns into characters.

Status of a PDF font:

- `identified`: at least `MIN_SHARE` of its glyphs match one bank font;
- `partial`: some glyphs match, fewer than `MIN_SHARE`;
- `unidentified`: no glyph matches any bank font;
- `no outlines`: embedded, but nothing to compare (only `.notdef` or blank glyphs);
- `not embedded`, `not read` (a program kind or file Dabir cannot read: Type 1, Type 3, errors).
"""

from __future__ import annotations

from typing import Any

import polars as pl

from .bank import Bank, is_placeholder
from .pdf import Document, Program

MIN_SHARE = 0.95  # a font is identified when this share of its glyphs match one bank font
FEW_GLYPHS = 4  # fewer glyphs than this to compare: identified, but on weak evidence
CLOSE_SHARE = 0.9  # runners-up matching this share are searched for glyphs the chosen font lacks

FONT_ID_SCHEMA = {
    "font": pl.Int64,  # the PDF font: `font` in the fonts table
    "base_font": pl.String,  # the PDF's /BaseFont
    "program": pl.String,  # TrueType, OpenType, CFF, Type1, Type3 or empty (not embedded)
    "status": pl.String,  # identified, partial, unidentified, no outlines, not embedded or not read
    "bank_font": pl.String,  # the chosen bank font_id
    "family": pl.String,  # of the bank font
    "style": pl.String,
    "version": pl.String,
    "hits": pl.Int32,  # glyphs matched by outline and advance
    "total": pl.Int32,  # glyphs compared
    "share": pl.Float64,  # hits / total
    "weak": pl.Boolean,  # fewer than FEW_GLYPHS glyphs compared
    "group": pl.List(pl.String),  # every bank font with the top score
    "name_score": pl.Float64,  # how alike the chosen font's name and /BaseFont are (0 to 1)
    "close": pl.List(pl.String),  # other bank fonts matching at least CLOSE_SHARE, best first
    "layer": pl.String,  # supplied (a font given with --fonts) or default (the bank's own)
}


def program_pairs(prog: Program) -> list[tuple[str, int]]:
    """(outline key, advance) of every glyph of a program that is evidence of which font it is."""
    return [
        (key, adv)
        for name, key, adv in zip(prog.names, prog.keys, prog.advances, strict=True)
        if key and not is_placeholder(name)
    ]


def _status(font: dict[str, Any], prog: Program | None, pairs: list[tuple[str, int]]) -> str | None:
    if not font["program"]:
        return "not embedded"
    if prog is None or prog.error or not prog.names:
        return "not read"
    if not pairs:
        return "no outlines"
    return None


def identify_fonts(doc: Document, bank: Bank) -> pl.DataFrame:
    """One row per font object of the document: which bank font it is, and how sure that is."""
    cache: dict[tuple[str, str], Any] = {}  # (program SHA-256, /BaseFont) -> Identification | None
    rows = []
    for font in doc.fonts.iter_rows(named=True):
        prog = doc.programs.get(font["program_sha256"]) if font["program_sha256"] else None
        pairs = program_pairs(prog) if prog is not None else []
        row: dict[str, Any] = {
            "font": font["font"],
            "base_font": font["base_font"],
            "program": font["program"],
            "total": len(pairs),
            "group": [],
            "close": [],
        }
        status = _status(font, prog, pairs)
        if status is None:
            key = (font["program_sha256"], font["base_font"])
            if key not in cache:
                cache[key] = bank.identify(
                    pairs, font["base_font"], close_share=CLOSE_SHARE, prefer_share=MIN_SHARE
                )
            ident = cache[key]
            if ident is None:
                status = "unidentified"
                row["hits"] = 0
            else:
                info = bank.font(ident.font_id)
                status = "identified" if ident.share >= MIN_SHARE else "partial"
                row.update(
                    bank_font=ident.font_id,
                    family=info["family"],
                    style=info["style"],
                    version=info["version"],
                    hits=ident.hits,
                    group=list(ident.group),
                    close=list(ident.close),
                    name_score=round(ident.name_score, 3),
                    layer=ident.layer,
                )
            row["share"] = (row["hits"] / len(pairs)) if pairs else None
            row["weak"] = len(pairs) < FEW_GLYPHS
        row["status"] = status
        rows.append(row)
    return pl.DataFrame(rows, schema=FONT_ID_SCHEMA, orient="row")


def bank_glyphs(doc: Document, bank: Bank, fonts: pl.DataFrame) -> pl.DataFrame:
    """The document's glyph records with the bank glyphs each one is.

    `bank_gids` are the glyph ids with the same outline key and advance (within 1 unit) in
    `bank_font`: the font chosen for its PDF font, or, for a glyph that font lacks, the first of the
    runners-up (`close`) that has it, and then `from_close` is true. Null when its font is not
    identified or no candidate has such a glyph.
    """
    return match_bank(doc.glyphs, bank, fonts)


def match_bank(rows: pl.DataFrame, bank: Bank, fonts: pl.DataFrame) -> pl.DataFrame:
    """`rows` (any table with `font`, `key` and `advance`: glyph records, ToUnicode map entries)
    with `bank_font`, `bank_gids` and `from_close` added, as `bank_glyphs` describes them."""
    cands = (
        fonts.filter(pl.col("bank_font").is_not_null())
        .select("font", pl.concat_list(pl.col("bank_font"), pl.col("close")).alias("cand"))
        .explode("cand")
        .with_columns(pl.int_range(pl.len()).over("font").alias("rank"))
        .rename({"cand": "bank_font"})
    )
    g = rows.with_row_index("_row")
    found = (
        g.filter(pl.col("key").is_not_null())
        .select("_row", "font", "key", "advance")
        .join(cands, on="font")
        .join(
            bank.glyphs.select(
                pl.col("font_id").alias("bank_font"),
                "key",
                pl.col("gid").alias("bank_gid"),
                pl.col("advance").alias("bank_advance"),
            ),
            on=["bank_font", "key"],
        )
        .filter((pl.col("advance") - pl.col("bank_advance")).abs() <= 1)
        .filter(pl.col("rank") == pl.col("rank").min().over("_row"))
        .group_by("_row")
        .agg(
            pl.col("bank_font").first(),
            pl.col("bank_gid").sort().alias("bank_gids"),
            (pl.col("rank").first() > 0).alias("from_close"),
        )
    )
    chosen = fonts.filter(pl.col("bank_font").is_not_null()).select(
        "font", pl.col("bank_font").alias("_chosen")
    )
    return (
        g.join(found, on="_row", how="left")
        .join(chosen, on="font", how="left")
        .with_columns(pl.col("bank_font").fill_null(pl.col("_chosen")))
        .sort("_row")
        .drop("_row", "_chosen")
    )


def bank_candidates(rows: pl.DataFrame, bank: Bank) -> pl.DataFrame:
    """`rows` from `match_bank` with what their bank glyphs stand for: `candidates` (every
    character, as base letters, sorted), `forms` (the letter forms named) and `routes` (each
    character with the route that reaches it, [chars, via]). Null where there is no bank glyph."""
    g = rows.with_row_index("_crow")
    origins = (
        g.select("_crow", "bank_font", "bank_gids")
        .drop_nulls("bank_gids")
        .explode("bank_gids")
        .join(
            bank.glyphs.select(
                pl.col("font_id").alias("bank_font"), pl.col("gid").alias("bank_gids"), "origins"
            ),
            on=["bank_font", "bank_gids"],
        )
        .explode("origins")
        .drop_nulls("origins")
        .unnest("origins")
    )
    per = origins.group_by("_crow").agg(
        pl.col("chars").unique().sort().alias("candidates"),
        pl.col("form").filter(pl.col("form") != "").unique().alias("forms"),
        pl.concat_list("chars", "via").unique().alias("routes"),
    )
    return g.join(per, on="_crow", how="left").sort("_crow").drop("_crow")


def format_fonts(fonts: pl.DataFrame) -> str:
    """The identification table as aligned text."""
    lines = [f"{'font':>7}  {'PDF font':<32} {'status':<13} {'match':>9}  bank font"]
    for r in fonts.sort("status", "base_font").iter_rows(named=True):
        match = f"{r['hits']}/{r['total']}" if r["hits"] is not None else ""
        if r["bank_font"]:
            others = f"  (+{len(r['group']) - 1} with the same shapes)" if len(r["group"]) > 1 else ""
            weak = "  weak evidence" if r["weak"] else ""
            weak += "  (supplied)" if r["layer"] == "supplied" else ""
            bank = (
                f"{r['family']} {r['style']}, {r['version'] or 'no version'} [{r['bank_font']}]{others}{weak}"
            )
        else:
            bank = ""
        lines.append(f"{r['font']:>7}  {r['base_font'][:32]:<32} {r['status']:<13} {match:>9}  {bank}")
    counts = fonts.group_by("status").len().sort("len", descending=True)
    lines.append("")
    lines.append(", ".join(f"{n} {s}" for s, n in counts.iter_rows()))
    layers = fonts.drop_nulls("layer").group_by("layer").len().sort("layer", descending=True)
    if "supplied" in layers["layer"].to_list():
        lines.append("identified from: " + ", ".join(f"{n} {s} fonts" for s, n in layers.iter_rows()))
    return "\n".join(lines)
