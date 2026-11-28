# Map glyphs by hand

Dabir takes each glyph's character from a font it holds: one you supply (`--fonts`) or one that ships
with it. Two kinds of glyph are left over:

- glyphs **no font covers**: the PDF was made with a font nobody has, so the glyph's character comes
  from its name, from the PDF's own ToUnicode map, or from nowhere (`glyph-name`, `tounicode`,
  `unverified`);
- glyphs a font maps to **several characters**: B Nazanin Bold draws one glyph for 4, ٤ and ۴, and one
  for ي and ی. Dabir proposes one by rule and marks it `proposed`.

For both, a person can look at the glyph and say what it shows. That is a **mapping**: a CSV file,
one row per glyph shape. With it, those glyphs read as `manual`.

## In the viewer

```powershell
uv run --extra viz dabir serve --map my-mapping.csv
```

Open a PDF, go to **Fonts**, and pick a font. Under the glyphs, **Map them** shows the glyphs of that
font that need a character (the filter *Needs a character*). Click a glyph, type what it shows in
**What this glyph shows**, and press Enter: the entry is saved to the file at once, the document's
text is redone, and the next glyph is selected. Type code points for characters that are hard to
type or invisible: `U+200C` (half space), `U+0644 U+0627` (لا). **Remove** deletes an entry; *Mapped
by hand* lists the glyphs you have mapped, marked ✎.

Without `--map`, entries go to a file in the viewer's temporary folder; **Download CSV** saves it.

## Use it

```powershell
uv run dabir text FILE.pdf --map my-mapping.csv
```

In Python: `dabir.read(pdf, mapping="my-mapping.csv")`. `--map` works with `chars`, `text`, `check`
and `serve`, and together with `--fonts`.

## How it applies

The mapping is keyed by the glyph's outline key, so one entry serves that shape in every PDF and
every subset, whatever codes the PDF gives it. For each glyph:

| The fonts Dabir holds give the glyph | With a mapping entry |
|---|---|
| one character (`shape`) | the font's character stays; an entry that disagrees is noted in `rule` |
| several characters | the entry's character, `manual` (instead of `proposed`) |
| nothing (no font covers it) | the entry's character, `manual` (before the glyph's name and ToUnicode) |

## The file

| Column | Meaning |
|---|---|
| `key` | the glyph's outline key: what Dabir looks up |
| `char` | the character(s) it shows, as text or code points (`U+06CC`) |
| `note` | why, or anything worth keeping; it appears in the `rule` column |
| `font`, `glyph` | where it was entered (the PDF's font name, the glyph id): for people only |

```csv
key,char,note,font,glyph
e0c7d97e5469c73c,۱,Persian digit 1,ABCDEE+BNazanin,20
```

To find the glyphs to map without the viewer:

```python
import dabir
import polars as pl

r = dabir.read("FILE.pdf")
todo = (
    r.chars.filter(pl.col("char_status").is_in(["proposed", "glyph-name", "tounicode", "unverified"]))
    .group_by("key")
    .agg(pl.col("char").first(), pl.col("candidates").first(), pl.len().alias("uses"))
    .sort("uses", descending=True)
)
```

## The rules Dabir proposes by

For glyphs a font maps to several characters, until a mapping says otherwise, in this order:

1. A digit drawn in a Persian font is the Persian digit (۴, not 4 or ٤).
2. One glyph for an Arabic and a Persian letter (ي/ی, ك/ک, ة/ۀ) is the Persian letter.
3. Otherwise, the character the font's cmap gives.
4. Otherwise, the first candidate.

## Check an entry

Run the [render check](render-check.md). It cannot tell ۴ from ٤ when both are the same glyph, but an
entry that changes a letter's form or the word's shaping shows up as a `glyph` failure.
