# Extract text from the command line

Every command takes the PDF as its first argument. Pages count from 1. Commands that need the bank
look for it in `./bank`; give `--bank FOLDER` to use another.

## A page, or the whole file

```powershell
uv run dabir text FILE.pdf --page 3
```

```powershell
uv run dabir text FILE.pdf --all
```

`--all` prints every page, each after a `--- page N` line. By default the text comes as blocks
separated by blank lines. `--lines` prints one line per line of the page instead, with its segments
(table cells) separated by ` | `, or by a tab with `--tabs`:

```powershell
uv run dabir text FILE.pdf --page 3 --lines --tabs
```

To save the text, redirect it to a file. Dabir always prints UTF-8, but Windows PowerShell 5.1
re-encodes what a program prints through the console's encoding, which can turn Persian into
question marks. Tell it the output is UTF-8 first:

```powershell
[Console]::OutputEncoding = [Text.Encoding]::UTF8
```

```powershell
uv run dabir text FILE.pdf --all | Out-File -Encoding utf8 FILE.txt
```

PowerShell 7, cmd and other shells need only `> FILE.txt`.

## Every level as tables

`--out FOLDER` writes Parquet tables for **all pages**, whichever page is printed:

```powershell
uv run dabir text FILE.pdf --out FILE-read
```

| File | One row per |
|---|---|
| `lines.parquet` | line, with its render check |
| `segments.parquet` | segment of a line (a table cell, a column), with its block and cell |
| `words.parquet` | word |
| `blocks.parquet` | block |
| `checks.parquet` | segment, with the render check's result |
| `cells.parquet` | table cell: a rectangle the drawn rules enclose, with its row, column and text |
| `chars.parquet` | glyph drawn, with its character, status and ToUnicode check |
| `identified.parquet` | font, with the bank font that drew it |
| `font_report.parquet` | font, with font triage's verdict on its ToUnicode map |

The earlier levels have commands of their own, each with `--out`:

| Command | Prints | `--out` writes |
|---|---|---|
| `dabir glyphs FILE.pdf` | a page's glyph records | `glyphs.parquet`, `fonts.parquet`, `pages.parquet`, `rules.parquet`, `maps.parquet` |
| `dabir fonts FILE.pdf` | which bank font drew each font, and font triage's verdict on each ToUnicode map (`--wrong` lists the wrong entries) | the five above, plus `identified.parquet`, `font_report.parquet` and `map_entries.parquet`; `glyphs.parquet` then holds each glyph's bank glyph |
| `dabir chars FILE.pdf` | a page's characters, with status and ToUnicode check | `chars.parquet` (a folder) |
| `dabir check FILE.pdf` | the render check's counts and failed segments | the checks (a `.parquet` file) |

[Read the output](output.md) describes the tables.

## Exit codes

Every command returns 0 on success and 1 when it cannot run: no such file, no bank (neither tables
nor fonts under `bank/fonts/`), or a page past the end. The message goes to standard error.

## Damaged PDFs

When the PDF reader cannot read a file as written (a broken cross-reference table, a font dictionary
it cannot find), Dabir has qpdf rewrite it and reads it again. It then prints a note to standard
error: `note: FILE.pdf could not be read as written and was repaired with qpdf`. Object numbers in
the `font` column refer to the repaired copy.

## All the commands

```powershell
uv run dabir --help
```

```powershell
uv run dabir text --help
```

The bank has commands of its own: see [The font bank](bank.md#a-bank-folder).
