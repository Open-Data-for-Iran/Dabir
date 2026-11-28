# What Dabir does not read

Dabir reads only what a PDF stores: glyph codes, fonts and positions. Where that is not enough, it
says so rather than guessing.

## Scanned pages

A scanned page is a picture: it has no glyphs, so Dabir finds no text on it, and its `page_text` is
empty. Dabir does no OCR, in any form. The HIES questionnaires of 1363–1381 are scans like this.

Text drawn as plain paths (outlined text) is the same: there are no glyphs to read.

## Fonts the bank does not have

A font that is not in the bank is `unidentified`. Its glyphs are read, in this order, from:

1. the glyph names in the embedded font (`glyph-name`), which are often right but only hints;
2. the PDF's ToUnicode map, when the map looks sound (`tounicode`);
3. otherwise ToUnicode's text, unchecked (`unverified`).

The Latin fonts in the HIES questionnaires (Times New Roman, Arial, Calibri and others) are not in
the bank, so Latin text there takes this path. [Supply the font](bank.md#supply-the-fonts)
(`--fonts DIR`) to read it by shape.

## Fonts with nothing to compare

| Font status | Why |
|---|---|
| `not embedded` | the PDF names the font but does not include it, so there are no shapes |
| `not read` | a Type 1 or Type 3 font, or a font program Dabir could not parse |
| `no outlines` | the embedded font has only empty glyphs |

Their glyphs fall back as above.

## Layout beyond blocks

Dabir finds lines, the segments of a line (table cells, columns), blocks (paragraphs, cells) and the
cells that drawn rules enclose, with their row and column. It does not extract tables: it finds no
table drawn without rules, tells no header row from the body, names no columns, and joins no table
across a page break. Nor does it follow text that flows from one column into the next, or remove
headers and footers. Consumers that know their layout can regroup lines and cells from the tables.

## Other kinds of text

The text Dabir gives is **as seen**: what the page shows. Two other readings are not built yet:

- **as typed**: what the author's keyboard produced, which a ToUnicode map tries to record;
- **normalised for search**: ASCII digits, no tatweel, Arabic and Persian letters unified.

So Dabir writes ۱۴۰۳ when the page shows Persian digits and 1403 when it shows Latin ones, and keeps
tatweel (ـ) where it is drawn.

## Repaired PDFs

Dabir does not write PDFs. It cannot give you a copy with a corrected ToUnicode map.
