import subprocess
import sys

import polars as pl
import pytest
from pdfmaker import PDF, page_pdf, type0_font
from test_text import forms_font, run

import dabir
from dabir.bank import build
from dabir.cli import main


@pytest.fixture(scope="module")
def doc(tmp_path_factory):
    root = tmp_path_factory.mktemp("reading")
    (root / "fonts" / "s").mkdir(parents=True)
    forms_font().save(root / "fonts" / "s" / "f.ttf")
    build(root / "fonts", root)
    pdf = PDF()
    fonts = {"F1": type0_font(pdf, forms_font(), name=b"ABCDEE+Forms")}
    content = run(700, [("alefFin", 100), ("hehIni", 105), ("behIso", 113)]) + run(
        500, [("alefFin", 100), ("behIso", 160)]
    )
    path = root / "doc.pdf"
    path.write_bytes(page_pdf(fonts, content, pdf))
    return root, path


def test_read_gives_every_level(doc):
    root, path = doc
    r = dabir.read(path, bank=root)
    assert r.pages == 1
    assert r.fonts["status"].to_list() == ["identified"]
    assert r.chars.height == r.doc.glyphs.height
    assert r.page_text(0) == "ب ها\n\nب\n\nا"  # the two cells of the second line are blocks of their own
    assert r.page_text(0, lines=True) == "ب ها\nب\tا"
    assert r.text == r.page_text(0)


def test_read_takes_a_loaded_bank(doc):
    root, path = doc
    bank = dabir.Bank(root)
    assert dabir.read(path, bank=bank).bank is bank


def test_read_without_a_bank_says_so(doc, tmp_path):
    _, path = doc
    with pytest.raises(FileNotFoundError, match="no bank at"):
        dabir.read(path, bank=tmp_path)


def test_check_is_computed_once_and_written(doc, tmp_path):
    root, path = doc
    r = dabir.read(path, bank=root)
    checks = r.check()
    assert r.check() is checks
    assert set(checks["check"]) <= {"verified", "failed", "skipped"}
    r.write(tmp_path / "out")
    names = {p.name for p in (tmp_path / "out").iterdir()}
    assert names == {
        "identified.parquet",
        "font_report.parquet",
        "chars.parquet",
        "checks.parquet",
        "lines.parquet",
        "words.parquet",
        "segments.parquet",
        "blocks.parquet",
        "cells.parquet",
    }
    assert "check" in pl.read_parquet(tmp_path / "out" / "lines.parquet").columns
    chars = pl.read_parquet(tmp_path / "out" / "chars.parquet")
    assert chars.height == r.chars.height and "char_status" in chars.columns
    assert "cell" in pl.read_parquet(tmp_path / "out" / "segments.parquet").columns
    assert pl.read_parquet(tmp_path / "out" / "cells.parquet").height == r.cells.cells.height


def test_text_command_out_of_range_page(doc, capsys):
    root, path = doc
    assert main(["text", str(path), "--bank", str(root), "--page", "3"]) == 1
    assert "has 1 pages" in capsys.readouterr().err


def test_public_names_resolve():
    for name in dabir.__all__:
        assert getattr(dabir, name) is not None
    assert set(dabir.__all__) <= set(dir(dabir))
    with pytest.raises(AttributeError):
        _ = dabir.no_such_name


def test_import_dabir_is_cheap():
    code = "import sys, dabir; print('polars' in sys.modules)"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "False"
