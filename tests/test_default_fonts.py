"""The fonts that ship with Dabir (src/dabir/fonts/): listed, unchanged, and the default bank."""

import csv
import hashlib

import polars as pl
import pytest
from fontTools.ttLib import TTFont
from pdfmaker import PDF, page_pdf, type0_font

import dabir
from dabir.bank import FONT_SUFFIXES, Bank, default_fonts_dir
from dabir.cli import main


def listed():
    with open(default_fonts_dir() / "fonts.csv", newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def test_every_font_file_is_listed_with_its_hash():
    root = default_fonts_dir()
    on_disk = {p.relative_to(root).as_posix() for p in root.rglob("*") if p.suffix.lower() in FONT_SUFFIXES}
    rows = listed()
    assert {r["path"] for r in rows} == on_disk and on_disk
    for r in rows:
        assert hashlib.sha256((root / r["path"]).read_bytes()).hexdigest() == r["sha256"], r["path"]
        assert r["source"] == r["path"].split("/", 1)[0]
        assert r["licence"] and (root / r["source"] / "SOURCE.md").is_file()


def test_vazirmatn_ships_with_its_licence():
    assert {r["source"] for r in listed()} >= {"vazirmatn"}
    assert "SIL Open Font License" in (default_fonts_dir() / "vazirmatn" / "OFL.txt").read_text(
        encoding="utf-8"
    )


@pytest.fixture(scope="module")
def cache(tmp_path_factory):
    # one description cache for the module: the shipped fonts are described once, not once per test
    return tmp_path_factory.mktemp("cache")


@pytest.fixture
def vazir_pdf(tmp_path, monkeypatch, cache):
    monkeypatch.setenv("DABIR_CACHE", str(cache))
    font_path = default_fonts_dir() / "vazirmatn" / "Vazirmatn-Regular.ttf"
    tt = TTFont(font_path)
    gid = {c: tt.getGlyphOrder().index(g) for c, g in tt.getBestCmap().items()}
    pdf = PDF()
    fonts = {"F1": type0_font(pdf, TTFont(font_path), name=b"ABCDEF+Vazirmatn-Regular")}
    codes = b"".join(b"%04X" % gid[ord(c)] for c in "دبیر")
    path = tmp_path / "vazir.pdf"
    path.write_bytes(page_pdf(fonts, b"BT /F1 24 Tf 1 0 0 1 100 700 Tm <%s> Tj ET" % codes, pdf))
    return path


def test_the_default_bank_is_the_shipped_fonts(vazir_pdf):
    bank = Bank.default()
    assert set(bank.fonts["source"]) == {r["source"] for r in listed()}
    assert bank.fonts.height == len(listed()) and len(bank.files) == bank.fonts.height
    assert not bank.supplied


def test_read_without_a_bank_uses_the_shipped_fonts(vazir_pdf):
    r = dabir.read(vazir_pdf)
    (f,) = r.fonts.to_dicts()
    assert (f["status"], f["family"], f["style"], f["layer"]) == (
        "identified",
        "Vazirmatn",
        "Regular",
        "default",
    )
    checks = r.check()
    assert checks.height and (checks["check"] != "skipped").all()  # the font file ships too


def test_cli_without_bank(vazir_pdf, capsys):
    assert main(["fonts", str(vazir_pdf)]) == 0
    assert "Vazirmatn" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("file", "family", "style", "text"),
    [
        ("bornaray/BNAZANIN.TTF", "B Nazanin", "Regular", "دبیر"),
        ("mrt-384/SMITRABD.TTF", "2  Mitra", "Bold", "خوب"),
        ("mrt-384/BLotus.ttf", "B Lotus", "Regular", "سکه"),
        ("bornaray/BTITRBD.TTF", "B Titr", "Bold", "سلام"),
        ("mrt-384/STITRBD.TTF", "2  Titr", "Bold", "دبیر"),
        ("bornaray/BZARBOLD.TTF", "B Zar", "Bold", "سلام"),
        ("mrt-384/SZAR.TTF", "2  Zar", "Regular", "خوب"),
        ("bornaray/BYEKAN.TTF", "B Yekan", "Regular", "دبیر"),
        ("mrt-384/SYEKAN.TTF", "2  Yekan", "Regular", "سکه"),
    ],
)
def test_the_shipped_b_fonts_are_identified(tmp_path, monkeypatch, cache, file, family, style, text):
    monkeypatch.setenv("DABIR_CACHE", str(cache))
    font_path = default_fonts_dir() / file
    tt = TTFont(font_path)
    gid = {c: tt.getGlyphOrder().index(g) for c, g in tt.getBestCmap().items()}
    pdf = PDF()
    fonts = {"F1": type0_font(pdf, TTFont(font_path), name=b"ABCDEF+" + family.replace(" ", "").encode())}
    codes = b"".join(b"%04X" % gid[ord(c)] for c in text)
    path = tmp_path / "b.pdf"
    path.write_bytes(page_pdf(fonts, b"BT /F1 24 Tf 1 0 0 1 100 700 Tm <%s> Tj ET" % codes, pdf))
    (f,) = dabir.read(path).fonts.to_dicts()
    assert (f["status"], f["family"], f["style"], f["layer"]) == ("identified", family, style, "default")


def test_the_sample_shows_what_dabir_does(monkeypatch, cache):
    from importlib.resources import files

    monkeypatch.setenv("DABIR_CACHE", str(cache))
    r = dabir.read(str(files("dabir").joinpath("samples", "hies-1401-sample.pdf")))
    verdicts = set(r.report["verdict"])
    assert {"broken", "sound"} <= verdicts and "unidentified" in set(r.fonts["status"])
    assert (r.chars["tounicode_check"] == "wrong").sum() > 100
    checks = r.check()
    assert (checks["check"] == "verified").sum() > 300 and (checks["check"] == "failed").sum() == 0
    # page 34 of the questionnaire is a ruled codebook table: most of its text sits in cells
    cells = r.cells.cells.filter(pl.col("page") == 2)
    assert cells.height > 100 and (cells["segments"] > 0).sum() > 50
    segs = r.blocks.segments.filter(pl.col("page") == 2)
    assert r.cells.segments.filter(pl.col("page") == 2).height > 0.9 * segs.height
    # a column border splits a line however narrow the gap: no segment runs across a vertical rule
    # (the code "۰۹۱۲" and its description used to be one segment, in the description's cell)
    borders = r.doc.rules.filter((pl.col("page") == 2) & (pl.col("orientation") == "v")).to_dicts()
    crossing = [
        s["text"]
        for s in segs.to_dicts()
        for b in borders
        if s["x0"] + 1 < (b["x0"] + b["x1"]) / 2 < s["x1"] - 1
        and b["y0"] <= (s["y0"] + s["y1"]) / 2 <= b["y1"]
    ]
    assert crossing == []
    assert "۰۹۱۲" in segs["text"].to_list()
