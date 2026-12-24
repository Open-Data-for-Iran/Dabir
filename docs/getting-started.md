# Getting started

Dabir (دبیر, "scribe") reads Persian text out of PDFs as a reader sees it on the page. It does not
trust the text a PDF says it holds. It identifies each font by its glyph shapes, takes characters from
a reference copy of that font, and marks every character it could not verify.

This page takes you from installing Dabir to the text of one page.

## Install

Dabir needs Python 3.11 or later.

```powershell
pip install dabir
```

The web viewer needs the `viz` extra: `pip install "dabir[viz]"`, then `dabir serve` (see
[the viewer](guides/viewer.md)).

The commands in these pages start with `uv run`, for a checkout of the repository. With Dabir
installed by pip, leave `uv run` out.

### From a checkout

This needs [uv](https://docs.astral.sh/uv/).

```powershell
git clone https://github.com/Open-Data-for-Iran/Dabir.git Dabir
```

```powershell
cd Dabir
```

```powershell
uv sync
```

`uv run --extra viz dabir serve` installs the `viz` extra and starts the viewer.

## The fonts Dabir reads with

Dabir identifies a PDF's fonts by their glyph shapes, against:

1. **the fonts you supply**: the fonts the PDF was made with, in a folder (`--fonts DIR`), tried first;
2. **the fonts that ship with Dabir**: a handful of the most common ones, installed with it:
   B Nazanin, B Mitra, B Lotus, B Zar, B Titr and B Yekan (in Borna Rayaneh's and MRT's builds) and
   Vazirmatn.

So a fresh install reads text set in those with nothing else. For anything else, **bring the fonts
the PDF was made with**:

```powershell
uv run dabir text FILE.pdf --fonts C:\path\to\fonts
```

Each font file is described the first time it is seen and cached. Its file also gives the render
check what it needs: without a font's file, its lines come out `skipped` with the reason
`no-font-file`. Whoever keeps a larger bank folder can read with it instead: `--bank FOLDER`
([The font bank](guides/bank.md#a-bank-folder)).

## Try it on the sample

Dabir ships a sample: three pages of the HIES questionnaire of 1401 (`dabir/samples/`), chosen because
they show most of what it does: fonts identified by shape, broken ToUnicode maps caught, Latin fonts
no bank holds, a dense table. In the viewer, **Open the sample** on the start page; in Python:

```python
from importlib.resources import files

import dabir

r = dabir.read(str(files("dabir").joinpath("samples", "hies-1401-sample.pdf")))
print(r.page_text(1))
```

## Read a page

```powershell
uv run dabir text questionnaire_1399.pdf --page 15
```

```text
بخش۰۱- هزینه‌های خوراکی خانوار در ماه گذشته

کد

شرح هزینه

طریق
تهیه
...
```

The text comes in **blocks**, separated by blank lines: a paragraph, a heading, or one table cell,
in reading order. `--lines` prints lines instead, with a line's segments (table cells) separated by
` | `:

```powershell
uv run dabir text questionnaire_1399.pdf --page 15 --lines
```

```text
بخش۰۱- هزینه‌های خوراکی خانوار در ماه گذشته
طریق | مقدار | قیمت واحد | هزینه
کد | شرح هزینه
...
```

This questionnaire's own text layer is broken: its ToUnicode map is wrong on thousands of glyphs, so
other PDF tools read `دو در لاوش` where the page shows `ده در بخش`. Dabir reads the shapes, so
the map does not matter.

## See how sure it is

```powershell
uv run dabir chars questionnaire_1399.pdf --page 15 --limit 12
```

```text
  seq        x        y  char   status      form      ToUnicode  check
    2   312.65    44.76  ه      shape       final     ه          agrees
    3   317.49    44.76  ح      shape       medial    ح          agrees
    ...
    7   298.25    44.76  ۱      proposed              1          agrees
```

Each glyph's `status` says how its character was decided: `shape` means the reference font draws
exactly this character, `proposed` means a rule chose between several (here ۱ over 1 and ١, because
the font draws Persian digits). [Statuses](concepts/statuses.md) lists them all.

## Check the result

```powershell
uv run dabir check questionnaire_1399.pdf --page 15
```

```text
lines: 1 skipped, 31 verified
segments: 1 skipped, 97 verified
  skipped (unidentified): 1
```

The render check draws each line's text again with the reference font and compares it with the page.
A `verified` line looks the same as the page, glyph for glyph. Here one segment is skipped because
its font is not in the bank. See [the render check](guides/render-check.md).

## From Python

```python
import dabir

r = dabir.read("questionnaire_1399.pdf", fonts="my-fonts")  # the PDF's own fonts, then the shipped ones
print(r.page_text(14))  # pages count from 0 in Python
```

[Use Dabir from Python](guides/python.md) shows the tables behind the text.

## Next

- [Extract text from the command line](guides/cli.md)
- [Use Dabir from Python](guides/python.md)
- [Read the output](guides/output.md): the tables, and what each status means
- [The viewer](guides/viewer.md): see every glyph's box and record on the page
- [What Dabir does not read](guides/limits.md)
