# Font bank: history

How the bank came to hold what it holds, decision by decision, as each was written down. What the bank is and
how to use it: [The font bank](../guides/bank.md).

**Contents: Borna Rayaneh's own fonts and the MRT pack** (decided 2026-11-28). The default bank
holds the 40 B fonts from [bornaray.com](https://www.bornaray.com/Content/downloads/bfonts.zip) (Version 2.01,
Build 1379, files of 2000) and the 647 fonts of MRT's "384 Farsi Fonts" pack (below), 687 fonts
in all. The sources used before (the soft98 Persian collection, 619 fonts, and
the Fontyab B Nazanin Bold, which turned out to be Borna's own file) are kept in
`archive/fonts/` and listed in `archive/sources-before-bornaray.csv`; `dabir bank add` can bring any
of them back as a source.

What Borna's files alone gave on the HIES questionnaires (the reason for adding MRT): the questionnaires were set with *modified* copies
of the B fonts. B Mitra Bold and B Lotus Bold there draw the digits 4, 5, 6 in Persian shapes
(۴ ۵ ۶); Borna's own files draw them in Arabic-Indic shapes (٤ ٥ ٦). Those three glyphs no longer
match by shape and are read from their glyph names (ASCII 4, 5, 6). B Yagut Bold (1384–1385) differs
in many letters, and 1382's nameless `TTE` fonts no longer match. Of 1,144 font objects in 1382–1403,
697 are identified (809 with the earlier bank) and 112 partial (1); 97.9% of drawn glyphs get a
bank glyph (98.2%).

**The MRT builds** (found 2026-11-28). The B fonts in the questionnaires come from MRT / Win2Farsi's
"384 Farsi Fonts" pack (the B Mitra Bold embedded in 1383 carries its "MRT® Magic Pack" notice).
Its installer was archived by the Wayback Machine from the Win2Farsi download host on 2014-09-17:
`https://web.archive.org/web/20140917050834id_/http://www.dl.win2farsi.com/EXE_1/384%20Farsi%20Fonts%20new.exe`
(17,897,409 bytes, SHA-256 `7c626b13f9de0220b906f7a40b86daeeb3d53904d8c4e4836ff7ff341372b14a`; a
WinRAR self-extractor, password `mrt`, given on the archived product page). Inside is `Setupm.exe`, an
Inno Setup 5.5 installer, extracted without running it by
[innoextract](https://github.com/dscharrer/innoextract) 1.9: 647 TrueType fonts, among them the
"2  …" MRT builds of the B fonts (Persian digits) and the 39 "IR…" fonts of the Supreme Council of
Information. 573 of the soft98 collection's 619 files are byte-identical to it; none is identical to
Borna's originals. The installer and the extracted fonts are under `archive/mrt-384/` (not in git);
the fonts are packed as the collection `fonts/mrt-384.parquet`, which `sources.csv` keeps out of
the default bank (added the same day, after the Borna-only trial below).
Tested as a bank on HIES 1382–1403: 810 font objects identified, 5 partial (Borna only: 697 and 112),
98.22% of drawn glyphs matched; with Borna's fonts added, the same. This is the current bank: the
questionnaires' digits 4, 5, 6 now come out as Persian digits (۴ ۵ ۶) by shape, e.g. 1,879 of
them in 1401 and none Arabic-Indic.

**Scope: Persian fonts only, for now** (decided 2026-11-28). Latin fonts embedded next to them
(Times New Roman, Arial, Calibri, Cambria, Microsoft Sans Serif in the HIES questionnaires) are not
in the bank and are reported as unidentified; adding them needs pinned, reproducible sources (several
Microsoft font versions), which is left for later.

**Adobe Font Folio 11 added** (decided 2026-11-28; amends the scope above). Adobe's own font library,
2,406 fonts in 1,142 families: 2,394 OpenType (CFF) fonts and 12 TrueType, covering Latin, CJK,
Arabic, Hebrew and Thai. Source: the Internet Archive item
[adobe_font_folio](https://archive.org/details/adobe_font_folio) ("Adobe Font Folio 11", added
2024-04-25), one disc image, `Adobe Font Folio 11.iso`: 465,471,488 bytes, SHA-1
`f910035ab3d65865dc828997fff0a5a881de8d3a`, MD5 `6df713f4823af777ffc5ea0853842809` as the archive
publishes them. The ISO is not kept here, so it has no SHA-256 of ours. The user downloaded and
extracted it; the fonts were packed as `fonts/adobe-font-folio-11.parquet` the same day and kept out
of the bank at first. The Mac Type 1 fonts on the disc are empty in the extracted copy (their
resource forks did not survive), so only OpenType and TrueType fonts are in it.
The collection's own metadata predates this provenance (it says the disc copy came from the user,
and has no page or download link); collections are never edited, so `sources.csv` is the record.

What it changes: the bank holds 3,093 fonts and 2.28 million glyph rows (11 times as many; 1.68
million distinct outline keys). `glyphs.parquet` grows from 2.0 MB to 29 MB, and loading the bank
from 0.03 s to 0.2 s. Only 5 outline keys are shared with the Persian sources, so the B fonts are
identified as before (on the triage demo PDF: B Nazanin Regular 211/211, same group and runners-up).
The Latin fonts of the HIES questionnaires are Microsoft's, which Adobe's library does not hold;
it identifies PDFs that embed Adobe's own fonts (Minion, Myriad, Adobe Arabic and the like), and
most of it is CFF, which never gives the same key as a TrueType build of a design (phase 7). Not measured
on the questionnaires (wrongly noted at the time as their not being on this machine; see the
measurement of the shipped fonts below).

**A handful of common fonts; the user brings the rest** (decided 2026-11-28; replaces the contents
above). The bank was growing toward every font a PDF might use (3,093 fonts and 29 MB of tables
with Adobe Font Folio). Instead, the default bank now holds only the fonts most Iranian PDFs are
set with, and whoever reads a PDF supplies the fonts it was made with (`dabir.read(..., fonts=DIR)`,
`--fonts DIR`), which are described on the fly and cached by file hash.

- **core-b** (54 fonts, tables only): the 10 most used B font families (Nazanin, Mitra, Lotus, Zar,
  Yagut, Titr, Yekan, Roya, Compset, Traffic), in Borna Rayaneh's builds and in MRT's (the
  questionnaires' modified copies, with the "2  …" builds' Persian digits). Taken byte for byte from
  the bornaray and mrt-384 collections. The B fonts are not openly licensed, so only their tables
  are in git; their collection stays private.
- **vazirmatn** (9 fonts, tables and files): Vazirmatn v33.003, the 9 static weights, from the
  GitHub release (`vazirmatn-v33.003.zip`, 13,047,191 bytes, SHA-256
  `0a9afd41967e6f57096a56a181a23f81a2b999b62f1f2a4e4b26736580854fdb`), SIL Open Font License 1.1.
  Openly licensed, so its collection (`fonts/vazirmatn.parquet`) and licence (`licences/`) are in
  git, and the render check works for it on any checkout. Sahel, Samim and Shabnam (same author,
  same licence) were considered and left out.
- **Kept, out of the default** (`in_bank: no`): bornaray (40), mrt-384 (647), adobe-font-folio-11
  (2,406). Their collections stay on this machine; anyone holding them can pass them as `--fonts`
  (exported with `dabir bank export`) or mark them `in_bank: yes` again.

The default tables are now 63 fonts: `glyphs.parquet` 203 KB, `fonts.parquet` 13 KB. On the triage
demo PDF, B Nazanin is identified as before (211/211). The HIES questionnaires were set with B fonts
of these 10 families and with Microsoft's Latin fonts; how many of their font objects the smaller
bank identifies was not measured then (wrongly noted as the questionnaires not being on this machine;
see the measurement of the shipped fonts below). Fonts of the
questionnaires outside the 10 families now need `--fonts`.

**The default bank's files in git; the tables become a cache** (decided 2026-11-28, the same day).
The core B fonts' files (`fonts/core-b.parquet`, 54 fonts, 1.1 MB) are committed next to Vazirmatn's:
Borna Rayaneh distributes the B fonts freely on its website and they are in wide use. They carry no
written licence (only "(c) 2000 Borna Rayaneh" and the "Parsa" trademarks, `fsType` 0); the MRT
builds among them come from MRT's pack, not from Borna's site. With every default font's file in git,
the tables (`fonts.parquet`, `glyphs.parquet`) are no longer committed: they are built from the
collections on first use (4.5 s for the first read on a fresh checkout, 0.9 s after) and rebuilt when
the sources or `DESCRIBE_VERSION` change. Tables built this way equal the last hand-built ones row
for row (23,827 glyph rows). The render check now works for every default font on any checkout.

**The default fonts become plain files in the package, starting with Vazirmatn** (decided 2026-11-28,
the same day; replaces the default bank above). So that a font can be added by dropping its file in,
the fonts that ship with Dabir are plain font files in `src/dabir/fonts/<source>/`, listed with their
hashes in `fonts.csv`, and installed with the package (`pip install dabir` brings them; the wheel is
0.76 MB). `Bank.default()` describes them through the per-file cache; reading no longer depends on
running from the repository. The default holds only the most common fonts, chosen one by one, and
starts with Vazirmatn alone (the 9 static weights, unchanged from the v33.003 release). The B fonts
are not shipped for now: `core-b` and every other collection stay in this folder, private again,
and can be used with `--bank bank` or `--fonts`. Which B fonts count as most common, and whether they
may be shipped (no written licence), is the next decision.

**B Nazanin, B Mitra and B Lotus ship with Dabir** (decided 2026-11-28, the same day). The three B font
families seen most, Regular and Bold, in both builds: Borna Rayaneh's originals (6 files, from
`bfonts.zip`) and MRT's (12 files: the "B …" builds and the "2  …" builds with Persian digits, which
the HIES questionnaires were set with), copied byte for byte from the bornaray and mrt-384
collections into `src/dabir/fonts/bornaray/` and `src/dabir/fonts/mrt-384/`, each with a
`SOURCE.md`. No written licence (see the core B fonts decision above): they ship because Borna
Rayaneh distributes them freely and they are in wide use. The default fonts are now 27 files
(2.2 MB). On the triage demo PDF, B Nazanin is identified with no bank folder (211/211) and the
render check verifies its 3 lines from the shipped file.

**B Titr ships too** (decided 2026-11-28, the same day). The B font for headings, Bold only: Borna
Rayaneh's `BTITRBD.TTF` and MRT's `BTitrBd.ttf` and `STITRBD.TTF` ("2  Titr", Persian digits), copied
byte for byte from the collections, on the same reasoning as the other B fonts. The default fonts are
now 30 files.

**B Zar and B Yekan ship too** (decided 2026-11-28, the same day). B Zar in Regular and Bold, B Yekan
in Regular (its only weight): Borna Rayaneh's `BZAR.TTF`, `BZARBOLD.TTF`, `BYEKAN.TTF` and MRT's
`BZar.ttf`, `BZarBd.ttf`, `SZAR.TTF`, `SZARBD.TTF`, `BYekan.ttf`, `SYEKAN.TTF`, copied byte for byte
from the collections, on the same reasoning as the other B fonts. The default fonts are now six B
families in both builds (30 files) and Vazirmatn (9): 39 files.

**The shipped fonts on the HIES questionnaires** (measured 2026-11-28). The questionnaires are on this
machine after all (`HIESIR-Codebook/data/pdf`); the earlier notes saying otherwise were wrong. With
only the fonts that ship with Dabir (six B families in Borna's and MRT's builds, and Vazirmatn), on
1383–1403: 99.0–99.9% of the visible characters are read by shape (`shape` or `proposed`), none
`unverified` except 0.3% in 1393–1394, and 99.7–100% of the line segments the render check can test
are verified. 1382 stays at 43%: its main font, `TTE19FF6E8t00`, is in no bank. Broken ToUnicode maps
(font triage): 1395 7 fonts, 1396 2, 1399 7, 1401 14, 1402 6, no other year. Unidentified fonts are
the Microsoft Latin fonts (0–17 font objects a year).

**The bank folder leaves git** (2026-11-28). The fonts that ship, their hashes and their provenance
are in the package (`src/dabir/fonts/`, `fonts.csv`, a `SOURCE.md` per source), so the repository's
`bank/` folder is only a maintainer's workshop for larger, private banks, and git now ignores all of
it. This history moved from `bank/history.md` to `docs/design/history.md`; the folder's README became [The
font bank](../guides/bank.md); its copy of the Vazirmatn licence, the same file as
`src/dabir/fonts/vazirmatn/OFL.txt`, was dropped; `sources.csv` stays on the machine that keeps the
collections.

**Sahel joins the maintainer's bank folder** (2026-12-24; it does not ship with Dabir). Sahel v3.4.0
(2020-02-21) by Saber Rastikerdar, SIL OFL 1.1, from
<https://github.com/rastikerdar/sahel-font/releases/tag/v3.4.0> (`sahel-font-v3.4.0.zip`, SHA-256
`3437606dbc3044289310dde3a9b63decdc7727e10dd01a4889cf5a04dfe070ad`): the 5 static weights, with Latin
and with Farsi digits (10 files); not the builds without Latin, nor the variable font. The 1403 budget
law is set in a different build (527 glyphs, not 552): its main text font matches 5 of 191 glyphs, and
the main bold font none, so it is `partial` at best. Measured on 46 PDFs with the bank folder before
and after: no character changes. In each copy of the law 23,769 glyphs are now confirmed by shape, and
7 lines out of some 7,400 lose word spaces, because the space width comes from the partial match (0.273 em)
and no longer from the PDF's own font (0.269 em), and spaces squeezed to about half of it fall below the threshold.
The other 44 PDFs read the same.

**The B font files go to PyPI with the package** (decided 2026-12-25). The first release on PyPI ships
the same 39 font files as the repository, the 30 B fonts among them, on the same reasoning as before:
Borna Rayaneh distributes the B fonts freely and they are in wide use. They still carry no written
licence, and 20 of the 30 are MRT's modified builds. Shipping only their tables was considered: glyphs
would still be identified, but the render check would skip B font lines unless given the files. The
package's licence expression (`MIT AND OFL-1.1`) covers Dabir's code and Vazirmatn, not the B fonts;
the README says so.
