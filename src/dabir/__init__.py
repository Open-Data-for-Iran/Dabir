"""Dabir (دبیر): read Persian text out of PDFs correctly.

Dabir does not trust a PDF's ToUnicode map. It identifies each embedded font by its glyph shapes
against a bank of reference fonts, takes characters from the reference font, and builds the text a
reader sees from the glyphs' geometry (see ``docs/design/as-seen.md``). Every character records how it was
decided, and each line can be checked by drawing it again.

The pipeline, one module per level:

- ``pdf``: ``read_pdf`` gives the glyph records of a document: every drawn glyph with its font,
  code, outline key, position and ToUnicode text (kept as evidence only).
- ``bank``: ``Bank``, the reference fonts described glyph by glyph (``bank/``); ``collection``
  stores a source's font files in one Parquet file; ``outline`` computes outline keys.
- ``identify``: ``identify_fonts`` says which bank font drew each font of the PDF.
- ``triage``: ``font_report`` gives one verdict per font on its ToUnicode map (``sound``,
  ``broken``, ``suspect``, ``unchecked``, ``no map``), checking every entry against the bank.
- ``chars``: ``glyph_chars`` gives the character each glyph shows and its status (``shape``,
  ``manual``, ``proposed``, ``glyph-name``, ``tounicode``, ``unverified``, ``blank``);
  ``glyphnames`` decodes glyph names for fonts not in the bank; ``mapping`` holds glyphs mapped by
  hand.
- ``text``: ``page_lines`` gives words and lines in reading order, with spaces and half spaces.
- ``blocks``: ``page_blocks`` groups line segments into blocks (paragraphs, table cells).
- ``render``: ``check_lines`` is the render check: each segment's text, shaped with the bank font,
  must give the page's glyphs in the page's places.
- ``cli`` is the ``dabir`` command; ``serve`` is the local web viewer (``viz`` extra).

``read`` (``reading``) runs them all and returns a ``Reading`` with every level's tables.

Dabir does no OCR: glyphs it cannot identify are marked, not guessed.

The names in ``__all__`` are the public API; everything else may change. They are imported on first
use, so ``import dabir`` stays cheap.
"""

from __future__ import annotations

from importlib import import_module
from typing import TYPE_CHECKING, Any

__version__ = "0.0.1"

_PUBLIC = {
    "read": "reading",
    "Reading": "reading",
    "read_pdf": "pdf",
    "Document": "pdf",
    "Bank": "bank",
    "identify_fonts": "identify",
    "font_report": "triage",
    "glyph_chars": "chars",
    "Mapping": "mapping",
    "page_lines": "text",
    "Lines": "text",
    "page_blocks": "blocks",
    "Blocks": "blocks",
    "page_cells": "cells",
    "Cells": "cells",
    "check_lines": "render",
    "line_checks": "render",
}

__all__ = [  # noqa: RUF022 (pipeline order, not alphabetical)
    "__version__",
    "read",
    "Reading",
    "read_pdf",
    "Document",
    "Bank",
    "identify_fonts",
    "font_report",
    "glyph_chars",
    "Mapping",
    "page_lines",
    "Lines",
    "page_blocks",
    "Blocks",
    "page_cells",
    "Cells",
    "check_lines",
    "line_checks",
]
assert set(__all__) == {"__version__", *_PUBLIC}

if TYPE_CHECKING:
    from .bank import Bank
    from .blocks import Blocks, page_blocks
    from .cells import Cells, page_cells
    from .chars import glyph_chars
    from .identify import identify_fonts
    from .mapping import Mapping
    from .pdf import Document, read_pdf
    from .reading import Reading, read
    from .render import check_lines, line_checks
    from .text import Lines, page_lines
    from .triage import font_report


def __getattr__(name: str) -> Any:
    if name in _PUBLIC:
        value = getattr(import_module(f".{_PUBLIC[name]}", __name__), name)
        globals()[name] = value
        return value
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(_PUBLIC))
