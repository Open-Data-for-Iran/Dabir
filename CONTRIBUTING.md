# Contributing to Dabir

Dabir is part of Open Data for Iran. This page is for people who change its code, its bank or its
documentation.

## Set up

Dabir needs Python 3.11 or later and [uv](https://docs.astral.sh/uv/).

```powershell
uv sync
```

## Check your change

Before you send a change, all four of these should pass:

```powershell
uv run pytest
```

```powershell
uv run ruff check
```

```powershell
uv run ruff format --check
```

```powershell
uv run python docs/gen_reference.py --check
```

The last one fails when the code no longer matches the generated reference pages; run
`uv run python docs/gen_reference.py` to update them, and commit the result.

### Tests that need the corpus

Tests marked `corpus` read the HIES questionnaires and the bank, and skip themselves when either is
missing; the end of the run then says how many were skipped and where the files were looked for. The
questionnaires are looked for in `HIESIR-Codebook/data/pdf` beside this repository or beside any folder
above it (`tests/corpusfiles.py`). If yours are elsewhere, name the folder:

```powershell
$env:DABIR_HIES = "D:/questionnaires"
```

To run only the tests that need nothing outside the repository:

```powershell
uv run pytest -m "not corpus"
```

The render check's corpus test also needs the bank's font files (`bank/fonts/`), which are not in git.

### Test PDFs and fonts

Most tests build what they need: `tests/fontmaker.py` makes small fonts, `tests/shapefont.py` makes a
font HarfBuzz can shape, and `tests/pdfmaker.py` writes PDFs that draw with them. Prefer these to
adding files: a synthetic PDF shows exactly the case it tests, and needs no licence.

## Code

- One module per level of the pipeline (see the docstring of `dabir/__init__.py`). Each module's
  docstring says what it does and refers to the section of [docs/design/as-seen.md](docs/design/as-seen.md) it
  builds.
- Tables are polars data frames with a `*_SCHEMA` dictionary. Give every column a comment on its line:
  the [tables reference](docs/reference/tables.md) is generated from those comments.
- Thresholds are module constants with a comment saying what they decide; they appear in the
  [thresholds reference](docs/reference/thresholds.md).
- The public API is `dabir.__all__`. Every name in it needs a docstring (the reference generator
  stops without one). Adding a name there is a promise; changing one needs an entry in the changelog.
- Never trust a PDF's ToUnicode map: it is evidence, not an answer. Every character Dabir gives says
  how it was decided.
- No OCR, in any form. A glyph Dabir cannot identify is flagged, not guessed.
- Line length is 110.

## Documentation

- User pages are in `docs/` ([docs/index.md](docs/index.md)): getting started, guides, concepts. The
  reference pages under `docs/reference/` are generated: do not edit them by hand.
- A change that users would notice updates the guide that covers it, and [CHANGELOG.md](CHANGELOG.md).
- The design records ([problem.md](docs/design/problem.md), [engines.md](docs/design/engines.md),
  [as-seen.md](docs/design/as-seen.md)) are dated: when you build a phase, add an "As built" section with
  what was built and what it measured, rather than rewriting the plan.
- Words, spelling and colours follow [docs/design/style.md](docs/design/style.md): British spelling, the fixed terms
  (*glyph*, *character*, *half space*, *bank*, *outline key*, *rule*), and say plainly how sure
  Dabir is.

## The bank

- Add fonts with `dabir bank add` ([guide](docs/guides/bank.md)), and record where they came from:
  the `--page`, `--download`, `--archive-sha256` and `--extracted-with` options, and a paragraph in
  [docs/design/history.md](docs/design/history.md).
- `bank/` is ignored by git: a bank folder (collections, `sources.csv`, the tables built from them)
  stays on the machine that keeps it. Never commit font files from it, attach them to issues, or put
  them in a release ([Fonts and licences](docs/guides/bank.md#fonts-and-licences)).
- The fonts that ship with Dabir are plain files in `src/dabir/fonts/`, each listed with its hash in
  `fonts.csv`; only fonts whose licence allows it ([adding one](docs/guides/bank.md#add-a-font-that-ships-with-dabir)).
- When a change to `outline.py` or `bank.describe` changes what describing a font gives, bump
  `DESCRIBE_VERSION` in `bank.py`: cached descriptions and built tables are then redone everywhere.
  Outline keys change with it, so mappings (`--map` files) must be checked against the new keys.
- A mapping entry is a person's call made by looking at the glyph; say why in its `note`.

## Release

GitHub Actions publishes Dabir to PyPI ([release.yml](.github/workflows/release.yml)) by [Trusted
Publishing](https://docs.pypi.org/trusted-publishers/), so no token is stored anywhere. A version's
files can never be replaced on PyPI: a mistake needs a new version.

Once, before the first release:

1. In the repository's settings, make the environments `testpypi` and `pypi`. Give `pypi` a required
   reviewer: without one, a pushed tag publishes with nobody asked.
2. On PyPI and on TestPyPI, add a pending publisher for the project `dabir`: owner
   `Open-Data-for-Iran`, repository `Dabir`, workflow `release.yml`, environment `pypi` (on TestPyPI,
   `testpypi`).

For each release:

1. Set the version, in `pyproject.toml` and `uv.lock` with `uv version X.Y.Z`, and in
   `src/dabir/__init__.py` (a test checks that they agree). Date its section in
   [CHANGELOG.md](CHANGELOG.md).
2. Merge to `master`. To rehearse, run the Release workflow by hand on GitHub: it publishes to
   TestPyPI, once per version.
3. Tag the commit `vX.Y.Z` and push the tag. The workflow runs the checks, builds, tries the wheel on
   its own, and waits for the reviewer before it publishes.

## Licence

Dabir is MIT-licensed ([LICENSE](LICENSE)). By contributing you agree that your contribution is
released under the same licence.
