# Statuses

Dabir's rule: no character leaves without saying where it came from. Every glyph's `char_status`
records how its character was decided, from the most certain to the least.

## Decided by shape

The glyph's font is identified and the glyph matched a bank glyph by outline and width.

**`shape`**: the bank glyph stands for exactly one character. Most letters are this.

**`manual`**: a person said what the glyph shows, in a mapping ([Map glyphs by hand](../guides/mapping.md)):
for a glyph a font maps to several characters (4, ٤ and ۴ on one glyph), or one no font covers.

**`proposed`**: several candidates, and the choice is a rule's, not a person's. The `rule` column
says which rule. This is a guess, if usually a good one; a mapping turns it into `manual`.
A digit can be `proposed` without candidates: a PDF may embed a build of an identified font whose zero
is drawn a little otherwise than the bank's, so only its name, `zero`, is left. Where the identified
font draws a Persian digit under that name, Dabir reads ۰, not 0.

## Taken from the PDF

No bank glyph matched, so the PDF's own word is taken, from the more reliable source first.

**`glyph-name`**: the embedded font names its glyphs (`uni06F4`, `alefisolated`) and the name
decodes to a character. Names are hints: one font calls ﺂ `Hcircumflex`.

**`tounicode`**: the PDF's ToUnicode map, from a font whose map font triage found `sound` or
`unchecked` (below). Where the map names letter forms (ﻫ, ﻪ), they also show where a half space
stands, in `glyph-name` text too when the name gives no form (`uni0647`); a map of plain letters does not, and half spaces in such text are not found.

## Not verified

**`unverified`**: none of the above. The ToUnicode text is given so the line stays readable, but
nothing has checked it.

## Neither

**`blank`**: an empty glyph, such as a space. Its character is not decided by itself: spaces and
half spaces come from the gaps between glyphs.

## ToUnicode, checked

The PDF's ToUnicode text is compared with the character Dabir reads. Whether a disagreement means
the map is wrong depends on how sure that character is:

| `tounicode_check` | Meaning |
|---|---|
| `agrees` | ToUnicode names the character (one of the glyph's candidates) |
| `variant` | ToUnicode names another form of the same letter or digit (ي for ی, ٤ for ۴): a reader sees the same |
| `wrong` | ToUnicode names something else, and a font Dabir holds (or a person's mapping) says what the glyph is: a broken map caught in the act |
| `differs` | ToUnicode names something else than the glyph's name, and no font says which is right: two unverified sources disagree |
| `missing` | the PDF gives no text for the glyph |

In the HIES questionnaires, ToUnicode is `wrong` on about 4,400 to 8,000 glyphs in each of 1395,
1396, 1399, 1401 and 1402, and on none in the other years (counted before `variant` was told apart).

## Fonts: ToUnicode maps

Before any glyph is read, font triage judges each font's ToUnicode map as a whole: every entry,
drawn or not, is compared with the bank glyph its code draws.

| `verdict` | Meaning |
|---|---|
| `sound` | entries were checked against the bank, and none names another character |
| `broken` | at least one checked entry names another character than its glyph shows |
| `suspect` | the font is not in the bank, and its map gives one character to several glyphs |
| `unchecked` | the font is not in the bank, and nothing in its map looks wrong |
| `no map` | the PDF gives no ToUnicode map for the font |

A glyph's `tounicode` status needs a `sound` or `unchecked` font. A `variant` entry (Arabic yeh
where the bank knows Farsi yeh, an Arabic-Indic digit for a Persian one) is not counted as wrong:
the reader sees the same thing.

## Above the glyph

Lines count their unsure glyphs (`unsure`: `proposed` or `unverified`). Fonts have a status of their
own (`identified`, `partial`, `unidentified`, …), and lines and segments a render check (`verified`,
`failed`, `skipped`).
