# Use Dabir from Python

## One call

```python
import dabir

r = dabir.read("FILE.pdf")  # add fonts="DIR" for the fonts the PDF was made with
print(r.page_text(0))
```

`dabir.read` runs every step and returns a `Reading`. Pages count from **0**, as in every table
(the command line counts from 1).

| `Reading` | What it is |
|---|---|
| `r.page_text(p)` | page `p` as blocks separated by blank lines |
| `r.page_text(p, lines=True)` | page `p` as lines, a line's segments separated by tabs |
| `r.text` | every page read, separated by a form feed (`\f`) |
| `r.pages` | pages in the file |
| `r.fonts` | one row per font of the PDF: which bank font drew it |
| `r.chars` | one row per glyph, with its character and status |
| `r.lines` | `r.lines.lines`, `r.lines.segments`, `r.lines.words` |
| `r.blocks` | `r.blocks.blocks`, and `r.blocks.segments` with each segment's block |
| `r.cells` | `r.cells.cells`, the table cells the drawn rules enclose, and `r.cells.segments` with each segment's cell |
| `r.doc` | the glyph records: `r.doc.glyphs`, `r.doc.fonts`, `r.doc.page_info`, `r.doc.rules` |
| `r.check()` | the render check, one row per segment (computed on first call) |
| `r.write(folder)` | the tables `dabir text --out` writes |

The tables are [polars](https://pola.rs/) data frames. [Read the output](output.md) describes them.

## Several files, or a few pages

Loading the bank takes a moment. Load it once and pass it to every call:

```python
from pathlib import Path

import dabir

bank = dabir.Bank.default().with_fonts("my-fonts")  # the shipped fonts, and the PDFs' own
for pdf in Path("pdfs").glob("*.pdf"):
    r = dabir.read(pdf, bank=bank, pages=[0, 1])  # only the first two pages
    pdf.with_suffix(".txt").write_text(r.text, encoding="utf-8")
```

`pages` reads only those pages, which is faster on a long file. `r.pages` is still the file's
page count.

The bank holds a handful of common fonts. To use the fonts a PDF was made with as well, pass their
folder: `dabir.read(pdf, fonts="my-fonts")`, or load them once with
`bank = dabir.Bank.default().with_fonts("my-fonts")`. Each file is described once and cached.

## Find what Dabir is not sure of

```python
import polars as pl

unsure = r.chars.filter(pl.col("char_status").is_in(["proposed", "unverified"]))
unsure.select("page", "seq", "char", "char_status", "tounicode")
```

Each line also counts its unsure glyphs:

```python
r.lines.lines.filter(pl.col("unsure") > 0).select("page", "line", "text", "unsure")
```

And the glyphs where the PDF's own ToUnicode map is wrong:

```python
r.chars.filter(pl.col("tounicode_check") == "wrong").select("page", "seq", "char", "tounicode")
```

## Words with their place on the page

```python
words = r.lines.words.explode("seqs").join(
    r.chars.select("page", "seq", "ink_x0", "ink_y0", "ink_x1", "ink_y1"),
    left_on=["page", "seqs"],
    right_on=["page", "seq"],
)
```

`seqs` lists a word's glyphs in logical order; each glyph has its ink box in points, origin at the
lower left of the page. See [coordinates](../concepts/coordinates.md).

## Step by step

`dabir.read` is these calls, which you can run yourself to stop early or change a step:

```python
from pathlib import Path

import dabir

bank = dabir.Bank.default().with_fonts("my-fonts")  # the shipped fonts, and the PDFs' own
doc = dabir.read_pdf("FILE.pdf")  # glyph records
fonts = dabir.identify_fonts(doc, bank)  # which bank font drew each PDF font
chars = dabir.glyph_chars(doc, bank, fonts)  # each glyph's character
lines = dabir.page_lines(doc, bank, fonts, chars)  # words and lines in reading order
blocks = dabir.page_blocks(lines, doc.rules)  # paragraphs and table cells
checks = dabir.check_lines(lines, chars, fonts, bank)  # the render check
```

`read_pdf` alone needs no bank.

## The public API

The names in `dabir.__all__` are the public API: `read`, `Reading`, `read_pdf`, `Document`, `Bank`,
`identify_fonts`, `glyph_chars`, `page_lines`, `Lines`, `page_blocks`, `Blocks`, `check_lines`,
`line_checks`. Anything else, including the modules' other functions, may change without notice
while Dabir is at version 0.
