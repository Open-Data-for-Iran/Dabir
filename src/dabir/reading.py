"""One call from a PDF to its as-seen text: ``dabir.read``.

`read(path, bank)` runs the whole pipeline (docs/design/as-seen.md §4–§8) and returns a `Reading` that
holds every level's tables::

    import dabir
    import polars as pl

    r = dabir.read("questionnaire.pdf")  # with the fonts that ship with Dabir
    r = dabir.read("questionnaire.pdf", fonts="my-fonts")  # the PDF's own fonts first
    print(r.page_text(0))  # first page: blocks separated by blank lines
    r.report.filter(pl.col("verdict") == "broken")  # fonts whose ToUnicode map is wrong
    r.chars.filter(pl.col("char_status") == "unverified")  # glyphs nothing could check
    r.check()  # the render check, one row per line segment

Pages are counted from 0, as in every table. Each step is also a function of its own
(`read_pdf`, `identify_fonts`, `font_report`, `glyph_chars`, `page_lines`, `page_blocks`,
`check_lines`), for callers that want to stop early or change a step.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

import polars as pl

from .bank import Bank, has_bank
from .blocks import Blocks, page_blocks
from .cells import Cells, page_cells
from .chars import glyph_chars
from .identify import identify_fonts
from .mapping import Mapping
from .pdf import Document, read_pdf
from .text import Lines, page_lines
from .triage import font_report


@dataclass
class Reading:
    """What Dabir read out of one PDF, level by level."""

    doc: Document  # glyph records: doc.glyphs, doc.fonts, doc.page_info, doc.rules
    bank: Bank  # the bank it was read with
    fonts: pl.DataFrame  # one row per PDF font: which bank font drew it, and how sure (identify.py)
    report: pl.DataFrame  # font triage: one verdict per PDF font on its ToUnicode map (triage.py)
    chars: pl.DataFrame  # the glyph records with each glyph's character and its status (chars.py)
    lines: Lines  # lines, segments and words in reading order (text.py)
    blocks: Blocks  # paragraphs and table cells, in reading order (blocks.py)
    cells: Cells  # the rectangles the drawn rules enclose, and the segments inside (cells.py)
    _checks: pl.DataFrame | None = field(default=None, repr=False)

    @property
    def pages(self) -> int:
        """Pages in the file (not only the ones read)."""
        return self.doc.pages

    def page_text(self, page: int, *, lines: bool = False) -> str:
        """A page's as-seen text, page from 0: its blocks separated by blank lines, or with
        `lines=True` its lines, with a line's segments (table cells) separated by tabs."""
        return self.lines.page_text(page) if lines else self.blocks.page_text(page)

    @property
    def text(self) -> str:
        """The as-seen text of every page read, pages separated by a form feed."""
        return "\f".join(self.page_text(p) for p in sorted(self.doc.page_info["page"].to_list()))

    def check(self) -> pl.DataFrame:
        """The render check (render.py), one row per line segment; computed once. Segments whose
        fonts are unidentified, or whose bank font file is not on this machine, are `skipped`."""
        if self._checks is None:
            from .render import check_lines

            self._checks = check_lines(self.lines, self.chars, self.fonts, self.bank)
        return self._checks

    def write(self, out_dir: Path | str) -> None:
        """Write the identified fonts, the font report, the characters (every glyph record with its
        character), lines (with each line's render check), words, segments (with their block and
        cell), blocks, cells and checks as Parquet files into `out_dir`."""
        from .render import line_checks

        out = Path(out_dir)
        out.mkdir(parents=True, exist_ok=True)
        checks = self.check()
        self.fonts.write_parquet(out / "identified.parquet", compression="zstd")
        self.report.write_parquet(out / "font_report.parquet", compression="zstd")
        self.chars.write_parquet(out / "chars.parquet", compression="zstd")
        checks.write_parquet(out / "checks.parquet", compression="zstd")
        self.lines.lines.join(line_checks(checks), on=["page", "line"], how="left").sort(
            "page", "line"
        ).write_parquet(out / "lines.parquet", compression="zstd")
        self.lines.words.write_parquet(out / "words.parquet", compression="zstd")
        self.blocks.segments.join(self.cells.segments, on=["page", "line", "segment"], how="left").sort(
            "page", "line", "segment"
        ).write_parquet(out / "segments.parquet", compression="zstd")
        self.cells.cells.write_parquet(out / "cells.parquet", compression="zstd")
        self.blocks.blocks.write_parquet(out / "blocks.parquet", compression="zstd")


def read(
    path: Path | str,
    bank: Bank | Path | str | None = None,
    pages: Iterable[int] | None = None,
    fonts: Path | str | None = None,
    mapping: Mapping | Path | str | None = None,
) -> Reading:
    """Read a PDF to its as-seen text.

    `bank` is None for the fonts that ship with Dabir (`Bank.default()`, a handful of common
    fonts), a loaded `Bank` (reuse one across files), or a bank folder (its tables are built from
    its fonts on first use). `fonts` is a folder of the fonts the PDF was set with: they are tried
    first, the bank's after (`Bank.with_fonts`). `pages` limits reading to these pages, counted from
    0; by default every page is read. `mapping` is glyphs mapped by hand (a `Mapping`, or its CSV
    file): the character a person said a glyph shows, for glyphs no font settles (`mapping.py`).
    """
    if bank is None:
        bank = Bank.default()
    elif not isinstance(bank, Bank):
        bank_dir = Path(bank)
        if not has_bank(bank_dir):
            raise FileNotFoundError(
                f"no bank at {bank_dir}: no tables and no fonts under {bank_dir / 'fonts'}"
            )
        bank = Bank(bank_dir)
    if fonts is not None:
        bank = bank.with_fonts(fonts)
    doc = read_pdf(path, pages=pages)
    ident = identify_fonts(doc, bank)
    report = font_report(doc, bank, ident)
    if mapping is not None and not isinstance(mapping, Mapping):
        mapping = Mapping.load(mapping)
    chars = glyph_chars(doc, bank, ident, mapping=mapping, report=report)
    lines = page_lines(doc, bank, ident, chars)
    blocks = page_blocks(lines, doc.rules)
    cells = page_cells(doc.rules, blocks.segments)
    return Reading(
        doc=doc, bank=bank, fonts=ident, report=report, chars=chars, lines=lines, blocks=blocks, cells=cells
    )
