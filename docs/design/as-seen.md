# As-seen text: from glyphs to characters, words and blocks

**Status:** Accepted and built, 2026-11-28: phases 1 to 6, each with an "As built" section saying what was built and measured. · **Applies to:** `src/dabir/` · **Builds on:** [problem.md](problem.md),
[engines.md](engines.md) · **Evidence:** HIES questionnaires 1382, 1388, 1395, 1398, 1399, 1402
(HIESIR-Codebook `data/pdf/`) and B Nazanin Bold build 1379.

> A design record, written while building Dabir. To use Dabir, start with [the documentation](../index.md).

## 1. Goal

Dabir can produce several extractions from one PDF. This spec defines the one we want first:
**the text exactly as a reader sees it in a PDF viewer**, built up in three levels:

```
glyph ──identify──▶ character ──space──▶ word ──line──▶ line ──group──▶ text block
```

The definition, which every rule below follows from:

> The as-seen text is the Unicode string that, shown by an ordinary text renderer with the same
> font, looks the same as the page.

Every character, word, line and block also records **why** it is what it is, so a wrong result can
be traced to the glyph and the rule that produced it.

## 2. Out of scope

- **OCR**, in any form. Dabir works only from what the PDF stores: glyph codes, fonts, positions.
  A glyph it cannot identify is marked `unverified`, never guessed from pixels. Scanned pages
  (HIES 1363–1381) and text drawn as plain paths have no glyphs, so Dabir reports that the page
  has no text layer and stops there.
- **Other extractions.** "As typed" (what the author's keyboard produced, which ToUnicode tries to
  record) and "normalised for search" (ASCII digits, no tatweel, Persian letters unified) are
  separate outputs, derived later from the same glyph records.
- **Tables and layout beyond blocks.** Blocks are found (§8), but table structure, columns that
  flow into each other and headers/footers are left to consumers (HIESIR `parse`, Mostanad layout).
- **Writing repaired PDFs.**

## 3. Facts this design rests on

Measured on the questionnaires, not assumed:

1. **The page stores glyphs, not characters.** A content stream says "font F8, 11.04 pt, at
   (215.57, 184.22), draw codes 3, 138, 122, 93…". Drawing uses the font program; text extraction
   uses the optional ToUnicode map. Every engine trusts ToUnicode, so on 1399 all eight engines
   tested return the same wrong text ([engines.md §3.2](engines.md)).
2. **The shapes are always right.** The page looks right, so the outlines are right. The B Nazanin
   Bold embedded in 1388, 1395, 1398, 1399 and 1402 matches the standalone font (build 1379) on
   every drawn glyph: same outline, same advance width. In 1399 its ToUnicode is wrong on 45 of 138
   glyphs, and 28 characters are the target of more than one code.
3. **One glyph can stand for several characters.** B Nazanin Bold draws one glyph for 4, ٤ and ۴,
   one for ة and ۀ, one for ك and ک, one for ي and ی: 21 shared glyphs in all. What the glyph
   *looks like* picks one of them: Persian digits, ۀ, ک, ی.
4. **Spacing is regular and measurable.** On pages 11–40 of 1399, every glyph sits exactly at the
   previous glyph's advance (pen gap 0 ± 0.012 em). The ink gap separates cleanly by kind:

   | Boundary | Pairs | Ink gap (em) |
   |---|---|---|
   | joined letters | 10,959 | −0.037 to −0.021 (joining strokes overlap) |
   | after a letter that can't join (ا د ر و …), no space | 7,291 | +0.026 to +0.090 (side bearing) |
   | one space glyph | 3,240 | +0.25 to +0.32 |
   | dual-joining letter left open, no space (ZWNJ) | 2 | – |

   Nothing falls between 0.09 and 0.25 em. This document has no half spaces: its typists used full
   spaces.
5. **Font names and glyph names are hints, not facts.** Subset prefixes change (`ABCDEE+`,
   `CHJOAE+`), names vary (`B Nazanin,Bold`, `BNazanin,Bold`), some fonts have none (`TTE…t00` in
   1382), and the standalone font calls one glyph `Hcircumflex` for ﺂ. The PDF subset's own glyph
   names in 1399 are right where its ToUnicode is wrong.

## 4. Level 0: glyph records

Dabir reads each page into glyph records, in content-stream order, from playa-pdf, with the font
program read by fontTools ([engines.md §5](engines.md)). One record per drawn glyph:

| Field | Meaning |
|---|---|
| `page`, `seq` | page index, position in content order |
| `font` | the PDF font object (object number), its `/BaseFont`, subtype, encoding |
| `code`, `gid` | the character code and, through `CIDToGIDMap` or the font's cmap, the glyph id |
| `origin` | pen position on the baseline, in page space |
| `size`, `matrix` | font size and the full text-to-page matrix (scaling, rotation, skew) |
| `advance` | the advance width in page units, from the font program (cross-checked with `/W`) |
| `ink` | the outline's bounding box in page units (empty for blank glyphs) |
| `visible` | false for render mode 3, glyphs outside the crop box, fully clipped, or white on white |
| `tounicode` | what the PDF's ToUnicode gives, kept as one piece of evidence |
| `actual_text` | the `/ActualText` of an enclosing marked-content span, if any |

Rules:
- **Invisible glyphs** are kept in the records but take no part in as-seen text.
- **Overprinted duplicates** (the same glyph drawn again within 0.05 em, a common fake bold) count
  as one glyph.
- **Type3 fonts** and fonts without an embedded program have no outlines to match; their glyphs go
  straight to §6.4 and are `unverified` unless a glyph name or `/ActualText` settles them.

### 4.1 As built (phase 1, 2026-11-28)

`dabir.pdf.read_pdf` ([pdf.py](../../src/dabir/pdf.py)) returns three polars tables: **glyphs** (the
fields above, with `key` and `advance` from the embedded program and `displacement` from the PDF's
widths), **fonts** (object number, `/BaseFont`, subtype, encoding, ToUnicode present, program kind
and SHA-256) and **pages** (displayed size, `/Rotate`, user-to-page matrix). `dabir glyphs FILE.pdf`
prints a page, `--out DIR` writes the tables as Parquet.

- **Space.** Coordinates are page space as displayed: `/Rotate` applied, origin lower left, y up. The
  crop box is moved into that space before the visibility test (playa reports boxes unrotated).
- **Clipping.** playa reads past `W` and `W*`, so Dabir keeps the clip itself, as the bounding box of
  each clipping path (and each form's `/BBox`) intersected with the one in force. A glyph whose ink box
  is wholly outside is not visible. The true clip lies inside its box, so this never hides a glyph that
  shows; it misses one hidden only by a slanted or curved clip, or by text used as a clip (render modes
  4 to 7). Found on 1403, page 62: a table cell draws two digits far outside its own clip, over the
  footer. The same stray digits were in 1399, 1401 and 1402. A visible glyph is never the duplicate of a
  hidden one: 1401 and 1402 draw some text twice, under two clips.
- **Code to glyph id.** Type0: `CIDToGIDMap` (read once per font; playa re-parses a map stream on
  every access, which made 1403 take 271 s instead of 4 s). Simple TrueType: `/Encoding` names, then
  the (3,0) cmap at `code` or `0xF000 + code` (1382's `TTE…` fonts), then (1,0), then (3,1).
- **Advance vs displacement.** Producers round `/W` widths, typically 1–5 units off the font's own
  advance, and the pen moves by `/W`. Positions follow `displacement`; `advance` serves
  identification.
- **Damaged files.** When playa cannot read a file as written (cross-reference table, font
  dictionaries), qpdf (pikepdf) rewrites it and it is read again; the result says `repaired`. HIES
  1393 and 1394 need this: playa loses their Times font dictionaries, falls back to default widths,
  and every glyph after one of them on a line drifts by up to 12 pt.
- **Check against pdfium** (22 questionnaires, 1382–1403, 1.52 million characters): 99.6% of
  pdfium's characters have a glyph of ours with the same box within 0.1 pt (pdfium's top edge is a
  control-point box, about 0.1 pt above the outline). The rest are in fonts that are not embedded,
  which have no outline to box. Non-blank glyph counts agree within 0.5%; our extra rows are the
  space glyphs pdfium merges. Every glyph of an embedded TrueType font gets a glyph id. Median
  3.1 s per questionnaire, 6.8 s for the two that are repaired.

### 4.2 As built: font numbers (2026-11-28)

A font's `font` number joins every table. It was the object number found through the page's own
font resources, and 0 when none was found, which happened in two cases: a font dictionary written
inline in the resources, and a font used only inside a form XObject. Every such font then shared
the number 0, and the joins multiplied glyph rows (a test PDF with three inline fonts gave 36 rows
for 12 glyphs). Fonts were also told apart by `id()` of playa's font objects, which playa makes
anew on every page for inline fonts, so a freed id could be reused by another font.

Now the number is the object number playa loaded the font from (its font cache is keyed by it,
wherever the font is used); an inline font gets a negative number, one per distinct inline font
(same subtype, name, encoding, program and ToUnicode map), however many pages draw it. Font
objects are held for the whole read, so no id is reused.

## 5. Font identification

The fonts on a page are identified against a **reference pool**: complete font files, collected
once and kept outside git (most are commercial, e.g. Borna Rayaneh's B series). What is committed
is the **reference index** derived from them (§5.4).

### 5.1 Glyph keys

Each glyph outline, in the PDF subset and in every reference font, gets a key:

1. **Exact key:** decompose composites, scale to 1000 units per em, round to integers, start each
   contour at its lowest-leftmost point, orient contours consistently, sort them, then hash. This
   is what matched B Nazanin Bold exactly across five years.
2. **Tolerant key** (phase 7): sample N points evenly along each contour after the same
   normalisation, and compare by mean point distance; or compare 64×64 rasters. Used only for
   glyphs the exact key misses, and every match records its distance.

The advance width is checked alongside the outline: equal widths (after scaling) are required for a
match. It is cheap and, in the evidence so far, never differs between true matches.

### 5.2 Matching a font

For each embedded font program (not each `/BaseFont` name; one name can be two subsets, as in 1397):

1. Rank candidate reference fonts by name similarity (prefix removed, spaces, commas and style words
   normalised), then by exact-key hits.
2. A candidate **matches** when at least 95% of the subset's drawn glyphs match it (outline and
   width) and none of the rest contradicts it (matches a different glyph in the same font).
3. Record the match: reference font, build, share matched, tolerant matches and their largest
   distance.

The threshold is a starting value; phase 2 calibrates it on the whole questionnaire set, including
negative pairs (B Nazanin vs B Nazanin Bold, B Lotus, B Mitra) that must not match.

### 5.3 When no reference font matches

The font is reported as `unidentified` with its name, producer and glyph count, so it can be added
to the pool. Its glyphs fall back to §6.4.

### 5.4 The reference index (the font bank)

Built by `dabir bank build` into two Parquet tables, a local cache since 2026-11-28, not committed ([The font bank](../guides/bank.md)):

- `bank/fonts.parquet`, one row per font file: family, style, version string, created date, vendor,
  units per em, space advance, file hash, source;
- `bank/glyphs.parquet`, one row per glyph: exact key, advance, every code point the cmap maps to it,
  and every origin (characters, form, route) from the cmap and from GSUB walked backwards;
- seen-as decisions in `bank/curated/seen_as.csv`, by outline key, so one decision covers every build
  with that shape;
- no outlines, font files, copyright or trademark text; name fields carrying contact details are
  blanked.

The font files themselves are kept, privately, as **collections**: one Parquet file per source
(`bank/fonts/<source>.parquet`), each file's bytes with its hash and original path, and the source's
provenance in the file's metadata. `bank/sources.csv` lists every source and whether it is built
into the default bank (`in_bank`), so a source can be kept for comparison without changing the
tables. `dabir bank add`, `pack`, `info` and `export` handle them.

**Since 2026-11-28 the default bank holds Borna Rayaneh's own 40 B fonts** (bornaray.com,
Build 1379, files of 2000) **and the 647 fonts of MRT / Win2Farsi's "384 Farsi Fonts" pack** (2014,
from the Wayback Machine); see [The font bank](../guides/bank.md). The questionnaires were set with
modified copies: B Mitra Bold and B Lotus Bold there draw 4, 5, 6 as Persian digits, Borna's files
draw them as Arabic-Indic digits (٤ ٥ ٦), checked by drawing both. So a digit's seen-as character
must come from its shape, per glyph and per build, never from a rule like "Persian font, Persian
digit" (§6.2). With Borna's files alone, 697 of 1,144 font objects are identified (809 before) and
97.9% of drawn glyphs get a bank glyph (98.2%); the lost glyphs fall back to glyph names. The MRT
pack holds the builds the questionnaires were set with: with it, 810 are identified, 5 partial,
98.22% of drawn glyphs get a bank glyph, and the digits come out Persian by shape.

First build (2026-11-28): 620 fonts from the soft98 Persian collection and the Fontyab B Nazanin Bold.
Against the HIES questionnaires 1380–1403, 816 embedded TrueType programs match a bank font on every
glyph, including 1382's nameless `TTE…t00` fonts (Nazanin Bold, Titr Bold). Unmatched: Windows fonts
not in the bank (Times New Roman, Arial, Calibri, Cambria, Microsoft Sans Serif) and a few `TTE` fonts
in 1382 and 1386. Several builds share most shapes but differ in a few glyphs (B Mitra Bold matches a
subset on 114 glyphs, its sibling build on 111), so identification must report every font at the top
score, and "same shapes" is measured by overlap, not by one digest over all glyphs.

### 5.5 As built (phase 2, 2026-11-28)

[identify.py](../../src/dabir/identify.py): `identify_fonts(doc, bank)` gives one row per font object;
`bank_glyphs(doc, bank, fonts)` adds to every glyph record the bank glyph(s) it is. `dabir fonts
FILE.pdf` prints the table (`--out DIR` writes it and the matched glyphs as Parquet).

- **Evidence** is the whole embedded program, not only the glyphs drawn: every glyph with an outline,
  as (key, advance), without `.notdef` (its plain box exists in many unrelated fonts) and blank glyphs.
- **Status**: `identified` at ≥ 95% of glyphs matching one bank font (`weak` when fewer than 4
  glyphs could be compared), `partial` below that, `unidentified` with no match; `not embedded`,
  `no outlines` and `not read` say why there was nothing to compare.
- **Group and choice.** All fonts at the top score form the `group`; the member whose family + style
  is most like `/BaseFont` (subset tag, case, punctuation and "Regular" removed) is reported. The name
  only chooses inside the group; it never overrides shapes.
- **Runners-up.** Other bank fonts matching ≥ 90% are kept as `close`. A glyph the chosen font lacks
  is taken from the first runner-up that has it (`from_close`). Needed for HIES 1396: its B Nazanin
  matches the *Nazanin Regular* build on 148 of 149 glyphs, and its isolated alef (drawn 2,080
  times) is the *2  Nazanin* build's: the PDF used a build the bank does not hold exactly.
- **Results** (22 questionnaires, 1382–1403): of 1,144 font objects, 809 identified, 1 partial, 82
  unidentified (Latin Windows fonts, 2 small `TTE` fonts in 1382), 16 with no outlines, 236 not
  embedded. 98.2% of the 1.54 million drawn glyphs with an outline get a bank glyph; every year but
  1382 is at 99.6–100%. 1382 is at 43%: most of its text is drawn in `TTE19FF6E8t00`, a Persian font
  the bank lacks (10 of its 133 glyphs match B Nazanin Regular). Identification takes about 0.1 s
  per questionnaire once the PDF is read.

### 5.6 Font triage (as built 2026-11-28)

A PDF's text breaks font by font: one wrong ToUnicode map makes every glyph of its font come out
wrong. So the fonts are judged first, each once, and every glyph then follows its font's verdict.
[triage.py](../../src/dabir/triage.py): `font_report(doc, bank, fonts)`; `dabir fonts` prints it.

- **Evidence.** Every entry of each font's own ToUnicode map (`Document.maps`), drawn or not. The
  entry's code gives a glyph; the glyph is matched to the bank as drawn glyphs are (same key and
  advance, in the chosen bank font or a runner-up); the map's text is compared with what the bank
  glyph stands for: `agrees`, `variant` (Arabic yeh for Farsi yeh, an Arabic-Indic digit for a
  Persian one: what a reader sees is the same), `wrong`, or `unchecked` without a bank glyph.
- **Verdict.** `sound` (checked, nothing wrong), `broken` (at least one wrong entry), `suspect`
  (nothing checkable, and one character given to several glyphs, the mark of the broken maps in the
  corpus, problem.md class 3), `unchecked` (nothing checkable, nothing suspicious), `no map`.
- **Use.** `glyph_chars` takes a glyph's ToUnicode text as `tounicode` only from a `sound` or
  `unchecked` font. Before, the test was the duplicate-target rule over the drawn glyphs alone, so a
  map that was wrong without giving one character twice was trusted.
- **Why every entry.** Only drawn glyphs were checked before, so a broken map showed only where a
  broken glyph happened to be drawn. The whole map is the font's evidence, as the whole program is
  for identification.
- **Shown.** The viewer's Fonts tab gives each font its verdict, each glyph the map's text in the
  colour of its check, and the never-drawn glyphs the map covers (dashed), with a filter for the
  wrong ones. A demo PDF embedding B Nazanin twice, once with four letters swapped in the map, gives
  `sound` 211/211 and `broken` with exactly those four entries.

On the HIES questionnaires (with the fonts that ship with Dabir, 2026-11-28; an earlier note here
wrongly said they were not on this machine): broken maps in 1395 (7 fonts), 1396 (2), 1399 (7), 1401
(14) and 1402 (6), none in the other years. The sample that ships with Dabir is three pages of 1401.

## 6. Level 1: glyph → character

### 6.1 Candidates

For a glyph in an identified font, the candidate characters come from the reference font:

1. its cmap entries, read backwards (glyph → every code point that maps to it);
2. the GSUB rules that produce it, walked backwards, for presentation forms and ligatures (a lam-alef
   glyph gives ل + ا);
3. nothing else.

Each candidate keeps its **joining form** (isolated, initial, medial, final), which §7 needs.

### 6.2 Seen-as

When a glyph has several candidates, the as-seen character is the one whose standard appearance
the glyph has. It is a property of the reference glyph, decided **once per glyph per font** and
stored in the index:

- Dabir proposes it: digit shapes are classified Persian, Arabic-Indic or Latin by comparing 4, 5 and
  6 (where the styles differ) against the font's own digits; letter pairs (ك/ک, ي/ی, ة/ۀ) by the
  presence of the distinguishing mark (hamza stroke, dots, yeh above).
- A person confirms each proposal. B Nazanin Bold needs 21 decisions: ۰–۹, ۀ, ک, ی and their
  forms, and `·` for the middle dot.

The as-seen character is the **base letter** of the chosen candidate (خ, not the medial form ﺨ):
the renderer chooses forms itself.

### 6.3 Status

Every character gets one status:

| Status | Meaning |
|---|---|
| `shape` | identified font, exactly one candidate (most letters) |
| `seen-as` | identified font, several candidates, the confirmed seen-as choice |
| `learnt` | unidentified font, the glyph's key is in the learnt table (§6.4) |
| `glyph-name` | unidentified font, decoded from the glyph name |
| `tounicode` | unidentified font, ToUnicode passed the checks of problem.md §5 (layer 1) |
| `actual-text` | taken from `/ActualText` |
| `unverified` | none of the above; ToUnicode's value is output and flagged |

The PDF's ToUnicode is recorded next to every character. Where the font is identified and
ToUnicode names a character **outside** the candidates (glyph `four` mapped to ۱), the record is
flagged `tounicode-wrong`: that is how broken maps are measured, page by page.

**As built (2026-12-25): digits known by name.** The budget laws of 1403 to 1405 embed builds of B
Nazanin and B Mitra whose zero has an outline no bank font has. Only its name, `zero`, was left, which
gave `۱۴0۳`. Where the PDF's font is identified and the bank font's glyph of that name also stands for
the Persian digit, that digit is now taken, as `proposed` (`named_digits`). The render check still fails
such a line: the bank's zero is not the shape on the page.

### 6.4 Fallbacks for unidentified fonts

In order: the learnt outline table (today's HIESIR and Mostanad tables, rebuilt with the exact key
of §5.1), glyph names (HIESIR's `glyph_name_to_text`, already needed for 1382), ToUnicode if its
checks pass, else `unverified`.

### 6.5 As built (phase 3, 2026-11-28)

[chars.py](../../src/dabir/chars.py): `glyph_chars(doc, bank, fonts)` adds `candidates`, `form`,
`char`, `char_status`, `rule` and `tounicode_check` to every glyph record (after phase 2's bank
glyphs). `dabir chars FILE.pdf --page N` prints a page; `--out DIR` writes `chars.parquet`.
[glyphnames.py](../../src/dabir/glyphnames.py) decodes glyph names.

- **Statuses** as §6.3, plus `proposed` (several candidates, a rule's choice not yet confirmed by
  a person) and `blank` (empty glyphs and spaces, left to phase 4). There is no learnt table yet:
  the fallbacks are glyph names, then ToUnicode from a font whose map gives no character to two
  glyphs, else `unverified`.
- **Proposal rules** (until `bank/curated/seen_as.csv` holds decisions): a digit drawn in a Persian
  font is the Persian digit; one glyph for an Arabic and a Persian letter (ي/ی, ك/ک, ة/ۀ) is the
  Persian letter; otherwise the cmap's character over GSUB origins. Across the questionnaires these
  cover 122 distinct outline keys in 13 bank fonts: that is the whole confirmation workload.
- **ToUnicode check** only where the PDF has a text source: a ToUnicode map, or a simple font's
  named encoding (WinAnsi, MacRoman, `/Differences`). Without one (Identity-H without ToUnicode,
  1382's symbolic fonts) playa's text is its own guess and the check says `missing`. The fonts table
  now records the PDF's own `/ToUnicode` only; playa builds a map from the font's cmap otherwise.
  Glyph names that decode to private-use code points (symbol fonts) and U+FFFD say nothing.
- **Results** (22 questionnaires): ToUnicode is `wrong` on 4,376–4,921 glyphs in each of 1395, 1396,
  1399 and 1402 (the years HIESIR repairs) and on **7,993 in 1401**, a year HIESIR treats as clean:
  its B Nazanin maps the ۰ glyph to "1" and the ۲ glyph to "0" (checked by rendering: a printed
  "۰۱" reads "11"). Every other year has no wrong ToUnicode. 1382 is now read mostly by shape
  (15,534 glyphs) and glyph names (25,708: its unbanked Persian font has usable names), with 94
  unverified. 2–8 s per questionnaire, almost all of it reading the PDF.

### 6.6 As built: glyphs mapped by hand (2026-11-28)

[mapping.py](../../src/dabir/mapping.py). The fonts Dabir holds give glyphs their characters; for the
rest, a person says what a glyph shows, in a **mapping**: a CSV of outline key → character (`key`,
`char`, `note`, and where it was entered), passed with `--map FILE` or `mapping=`. It replaces the
seen-as file (`bank/curated/seen_as.csv`, which held no decisions): seen-as was a hand mapping
limited to glyphs with several candidates. Order: a glyph with one candidate keeps it (a mapping that
disagrees is noted in `rule`); one with several, or none, takes the mapping's character, status
`manual` (before glyph names and ToUnicode). Entries are keyed by shape, so one serves every PDF and
subset. The viewer's Fonts page maps glyphs: type what a glyph shows, Enter saves the entry to the
`--map` file, redoes the document's characters (the glyph records are kept) and moves to the next
glyph that needs one.

## 7. Level 2: words

Glyphs are grouped into lines first (§8.1); within a line, neighbours are compared in visual order.
For a left glyph A and the glyph B to its right:

```
pen gap = B.origin.x − (A.origin.x + A.advance)        (page units, along the baseline)
s       = the font's space advance at this size         (from the reference index, else the subset)
```

A space glyph contributes its advance to the gap and is otherwise dropped.

### 7.1 Spaces

| Pen gap | As seen |
|---|---|
| < 0.5 s | same word |
| 0.5 s to 4 s | one space |
| > 4 s, or a positioning jump on the same baseline | a separation; the line splits into segments (§8.2) |

Runs of space glyphs (used to fill lines in the questionnaires) are one gap. The thresholds are
fractions of the font's own space width, so they carry over to other fonts and sizes, and stretched
spaces in justified text stay spaces.

The ink gap is a cross-check: for each pair, the reference font predicts the ink gap with no space
(overlap for joined letters, side bearings otherwise). A pen gap of about 0 whose ink gap disagrees
with the prediction is flagged.

### 7.2 Half spaces (ZWNJ)

A ZWNJ is output between B (read first) and A when all hold:
- the pen gap is below 0.5 s;
- B is a dual-joining letter drawn in final or isolated form, so it could have joined and did not;
- A is a letter.

Forms come from the identified glyph (§6.1), never from ToUnicode. After a letter that cannot join
(ا آ د ذ ر ز ژ و), a ZWNJ changes nothing visible, so as-seen text leaves it out.

A **narrow gap** (pen gap between 0.05 s and 0.5 s at such a boundary: a narrow space, or a space set
in a tiny size) is output as ZWNJ and the gap is recorded on the word boundary, so the render check
(§9) treats it as a known deviation.

**As built (2026-12-24): forms from ToUnicode.** Where a character is itself read from ToUnicode
(`tounicode`: no bank font, name or mapping), its form now comes from there too. The map must say so:
a presentation form names its own form, and a plain letter counts as isolated only when the same map
names a joined form of that letter and gives the plain one to a single glyph. The next letter must not
be named medial or final. For joins (§7.3), it must be named one of them. Unverified characters get no form.
The case is the 1403 budget law, set in Sahel, whose map names ﻫ, ﻬ and ﻪ but the isolated heh as ه.
Measured on 46 PDFs (15 budget volumes, 24 HIES questionnaires, the 7 corpus extracts): the two copies
of that law gain 1,913 half spaces each and change in nothing else; the text of the other 44 is
unchanged. A map that names plain letters only still gives no half spaces.

**As built (2026-12-24): glyph names without a form.** A name such as `uni0647` gives the letter and
no form, so the isolated heh of the same law's second Sahel build still gave no half space. Where the
name gives no form and a trusted map names the same letter, the form is taken from the map by the
rule above, and the same check on the next letter now holds for every `glyph-name` character. The two
copies of the law gain 584 more half spaces each. 64 other PDFs (13 budget volumes, 44 HIES
questionnaires, the 7 extracts; every page, every third or every twelfth) read the same. What stays
joined is printed joined: `دستگاههای` on PDF page 151, with ﻫ and ﻬ.

**As built (2026-12-25): marks.** A combining mark (a short vowel, tashdid, tanwin) is no neighbour for
a gap. Gaps were measured from the glyph before, mark or not, and a mark's origin lies inside its
letter's width, so the rest of the letter looked like a space: `مح مّد`. Gaps are now measured between
letters, and each mark then goes to the letter whose width covers its ink, also when it is raised above
the line's baseline tolerance (up to `MARK_RISE_EM`), as a tashdid over a lam is. The spacing forms of
marks (ﱢ) lose the space Unicode writes them with. `tests/test_roundtrip.py` draws words with marks in
two fonts and reads them back.

### 7.3 Joins

Joined letters are confirmed by their forms (B initial or medial, A medial or final). A pair whose
forms say "joined" but whose pen gap says "space" is flagged, not silently resolved.

### 7.4 Other characters

- **Tatweel** (ـ) is visible ink: kept as seen.
- **Lam-alef** ligature glyphs give ل then ا (§6.1).
- **Brackets** are output as the logical character, so a renderer mirrors them correctly in RTL:
  the glyph drawn at the visual right end of an RTL parenthetical is the opening bracket.

## 8. Level 3: lines and text blocks

### 8.1 Lines

Glyphs belong to the same line when their baselines are within 0.2 em of each other (larger font
wins) and their direction (from the matrix) is the same. Superscripts and subscripts (`Ts`, a raised
baseline in a smaller size) join the line they sit on.

### 8.2 Order within a line

1. Split the line at separations (§7.1) into segments.
2. Within a segment, sort glyphs by x.
3. Decide the paragraph direction from the letters: right-to-left if Arabic-script letters outnumber
   Latin ones.
4. Build the logical string: for a right-to-left segment, take words from right to left; inside a
   run of Latin letters or digits, keep left-to-right order. Persian digits are bidi class EN, so a
   correct string never reverses a number.
5. Order segments by the same direction.

The visual order comes from geometry only. The engine's own reordering is not used (playa returns
raw content order), so nothing is reversed twice.

### 8.2a As built (phase 4, 2026-11-28)

[text.py](../../src/dabir/text.py): `page_lines(doc, bank, fonts, chars)` returns lines (page, line,
direction, angle, baseline, box, segments, text with segments joined by a tab, count of glyphs whose
character is proposed or unverified), words (segment, word, text, what follows it, half spaces and
narrow ones, glyph seqs) and each glyph's place. `dabir text FILE.pdf --page N` prints a page
(`--all`, `--out DIR` for Parquet).

- **Frame.** Glyphs are grouped by writing angle (from the text matrix) and laid out in that
  angle's rotated frame, so rotated text needs no special case.
- **Gaps** use the glyph's `displacement` (the PDF's width), so they work for unbanked and
  unembedded fonts too. The space width comes from the bank font, else the program's `space` glyph,
  else the median width of the font's drawn spaces, else 0.25 em.
- **Bidi.** Visual order reversed for an RTL line, then each left-to-right run turned back; neutral
  characters take the direction of their neighbours, separators between digits stay in the number;
  brackets in RTL runs are mirrored.
- **Check against HIESIR-Codebook** (its "as printed" item descriptions, 1383–1403, 27,954 rows, by
  the Dabir lines inside each item's table row): 83.0% identical; 10.8% contained in Dabir's text
  (the row band also holds other cells); 3.9% equal once digits, tatweel and "…" are normalised
  (HIESIR writes ASCII digits and drops tatweel; Dabir writes what is drawn); 2.3% other. Of those,
  most sampled cases are punctuation spacing ("و. ." against "و..."). The years with broken maps
  (1395, 1396, 1399, 1401, 1402) score the same as the clean ones.
- Found on the way: 1386's unidentified Latin fonts name their glyphs with single letters (`V`,
  `H`, `S`); glyph names now fall back to the Adobe Glyph List (`fontTools.agl`).

### 8.3 Text blocks

Lines are grouped into blocks when consecutive lines (top to bottom):
- overlap horizontally by at least half the narrower line;
- are no further apart than 1.5 × the line height;
- share font size within 10%.

A segment boundary that repeats at the same x on consecutive lines (a table column) splits blocks.
Blocks are ordered top to bottom, then by paragraph direction across columns. This is deliberately
simple; consumers that know their layout (HIESIR's questionnaire grids) can regroup lines themselves.

### 8.3a As built (phase 5, 2026-11-28)

[blocks.py](../../src/dabir/blocks.py): `page_blocks(lines, doc.rules)` returns blocks (page, reading
order, box, number of lines, `text` with its lines on separate lines, `joined` with them joined by a
space, and its member segments) and each segment's block. `dabir text` now prints blocks separated
by blank lines (`--lines` for the line view); `--out` also writes `segments.parquet` and
`blocks.parquet`.

- **The unit is the segment**, not the line: one table line holds several cells, and a wrapped cell
  continues in the segment below it. Phase 4 now records each segment's span, baseline and size.
- **Continuation** as specified above (nearest segment above, ≤ 1.8 em, half overlap, start edge or
  centre within 1.5 em, sizes within 15%), plus two rules the questionnaires needed:
  - a **horizontal rule** drawn between the two baselines across half the segment's width ends the
    block, so table rows separate while a cell's wrapped lines stay together. [pdf.py](../../src/dabir/pdf.py)
    now records each page's rules (`Document.rules`): thin filled rectangles (how Word draws borders)
    and straight stroked segments (closepath edges included, so all four sides of a stroked box),
    with pieces of one line (a border drawn cell by cell) merged when their centre lines are within
    1 pt and they touch or overlap within 1 pt, then kept when at most 2 pt thick and at least 5 pt long;
  - a segment does not continue one that **spans several cells** of its line, or the reverse
    (a heading over table columns).
- **Order**: blocks whose vertical extents overlap form a band; bands top to bottom, blocks right to
  left in a band on a right-to-left page.
- **Check against HIESIR-Codebook** (27,954 item descriptions, 1383–1403): 89.5% equal one Dabir
  block exactly, 4.0% more once digits and tatweel are normalised (93.5% in all); 4.2% sit inside a
  bigger block (in 1383–1385 the item code is printed so close to its description that both are one
  segment); 5 are split over two blocks; 2.3% differ, almost all in dots after "و": HIESIR has
  "و .." or "و. ." where the page shows three evenly spaced dots, as Dabir reads them (checked by
  rendering). About 5–11 s per questionnaire for everything from reading the PDF to blocks.

## 9. The render check

Because as-seen means "renders the same", each line can be checked without OCR, when its fonts are
identified:

1. Apply the Unicode bidi algorithm to the line's logical string.
2. Shape it with HarfBuzz using the reference font at the page's size.
3. Compare with the glyph records: the same glyph ids in the same visual order, and origins within
   0.02 em after accumulating advances and the recorded gaps (§7.1, §7.2).

A line that passes is `verified`. A mismatch names the first glyph that differs, which points to the
cause: a wrong seen-as choice, a missed ZWNJ, a wrong order. The check is skipped, and the line
marked so, when a font is unidentified.

### 9a As built (phase 6, 2026-11-28)

[render.py](../../src/dabir/render.py): `check_lines(lines, chars, fonts, bank)` returns one row per
segment of every line (`check`: `verified`, `failed` or `skipped`; `reason`; the first glyph that
differs, what shaping expected there and what the page draws); `line_checks` rolls them up per line
(`failed` if any segment fails, `verified` if all pass, else `skipped`). `dabir check FILE.pdf
--page N` prints the counts and the failed segments (`--all`, `--out FILE.parquet`); `dabir text
--out DIR` also writes `checks.parquet` and adds each line's check to `lines.parquet`.

It differs from the plan above in four ways:

- **Per segment, not per line.** A line's segments (table cells) are checked separately, each with
  its own bidi paragraph, since a renderer never lays them out as one string.
- **Outline keys, not glyph ids.** Shaped glyphs are compared with the page's by outline key, so a
  subset's renumbered glyph ids do not matter. Blank glyphs, spaces and ZWNJs are left out of the
  comparison; the gaps they make are §7.1 and §7.2's business.
- **Positions only where the font moves a glyph.** Origins are compared in em, within 0.02 em,
  between neighbours of one word and one shaping run, and only where the font itself places the
  next glyph (mark offsets, kerning, cursive attachment). Where the font simply puts the next glyph
  after the previous one, a gap on the page is layout: justification spreads the letters of a word
  where they do not join, and producers round widths. Those gaps are counted (`spaced`), not failed.
- **Runs with the whole segment as context.** Runs of one bidi level and one bank font are shaped
  with HarfBuzz from the bank font's own file, with the rest of the segment as context, so joining
  across a font change is right.

`failed` gives the reason: `glyph` (another shape is drawn there), `count` (one side has more
glyphs) or `position` (same shapes, but the font places a glyph elsewhere than the page does).
`skipped` gives `unidentified` (a font of the segment is not identified) or `no-font-file` (the bank
font's file is not on this machine: the collections are not in git). Bidi levels come from
python-bidi (its Python implementation, which gives every character's level), shaping from
uharfbuzz.

**What it found in the text, and fixed in [text.py](../../src/dabir/text.py):**

- *Number order.* The logical order comes from the bidi algorithm itself (`visual_to_logical`): the
  guess a reader expects (Latin words and numbers kept left to right) is kept when the algorithm
  lays it out as the page; otherwise the algorithm's reordering is inverted until it does. A guess
  the search gives up on is never used, since its digits may be mixed up: each stretch between
  Persian letters is then solved by itself, and one with no order stays as drawn.
- *Numbers with separators* (decided 2026-12-24). A number or code with separators inside it and no
  spaces (`۱۲۳-۴۵۶۷`, `۲۱-۰۲-FO-۰۱-۱۷`; `NUMBER_SEPARATORS`) is one number, written as drawn. By the
  algorithm alone, a `-` between two numbers after Persian letters does not join them (rules W2, W4),
  so it would draw the text `۴۵۶۷-۱۲۳` that way; Dabir followed it at first, which broke identifiers.
  Text and render check both lay such a number out as one unit (`one_number`), so a plain renderer
  may show it with its parts the other way round. The cost: a range typed in Persian order is
  written as drawn too. 1401's "(۰۱- ماه گذشته و ۰۲-۱۲ ماه گذشته)", months 02 to 12, is drawn, and
  now read, ۱۲-۰۲. Table numbers too: the 1403 budget law draws table 22-3 as ۳-۲۲, and so it is
  read. An exception for two short numbers was considered and rejected: the page does not say which
  is meant (the 1405 law draws table 7-1 both ways), so the rule has no exceptions.
- *Marks* follow the letter whose width covers their ink, whatever x their origin has.
- *Joined letters split by justification.* A letter drawn in its initial or medial form, or a
  tatweel before a final or medial form, is joined to the next glyph, so the gap after it is never
  a space: letter-spaced lines of 1395 and 1396 read "ح ق ب ی م ه" before. (A tatweel after a
  number, "۱ـنحوه", is a dash: the letter after it is in its initial form and starts a word.)

**HIES questionnaires 1382–1403** (2026-11-28, Borna + MRT bank): 144,720 segments; 5,015 skipped
(unidentified fonts: the Latin ones, and 1382's nameless subsets); of the 139,705 checked, 139,613
verified (99.93%) and 92 failed:

- 55 on position, all marks: a tanwin in مستقیماً sits 0.03 em higher than the bank font's anchor
  (the same line every year), and a heading in 1403;
- 37 on a glyph, each a place where the text does not redraw the page: ژ in واژه drawn joined to the
  alef before it (1388–1400; only a ZWJ would give that); letters missing from a line ("سیر نشریات",
  "مبوط", "تداد طها داا": their glyphs are not among the line's); words split by a gap that no
  joining form explains; and a shadda typed on alef madda (آّبرنگ).

The check itself takes under a second per questionnaire.

## 10. Output

One result per document, kept as glyph records plus the three levels above them:

```
Document
  fonts:   [{pdf font, reference match | unidentified, share matched, tounicode-wrong count}]
  pages:   [{index, has_text_layer, blocks: [Block]}]
Block      {bbox, lines: [Line]}
Line       {baseline, direction, verified, text, words: [Word]}
Word       {bbox, text, boundary_after: space | zwnj | narrow(gap) | none, glyphs: [ref]}
Character  {char, status, glyph ref, tounicode, flags}
```

The as-seen text of a page is its blocks joined by blank lines, lines by newlines. JSON is the
interchange format; consumers (HIESIR `parse`, Mostanad text layers) read the structure, not the
flat text.

## 11. Phases

1. **Glyph records** (§4) from playa, with visibility and duplicates; `dabir glyphs FILE` dumps them.
   *Done 2026-11-28 (§4.1).*
2. **Reference pool and font identification** (§5.1 exact key, §5.2, §5.4); `dabir fonts FILE` reports
   matches. Start the pool with `C:\Windows\Fonts` and B Nazanin Bold; run it on all 44
   questionnaires. *Done 2026-11-28 with the Persian bank only (§5.4, §5.5).*
3. **Glyph → character** (§6): candidates, seen-as proposals and confirmation, statuses, fallbacks.
   *Done 2026-11-28 (§6.5); settling the 122 proposed keys by hand (a mapping, §6.6) is still open.*
4. **Words and lines** (§7, §8.1, §8.2). *Done 2026-11-28 (§8.2a).*
5. **Blocks** (§8.3). *Done 2026-11-28 (§8.3a).*
6. **Render check** (§9). *Done 2026-11-28 (§9a): 99.93% of checked segments verified.*
7. **Tolerant keys** (§5.1), once phase 2 shows where exact keys miss.

## 12. Tests

- **Identification:** every B Nazanin Bold subset in 1388–1402 matches the reference font at 100%;
  B Nazanin Bold does not match B Nazanin or B Lotus.
- **Characters:** page 15 of 1399 gives `ده در بخش 1`, not `دو در لاوش 1`; glyph 122 is `shape`
  with ToUnicode `و` flagged `tounicode-wrong`.
- **Seen-as:** B Nazanin Bold's `four` gives ۴ whatever ToUnicode says; `u0629` gives ۀ.
- **No ToUnicode:** a 1382 line decodes from glyph names with status `glyph-name`.
- **Spaces:** the 1399 measurements of §3.4 reproduce; space runs collapse to one space.
- **ZWNJ:** a synthetic PDF with میوه‌گیری (made with the reference font) gives the ZWNJ back; the same
  word with a narrow space gives ZWNJ plus a recorded gap.
- **Order:** a line mixing Persian, a Persian number and a Latin word comes out in logical order and
  passes the render check.
- **Render check:** a deliberately wrong seen-as choice fails on that glyph.

## 13. Open questions

1. **Narrow gaps.** ZWNJ (meaning) or U+202F (appearance) for a visible narrow gap? This spec says
   ZWNJ plus a recorded gap.
2. **Latin-shaped digits in Persian text** (Arial digits inside a B Nazanin line): as seen they are
   ASCII digits. Confirm that consumers want that rather than unified digits in this extraction.
3. **Pool location and access.** Where the private pool lives, and who can add fonts to it.
4. **Index versioning.** The index changes as fonts and seen-as decisions are added; results should
   record the index version they were made with.
5. **Block thresholds** are first guesses, to calibrate on questionnaires and yearbooks.
6. **Symbol and legacy encodings** (problem.md classes 5 and 6) may need reference fonts with the
   (3,0) cmap; none are in the corpus yet.
7. **Latin fonts.** Settled differently on 2026-11-28 ([history](history.md)): the default bank holds a
   handful of common Persian fonts, and the fonts a PDF was made with, Latin ones included, are
   supplied by whoever reads it (`--fonts DIR`). Latin fonts in the corpus are Microsoft's (Times New
   Roman, Arial, Calibri, Cambria, Microsoft Sans Serif), in several versions: a scratch test with the
   Windows 11 copies identified most questionnaire subsets, older versions matched only partly. Without
   them supplied, Latin glyphs fall back to §6.4.
