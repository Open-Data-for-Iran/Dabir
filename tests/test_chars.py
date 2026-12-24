import polars as pl
import pytest
from corpusfiles import BANK, HIES
from fontmaker import make_font, square
from pdfmaker import PDF, page_pdf, type0_font

from dabir.bank import Bank, build
from dabir.chars import bare_marks, glyph_chars, propose
from dabir.cli import main
from dabir.glyphnames import name_to_text
from dabir.identify import identify_fonts
from dabir.pdf import read_pdf

FEATURES = """
languagesystem arab dflt;
feature init { sub beh by beh.init; } init;
"""


def persian_font(family="Persianish"):
    # .notdef 0, space 1, beh 2, beh.init 3, yeh 4, four 5
    return make_font(
        {
            "space": [],
            "beh": [square(100, 0, 300)],
            "beh.init": [square(0, 0, 300)],
            "yeh": [square(100, 0, 500)],
            "four": [square(100, 100, 250)],
        },
        cmap={
            0x20: "space",
            0x0628: "beh",
            0x064A: "yeh",
            0x06CC: "yeh",
            0x34: "four",
            0x0664: "four",
            0x06F4: "four",
        },
        advances={"space": 215},
        features=FEATURES,
        family=family,
    )


def unbanked_font():
    # glyph names decode even though the bank does not know the font
    return make_font({"uni0633": [square(10, 10, 77)], "noname": [square(20, 20, 33)]}, family="Unbanked")


def test_glyph_names():
    assert name_to_text("uniFEA8") == ("خ", "medial")
    assert name_to_text("uni0627") == ("ا", "")
    assert name_to_text("alefisolated") == ("ا", "isolated")
    assert name_to_text("behinitial") == ("ب", "initial")
    assert name_to_text("lamwithalef") == ("لا", "")
    assert name_to_text("persiandigitfour") == ("۴", "")
    assert name_to_text("u06CC") == ("ی", "")
    assert name_to_text(".notdef.3") is None and name_to_text("glyph00012") is None


def test_proposals():
    assert propose([("4", "cmap"), ("٤", "cmap"), ("۴", "cmap")])[0] == "۴"
    assert propose([("ي", "cmap"), ("ی", "cmap")])[0] == "ی"
    assert propose([("ك", "cmap"), ("ک", "cmap")])[0] == "ک"
    assert propose([("ة", "cmap"), ("ۀ", "cmap")])[0] == "ۀ"
    assert propose([("الله", "cmap"), ("لله", "gsub:liga")])[0] == "الله"


@pytest.fixture(scope="module")
def chars(tmp_path_factory):
    root = tmp_path_factory.mktemp("chars")
    (root / "fonts" / "s").mkdir(parents=True)
    persian_font().save(root / "fonts" / "s" / "p.ttf")
    build(root / "fonts", root)
    (root / "curated").mkdir()
    pdf = PDF()
    # a wrong map, as in 1399: beh.init (3) is called "لا", yeh (4) is right, four (5) is called "۱"
    fonts = {
        "F1": type0_font(
            pdf, persian_font(), name=b"ABCDEE+Persianish", tounicode={3: "لا", 4: "ی", 5: "۱", 1: " "}
        ),
        "F2": type0_font(pdf, unbanked_font(), name=b"Unbanked"),
    }
    content = (
        b"BT /F1 10 Tf 1 0 0 1 100 700 Tm <0003000400010005> Tj ET\n"
        b"BT /F2 10 Tf 1 0 0 1 100 600 Tm <00010002> Tj ET\n"
    )
    path = root / "doc.pdf"
    path.write_bytes(page_pdf(fonts, content, pdf))
    bank = Bank(root)
    doc = read_pdf(path)
    return root, glyph_chars(doc, bank, identify_fonts(doc, bank), mapping={}).sort("seq")


def test_characters_by_shape_with_form_and_tounicode_check(chars):
    _, c = chars
    beh, yeh, space, four = c.filter(pl.col("origin_y") == 700).to_dicts()
    assert (beh["char"], beh["char_status"], beh["form"], beh["tounicode_check"]) == (
        "ب",
        "shape",
        "initial",
        "wrong",
    )
    assert (yeh["char"], yeh["char_status"], yeh["tounicode_check"]) == ("ی", "proposed", "agrees")
    assert sorted(yeh["candidates"]) == ["ي", "ی"]
    assert space["char_status"] == "blank"
    assert (four["char"], four["char_status"], four["tounicode_check"]) == ("۴", "proposed", "wrong")


def test_a_mapping_settles_a_glyph_with_several_candidates(tmp_path, chars):
    root, c = chars
    yeh_key = c.filter(pl.col("char") == "ی")["key"][0]
    bank = Bank(root)
    doc = read_pdf(root / "doc.pdf")
    c2 = glyph_chars(doc, bank, identify_fonts(doc, bank), mapping={yeh_key: ("ي", "test decision")})
    r = c2.filter(pl.col("key") == yeh_key).to_dicts()[0]
    assert (r["char"], r["char_status"], r["rule"]) == ("ي", "manual", "test decision")


def test_unbanked_font_falls_back_to_glyph_names(chars):
    _, c = chars
    named, unnamed = c.filter(pl.col("origin_y") == 600).to_dicts()
    assert (named["char"], named["char_status"]) == ("س", "glyph-name")
    assert unnamed["char_status"] == "unverified"  # no bank glyph, no usable name, no ToUnicode


def digit_font(zero_size, zero_codes=(0x30, 0x0660, 0x06F0)):
    """Twenty letters and a glyph named `zero`, whose drawing and characters vary."""
    letters = {f"uni{0x0633 + i:04X}": [square(10, 10, 100 + 9 * i)] for i in range(20)}
    cmap = {0x0633 + i: n for i, n in enumerate(letters)} | dict.fromkeys(zero_codes, "zero")
    return make_font({**letters, "zero": [square(100, 200, zero_size)]}, cmap=cmap, family="Digits")


@pytest.mark.parametrize(
    ("codes", "char", "status"),
    [((0x30, 0x0660, 0x06F0), "۰", "proposed"), ((0x30,), "0", "glyph-name")],
)
def test_a_digit_the_bank_build_draws_otherwise_follows_the_identified_font(tmp_path, codes, char, status):
    # the budget laws' B Nazanin and B Mitra draw a zero no bank font has: only its name is left
    (tmp_path / "fonts" / "s").mkdir(parents=True)
    digit_font(300, codes).save(tmp_path / "fonts" / "s" / "digits.ttf")
    build(tmp_path / "fonts", tmp_path)
    pdf = PDF()
    font = type0_font(pdf, digit_font(280, codes), name=b"ABCDEE+Digits")
    path = tmp_path / "doc.pdf"
    path.write_bytes(page_pdf({"F1": font}, b"BT /F1 10 Tf 1 0 0 1 100 700 Tm <0015> Tj ET", pdf))
    bank, doc = Bank(tmp_path), read_pdf(path)
    fonts = identify_fonts(doc, bank)
    assert fonts["status"].to_list() == ["identified"]
    (zero,) = glyph_chars(doc, bank, fonts).to_dicts()
    assert (zero["char"], zero["char_status"]) == (char, status)


def test_marks_lose_the_space_of_their_spacing_forms():
    assert bare_marks(" \u0651") == "\u0651" and bare_marks(" \u0650\u0651") == "\u0650\u0651"
    assert [bare_marks(t) for t in (" ", " ب", "ب", "")] == [" ", " ب", "ب", ""]


def test_chars_command(chars, capsys):
    root, _ = chars
    assert main(["chars", str(root / "doc.pdf"), "--bank", str(root)]) == 0
    out = capsys.readouterr().out
    assert "shape" in out and "wrong" in out


@pytest.mark.corpus
def test_1399_broken_map_is_caught_and_1398_is_clean():
    if not (HIES / "questionnaire_1399.pdf").exists() or not (BANK / "glyphs.parquet").exists():
        pytest.skip("HIES PDFs or the bank not present")
    bank = Bank(BANK)
    wrong = {}
    for year in (1398, 1399):
        doc = read_pdf(HIES / f"questionnaire_{year}.pdf", pages=[14])
        c = glyph_chars(doc, bank, identify_fonts(doc, bank))
        wrong[year] = (c["tounicode_check"] == "wrong").sum()
        if year == 1399:
            r = (
                c.filter((pl.col("origin_x") - 229.13).abs() < 0.01)
                .filter(pl.col("code") == 122)
                .to_dicts()[0]
            )
            assert (r["char"], r["form"], r["tounicode"], r["tounicode_check"]) == (
                "خ",
                "medial",
                "و",
                "wrong",
            )
    assert wrong[1398] == 0 and wrong[1399] > 50


def test_private_use_glyph_names_say_nothing():
    assert name_to_text("uniF001") is None
    assert name_to_text("uE818") is None


def test_standard_glyph_names_from_the_adobe_glyph_list():
    assert name_to_text("V") == ("V", "")
    assert name_to_text("ellipsis") == ("…", "")
    assert name_to_text("quoteright") == ("’", "")


def test_a_plain_letter_means_isolated_only_beside_its_joined_forms():
    from dabir.chars import isolated_letters, map_form

    rows = [
        (1, 1, "ه"),
        (1, 2, "\ufeeb"),  # font 1 names the initial heh, so its plain heh is the isolated one
        (1, 3, "م"),  # no other form of meem: nothing is known
        (1, 4, "ب"),
        (1, 5, "ب"),
        (1, 6, "\ufe91"),  # two glyphs are plain beh: one may be a joined form
        (2, 1, "ه"),  # font 2 has plain letters only
    ]
    maps = pl.DataFrame(
        [(f, g, g, t) for f, g, t in rows], schema=["font", "code", "gid", "tounicode"], orient="row"
    )
    isolated = isolated_letters(maps)
    assert isolated == {(1, "ه")}
    assert map_form(1, "ه", isolated) == "isolated" and map_form(2, "ه", isolated) == ""
    assert map_form(1, "\ufeea", isolated) == "final" and map_form(1, "\ufefc", isolated) == "final"
    assert map_form(1, "۱", isolated) == "" and map_form(1, "", isolated) == ""


def test_tounicode_check_values():
    from dabir.chars import tounicode_check

    assert tounicode_check("ب", ["ب"], settled=True) == "agrees"
    assert tounicode_check("ي", ["ی"], settled=True) == "variant"  # Arabic yeh for Farsi yeh
    assert tounicode_check("٤", ["۴"], settled=False) == "variant"  # the same digit in another script
    assert tounicode_check("و", ["خ"], settled=True) == "wrong"  # a font says what the glyph is
    assert tounicode_check("و", ["خ"], settled=False) == "differs"  # only the glyph's name says so
    assert tounicode_check("", ["خ"], settled=True) == "missing"


def test_a_glyph_name_and_tounicode_that_disagree_differ(tmp_path):
    from fontmaker import make_font, square
    from pdfmaker import PDF, page_pdf, type0_font

    from dabir.bank import build

    (tmp_path / "fonts" / "s").mkdir(parents=True)
    make_font({"a": [square(0, 0, 50)]}, family="Other").save(tmp_path / "fonts" / "s" / "other.ttf")
    build(tmp_path / "fonts", tmp_path)
    # a font no bank holds; its glyphs are named: yeh, beh
    named = make_font({"uni064A": [square(10, 10, 70)], "uni0628": [square(30, 30, 20)]}, family="Named")
    pdf = PDF()
    fonts = {"F1": type0_font(pdf, named, name=b"Named", tounicode={1: "ی", 2: "و"})}
    path = tmp_path / "doc.pdf"
    path.write_bytes(page_pdf(fonts, b"BT /F1 10 Tf 1 0 0 1 100 700 Tm <00010002> Tj ET", pdf))
    bank = Bank(tmp_path)
    doc = read_pdf(path)
    c = glyph_chars(doc, bank, identify_fonts(doc, bank)).sort("seq")
    assert c["char_status"].to_list() == ["glyph-name", "glyph-name"]
    assert c["tounicode_check"].to_list() == ["variant", "differs"]  # ي/ی the same; ب/و: nothing settles it
