# PDF engines for Dabir

**Status:** Decided, 2026-11-28 (§5). · Measured on the HIES questionnaires (HIESIR-Codebook
`data/pdf/`) on Windows, Python 3.14, latest PyPI releases on that date.
The probe scripts are not in the repo yet; they will move to `tools/` with the corpus.

> A design record, written while building Dabir. To use Dabir, start with [the documentation](../index.md).

## 1. The question

Dabir does not want an engine's *text*. Every engine trusts the ToUnicode map, so
on a broken font they all return the same wrong letters (§3.2). Dabir needs the
**raw material to decide the text itself**, per glyph:

| Need | Why |
|---|---|
| **Character code** (and CID → GID) | Key into the font program; detect duplicate ToUnicode destinations |
| **The font object**: subtype, encoding, ToUnicode, descriptor | Triage per font (failure classes 1–11 in `problem.md`) |
| **The embedded font program** (FontFile2/3) | Outlines, cmap, GSUB, glyph names via fontTools |
| **Glyph box** in page space | Line building, geometric reading order, ZWNJ gaps, lam-alef |
| **Content-stream order**, not the engine's reordered text | Detect visual vs logical storage ourselves; no double bidi |
| Marked content (`/ActualText`, MCID) | Respect producer-supplied text |
| **Rendering** | Page images for review and visual checks (Dabir does no OCR) |
| Licence compatible with an MIT library | Both HIESIR and Mostanad must be able to depend on it |

## 2. Candidates

| Engine | Version | Licence | Core | Used by |
|---|---|---|---|---|
| PyMuPDF | 2.2 | **AGPL-3.0** or commercial | MuPDF (C) | HIESIR-Codebook |
| pypdfium2 | 5.15.2 | BSD-3 / Apache-2.0 | PDFium (C++) | Mostanad (text, rendering) |
| playa-pdf | 1.1.0 | MIT | Python (pdfminer fork) | Mostanad (glyphs) |
| pdfminer.six | 20260107 | MIT | Python | – |
| pdfplumber | 0.11.11 | MIT | on pdfminer.six | – |
| pypdf | 7.2.0 | BSD-3 | Python | – |
| pdf_oxide | 0.3.78 | MIT / Apache-2.0 | Rust | – |
| Poppler `pdftotext` | 4.00 | GPL | C++ (CLI) | – |
| pikepdf | 10.18.3 | MPL-2.0 | qpdf (C++) | – (no text extraction; object access and writing) |
| fontTools | 4.69 | MIT | Python | both (font programs, not PDFs) |

## 3. Measurements

Three files: **1398** (clean ToUnicode), **1399** (wrong ToUnicode: "بخش" → "لاوش"),
**1382** (simple TrueType `TTE…` fonts with no ToUnicode, glyph names only).
Whole-document plain text, 69/69/41 pages.

### 3.1 Speed (seconds, whole document)

| Engine | 1398 | 1399 | 1382 |
|---|---|---|---|
| PyMuPDF | 0.27 | 0.24 | 0.06 |
| Poppler | 0.30 | 0.32 | 0.11 |
| pypdfium2 | 0.45 | 0.22 | 0.07 |
| pdf_oxide | 0.58 | 0.77 | 0.11 |
| playa | 1.49 | 2.33 | 0.63 |
| pypdf | 3.16 | 4.21 | 1.24 |
| pdfminer.six | 4.57 | 8.84 | 2.54 |
| pdfplumber | 5.26 | 9.30 | 3.24 |

playa is about 6–10× slower than the C engines and 3–4× faster than pdfminer.six.
For an 870-page yearbook that is roughly 20–30 s against 3 s: fine for batch work,
noticeable in an interactive upload.

### 3.2 A wrong ToUnicode always wins

On **1399** every engine returns the same broken words (`هااای آماااری … سشااور`
for "های آماری … کشور"). Not one notices or repairs the map. The count of the real
word "بخش" is 12 in all engines (the few spans in an unbroken font), against 83–85 in 1398.
pypdf and Poppler also produce 73 matches of the garbage word "لاوش". **The choice of engine
cannot fix this; only Dabir's own mapping can.**

### 3.3 No ToUnicode: only MuPDF falls back usefully

On **1382** PyMuPDF alone returns Persian (24% Arabic-script characters, "نام ونام
خانوادگی سرپرست خانوار"). It falls back to the glyph names in the embedded fonts.
Every other engine returns junk: `$$$$ /0123` (pypdfium2, playa, pypdf, pdf_oxide,
Poppler) or `(cid:N)` (pdfminer.six, pdfplumber; 37,566 of them). The fonts are simple
TrueType with names like `parenleft`, `hyphen`, `.notdef.N`. Dabir can do the same
glyph-name decoding itself (HIESIR's `glyph_name_to_text`) given the code and the font
program, which playa exposes. Note that Mostanad's `glyphs.py` skips simple fonts today
("not hashed").

### 3.4 Order and form of the plain text (1398, clean)

| Engine | Order | Letter forms | Notes |
|---|---|---|---|
| PyMuPDF | logical | presentation forms kept | |
| pypdfium2 | logical | base letters (forms mapped back) | own bidi pass, mirrors brackets |
| Poppler | logical | presentation forms | inserts bidi embedding marks U+202B/U+202C |
| pdf_oxide | logical | base letters | **drops letters**: اطلاعات → `اطلعات`, garbled `يقـحقـت` |
| pypdf | words reversed within a line | presentation forms | |
| playa, pdfminer, pdfplumber | **visual** (content order, reversed) | presentation forms | raw, no bidi |

For Dabir, "raw content order" (playa) is a feature: reading order is decided from
geometry once, in one place, and never reversed twice.

### 3.5 What each engine exposes per glyph (1399, page 3)

| Engine | Code / GID | Box | Font object | Font program | Content order | Rendering |
|---|---|---|---|---|---|---|
| **playa** | **CID + `cid2gid`** | yes | **yes** (descriptor, ToUnicode, encoding) | **yes** (`FontFile2/3`) | **yes** | no |
| **PyMuPDF** | **GID** (`get_texttrace`) | yes | name only, plus xref | **yes** (`extract_font`) | yes | yes |
| pypdfium2 | **no** (Unicode only) | yes | via text object → `FPDFFont_*` | yes (`FPDFFont_GetFontData`) | no (reordered) | **yes** |
| pdfminer.six | no on `LTChar` (only inside a custom device) | yes | name | via resources | yes | no |
| pdfplumber | no | yes | name | no | yes | basic |
| pdf_oxide | no | yes | name | no | no | yes |
| pypdf | no | no (text matrices per run) | font dict | via dict | per run | no |
| Poppler CLI | no | with `-bbox` | no | no | no | yes (`pdftoppm`) |
| pikepdf | – | – | **raw objects** | yes | – | no |

Only **playa** and **PyMuPDF** give the glyph code together with its font program,
which is the whole basis of outline matching, cmap/GSUB inversion and glyph-name
decoding. pypdfium2 has no per-character glyph code, which is why Mostanad has to
read glyphs with playa and match them back to pdfium's characters by position.

## 4. Assessment

| Engine | Verdict for Dabir | Reason |
|---|---|---|
| **playa-pdf** | **Primary glyph source** | MIT; code, CID→GID, font dict, font program, box, content order. Already in Mostanad. Slower but acceptable. |
| **pypdfium2** | **Renderer** | BSD/Apache; fast, good rendering for review images. Its text path is redundant once Dabir builds text from playa glyphs. |
| **fontTools** | **Font programs** | outlines, cmap, GSUB, `post`, OS/2. |
| **PyMuPDF** | **Optional backend / reference only** | Technically the best single engine (fastest, GID + font program + rendering, the only useful no-ToUnicode fallback). But AGPL: a hard dependency would make Dabir, and every app using it, AGPL in practice. Keep as an optional extra (`dabir[mupdf]`) and as a benchmark. |
| pikepdf | Later, optional | Writing a repaired ToUnicode into an archival copy. |
| pdfminer.six / pdfplumber | No | Same lineage as playa, slower, hides the code. |
| pypdf | No | No glyph boxes, no codes. |
| pdf_oxide | No (watch) | Fast and permissive, but hides codes and fonts, and loses lam-alef letters in its normalised output. |
| Poppler | No | GPL, CLI only, no glyph data. |

## 5. Decision

**Decided 2026-11-28: playa-pdf is Dabir's glyph source.** fontTools reads the font
programs and pypdfium2 renders. All three sit behind a small internal interface
(`GlyphSource`: per page, an iterator of `(code, gid, font_ref, box, mcid/actual_text)`
plus font lookup).

### 5.1 Why playa

Dabir needs, for every drawn glyph, **the character code / glyph id together with the
font object and its embedded program**. That pair is the basis of everything after
level 0: font inventory, outline matching against the bank, ToUnicode cross-checks,
cmap/GSUB inversion and glyph-name decoding. Of the engines in §3.5, only playa and
PyMuPDF expose both. Between those two:

| | playa-pdf | PyMuPDF |
|---|---|---|
| Licence | **MIT**, same as Dabir | AGPL-3.0 or commercial |
| Code / GID | CID and `CIDToGIDMap` | GID (`get_texttrace`) |
| Font object | raw dictionary, ToUnicode, descriptor, encoding | name and xref |
| Font program | `FontFile2/3` stream | `extract_font` |
| Order | raw content-stream order | content order |
| Speed (§3.1) | 1.5–2.3 s per questionnaire | 0.2–0.3 s |
| Already used in | Mostanad | HIESIR-Codebook |

The licence decides it: a hard AGPL dependency would make Dabir, and every project that
imports it (HIESIR, Mostanad), AGPL in practice. playa gives the same information and
more of the font dictionary, in raw content order, which Dabir wants anyway: it decides
reading order once, from geometry (§3.4).

Consequences:

1. HIESIR can switch from PyMuPDF to Dabir without losing its 1382 glyph-name decoding:
   Dabir does that decoding itself.
2. Mostanad's pdfium↔playa position matching disappears: text is built from playa
   glyphs directly, and pdfium only renders.

### 5.2 Alternatives considered

| Option | Why not |
|---|---|
| **PyMuPDF** | AGPL (above). Kept as an optional extra (`dabir[mupdf]`) for speed, and in tests as a cross-check: two independent glyph sources must agree on codes and glyph ids. |
| **pdf_oxide** | Checked on 0.3.78: `extract_chars()` gives `char` (already decoded through ToUnicode), `font_name`, size, box and advance, and nothing else. No code, no glyph id, no font object, no font program (`EmbeddedFont` is for writing PDFs), and spans are already reordered. On 1399 it can only return the wrong letters, with no way to see the glyph behind them. Fine for plain text from healthy PDFs; revisit only if it exposes codes and font references. |
| **pikepdf + own interpreter** | MPL-2.0, full raw object access and `parse_content_stream()`. Enough on its own for a font inventory (fonts used and codes drawn need only `Tf` and the string bytes). Full glyph records would mean writing the text and graphics state (`cm`, `q`/`Q`, `Tm`/`Td`/`TJ`, `Tc`/`Tw`/`Tz`/`Ts`, render mode, clipping, Type3 and form XObject nesting): rewriting the part of playa we use, at the same Python speed. Kept as the fallback if playa fails us. |
| pdfminer.six | Same lineage as playa, 3–4× slower; the code is visible only inside a custom device. |
| pypdfium2 | Unicode per character only, no code; reorders text. Used for rendering only. |
| pdfplumber, pypdf, Poppler | No codes; most have no font access either (§3.5). |

### 5.3 Costs and safeguards

**Costs accepted:** Dabir owns line building and reading order (it has to anyway for
correct Persian), and playa is 6–10× slower than the C engines (about 20–30 s for an
870-page yearbook).

**Risk:** playa is a small project with essentially one maintainer. Safeguards:

- **Only one module imports playa** (the `GlyphSource` implementation); the rest of Dabir
  sees glyph records and font records.
- **The font inventory reads raw dictionaries** (`/Resources /Font`, font dictionary,
  descendant font, descriptor) rather than relying on playa's parsed font classes, so it
  could move to pikepdf with little work. pikepdf is planned anyway for writing repaired
  ToUnicode maps into archival copies.
- **A PyMuPDF cross-check in tests** catches bugs in either engine.
- Pin a minimum playa version in `pyproject.toml` when the first module that uses it lands.

### 5.4 playa notes for implementers (1.1.0)

Found while dumping the 1399 fonts:

- **Identify a font by its object number**, from the indirect reference in the page's
  `/Resources /Font`. `/F1`-style names are local to a page: `/F1` is obj 49130 on page 1
  and obj 759 on page 64. One family can be several objects (B Nazanin Bold: 49160, 769,
  807, plus a simple TrueType copy).
- `page.fonts` maps resource names to playa `Font` objects; `page.resources` gives the raw
  resources. `CIDFont` keeps the raw dictionary as `.spec`; **simple fonts
  (`TrueTypeFont`, `Type1Font`) do not**, so read their dictionary from the resources.
- `font.tounicode.bytes2unicode` is the parsed ToUnicode map, keyed by code bytes.
- `font.descriptor` is the resolved descriptor; `stream_value(desc["FontFile2"]).buffer`
  is the decompressed program for fontTools. `FontFile3` may be bare CFF
  (`fontTools.cffLib`), `FontFile` is Type 1 (`fontTools.t1Lib`).
- Values in raw dictionaries may be indirect: `playa.pdftypes.resolve1()` before use.
- `page.glyphs` follows into form XObjects; `page.fonts` lists only the page's own
  resources. Build "used fonts" from drawn glyphs, not from declarations: in 1399 the
  simple TrueType copies of the B fonts are declared on most pages but draw about 150
  glyphs in the whole document.

**To check next:** playa's `/ActualText` handling, its parallel page parsing for large
yearbooks, how a glyph drawn inside a form XObject reports its font reference, and
whether the PyMuPDF and playa outline hashes agree once both go through the same
canonical key.
