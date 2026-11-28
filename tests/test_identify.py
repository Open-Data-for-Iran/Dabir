from pathlib import Path

import polars as pl
import pytest
from fontmaker import make_font, square
from pdfmaker import PDF, page_pdf, type0_font, unembedded_font

from dabir.bank import Bank, build
from dabir.cli import main
from dabir.identify import bank_glyphs, format_fonts, identify_fonts
from dabir.pdf import read_pdf

HIES = Path("C:/Users/amino/Work/HIESIR-Codebook/data/pdf")
BANK = Path(__file__).resolve().parents[1] / "bank"


def banked_font(family="Banked"):
    # .notdef 0, a 1, b 2, c 3, d 4
    return make_font(
        {
            "a": [square(100, 0, 400)],
            "b": [square(100, 0, 300)],
            "c": [square(50, 0, 200)],
            "d": [square(0, 0, 100)],
        },
        cmap={0x61: "a", 0x62: "b", 0x63: "c", 0x64: "d"},
        advances={"a": 500, "b": 600, "c": 700, "d": 300},
        family=family,
    )


def stranger_font():
    return make_font({"x": [square(10, 10, 77)], "y": [square(20, 20, 33)]}, family="Stranger")


@pytest.fixture(scope="module")
def setup(tmp_path_factory):
    root = tmp_path_factory.mktemp("ident")
    (root / "fonts" / "s").mkdir(parents=True)
    banked_font().save(root / "fonts" / "s" / "banked.ttf")
    banked_font("Twin").save(root / "fonts" / "s" / "twin.ttf")  # the same shapes, another name
    build(root / "fonts", root)
    pdf = PDF()
    fonts = {
        "F1": type0_font(pdf, banked_font(), name=b"ABCDEE+Twin"),
        "F2": type0_font(pdf, stranger_font(), name=b"Stranger"),
        "F3": unembedded_font(pdf),
    }
    content = (
        b"BT /F1 10 Tf 1 0 0 1 100 700 Tm <000100020003> Tj ET\n"
        b"BT /F2 10 Tf 1 0 0 1 100 600 Tm <0001> Tj ET\n"
        b"BT /F3 10 Tf 1 0 0 1 100 500 Tm (A) Tj ET\n"
    )
    path = root / "doc.pdf"
    path.write_bytes(page_pdf(fonts, content, pdf))
    bank = Bank(root)
    doc = read_pdf(path)
    return root, bank, doc, identify_fonts(doc, bank)


def by_name(fonts, name):
    return fonts.filter(pl.col("base_font") == name).to_dicts()[0]


def test_embedded_font_in_the_bank_is_identified(setup):
    _, _, _, fonts = setup
    r = by_name(fonts, "ABCDEE+Twin")
    assert r["status"] == "identified"
    assert r["hits"] == r["total"] == 4  # the whole program, not only the 3 glyphs drawn
    assert len(r["group"]) == 2  # Banked and Twin draw the same shapes
    assert r["family"] == "Twin" and r["name_score"] == 1.0  # chosen by the PDF's name
    assert not r["weak"]


def test_font_not_in_the_bank_is_unidentified(setup):
    _, _, _, fonts = setup
    r = by_name(fonts, "Stranger")
    assert r["status"] == "unidentified" and r["hits"] == 0 and r["bank_font"] is None


def test_unembedded_font(setup):
    _, _, _, fonts = setup
    assert by_name(fonts, "Arial")["status"] == "not embedded"


def test_each_glyph_gets_its_bank_glyph(setup):
    _, bank, doc, fonts = setup
    g = bank_glyphs(doc, bank, fonts).sort("seq")
    twin = by_name(fonts, "ABCDEE+Twin")["bank_font"]
    drawn = g.filter(pl.col("bank_font") == twin)
    assert drawn["bank_gids"].to_list() == [[1], [2], [3]]  # a, b, c
    names = dict(zip(bank.glyph_table(twin)["gid"], bank.glyph_table(twin)["name"], strict=True))
    assert [names[x[0]] for x in drawn["bank_gids"]] == ["a", "b", "c"]
    others = g.filter(pl.col("bank_font").is_null())
    assert others.height == 2 and others["bank_gids"].null_count() == 2
    assert g.height == doc.glyphs.height


def test_format_and_command(setup, capsys):
    root, _, _, fonts = setup
    text = format_fonts(fonts)
    assert "identified" in text and "unidentified" in text and "+1 with the same shapes" in text
    assert main(["fonts", str(root / "doc.pdf"), "--bank", str(root), "--out", str(root / "out")]) == 0
    assert "1 identified" in capsys.readouterr().out
    assert (root / "out" / "identified.parquet").exists()
    saved = pl.read_parquet(root / "out" / "glyphs.parquet")
    assert "bank_gids" in saved.columns


@pytest.mark.corpus
def test_1399_nazanin_bold_is_identified_and_glyph_122_is_khah_medial():
    path = HIES / "questionnaire_1399.pdf"
    if not path.exists() or not (BANK / "glyphs.parquet").exists():
        pytest.skip("HIES PDFs or the bank not present")
    bank = Bank(BANK)
    doc = read_pdf(path, pages=[14])
    fonts = identify_fonts(doc, bank)
    nb = fonts.filter(pl.col("base_font") == "ABCDEE+B Nazanin,Bold").to_dicts()[0]
    assert nb["status"] == "identified" and nb["share"] == 1.0
    assert nb["family"] == "B Nazanin" and nb["style"] == "Bold"
    g = bank_glyphs(doc, bank, fonts)
    r = g.filter((pl.col("origin_x") - 229.13).abs() < 0.01).filter(pl.col("code") == 122).to_dicts()[0]
    names = bank.glyph_table(r["bank_font"]).filter(pl.col("gid").is_in(r["bank_gids"]))["name"].to_list()
    assert names == ["uFEA8"]  # ﺨ, though ToUnicode says و


def test_glyph_missing_from_the_chosen_font_is_found_in_a_runner_up(tmp_path):
    shared = {f"g{i}": [square(10 * i, 0, 50 + i)] for i in range(20)}
    build_a = make_font({**shared, "e": [square(0, 0, 222)]}, family="Alpha")  # has e, not d2
    build_b = make_font({**shared, "d2": [square(0, 0, 333)]}, family="Beta")  # has d2, not e
    embedded = make_font({**shared, "d2": [square(0, 0, 333)], "e": [square(0, 0, 222)]}, family="Mixed")
    (tmp_path / "fonts" / "s").mkdir(parents=True)
    build_a.save(tmp_path / "fonts" / "s" / "a.ttf")
    build_b.save(tmp_path / "fonts" / "s" / "b.ttf")
    build(tmp_path / "fonts", tmp_path)
    bank = Bank(tmp_path)
    pdf = PDF()
    fonts = {"F1": type0_font(pdf, embedded, name=b"ABCDEE+Alpha")}
    order = embedded.getGlyphOrder()
    codes = b"".join(b"%04X" % order.index(n) for n in ("g0", "d2", "e"))
    path = tmp_path / "mixed.pdf"
    path.write_bytes(page_pdf(fonts, b"BT /F1 10 Tf 1 0 0 1 100 700 Tm <" + codes + b"> Tj ET", pdf))
    doc = read_pdf(path)
    ident = identify_fonts(doc, bank)
    (r,) = ident.to_dicts()
    assert r["status"] == "identified" and r["family"] == "Alpha" and r["hits"] == 21 and r["total"] == 22
    g = bank_glyphs(doc, bank, ident).sort("seq").to_dicts()
    families = [bank.font(x["bank_font"])["family"] for x in g]
    assert families == ["Alpha", "Beta", "Alpha"]  # d2 only exists in Beta
    assert [x["from_close"] for x in g] == [False, True, False]
