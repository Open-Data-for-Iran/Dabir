# The viewer

The viewer is a local web app that shows what Dabir read, drawn over the page itself. Use it to see
why a word came out the way it did.

## Start it

```powershell
uv run --extra viz dabir serve
```

Then open <http://127.0.0.1:8765> and choose a PDF. `--port N` and `--host ADDRESS` change where it
listens; `--bank FOLDER` picks the bank. Uploads stay on your machine, in a temporary folder
(`dabir-serve-…` in the system's temp folder), and are not deleted when the server stops. Without a bank the viewer still shows glyph records, but no
characters, words, lines or blocks.

## Before you open a PDF

The top bar links three pages that need no document:

- **Read a PDF** (the start page): open or drop a PDF, and see the files opened since the server
  started. No PDF at hand? **Open the sample**: three pages of the HIES questionnaire of 1401, which
  ship with Dabir (broken ToUnicode maps, Latin fonts no bank holds, a dense table).
- **Bank**: what the font bank holds (fonts, families, glyph shapes) and where
  each source came from. Pick a font for its details and every glyph, drawn from the font file when
  it is on this machine, with the characters the glyph stands for, its letter forms, how they were
  reached (cmap or GSUB) and the other bank fonts that draw the same shape. Without a bank the page
  says how to build one.
- **Documentation**: these pages, rendered, with the sections of the [index](../index.md) on the
  left. It needs Dabir to run from its repository (the docs are not part of the package), and the
  Markdown renderer is loaded from cdnjs, as pdf.js is; without the network the page shows the
  Markdown source.

## Overview

Opening a PDF lands on its overview: the whole document at a glance, read once (a few seconds on a
long file).

- **Counts**: pages, fonts, glyphs shown, the share of characters decided by shape, words, lines and
  blocks.
- **Fonts**: a bar of identification statuses and one of font triage's verdicts on the ToUnicode
  maps, then the fonts to look at first (broken or suspect maps, unidentified fonts), most used
  first, each linked to the Fonts tab.
- **Characters**: a bar of how the glyphs shown got their characters (`shape` … `unverified`), and
  one of the PDF's ToUnicode text against the character read (`agrees`, `variant`, `wrong`, `differs`,
  `missing`). `differs` is amber, not wine red: the glyph's name and the PDF's map disagree and no
  font can say which is right.
- **The file**: hidden and duplicate glyphs, glyphs without an outline key, drawn rules, half
  spaces, right-to-left lines, and the reader's warnings about the file.
- **First lines** of the text, and a table with **one row per page**: glyphs, fonts, lines, words,
  blocks, unsure and unverified glyphs, ToUnicode `wrong`. Click a row to open the page.

## Pages

Each page is drawn with a box over every **glyph**, **word**, **line** or table **cell** (the
buttons above the page). Click a box for its record:

- a glyph: what the PDF stores (code, ToUnicode, font), what Dabir reads (character, status, form),
  its geometry, and the bank glyphs with the same outline;
- a word: its glyphs in reading order and its half spaces;
- a line: its segments and its text;
- a cell: its table, row and column, the rows and columns it spans, the sides drawn without a rule,
  and the text inside. Cells come from the drawn rules alone, so they show even without a bank.

**Colour by status** colours each box by how sure Dabir is; **Colour by font** gives each font its
own colour. The legend beside the page says what each colour means (green: decided by shape; amber:
a guess; wine red: not verified). The checkboxes above the page hide the boxes, the page image, or
the **rules**: the drawn lines Dabir found (table borders, underlines), which separate blocks.

The tabs on the right:

| Tab | Shows |
|---|---|
| Details | the record of the box you clicked |
| Text | the page's text in reading order |
| All glyphs | every glyph of the page as a list |
| Fonts here | the fonts this page uses |

Ctrl + scroll zooms; the arrows move between pages.

## Fonts

Every font of the document: which bank font it is and how many glyphs matched, font triage's
verdict on its ToUnicode map (`ToUnicode sound`, `ToUnicode broken`, `no ToUnicode`, …), and each
glyph it draws, shown from the font program embedded in the PDF, with the character Dabir reads for
it. Under each glyph, `map`
gives what the ToUnicode map says for it: green when the bank agrees, wine red when the map names
another character. Glyphs the map covers but the document never draws are shown too, with a dashed
border, so a broken map shows in full. Sort the glyphs by use, by character or by glyph id, or show
only the drawn ones, the problems, the glyphs whose map entry is wrong, the ones that need a
character, or the ones mapped by hand. **What this glyph shows**, beside a selected glyph, maps it by
hand: type the character and press Enter ([Map glyphs by hand](mapping.md)); `dabir serve --map FILE`
saves the entries to that file. Click a glyph to see
where it is used, and jump to that place on the page.

The first visit reads the whole document, which can take a few seconds on a long file.
