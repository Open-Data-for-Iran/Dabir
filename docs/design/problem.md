# The problem: Persian PDFs lie about their text

**Status:** Background, written 2026-11-28: the problem Dabir answers, as found then. · **Sources:** HIESIR-Codebook `src/hiesir_codebook/extraction/`,
Mostanad `packages/mostanad-pdf/`, Mostanad `reports/Persian PDF glyph extraction.md`
and `research_notes/Persian PDF glyph extraction/`, Mostanad `docs/specs/text-layers.md`.

> A design record, written while building Dabir. To use Dabir, start with [the documentation](../index.md).

## 1. In one paragraph

A PDF page stores **glyph codes, not characters**. The page always *looks* right,
because drawing needs only code → glyph. Getting text out needs code → Unicode,
which comes from a separate, optional, unchecked table (ToUnicode), and every
mainstream engine (PDFium, pdfminer/playa, pdf.js, PyMuPDF) trusts it without
question. Iranian government PDFs, set in the non-standard Borna "B" fonts
(B Nazanin, B Mitra, B Lotus, B Koodak…) through Word, Distiller, Win2PDF and
others, often carry a **wrong** ToUnicode. On top of that, Persian is shaped and
right-to-left, so even a correct map leaves presentation forms, visual order,
split lam-alef and mirrored brackets. The result is text that is **wrong but
plausible**: "بخش" comes out as "لاوش", and in a yearbook the digits ۴ ۵ ۶ ۷ all
come out as ۱. For statistics, a wrong number is worse than a missing one.

## 2. What we have actually seen

### 2.1 HIES questionnaires (HIESIR-Codebook, 44 PDFs)

Measured with PyMuPDF on `data/pdf/` today:

| Years | Pages | Text layer | Producer | Problem |
|---|---|---|---|---|
| 1363–1381 (22 files, urban/rural split until 1367) | 16–58 each | **none** (0 chars/page) | Distiller 11, Acrobat Image Conversion, Konica Minolta scanner | Scanned images: only OCR can read them. Not covered by the codebook today. |
| 1382 | 41 | yes | Jaws PDF Creator | Subset fonts named `TTE…t00`, no ToUnicode; decoded by glyph names. Old 3+2 code scheme, left out. |
| 1386 | 78 | yes | Jaws PDF Creator | Same `TTE…` fonts. |
| 1383–1403, others | 63–79 | yes | Distiller 7–11, Word 2013/2016, Acrobat 9, Win2PDF, Nitro, unknown | Visual order, presentation forms; per-year print quirks. |
| **1395, 1396, 1399, 1402** | 68–69 | yes | Word 2013/2016, Acrobat 9, none | **Wrong ToUnicode** in B Nazanin / Lotus / Zar: "بخش" → "لاوش". Repaired by outline hash. |
| **1401** | 69 | yes | Word 2013 | **Wrong ToUnicode, digits included** (found by Dabir, 2026-11-28): the ۰ glyph maps to "1", the ۲ glyph to "0"; 7,993 glyphs wrong. Not among the years HIESIR repairs. |

Other facts from the code:
- One font name can stand for **two subsets on one page** (1397: `HKOEMJ+BNazanin`
  holds a few digits, `HKOEMI+BNazanin` the letters); the right one is picked by which
  has outlines for the span's glyph ids.
- In 1395 and 1402 the fonts map **every letter form to the plain letter**, so a plain
  letter says nothing about joining form; ZWNJ recovery (میوه‌گیری) needs the form, so
  the table is learnt only from fonts that keep forms apart (`shaped_fonts`).
- Outline coverage: 0.94–1.0 of glyphs in 1383–1403, 0.82 in 1382.

### 2.2 SCI yearbooks and uploads (Mostanad)

- 1399 SCI yearbook: B Nazanin glyphs for **4, 5, 6 and 7 all map to `1`**. The figures
  cannot be recovered from the text layer at all; only the outlines are intact.
- Yearbook file `5db2d98c…`: an `ABCDEE+Courier New,Bold` font whose glyph names say
  `uni0669` (٩) and `uni0660` (٠) for two digits ToUnicode maps to "7". It passes as
  clean today: **nothing checks digits that the table doesn't know**.
- pdfium reorders RTL text itself (and mirrors brackets), so Mostanad matches pdfium's
  characters to playa's glyphs **by position**, a fragile seam wherever the two engines
  disagree (Type3, ligatures, clipping).
- Thresholds are constants in code (`BROKEN_SHARE = 0.005`, `MIN_KNOWN = 20`,
  `MIN_COVERAGE = 0.9`, `MIN_TEXT_CHARS = 20`).

## 3. Failure taxonomy

Diagnosis must be **per font, not per document**: one page can carry a clean font
next to a broken one. Each class is visible in the file itself (from the Mostanad report).

| # | Symptom | Root cause | Seen in our corpus |
|---|---|---|---|
| 1 | `(cid:N)`, empty, U+FFFD | Identity-H font, no ToUnicode | 1382, 1386 (`TTE…`) |
| 2 | Latin/CJK junk | identity or code-page fallback on glyph ids | – |
| 3 | Wrong but consistent chars (۴۵۶۷ → ۱) | ToUnicode with duplicate destinations (glyphs shared across code points, e.g. B Koodak) | 1399 yearbook |
| 4 | Presentation forms U+FB50–FDFF, FE70–FEFF | map points at shaped forms | most questionnaires |
| 5 | PUA U+F1xx/F2xx | legacy symbol-encoded Arabic fonts | to check |
| 6 | Latin-1 mojibake (À Ç ÿ) | 8-bit legacy Persian encoding through WinAnsi | to check |
| 7 | Reversed words/lines | visual-order storage, plus the engine's own bidi pass | all questionnaires |
| 8 | Lam-alef as "ال", lam only, or U+FEFB | 1:n map in wrong order, truncated map | yearbooks (`پااليشگاه`) |
| 9 | ي ك ٤٥٦ instead of ی ک ۴۵۶ | Arabic-block code points | common |
| 10 | No text at all | scanned, or text as outlines | 1363–1381 |
| 11 | Arbitrary names, no mapping | Type3 fonts | to check |
| – | **Wrong letters, plausible words** ("بخش" → "لاوش") | wrong ToUnicode, many-to-many | 1395, 1396, 1399, 1402 |

## 4. Why this is a separate project

1. **The same fix exists twice and is drifting.**
   - HIESIR hashes outlines with fontTools `RecordingPen` on PyMuPDF glyphs;
     Mostanad with `DecomposingRecordingPen` on playa glyphs (composites decomposed).
     The same glyph can get two different hashes.
   - The tables: HIESIR 567 hashes, Mostanad 493, **only 282 in common**. A font
     learnt in one project does not help the other.
   - HIESIR keeps letter forms (ﻬ ﮔ ﻪ) for ZWNJ recovery; Mostanad collapses to base
     letters with ASCII digits. Different contracts for "the character of a glyph".
   - Order, lam-alef, brackets, normalisation: written twice, in different ways.
2. **The exact hash is brittle.** Any coordinate change (another converter's rounding,
   TrueType vs CFF curves, a different unitsPerEm, contour start or direction) misses.
   HIESIR guards this with a coverage check that fails loudly if a fontTools upgrade
   changes `RecordingPen` output: a symptom of the key not being canonical.
3. **Unseen fonts have no path.** A broken font the table doesn't know is flagged
   (Mostanad `unknown`) but never repaired; the only fallback is whole-page OCR,
   which makes a fresh random error in every cell.
4. **No one checks the numbers.** Digits that the table doesn't know pass through;
   table arithmetic (totals, percentages, year sequences) is not used as an oracle.

## 5. What Dabir must do

The governing rule: **no character leaves Dabir without saying where it came from,
and no number leaves unless it was checked or is marked unverified.**

A layered pipeline per font, cheapest and most certain first (detailed in the Mostanad report):

1. **Triage.** Per font: subtype, encoding, embedding, ToUnicode presence, producer.
   Score the ToUnicode: duplicate destinations, PUA, presentation forms, Arabic
   variants, coverage of the codes actually drawn. Type3 fonts and text-less pages are
   reported as such (no outlines, or no text layer).
2. **Deterministic mapping.** Embedded cmap inverted, GSUB walked backwards for
   contextual forms and ligatures, (3,0) symbol subtables, `post`/CFF glyph names
   via the Adobe Glyph List, static tables for legacy encodings.
3. **Outline matching.** One canonical outline key (decompose, scale to 1000 upem,
   canonical contour order/start/direction) as the exact path; nearest-neighbour on
   normalised points or a small raster as the fuzzy path, with the distance recorded.
4. **Reference fonts.** Identify each embedded font against a pool of complete font
   files by its glyph shapes, and take characters from the reference font's own cmap
   and GSUB (see [as-seen.md](as-seen.md) §5–6). Whatever is still unknown is marked
   `unverified`: Dabir does no OCR.
5. **Order and normalisation.** Reading order from glyph geometry per line, not text
   heuristics; lam-alef, brackets, ZWNJ from joining forms; NFKC only on presentation
   forms; ی ک; a display copy (Persian digits) and a numeric copy (ASCII).
6. **Quality gates.** Persian-aware statistics (single-letter tokens, lexicon hit rate
   forward vs reversed, digit concentration) to flag regions as unverified.
7. **Numeric validation** (maybe in the consumers, with helpers here): totals,
   percentages, year ranges; failures are flagged for review, never silently corrected.

### 5.1 What Dabir gives its users

- **Glyph-level output** in logical order: character, box, font, and **provenance**
  (`tounicode` / `cmap` / `gsub` / `glyph_name` / `outline_exact` / `outline_fuzzy:d` /
  `reference_font` / `unverified`), plus the joining form when known.
- **A per-font report**: verdict (`clean`, `repaired`, `broken_unknown`, `unjudged`,
  `not_hashed`), failure classes, digits unverified.
- **One shared outline table**, versioned, built from both projects' clean PDFs.
- Lines and words are built from that; HIESIR's `parse` and Mostanad's text layers
  consume it instead of their own copies.

## 6. Out of scope (for now)

- Layout and table structure detection (Mostanad's PP-DocLayout, HIESIR's `parse`/`layout`).
- **OCR, in any form.** Scanned pages such as the 1363–1381 questionnaires have no
  glyphs; Dabir reports that they have no text layer and does nothing more.
- Writing repaired PDFs (corrected ToUnicode via pikepdf): useful for archives, later.

## 7. Open questions

1. **Which PDF engine?** HIESIR uses PyMuPDF (AGPL), Mostanad pypdfium2 + playa-pdf
   (permissive). A shared MIT library probably wants playa-pdf as the glyph source and
   its own line building, which removes Mostanad's pdfium↔playa position seam, at the
   cost of reimplementing layout. PyMuPDF's licence matters if Dabir depends on it.
2. **Character contract.** Keep presentation forms in the table (HIESIR, needed for
   ZWNJ) or base letters (Mostanad)? Proposal: store base letter **and** joining form.
3. **Python floor.** HIESIR allows 3.11, Mostanad 3.12; both run 3.14. Dabir says 3.11.
4. **Glyphs that look alike but differ** (ی/ي, ک/ك, shared digit shapes): a policy step,
   not outline matching.
5. **Thresholds** must be calibrated on our own corpus; nothing published for Persian.

## 8. First steps

1. **Corpus census.** Gather the HIES questionnaires and the SCI yearbooks into
   `corpus/corpus.csv`; run triage over all of them; tabulate failure classes by font,
   producer and year.
2. **Gold set.** 20–50 pages with hand-checked text and digits, from both projects,
   to measure every change against.
3. **Unify the outline key and table.** Canonical key; rebuild one table from both
   projects' clean PDFs; check it repairs 1395/1396/1399/1402 and the 1399 yearbook
   at least as well as each project does today.
4. **Port, then replace.** Move the shared parts (glyph names, order, lam-alef,
   brackets, ZWNJ, normalisation) here with the tests from both projects; switch
   HIESIR and Mostanad to depend on Dabir.
