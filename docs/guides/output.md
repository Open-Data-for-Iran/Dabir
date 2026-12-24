# Read the output

Dabir's output is a set of tables, one per level, from the glyphs drawn on the page up to blocks of
text. Each level points back to the one below, so any character can be traced to the glyph it came
from and the rule that decided it.

```
glyph records ─▶ fonts identified ─▶ characters ─▶ words, segments, lines ─▶ blocks
  read_pdf         identify_fonts      glyph_chars       page_lines            page_blocks
```

This page covers the columns you will use most. [Tables](../reference/tables.md) lists every column
of every table.

## Keys that join the tables

| Columns | Identify |
|---|---|
| `page` | a page, from 0 |
| `page`, `seq` | a glyph: its place in the page's content stream |
| `font` | a font of the PDF: its object number |
| `page`, `line` | a line, numbered top to bottom |
| `page`, `line`, `segment` | a segment of a line, in logical order |
| `page`, `block` | a block, in reading order |
| `bank_font`, `font_id` | a font of the bank (12 hex digits of its file's SHA-256) |

## Glyphs and characters (`chars`)

One row per glyph drawn, in content-stream order: the glyph records of `read_pdf` with the
character Dabir reads added.

| Column | Meaning |
|---|---|
| `char` | the character a reader sees |
| `char_status` | how it was decided: see below |
| `candidates` | every character the bank glyph can stand for |
| `form` | its letter form (`isolated`, `initial`, `medial`, `final`) when the bank knows exactly one; for a `glyph-name` or `tounicode` character, the form the PDF names |
| `rule` | for `proposed` and `manual`, the reason for the choice; for `shape`, a mapping that disagrees |
| `tounicode` | what the PDF's ToUnicode map says, kept as evidence only |
| `tounicode_check` | `agrees`, `variant` (the same letter or digit in another form), `wrong` (a font says the glyph is something else), `differs` (only the glyph's name disagrees with it) or `missing` |
| `key` | the glyph's outline key: a hash of its shape |
| `bank_font`, `bank_gids` | the bank glyph it matched |
| `visible`, `duplicate_of` | hidden glyphs and overprinted copies (fake bold) take no part in the text |
| `origin_x`, `origin_y`, `ink_x0` … `ink_y1` | its pen position and ink box, in points |

### Statuses

| `char_status` | Decided by | Sure? |
|---|---|---|
| `shape` | the bank glyph stands for exactly one character | yes |
| `manual` | several candidates, or no font covers it: a person's entry in a mapping (`--map`) | yes |
| `proposed` | several candidates, or a digit known only by its name in an identified font; a rule's choice, not yet confirmed by a person | a guess |
| `glyph-name` | no bank glyph; the embedded glyph's name decoded | the PDF's word |
| `tounicode` | no bank glyph or name; ToUnicode, from a font whose map looks sound | the PDF's word |
| `unverified` | none of the above; ToUnicode's text, unchecked | no |
| `blank` | an empty glyph (a space): spaces are decided from the gaps between glyphs | |

[Statuses](../concepts/statuses.md) explains each in more depth.

## Fonts (`fonts`, `identified.parquet`)

One row per font of the PDF.

| Column | Meaning |
|---|---|
| `status` | `identified`, `partial`, `unidentified`, `no outlines`, `not embedded` or `not read` |
| `bank_font`, `family`, `style`, `version` | the bank font that drew it |
| `hits`, `total`, `share` | glyphs matched by shape and width, out of those compared |
| `weak` | true when fewer than 4 glyphs could be compared |
| `group` | every bank font that draws these glyphs the same way |
| `layer` | `supplied` (a font given with `--fonts`, which comes first) or `default` (the bank's own) |

## Font report (`r.report`, `font_report.parquet`)

One row per font of the PDF: font triage's verdict on its ToUnicode map, from every entry of the
map checked against the bank glyph its code draws.

| Column | Meaning |
|---|---|
| `verdict` | `sound`, `broken`, `suspect`, `unchecked` or `no map` ([statuses](../concepts/statuses.md#fonts-tounicode-maps)) |
| `entries`, `checked` | map entries whose code draws an inked glyph; of those, the ones the bank could check |
| `agrees`, `variant`, `wrong`, `unchecked` | how the checked entries compare, and the ones it could not check |
| `duplicates` | characters the map gives to more than one glyph |
| `examples` | up to 8 wrong entries: code, glyph, the map's text, what the bank glyph stands for |

## Words, segments and lines

**Lines** (`r.lines.lines`, `lines.parquet`): `text` (segments joined by a tab), `direction` (`rtl`
or `ltr`), `angle`, `baseline`, box, `glyphs`, and `unsure`, the number of glyphs whose character is
`proposed` or `unverified`. `lines.parquet` also has `check`, the line's render check.

**Segments** (`r.lines.segments`, `segments.parquet`): the parts of a line separated by a gap wider
than four spaces, usually table cells. `text`, `size`, box; `segments.parquet` adds `block` and `cell`.

**Words** (`r.lines.words`, `words.parquet`): `text`; `after` (`space`, `segment` or `end`);
`zwnj`, the half spaces inside the word, and `narrow`, those drawn as a visible narrow gap; `seqs`,
the word's glyphs in logical order.

## Blocks

`r.blocks.blocks`, `blocks.parquet`: a paragraph, a heading or a table cell. `text` has its lines on
separate lines, `joined` has them joined by a space (for search), `members` lists its segments.

## Cells

`r.cells.cells`, `cells.parquet`: the rectangles a page's drawn rules enclose, one row per cell.
Rules that meet make a table; a cell is a square of the table's grid, or several when no rule
separates them. Cells come from the rules alone, not from the text, so a table drawn without rules
has none.

| Column | Meaning |
|---|---|
| `table`, `row`, `col` | the table on the page (top to bottom), and the cell's place in its grid: rows from the top, columns in the page's reading direction (from the right on a right-to-left page) |
| `rows`, `cols` | the grid rows and columns the cell spans |
| `x0` … `y1` | its box, on the rules' centre lines |
| `open` | sides no rule covers (`top`, `bottom`, `left`, `right`): the edge of a table drawn without its outer border |
| `segments`, `text` | the line segments inside (each goes to the cell that holds its centre), and their text |

`r.cells.segments` gives each segment's `cell`; `segments.parquet` has it as a column. Empty cells
(answer boxes, blank cells) are kept.

## Render checks

`r.check()`, `checks.parquet`: one row per segment. `check` is `verified`, `failed` or `skipped`;
`reason` says why. See [the render check](render-check.md).

## Coordinates

Positions are in points, on the page as displayed (rotation applied), origin at the lower left, y up.
See [coordinates](../concepts/coordinates.md).
