# Dabir documentation

Dabir (دبیر, "scribe") reads Persian text out of PDFs correctly, or says which part it could not
verify.

**New here?** Start with [Getting started](getting-started.md): install, the bank, and the text of
one page.

## Guides

| Page | For when you want to |
|---|---|
| [Extract text from the command line](guides/cli.md) | read a page or a file, and save every level as tables |
| [Use Dabir from Python](guides/python.md) | use `dabir.read` and the tables behind the text |
| [Read the output](guides/output.md) | know what each table and column means |
| [The render check](guides/render-check.md) | test the text by drawing it again, and read a failure |
| [The viewer](guides/viewer.md) | see every glyph, word and line drawn over the page |
| [The font bank](guides/bank.md) | the fonts Dabir matches against, supplying your own, and adding to a bank |
| [Map glyphs by hand](guides/mapping.md) | say what a glyph shows, for fonts nobody has or glyphs with several characters |
| [What Dabir does not read](guides/limits.md) | know where it stops: scans, missing fonts, layout |

## Concepts

| Page | Explains |
|---|---|
| [As-seen text](concepts/as-seen-text.md) | what Dabir's text is, and why not the PDF's own |
| [Font identification](concepts/identification.md) | outline keys, matching, and the bank |
| [Statuses](concepts/statuses.md) | how each character was decided, and how sure that is |
| [Coordinates](concepts/coordinates.md) | where positions are measured from |

## Reference

Generated from the source by `docs/gen_reference.py`; a test fails when they fall behind.

| Page | Lists |
|---|---|
| [Command line](reference/cli.md) | every command and option |
| [Python API](reference/python.md) | the public functions and classes, with their docstrings |
| [Tables](reference/tables.md) | every column of every table, with its type and meaning |
| [Thresholds](reference/thresholds.md) | the numbers the rules depend on |
| [Viewer API](reference/viewer-api.md) | the JSON endpoints behind `dabir serve` |

## Design records

Written while building Dabir, for those who work on it, in `docs/design/`. Each is dated; the specification records what was built under "As built".

| Page | Records |
|---|---|
| [problem.md](design/problem.md) | what is broken in Persian PDFs and why, and what Dabir must do |
| [engines.md](design/engines.md) | PDF engines compared on our PDFs, and why playa-pdf |
| [as-seen.md](design/as-seen.md) | the specification, level by level, with what was built and measured |
| [style.md](design/style.md) | the name, the icon, colours and words |
| [history.md](design/history.md) | how the bank came to hold what it holds, source by source |

## Project

| Page | For |
|---|---|
| [CONTRIBUTING.md](../CONTRIBUTING.md) | changing the code, the bank or the docs: checks, tests, conventions |
| [CHANGELOG.md](../CHANGELOG.md) | what changed in each version |
| [LICENSE](../LICENSE) | MIT |
