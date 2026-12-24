<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/Open-Data-for-Iran/Dabir/master/docs/assets/icon-512-dark.png">
  <img src="https://raw.githubusercontent.com/Open-Data-for-Iran/Dabir/master/docs/assets/icon-512.png" width="96" height="96" alt="The Dabir icon: a page with the letter د on it, drawn as the bowl of a D">
</picture>

# Dabir

Dabir (دبیر, "scribe") reads Persian text out of PDFs correctly, or says
which part it could not verify. It is part of Open Data for Iran (داده‌ی باز برای ایران).

It is meant to be the one place where this is solved for the Open Data for
Iran projects. Today the same repair lives twice:

| Project | What it reads | How it repairs fonts |
|---|---|---|
| [HIESIR-Codebook](https://github.com/Open-Data-for-Iran/HIESIR-Codebook) | HIES questionnaires 1363–1403 | PyMuPDF glyphs, `glyph_db.json` (567 outline hashes) |
| Mostanad | SCI yearbooks, any uploaded PDF | playa-pdf + pdfium, `glyph_table.json` (493 hashes) |

The two tables share only 282 hashes, because the two projects hash outlines
differently. See **[docs/design/problem.md](https://github.com/Open-Data-for-Iran/Dabir/blob/master/docs/design/problem.md)** for the full problem.

## Install

Dabir needs Python 3.11 or later.

```powershell
pip install dabir
```

For the [viewer](#viewer) as well:

```powershell
pip install "dabir[viz]"
```

## Documentation

Start with **[Getting started](https://github.com/Open-Data-for-Iran/Dabir/blob/master/docs/getting-started.md)**, then see [the documentation](https://github.com/Open-Data-for-Iran/Dabir/blob/master/docs/index.md)
for guides (command line, Python, the output tables, the render check, the viewer, the bank) and the
concepts behind them.

```python
import dabir

r = dabir.read("FILE.pdf")  # add fonts="DIR" for the fonts the PDF was made with
print(r.page_text(0))
```

## Status

Phases 1 to 6 of [docs/design/as-seen.md](https://github.com/Open-Data-for-Iran/Dabir/blob/master/docs/design/as-seen.md) are written:

| Command | What it gives | Phase |
|---|---|---|
| `dabir bank build`, `bank add`, `bank show NAME` | the font bank | |
| `dabir glyphs FILE.pdf` | glyph records | 1 |
| `dabir fonts FILE.pdf` | which bank font drew each font of the PDF, and is its ToUnicode map sound | 2 |
| `dabir chars FILE.pdf` | the character of each glyph, and how it was decided | 3 |
| `dabir text FILE.pdf` | words and lines in reading order, then blocks such as table cells and paragraphs | 4, 5 |
| `dabir check FILE.pdf` | the render check: does the text, drawn with the bank font, look like the page? | 6 |

On the HIES questionnaires 1382–1403, 99.93% of the line segments the render check can test redraw
the page exactly; the rest point at the text's remaining errors (docs/design/as-seen.md §9a).

Tolerant outline keys (phase 7) are not written yet. The render check needs each font's file: the
fonts that ship with Dabir have theirs; for other fonts, supply them with `--fonts DIR`, or their
lines are `skipped`.

## Viewer

A local web app for inspecting what Dabir reads. Open a PDF, then:

- **Pages**: each page with a box over every glyph, word or line; click one for its record (a
  glyph's character and bank matches, a word's glyphs and half spaces, a line's segments). The
  Text tab shows the page's text in reading order. Words, lines and blocks need the bank.
- **Fonts**: every font of the document, which bank font it is, and each glyph it draws (shown
  from the embedded program) with the character Dabir reads; click a glyph to jump to where it is
  used.

```powershell
dabir serve
```

Then open http://127.0.0.1:8765. Uploads stay on your machine, in a temporary folder.

## Develop

In a checkout of the repository, with [uv](https://docs.astral.sh/uv/). There, write `uv run dabir`
for `dabir`, and `uv run --extra viz dabir serve` for the viewer.

```powershell
uv sync
```

```powershell
uv run pytest
```

```powershell
uv run ruff check
```

[CONTRIBUTING.md](https://github.com/Open-Data-for-Iran/Dabir/blob/master/CONTRIBUTING.md) lists every check a change must pass, the conventions, and how to
add fonts to the bank. [CHANGELOG.md](https://github.com/Open-Data-for-Iran/Dabir/blob/master/CHANGELOG.md) records what changed.

## Layout

| Path | What it is |
|---|---|
| `src/dabir/` | the library |
| `tests/` | tests; `-m corpus` ones need the PDFs |
| `corpus/` | test PDFs (not in git), listed in `corpus.csv` |
| `src/dabir/fonts/` | the fonts that ship with Dabir, a handful of common ones, described glyph by glyph on first use ([the font bank](https://github.com/Open-Data-for-Iran/Dabir/blob/master/docs/guides/bank.md)) |
| `docs/index.md` | the documentation: getting started, guides (`docs/guides/`), concepts (`docs/concepts/`) |
| `docs/reference/` | reference pages generated from the code by `docs/gen_reference.py` (do not edit) |
| `docs/design/problem.md` | what is broken and why, and what Dabir must do |
| `docs/design/engines.md` | PDF engines compared on our PDFs, and which one to build on |
| `docs/design/as-seen.md` | spec: the text as a reader sees it, from glyphs to characters, words and blocks |
| `docs/design/style.md` | style guide: the name, the icon, and what each colour of the viewer means |
| `docs/design/history.md` | how the font bank came to hold what it holds, decision by decision |
| `docs/assets/` | the icon, in every size and for light and dark |

## License

Dabir's code is MIT, see [LICENSE](https://github.com/Open-Data-for-Iran/Dabir/blob/master/LICENSE). The fonts that ship with it are not: Vazirmatn is under
the SIL Open Font License 1.1, and the B fonts carry no written licence
([Fonts and licences](https://github.com/Open-Data-for-Iran/Dabir/blob/master/docs/guides/bank.md#fonts-and-licences)).
