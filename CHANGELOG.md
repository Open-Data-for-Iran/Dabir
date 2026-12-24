# Changelog

What changed in each version of Dabir that a user would notice. Dabir follows
[semantic versioning](https://semver.org/); while it is at version 0, any release may change the
public API (`dabir.__all__`), and this file says when one does.

## 0.1.0 (not released yet)

The first version: Persian text read from PDFs by glyph shape, with every character's provenance.

### Reading

- **Glyph records** (`read_pdf`, `dabir glyphs`): every glyph a PDF draws, with its font, code,
  glyph id, outline key, position, ink box, visibility and the PDF's ToUnicode text. Damaged files
  are repaired with qpdf and read again. Glyphs wholly outside the clipping path are not visible, and
  stay out of the text.
- **Font identification** (`identify_fonts`, `dabir fonts`): each embedded font matched by its glyph
  shapes against the bank: `identified`, `partial` or `unidentified`.
- **Glyphs mapped by hand** (`mapping=`, `--map FILE`, `dabir.mapping.Mapping`): a CSV of outline key
  → character for glyphs no font settles (several candidates, or no font covers them), read as
  `manual`. It replaces the seen-as file and status. The viewer's Fonts page writes one: type what a
  glyph shows, Enter saves it (`dabir serve --map FILE`) and moves to the next.
- **Font triage** (`font_report`, `dabir fonts`): one verdict per font on its ToUnicode map,
  `sound`, `broken`, `suspect`, `unchecked` or `no map`, from every entry of the map checked against
  the bank glyph its code draws, drawn or not, with examples of the wrong entries (`--wrong`). A
  glyph nothing else decides takes its ToUnicode text only from a `sound` or `unchecked` font.
- **ToUnicode map entries** (`Document.maps`, `maps.parquet`): every entry of every font's own map,
  with the glyph its code draws.
- **Characters** (`glyph_chars`, `dabir chars`): each glyph's character from the bank font, with its
  status (`shape`, `manual`, `proposed`, `glyph-name`, `tounicode`, `unverified`, `blank`) and a
  check of the PDF's ToUnicode against it: `agrees`, `variant` (the same letter or digit in another
  form), `wrong` (a font says otherwise), `differs` (only the glyph's name says otherwise) or `missing`.
- **Words and lines** (`page_lines`): reading order from geometry, spaces and half spaces from the
  gaps between glyphs, right-to-left text with numbers and Latin words in logical order. A drawn
  column border splits a line into segments whatever the gap, so a table's code and the text in the
  next column stay apart.
  A number or code with separators inside it (`۱۲۳-۴۵۶۷`, `FO-۰۱-۱۷`) is written as it is drawn, left
  to right.
- **Blocks** (`page_blocks`, `dabir text`): paragraphs, headings and table cells, in reading order,
  separated by drawn rules where a table has them.
- **Cells** (`page_cells`, `r.cells`, `cells.parquet`): the rectangles a page's drawn rules
  enclose, with their table, row, column, the rows and columns they span, the sides drawn without a
  rule, and the segments inside; each segment's cell. Geometry only: not table extraction. The
  viewer's pages draw them (**Cells**).
- **The render check** (`check_lines`, `dabir check`): each segment's text, shaped with the bank
  font, compared with the page's glyphs; `verified`, `failed` or `skipped`.
- **One call** (`dabir.read`): the whole pipeline, returning a `Reading` with every level's tables.

### Fixed

- Persian numbers held a Latin zero (`۱۴0۳` for `۱۴۰۳`, in the budget laws of 1403 to 1405) where a PDF
  embeds a build of a B font whose zero is drawn otherwise than the bank's. A digit known only by its
  glyph's name is now the Persian one when the identified font draws it so, with status `proposed`.
- Short vowels, tashdid and tanwin split words (`مح مّد` for `محمّد`), hid half spaces, and a high tashdid
  could land on a line of its own. Gaps are now measured between letters, and marks go to their letter.
- Half spaces were lost in text read from ToUnicode alone (`دستگاههای` for `دستگاه‌های`, in the 1403
  budget law, set in Sahel): the letter forms the map names were dropped with the presentation forms.
  `form` now keeps them for `tounicode` characters, and for `glyph-name` ones whose name gives no
  form (`uni0647`), and half spaces and joins use them as they use the bank's.
- Fonts written inline in a page's resources, and fonts used only inside a form XObject, all had
  font number 0, which multiplied glyph rows in every join and lost their names and ToUnicode
  flags. Inline fonts now get negative numbers, one per distinct font; fonts in forms keep their
  object numbers.
- The viewer drew glyphs only for fonts listed in a page's own resources; it now draws them from the
  program read with the document.
- Glyphs far apart could be marked duplicates (`duplicate_of`) of one another and dropped from the
  text: the check for a glyph drawn twice filed glyphs on a grid whose spacing follows the font
  size, without the size in the key, so the same letter at two sizes could share a cell. Found on
  HIES 1401, where two letters of a heading vanished.
- `displacement` is now the glyph's own width from the PDF's widths. It was the length of the
  pen's movement, which includes the character and word spacing: a producer that sets right-to-left
  text with a negative character spacing made every glyph look followed by a space
  ("ا ستعلا جی").
- A filled path that draws many thin rectangles at once (a whole table's borders in one path, as
  in HIES 1393 and 1394) gave no rules: its box together is thick. Each subpath is now judged on its
  own.

### The bank

- **Fonts that ship with Dabir** (`Bank.default()`, the default everywhere): plain font files in
  `dabir/fonts/`, installed with the package: B Nazanin, B Mitra, B Lotus and B Zar (Regular and Bold),
  B Titr (Bold) and B Yekan (Regular), in Borna Rayaneh's and MRT's builds, and Vazirmatn (9 weights, SIL OFL 1.1). Reading no
  longer needs the repository's `bank/` folder; `--bank FOLDER` reads with one instead.
- A bank folder's tables are built from its collections on first use and rebuilt when its sources
  change; they are no longer committed. `dabir bank build` still builds them by hand.
- **Supplied fonts** (`dabir.read(..., fonts=DIR)`, `Bank.with_fonts`, `--fonts DIR` on `fonts`,
  `chars`, `text`, `check` and `serve`): the fonts a PDF was made with, described on the fly, cached
  by file hash, and tried before the default bank: a PDF font a supplied font draws is matched to
  it, the rest fall back to the bank (`layer`: `supplied` or `default`). Their files serve the render
  check.
- `dabir bank add`, `build`, `show`, `pack`, `export`, `info`; font files kept as collections, one
  Parquet file per source, with their provenance.

### Tools

- `dabir serve`: a local viewer showing every glyph, word and line over the page, and every font's
  glyphs with the characters Dabir reads (the `viz` extra). A PDF opens on its overview: fonts and
  their verdicts, how its characters were decided, its text and one row per page. Before any PDF is
  opened it shows the font bank (its sources, every font, each font's glyphs and the characters they
  stand for) and the documentation. The Fonts tab shows each font's triage verdict and, for every
  glyph its map covers, what the map says and whether the bank agrees.
- The `dabir` command line is built with [Typer](https://typer.tiangolo.com/): `--help` on any
  command lists its arguments, with provenance options in a group of their own; a usage error exits
  with 2.

### Sample

- `dabir/samples/hies-1401-sample.pdf`: three pages of the HIES questionnaire of 1401 (the year with
  the most broken ToUnicode maps), with its source; the viewer's start page opens it.

### Documentation

- Getting started, guides, concepts, and a reference generated from the code (`docs/`).
