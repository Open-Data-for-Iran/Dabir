# The render check

Dabir defines its text as the string that, drawn with the same font, looks like the page. That can
be tested without OCR: draw each line's text with the reference font and compare it with what the
page draws. A line that passes is `verified`.

## Run it

```powershell
uv run dabir check FILE.pdf --page 15
```

```powershell
uv run dabir check FILE.pdf --all --show 50 --out FILE-checks.parquet
```

```text
lines: 1 skipped, 31 verified
segments: 1 skipped, 97 verified
  skipped (unidentified): 1
```

Failed segments are printed after the counts (the first 20, or `--show N`), each with the glyph
where it went wrong and its text. In Python, `r.check()` gives one row per segment, and
`dabir.line_checks(r.check())` one row per line.

The check needs each font's file. The fonts that ship with Dabir have theirs (`dabir/fonts/`); for
any other font, supply its file with `--fonts DIR`. A segment
whose font file is missing is `skipped` with the reason `no-font-file`.

## What it compares

For each segment (a table cell, a column) of each line:

1. The segment's text is laid out with the Unicode bidi algorithm, as a renderer would. A number with
   separators inside it, such as `۱۲۳-۴۵۶۷`, is laid out as one number, left to right.
2. Runs of one direction and one font are shaped with HarfBuzz from the bank font's own file.
3. The shaped glyphs are compared with the page's, left to right: the same shapes (by outline key)
   in the same order, and, where the font itself places a glyph (a mark above a letter, a kerned
   pair), the same position within 0.02 em.

Spaces and half spaces are left out of the comparison; gaps between the letters of a word that the
font does not make (justification) are counted in `spaced`, not failed.

## Results

| `check` | `reason` | Meaning | Usual cause |
|---|---|---|---|
| `verified` | | the text draws the page | |
| `failed` | `glyph` | another shape is drawn at glyph `seq` | a wrong `manual` or `proposed` choice; a missed or extra half space, which changes a letter's form |
| `failed` | `count` | one side has more glyphs | a missing or extra character |
| `failed` | `position` | the shapes agree, but the font places a glyph elsewhere | a mark attached to the wrong letter; wrong order |
| `skipped` | `unidentified` | a font of the segment is not identified | the font is not in the bank |
| `skipped` | `no-font-file` | the bank font's file is not on this machine | `bank/fonts/` is missing |

`expected` and `found` say what shaping draws at the first difference and what the page draws there.

A line is `verified` when all its segments are, `failed` when any fails, and `skipped` otherwise.

## What it does not prove

- A `skipped` line is not wrong, only unchecked.
- The check compares shapes. Two characters drawn with the same glyph (the font's ۴ and ٤, for
  instance) pass either way: which one is right is for a [mapping](mapping.md) to say.
- It checks the order of glyphs within a segment, not the order of segments or blocks on the page.
