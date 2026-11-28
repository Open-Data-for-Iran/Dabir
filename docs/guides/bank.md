# The font bank

Dabir identifies the fonts embedded in a PDF by their glyph shapes ([font
identification](../concepts/identification.md)), against three sets of fonts, tried in this order:

1. **Supplied fonts**: the fonts the PDF was made with, given by whoever reads it
   (`dabir.read(pdf, fonts=DIR)`, `--fonts DIR`).
2. **The fonts that ship with Dabir**: plain font files in the package, `src/dabir/fonts/`, one folder
   per source, every file listed with its hash in `fonts.csv`. A handful of the most common fonts:
   B Nazanin, B Mitra, B Lotus and B Zar (Regular and Bold), B Titr (Bold) and B Yekan (Regular), in
   Borna Rayaneh's builds and MRT's (30 files), and Vazirmatn (9 weights, SIL OFL 1.1). This is the
   default bank (`Bank.default()`).
3. **A bank folder** (`--bank FOLDER`): sources packed as collections, for whoever keeps a larger
   set of fonts. It lives on that person's machine only: no bank folder is in git.

Every font file is described once (outline keys, advances, the characters each glyph stands for) and
cached by its hash (`%LOCALAPPDATA%\dabir\fonts`, `~/.cache/dabir/fonts`, or `DABIR_CACHE`).
[History](../design/history.md) records how the fonts that ship came to be chosen, source by source.

## Find out what is missing

```powershell
uv run dabir fonts FILE.pdf
```

```text
   font  PDF font                         status            match  bank font
    795  ABCDEE+B Mitra                   identified      103/103  B Mitra Regular, Version 2.01 - Build 1379 [309369904539]
   ...
```

`match` is glyphs matched by shape and width out of those compared. A font needs 95% to be
`identified`. Below that it is `partial`: usually a different build of a font the bank has (the HIES
questionnaires use modified copies of the B fonts whose digits differ). With no match at all it is
`unidentified`. The PDF's font name (after the six-letter subset prefix) says what to look for.

## Supply the fonts

Usually you do not need to add anything to the bank: put the fonts the PDF was made with in a folder
and pass it with each read.

```powershell
uv run dabir fonts FILE.pdf --fonts C:\path\to\fonts
```

In Python, `dabir.read(pdf, fonts="C:/path/to/fonts")`, or `bank.with_fonts(folder)` to load them once
for many files. Every `.ttf`, `.otf` and `.ttc` under the folder is described the first time it is
seen and cached. Supplied fonts show as source `user`. A file identical to a bank font adds its
file, so the render check can draw that font.

**Supplied fonts come first.** Each font of the PDF is matched against the supplied fonts before the
default bank: when a supplied font draws it (95% of its glyphs match), it is chosen, even where a
default font draws the same shapes. A PDF font none of them draws falls back to the default bank.
The `layer` column of `dabir fonts` (`identified.parquet`) says which: `supplied` or `default`.

## Add a font that ships with Dabir

Only fonts whose files may be shared, and only the most common ones:

1. Put the files in `src/dabir/fonts/<source>/`, unchanged, with the licence and a `SOURCE.md` that
   says where they came from (release, download, hash).
2. Add a line per file to `src/dabir/fonts/fonts.csv` (path, sha256, family, style, source, licence,
   page). A test checks that every file is listed with its hash.
3. Record the decision in [History](../design/history.md).

## Fonts and licences

- **The fonts that ship with Dabir** (`src/dabir/fonts/`) are in git and in the package. Vazirmatn
  is under the SIL Open Font License 1.1. The B fonts carry no written licence ("(c) 2000 Borna
  Rayaneh", trademarks "Parsa"); these six B families ship because Borna Rayaneh distributes them
  freely on its own website and they are in wide use; the MRT builds among them are modified copies
  from MRT's pack ([History](../design/history.md); each folder's `SOURCE.md` says where its files came from).
- **A bank folder's font files** (its collections, and any downloaded archives) are private. Do not
  commit them, attach them to issues, or put them in a release.
- **The bank tables** (`fonts.parquet`, `glyphs.parquet`, built locally) hold facts *about* the fonts:
  names, versions, metrics, and for each glyph an outline key (a hash of its shape), its advance width
  and the characters it stands for. They hold no outlines, no font files, and no copyright or
  trademark text, and name fields that carry an email address or phone number (left there by
  repackagers) are blanked.

Whether a font may be added to a bank, and whether its derived tables may be published, depends on
that font's licence; check it before adding a source.

## A bank folder

For a larger set of fonts than the package ships, kept with their provenance. Read with it by passing
`--bank FOLDER` (`dabir.read(pdf, bank=FOLDER)`); it replaces the default bank for that read.

| Path | Content | Edited by |
|---|---|---|
| `sources.csv` | every source: whether it is in this bank, its collection file, where it came from | people, `bank add` |
| `fonts/<source>.parquet` | a **collection**: the source's font files, byte for byte, with its provenance | `bank add`, `bank pack` |
| `fonts.parquet`, `glyphs.parquet` | one row per font, one per glyph: built from the collections on first use, rebuilt when the sources or `DESCRIBE_VERSION` change | Dabir |

The repository ignores `bank/`, so a maintainer can keep one there (`--bank bank`, the default of the
`dabir bank` commands) without it reaching git.

### Add a folder of fonts

```powershell
uv run dabir bank add C:\path\to\fonts --source my-fonts --page "https://where.they.came.from"
```

This looks for `.ttf`, `.otf` and `.ttc` files at any depth, in any letter case, and then:

1. packs them into one **collection**, `bank/fonts/my-fonts.parquet`, byte for byte (unreadable
   files are left out and reported);
2. adds a row for the source to `bank/sources.csv`, with where it came from;
3. describes the fonts the bank does not hold yet (same bytes, from any source) into
   `bank/fonts.parquet` and `bank/glyphs.parquet` in place, which gives byte for byte what a full
   `build` gives.

Record provenance as you add: `--download` (the link), `--archive` and `--archive-sha256` (the file
you downloaded), `--extracted-with` (how you got the fonts out of it), `--notes`. A source name is
used once; a corrected source is a new source.

To keep a collection without building it into the tables (to try it out, or keep it for the
record), add `--not-in-bank`. To change your mind later, edit `in_bank` in `sources.csv`: the tables
follow on next use.

### Check that it worked

```powershell
uv run dabir fonts FILE.pdf --bank bank
```

```powershell
uv run dabir bank show "b mitra bold"
```

`bank show` prints a font's identity and every glyph with the characters it stands for. Give a
`font_id` prefix when several fonts match the name.

### Rebuild the tables

```powershell
uv run dabir bank build
```

You rarely need to: the tables are a cache of the sources marked `in_bank: yes`, and Dabir rebuilds
them by itself when they no longer match (a source added or switched in or out, or a Dabir update
that changes what describing a font records). `build` does it now and reports what changed since the
last build. Each font file is described once and cached by its hash, so a rebuild is quick.

A folder of font files under `fonts/` is read as a source by `build` too (named after the folder),
for trying fonts out before packing them.

### Collections

A collection is one Parquet file holding one source's font files exactly as found, one row per file
(each distinct file once, sorted by `sha256`, in row groups of 4 so one font reads alone). The files
are never re-saved, so their hashes stay meaningful.

The source's provenance (name, page, download link, the downloaded file and its hash, how the fonts
were extracted, the pack date and Dabir version) is in the file's metadata (`dabir.collection`, JSON),
so a collection still says where it came from when copied elsewhere. A collection is written once;
a corrected source is a new file. Zstd at level 19: MRT's 647 fonts, 52.7 MB, take 22.3 MB.

| Command | Does |
|---|---|
| `dabir bank info COLLECTION --files` | prints a collection's provenance and its files |
| `dabir bank export COLLECTION FOLDER` | writes its files back, at their original paths (pass the folder with `--fonts`) |
| `dabir bank pack FOLDER OUT --source NAME` | makes a collection without touching a bank |

### `sources.csv`

| Column | Meaning |
|---|---|
| `source` | the source's name (also the collection's file name and the `source` column of `fonts.parquet`) |
| `in_bank` | `yes`: built into the tables; `no`: kept, not built |
| `collection`, `collection_sha256` | the file under `fonts/` and its hash |
| `page`, `download`, `archive`, `archive_sha256` | where it came from, and the downloaded file |
| `fonts`, `retrieved`, `notes` | files in the collection, date, notes |

The columns of `fonts.parquet`, `glyphs.parquet` and of a collection are in [the tables
reference](../reference/tables.md#bank-fonts), generated from the code.

### In Python

```python
import polars as pl
from dabir.collection import font_bytes

glyphs = pl.read_parquet("bank/glyphs.parquet")
glyphs.filter(pl.col("cmap").list.contains(0x06F4))  # every glyph that stands for ۴
font = pl.read_parquet("bank/fonts.parquet").row(0, named=True)
data = font_bytes(f"bank/fonts/{font['source']}.parquet", font["sha256"])  # the font file itself
```
