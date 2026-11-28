import polars as pl
import pytest
from fontmaker import make_font, square
from pdfmaker import PDF, page_pdf, type0_font
from test_identify import banked_font

import dabir
from dabir.bank import Bank, build
from dabir.chars import glyph_chars
from dabir.cli import main
from dabir.identify import identify_fonts
from dabir.pdf import read_pdf
from dabir.triage import entry_check, font_report, format_report


def nameless_font():
    # not in the bank, and glyph names that say nothing: .notdef 0, glyph1 1, glyph2 2
    return make_font({"glyph1": [square(10, 10, 77)], "glyph2": [square(20, 20, 33)]}, family="Stranger")


@pytest.fixture(scope="module")
def setup(tmp_path_factory):
    root = tmp_path_factory.mktemp("triage")
    (root / "fonts" / "s").mkdir(parents=True)
    banked_font().save(root / "fonts" / "s" / "banked.ttf")
    build(root / "fonts", root)
    pdf = PDF()
    # banked font: .notdef 0, a 1, b 2, c 3, d 4 (Identity-H, so codes are glyph ids)
    fonts = {
        "F1": type0_font(pdf, banked_font(), name=b"Sound", tounicode={1: "a", 2: "b", 3: "c", 4: "d"}),
        "F2": type0_font(pdf, banked_font(), name=b"Broken", tounicode={1: "a", 2: "a", 3: "c", 4: "x"}),
        "F3": type0_font(pdf, nameless_font(), name=b"Suspect", tounicode={1: "q", 2: "q"}),
        "F4": type0_font(pdf, nameless_font(), name=b"Unchecked", tounicode={1: "q", 2: "r"}),
        "F5": type0_font(pdf, banked_font(), name=b"NoMap"),
    }
    content = b"".join(
        b"BT /%s 10 Tf 1 0 0 1 100 %d Tm <0001> Tj ET\n" % (name.encode(), 700 - 50 * i)
        for i, name in enumerate(fonts)
    )
    path = root / "doc.pdf"
    path.write_bytes(page_pdf(fonts, content, pdf))
    bank = Bank(root)
    doc = read_pdf(path)
    ident = identify_fonts(doc, bank)
    return root, path, bank, doc, ident, font_report(doc, bank, ident)


def row(report, name):
    return report.filter(pl.col("base_font") == name).to_dicts()[0]


def test_every_map_entry_is_read_drawn_or_not(setup):
    _, _, _, doc, _, _ = setup
    sound = doc.fonts.filter(pl.col("base_font") == "Sound")["font"].item()
    m = doc.maps.filter(pl.col("font") == sound).sort("code")
    assert m["code"].to_list() == [1, 2, 3, 4] and m["gid"].to_list() == [1, 2, 3, 4]
    assert m["tounicode"].to_list() == ["a", "b", "c", "d"] and m["key"].null_count() == 0


def test_sound_map(setup):
    r = row(setup[-1], "Sound")
    assert r["verdict"] == "sound"
    assert (r["entries"], r["checked"], r["agrees"], r["wrong"]) == (4, 4, 4, 0)  # 3 of them never drawn
    assert r["drawn"] == 1 and r["examples"] == []


def test_broken_map_with_examples(setup):
    r = row(setup[-1], "Broken")
    assert r["verdict"] == "broken" and (r["agrees"], r["wrong"]) == (2, 2)
    assert [(e["code"], e["tounicode"], e["expected"]) for e in r["examples"]] == [
        (2, "a", "b"),
        (4, "x", "d"),
    ]


def test_unknown_fonts_are_suspect_or_unchecked(setup):
    report = setup[-1]
    s, u = row(report, "Suspect"), row(report, "Unchecked")
    assert (s["verdict"], s["duplicates"], s["checked"], s["unchecked"]) == ("suspect", 1, 0, 2)
    assert (u["verdict"], u["duplicates"]) == ("unchecked", 0)


def test_font_without_a_map(setup):
    r = row(setup[-1], "NoMap")
    assert r["verdict"] == "no map" and r["entries"] == 0 and r["bank_font"]


def test_entry_checks():
    assert entry_check("ب", "ink", ["ب"]) == "agrees"
    assert entry_check("ﺑ", "ink", ["ب"]) == "agrees"  # a presentation form is its base letter
    assert entry_check("ي", "ink", ["ی"]) == "variant"  # Arabic yeh for Farsi yeh
    assert entry_check("٤", "ink", ["۴"]) == "variant"  # Arabic-Indic four for Persian four
    assert entry_check("و", "ink", ["خ"]) == "wrong"
    assert entry_check("x", "ink", None) == "unchecked"
    assert entry_check("", "ink", ["a"]) == "empty"
    assert entry_check(" ", "blank", None) == "blank"
    assert entry_check("a", "no glyph", None) == "no glyph"


def test_glyphs_follow_their_fonts_verdict(setup):
    _, _, bank, doc, ident, report = setup
    chars = glyph_chars(doc, bank, ident, report=report)
    status = dict(
        chars.join(doc.fonts.select("font", "base_font"), on="font")
        .select("base_font", "char_status")
        .iter_rows()
    )
    assert status["Unchecked"] == "tounicode"  # an unknown font whose map looks sound: its text
    assert status["Suspect"] == "unverified"  # one character for two glyphs: not trusted
    assert status["Broken"] == "shape"  # the bank decides; the map is not needed


def test_reading_carries_the_report(setup):
    root, path, *_ = setup
    r = dabir.read(path, bank=root)
    assert dict(zip(r.report["base_font"], r.report["verdict"], strict=True)) == {
        "Sound": "sound",
        "Broken": "broken",
        "Suspect": "suspect",
        "Unchecked": "unchecked",
        "NoMap": "no map",
    }


def test_format_report_lists_broken_first(setup):
    text = format_report(setup[-1], examples=True)
    lines = text.splitlines()
    assert "Broken" in lines[1] and "broken" in lines[1]
    assert "map says a" in text and "bank glyph is b" in text
    assert lines[-1].startswith("ToUnicode maps:")


def test_cli_fonts_prints_verdicts(setup, capsys):
    root, path, *_ = setup
    assert main(["fonts", str(path), "--bank", str(root), "--wrong"]) == 0
    out = capsys.readouterr().out
    assert "broken" in out and "map says x" in out
