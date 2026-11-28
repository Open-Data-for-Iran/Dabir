"""Command line: ``dabir <command>``, built with Typer.

- ``dabir bank build``: describe every font under ``bank/fonts/`` into ``bank/fonts.parquet`` and
  ``bank/glyphs.parquet``.
- ``dabir bank add FOLDER --source NAME``: pack every font under a folder (any depth) into a
  collection, ``bank/fonts/NAME.parquet``, record it in ``bank/sources.csv`` and add its new fonts
  to the tables (``--not-in-bank`` keeps it out of the default bank).
- ``dabir bank pack FOLDER OUT --source NAME``, ``dabir bank export COLLECTION DIR``,
  ``dabir bank info COLLECTION``: make, unpack and inspect collection files.
- ``dabir bank show QUERY``: a font's identity and glyph table, by id prefix, name or file.
- ``dabir glyphs FILE.pdf``: the glyph records of a page, or of the whole file into Parquet.
- ``dabir serve``: a local web viewer; upload a PDF and inspect each glyph (needs the viz extra).
- ``dabir fonts FILE.pdf``: which bank font drew each font of the PDF.
- ``dabir chars FILE.pdf``: the character each glyph of a page shows, and how that was decided.
- ``dabir check FILE.pdf``: the render check (docs/design/as-seen.md §9): each line's text, shaped with
  the identified bank fonts, must give the page's glyphs in the page's places.
- ``dabir text FILE.pdf``: a page as text in reading order, as a reader sees it: blocks (cells,
  paragraphs) separated by blank lines, or `--lines`.

Commands that cannot run print the reason on standard error and exit with 1 (`_fail`).
"""

from __future__ import annotations

import contextlib
import sys
from pathlib import Path
from typing import Annotated, Any, NoReturn

import typer
from typer.core import TyperGroup

from . import __version__

_CONTEXT = {"help_option_names": ["-h", "--help"]}

app = typer.Typer(
    name="dabir",
    help="Read Persian text out of PDFs correctly.",
    context_settings=_CONTEXT,
    add_completion=False,
    pretty_exceptions_enable=False,
)
bank_app = typer.Typer(help="the reference font bank", context_settings=_CONTEXT)
app.add_typer(bank_app, name="bank")


# --- options shared by several commands -----------------------------------------------------------

BankDir = Annotated[Path, typer.Option("--bank", help="the bank folder")]
ReadBank = Annotated[
    Path | None,
    typer.Option("--bank", help="a bank folder to read with instead of the fonts that ship with Dabir"),
]
MapFile = Annotated[
    Path | None,
    typer.Option("--map", help="a CSV of glyphs mapped by hand (outline key -> character)"),
]
FontsDir = Annotated[
    Path | None,
    typer.Option("--fonts", help="a folder of font files to use as well (the fonts the PDF was set with)"),
]
Pdf = Annotated[Path, typer.Argument(metavar="PDF", help="the PDF file", show_default=False)]
Folder = Annotated[
    Path, typer.Argument(metavar="FOLDER", help="the folder to read fonts from", show_default=False)
]
Limit = Annotated[int | None, typer.Option(help="print at most this many glyphs")]

_PROV = "Provenance"
Page = Annotated[str, typer.Option(help="where the fonts came from (web page)", rich_help_panel=_PROV)]
Download = Annotated[str, typer.Option(help="the download link", rich_help_panel=_PROV)]
Archive = Annotated[str, typer.Option(help="the downloaded file's name", rich_help_panel=_PROV)]
ArchiveSha = Annotated[str, typer.Option(help="the downloaded file's SHA-256", rich_help_panel=_PROV)]
ExtractedWith = Annotated[str, typer.Option(help="how the fonts were taken out of it", rich_help_panel=_PROV)]
Notes = Annotated[str, typer.Option(help="a note", rich_help_panel=_PROV)]


def _fail(message: str) -> NoReturn:
    print(f"dabir: {message}", file=sys.stderr)
    raise typer.Exit(1)


def _utf8_output() -> None:
    """Persian text must print on consoles whose default encoding can't hold it (Windows cp1252)."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            with contextlib.suppress(ValueError, OSError):
                reconfigure(encoding="utf-8", errors="replace")


def _need_file(path: Path) -> None:
    if not path.is_file():
        _fail(f"no file {path}")


def _need_bank(bank_dir: Path) -> None:
    from .bank import has_bank, tables_current

    if not has_bank(bank_dir):
        _fail(f"no bank at {bank_dir}: no tables and no fonts under {bank_dir / 'fonts'}")
    if not tables_current(bank_dir):
        print(f"note: building the bank's tables from {bank_dir / 'fonts'} (once)", file=sys.stderr)


def _version(value: bool) -> None:
    if value:
        print(f"dabir {__version__}")
        raise typer.Exit()


@app.callback(invoke_without_command=True)
def _root(
    ctx: typer.Context,
    version: Annotated[
        bool | None,
        typer.Option("--version", callback=_version, is_eager=True, help="print the version and exit"),
    ] = None,
) -> None:
    if ctx.invoked_subcommand is None:
        print(ctx.get_help())


@bank_app.callback(invoke_without_command=True)
def _bank_root(ctx: typer.Context) -> None:
    if ctx.invoked_subcommand is None:
        print(ctx.get_help())


# --- dabir bank ---------------------------------------------------------------------------------


@bank_app.command("build", help="describe every font under BANK/fonts into BANK/*.parquet")
def bank_build(bank: BankDir = Path("bank")) -> None:
    from .bank import build

    fonts = bank / "fonts"
    if not fonts.is_dir():
        _fail(f"no font folder at {fonts}")
    r = build(fonts, bank)
    print(f"{r.fonts} fonts from {r.files} files -> {bank / 'fonts.parquet'}, {bank / 'glyphs.parquet'}")
    print(f"sources in the bank: {', '.join(r.sources) or '(none)'}")
    if r.left_out:
        print(f"kept but not in the bank (sources.csv in_bank: no): {', '.join(r.left_out)}")
    if r.duplicates:
        print(f"{len(r.duplicates)} identical files skipped")
    print(
        f"since the last build: {len(r.added)} fonts added, {len(r.removed)} removed, "
        f"{r.glyphs_changed} glyph rows changed in the others"
    )
    for file, err in r.errors:
        print(f"  could not read {file}: {err}", file=sys.stderr)


@bank_app.command(
    "add", help="pack every font under a folder (any depth) into BANK/fonts/SOURCE.parquet and add it"
)
def bank_add(
    folder: Folder,
    source: Annotated[str, typer.Option(help="a name for this source (letters, digits, . _ -)")],
    page: Page = "",
    download: Download = "",
    archive: Archive = "",
    archive_sha256: ArchiveSha = "",
    extracted_with: ExtractedWith = "",
    notes: Notes = "",
    not_in_bank: Annotated[
        bool,
        typer.Option("--not-in-bank", help="keep the collection but leave it out of the default bank"),
    ] = False,
    bank: BankDir = Path("bank"),
) -> None:
    from .bank import add_directory

    if not folder.is_dir():
        _fail(f"no folder {folder}")
    try:
        r = add_directory(
            folder,
            bank,
            source,
            include=not not_in_bank,
            page=page,
            download=download,
            archive=archive,
            archive_sha256=archive_sha256,
            extracted_with=extracted_with,
            notes=notes,
        )
    except ValueError as e:
        _fail(str(e))
    print(f"{r.found} font files packed -> {r.collection}")
    if not_in_bank:
        print(
            f"source {r.source!r} kept, not in the bank (sources.csv in_bank: no); the tables are unchanged"
        )
    else:
        print(
            f"{len(r.added)} added to the bank as source {r.source!r} ({r.fonts} fonts), "
            f"{len(r.duplicates)} already in the bank"
        )
    if r.errors:
        print(f"{len(r.errors)} unreadable, left out")
    for file, err in r.errors:
        print(f"  could not read {file}: {err}", file=sys.stderr)
    tables = f", {bank / 'fonts.parquet'}, {bank / 'glyphs.parquet'}" if r.added else ""
    print(f"-> {bank / 'sources.csv'}{tables}")


@bank_app.command("pack", help="pack every font under a folder into a collection file")
def bank_pack(
    folder: Folder,
    out: Annotated[
        Path,
        typer.Argument(metavar="OUT", help="the collection file to write (.parquet)", show_default=False),
    ],
    source: Annotated[str, typer.Option(help="the source's name, stored in the collection")],
    page: Page = "",
    download: Download = "",
    archive: Archive = "",
    archive_sha256: ArchiveSha = "",
    extracted_with: ExtractedWith = "",
    notes: Notes = "",
    force: Annotated[bool, typer.Option("--force", help="replace an existing file")] = False,
) -> None:
    from .collection import pack

    if not folder.is_dir():
        _fail(f"no folder {folder}")
    if out.exists() and not force:
        _fail(f"{out} exists (collections are written once; --force replaces it)")
    r = pack(
        folder,
        out,
        source,
        page=page,
        download=download,
        archive=archive,
        archive_sha256=archive_sha256,
        extracted_with=extracted_with,
        notes=notes,
    )
    print(f"{r.files} font files -> {out} ({out.stat().st_size / 1e6:.1f} MB)")
    if r.duplicates:
        print(f"{len(r.duplicates)} identical files packed once")
    for file, err in r.errors:
        print(f"  left out {file}: {err}", file=sys.stderr)


@bank_app.command("export", help="write a collection's font files back to a folder")
def bank_export(
    collection: Annotated[
        Path, typer.Argument(metavar="COLLECTION", help="the collection file", show_default=False)
    ],
    dir: Annotated[Path, typer.Argument(metavar="DIR", help="the folder to write into", show_default=False)],
) -> None:
    from .collection import export

    if not collection.is_file():
        _fail(f"no collection {collection}")
    print(f"{export(collection, dir)} font files -> {dir}")


@bank_app.command("info", help="a collection's provenance and contents")
def bank_info(
    collection: Annotated[
        Path, typer.Argument(metavar="COLLECTION", help="the collection file", show_default=False)
    ],
    files: Annotated[bool, typer.Option("--files", help="list every file")] = False,
) -> None:
    import polars as pl

    from .collection import collection_info, read_collection

    if not collection.is_file():
        _fail(f"no collection {collection}")
    for k, v in sorted(collection_info(collection).items()):
        print(f"{k}: {v}")
    rows = read_collection(collection, with_data=False)
    print(f"size: {collection.stat().st_size / 1e6:.1f} MB for {rows['size'].sum() / 1e6:.1f} MB of fonts")
    formats = ", ".join(f"{n} {f}" for f, n in rows.group_by("format").len().sort("format").iter_rows())
    print(f"formats: {formats}")
    if files:
        table = rows.select("sha256", "path", "family", "style", "version", "glyphs")
        with pl.Config(tbl_rows=-1, tbl_width_chars=200, fmt_str_lengths=60, tbl_hide_dataframe_shape=True):
            print(table.with_columns(pl.col("sha256").str.slice(0, 12)))


_SHOW_FIELDS = (
    "version",
    "vendor",
    "created",
    "modified",
    "units_per_em",
    "glyphs",
    "space_advance",
    "outlines",
    "cmap_subtables",
    "gsub_features",
    "shape_digest",
    "sha256",
    "source",
    "file",
)


@bank_app.command("show", help="print a font's identity and glyphs")
def bank_show(
    query: Annotated[
        str,
        typer.Argument(
            metavar="QUERY",
            help="font id prefix, or part of the family + style or file name",
            show_default=False,
        ),
    ],
    all: Annotated[bool, typer.Option("--all", help="print every matching font")] = False,
    bank: BankDir = Path("bank"),
) -> None:
    from .bank import Bank, format_glyphs

    fonts = Bank(bank)
    found = fonts.find(query)
    if found.height == 0:
        _fail(f"no font matches {query!r}")
    if found.height > 1 and not all:
        print(f"{found.height} fonts match; give an id prefix, or --all:")
        for r in found.iter_rows(named=True):
            print(
                f"  {r['font_id']}  {r['family']} {r['style']}  {r['version']}  created {r['created']}"
                f"  {r['glyphs']} glyphs  {r['file']}"
            )
        return
    for r in found.iter_rows(named=True):
        print(f"{r['font_id']}  {r['family']} {r['style']}")
        for k in _SHOW_FIELDS:
            v = r[k]
            print(f"  {k:<15} {', '.join(v) if isinstance(v, list) else v}")
        print(format_glyphs(fonts.glyph_table(r["font_id"])))
        print()


# --- reading a PDF ------------------------------------------------------------------------------


@app.command("glyphs", help="the glyph records of a PDF")
def glyphs(
    pdf: Pdf,
    page: Annotated[int, typer.Option(help="page to print, from 1")] = 1,
    limit: Limit = None,
    out: Annotated[
        Path | None, typer.Option(help="write fonts.parquet and glyphs.parquet for all pages here")
    ] = None,
) -> None:
    from .pdf import format_page, read_pdf

    _need_file(pdf)
    doc = read_pdf(pdf, pages=None if out else [page - 1])
    if doc.repaired:
        print(f"note: {pdf.name} could not be read as written and was repaired with qpdf:", file=sys.stderr)
        for w in doc.warnings[:5]:
            print(f"  {w}", file=sys.stderr)
    if out:
        doc.write(out)
        print(f"{doc.glyphs.height} glyphs, {doc.fonts.height} fonts, {doc.pages} pages -> {out}")
        return
    if not 1 <= page <= doc.pages:
        _fail(f"{pdf.name} has {doc.pages} pages")
    print(f"{pdf.name}, page {page} of {doc.pages}")
    print(format_page(doc, page - 1, limit=limit))


@app.command("fonts", help="which bank font drew each font of a PDF, and is its ToUnicode map sound")
def fonts(
    pdf: Pdf,
    bank: ReadBank = None,
    fonts_dir: FontsDir = None,
    wrong: Annotated[bool, typer.Option("--wrong", help="list the wrong entries of each broken map")] = False,
    out: Annotated[
        Path | None, typer.Option(help="also write the tables (glyphs with their bank glyphs) here")
    ] = None,
) -> None:
    from .identify import bank_glyphs, format_fonts, identify_fonts
    from .pdf import read_pdf
    from .triage import font_report, format_report, map_entries

    _need_file(pdf)
    fonts_bank = _load_bank(bank, fonts_dir)
    doc = read_pdf(pdf)
    if doc.repaired:
        print(f"note: {pdf.name} was repaired with qpdf before reading", file=sys.stderr)
    found = identify_fonts(doc, fonts_bank)
    report = font_report(doc, fonts_bank, found)
    print(f"{pdf.name}: {doc.pages} pages, {found.height} fonts")
    print(format_fonts(found))
    print()
    print(format_report(report, examples=wrong))
    if out:
        doc.write(out)
        found.write_parquet(out / "identified.parquet", compression="zstd")
        report.write_parquet(out / "font_report.parquet", compression="zstd")
        map_entries(doc, fonts_bank, found).write_parquet(out / "map_entries.parquet", compression="zstd")
        bank_glyphs(doc, fonts_bank, found).write_parquet(out / "glyphs.parquet", compression="zstd")
        print(f"-> {out}")


@app.command("chars", help="the character each glyph of a page shows")
def chars(
    pdf: Pdf,
    page: Annotated[int, typer.Option(help="page to print, from 1")] = 1,
    limit: Limit = None,
    bank: ReadBank = None,
    fonts_dir: FontsDir = None,
    map_file: MapFile = None,
    out: Annotated[Path | None, typer.Option(help="write chars.parquet for all pages here")] = None,
) -> None:
    from .chars import format_chars, glyph_chars
    from .identify import identify_fonts
    from .pdf import read_pdf

    _need_file(pdf)
    fonts_bank = _load_bank(bank, fonts_dir)
    doc = read_pdf(pdf, pages=None if out else [page - 1])
    if not 1 <= page <= doc.pages:
        _fail(f"{pdf.name} has {doc.pages} pages")
    table = glyph_chars(doc, fonts_bank, identify_fonts(doc, fonts_bank), mapping=_load_mapping(map_file))
    print(f"{pdf.name}, page {page} of {doc.pages}")
    print(format_chars(table, page - 1, limit=limit))
    if out:
        out.mkdir(parents=True, exist_ok=True)
        table.write_parquet(out / "chars.parquet", compression="zstd")
        print(f"-> {out / 'chars.parquet'} ({table.height} glyphs, all pages)")


def _load_mapping(path: Path | None) -> Any:
    """The mapping in `path`, or None; exits with 1 when the file is missing."""
    from .mapping import Mapping

    if path is None:
        return None
    if not path.is_file():
        _fail(f"no mapping file {path}")
    return Mapping.load(path)


def _load_bank(bank: Path | None, fonts: Path | None) -> Any:
    """The bank (the fonts that ship with Dabir, or the folder given with --bank), with the fonts
    under `fonts` added when given; exits with 1 when it cannot load."""
    from .bank import Bank

    if bank is None:
        loaded = Bank.default()
    else:
        _need_bank(bank)
        loaded = Bank(bank)
    if fonts is None:
        return loaded
    if not fonts.is_dir():
        _fail(f"no fonts folder {fonts}")
    return loaded.with_fonts(fonts)


def _read(
    pdf: Path,
    bank: Path | None,
    page: int,
    pages: list[int] | None,
    fonts: Path | None = None,
    mapping: Path | None = None,
) -> Any:
    """`dabir.read` for a command; exits with 1 when it cannot run."""
    from .reading import read

    _need_file(pdf)
    r = read(pdf, _load_bank(bank, fonts), pages=pages, mapping=_load_mapping(mapping))
    if not 1 <= page <= r.pages:
        _fail(f"{pdf.name} has {r.pages} pages")
    return r


@app.command("text", help="a page as lines of text, as a reader sees it")
def text(
    pdf: Pdf,
    page: Annotated[int, typer.Option(help="page to print, from 1")] = 1,
    all: Annotated[bool, typer.Option("--all", help="print every page")] = False,
    lines: Annotated[
        bool, typer.Option("--lines", help="print lines (with their segments), not blocks")
    ] = False,
    tabs: Annotated[
        bool, typer.Option("--tabs", help="with --lines: separate segments with tabs, not ' | '")
    ] = False,
    bank: ReadBank = None,
    fonts_dir: FontsDir = None,
    map_file: MapFile = None,
    out: Annotated[
        Path | None,
        typer.Option(
            help="write identified fonts, font report, characters, lines (with their render"
            " check), words, segments, blocks, cells and checks for all pages here"
        ),
    ] = None,
) -> None:
    r = _read(pdf, bank, page, None if (out or all) else [page - 1], fonts_dir, map_file)
    for p in range(r.pages) if all else [page - 1]:
        if all:
            print(f"--- page {p + 1}")
        if lines:
            t = r.page_text(p, lines=True)
            print(t if tabs else t.replace("\t", " | "))
        else:
            print(r.page_text(p))
    if out:
        r.write(out)
        print(
            f"-> {out} ({r.blocks.blocks.height} blocks, {r.lines.lines.height} lines, "
            f"{r.lines.words.height} words, all pages)",
            file=sys.stderr,
        )


@app.command("check", help="the render check: does the extracted text redraw the page?")
def check(
    pdf: Pdf,
    page: Annotated[int, typer.Option(help="page to check, from 1")] = 1,
    all: Annotated[bool, typer.Option("--all", help="check every page")] = False,
    show: Annotated[int, typer.Option(help="failed segments to print")] = 20,
    bank: ReadBank = None,
    fonts_dir: FontsDir = None,
    map_file: MapFile = None,
    out: Annotated[
        Path | None, typer.Option(help="also write the result for every segment to this .parquet file")
    ] = None,
) -> None:
    import polars as pl

    from .render import format_checks, line_checks

    r = _read(pdf, bank, page, None if all else [page - 1], fonts_dir, map_file)
    found, checks = r.lines, r.check()
    per_line = line_checks(checks)
    print(
        "lines: "
        + ", ".join(f"{n} {c}" for c, n in per_line.group_by("check").len().sort("check").iter_rows())
    )
    print(format_checks(checks))
    failed = (
        checks.filter(pl.col("check") == "failed")
        .join(found.segments.select("page", "line", "segment", "text"), on=["page", "line", "segment"])
        .sort("page", "line", "segment")
    )
    for f in failed.head(show).iter_rows(named=True):
        print(
            f"page {f['page'] + 1} line {f['line']} segment {f['segment']}: {f['reason']} at glyph {f['seq']}"
            f": expected {f['expected']}, found {f['found']}" + (f" ({f['detail']})" if f["detail"] else "")
        )
        print(f"    {f['text']}")
    if failed.height > show:
        print(f"... {failed.height - show} more failed segments (--show N)")
    if out:
        checks.write_parquet(out, compression="zstd")
        print(f"-> {out}", file=sys.stderr)


@app.command("serve", help="a local web viewer: upload a PDF and inspect its glyphs")
def serve(
    host: Annotated[str, typer.Option(help="address to listen on")] = "127.0.0.1",
    port: Annotated[int, typer.Option(help="port")] = 8765,
    bank: ReadBank = None,
    fonts_dir: FontsDir = None,
    map_file: MapFile = None,
) -> None:
    from importlib.util import find_spec

    if find_spec("starlette") is None or find_spec("uvicorn") is None:
        _fail("the viewer needs the viz extra: uv sync --extra viz")
    from .serve import run

    if fonts_dir is not None and not fonts_dir.is_dir():
        _fail(f"no fonts folder {fonts_dir}")
    run(host=host, port=port, bank_dir=bank, fonts_dir=fonts_dir, map_file=map_file)


def command() -> TyperGroup:
    """The ``dabir`` command as a group of commands (read by docs/gen_reference.py)."""
    return typer.main.get_command(app)


def main(argv: list[str] | None = None) -> int:
    """Run ``dabir`` with ``argv`` (default: ``sys.argv[1:]``) and return its exit code: 0 on
    success, 1 when a command cannot run, 2 for a usage error."""
    _utf8_output()
    try:
        app(args=sys.argv[1:] if argv is None else argv, prog_name="dabir")
    except SystemExit as e:
        return e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
    return 0
