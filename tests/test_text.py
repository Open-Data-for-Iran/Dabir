import random
import re
from pathlib import Path

import polars as pl
import pytest
from fontmaker import make_font, square
from pdfmaker import PDF, page_pdf, type0_font

import dabir
from dabir.bank import Bank, build
from dabir.chars import glyph_chars
from dabir.cli import main
from dabir.identify import identify_fonts
from dabir.pdf import read_pdf
from dabir.text import NUMBER_SEPARATORS, ZWNJ, Token, page_lines, visual_to_logical

HIES = Path("C:/Users/amino/Work/HIESIR-Codebook/data/pdf")
BANK = Path(__file__).resolve().parents[1] / "bank"


def logical(visual: str, rtl: bool = True) -> str:
    tokens = [Token(c, "space") if c == " " else Token(c, "glyph") for c in visual]
    return "".join(t.text for t in visual_to_logical(tokens, rtl))


def test_rtl_letters_are_reversed():
    assert logical("شخب") == "بخش"


def test_numbers_keep_their_order_in_rtl():
    assert logical("۱۳۹۹ لاس") == "سال ۱۳۹۹"
    # after Persian letters, digits are Arabic numbers (bidi W2): "/" keeps one number in order ...
    assert logical("۱۴۰۱/۰۲/۰۳ خیرات") == "تاریخ ۱۴۰۱/۰۲/۰۳"
    # ... and so does "-", though bidi alone (W4) would lay the two numbers out right to left
    assert logical("۰۱-۲۰ دک") == "کد ۰۱-۲۰"
    assert logical("۰۱-۲۰") == "۰۱-۲۰"
    assert logical("AB-۰۱-۲۰ دک") == "کد AB-۰۱-۲۰"  # after a Latin letter, too


@pytest.mark.parametrize("separator", [*NUMBER_SEPARATORS, "--", "//"])
@pytest.mark.parametrize("digits", ["0123456789", "۰۱۲۳۴۵۶۷۸۹", "٠١٢٣٤٥٦٧٨٩"])
def test_a_number_with_separators_is_read_as_drawn(separator, digits):
    for parts in (("12", "34"), ("123", "4567"), ("1403", "12", "345", "6")):
        number = separator.join(parts).translate(str.maketrans("0123456789", digits))
        assert logical(number) == number
        assert logical(f"{number} دک") == f"کد {number}"
        assert logical(f"تسا {number} دک") == f"کد {number} است"
        assert logical(f"({number}) دک") == f"کد ({number})"
        assert number in logical(f"file {number} دک", rtl=False)


@pytest.mark.parametrize(
    "code",
    ["۲۱-۰۲-FO-۰۱-۱۷", "۲۱۹-۹۰۲-FO-۰۱-۱۷", "12/34/A", "123/AB/4567", "AB-٠١", "1403/12/5-7", "12.5-13.75"],
)
def test_a_mixed_code_is_read_as_drawn(code):
    assert logical(f"{code} دنس") == f"سند {code}"
    assert logical(f"(لایر) ۱۲/۰۲ دک {code} دنس") == f"سند {code} کد ۱۲/۰۲ (ریال)"


def test_a_row_of_dots_does_not_join_two_numbers():
    # a contents line: the title ends in a year, the page number is at the left end
    assert logical("۲۶........۱۴۰۵ لاس") == "سال ۱۴۰۵........۲۶"


def test_a_spaced_dash_or_a_list_comma_is_not_inside_a_number():
    assert logical("۱۲ - ۳۴ دک") == "کد ۳۴ - ۱۲"
    assert logical("هام -۱۲") == "۱۲- ماه"


def test_a_number_never_loses_its_digit_order():
    rng = random.Random(0)
    atoms = ["12", "345", "6789", "۱۲", "۳۴۵", "AB", "دک", "ب", " ", "-", "/", ".", "+", "_", "(", ")", "%"]
    for _ in range(1500):
        visual = "".join(rng.choice(atoms) for _ in range(rng.randint(2, 11)))
        tokens = [Token(c, "space" if c == " " else "glyph", i) for i, c in enumerate(visual)]
        for rtl in (True, False):
            seqs = [t.seq for t in visual_to_logical(tokens, rtl)]
            assert sorted(seqs) == list(range(len(visual)))
            for m in re.finditer(r"\d+", visual):
                at = seqs.index(m.start())
                assert seqs[at : at + len(m[0])] == list(range(*m.span())), visual


def test_brackets_are_mirrored_in_rtl():
    assert logical("(لایر)") == "(ریال)"


def test_latin_word_in_an_rtl_line():
    assert logical("PDF لیاف") == "فایل PDF"


def test_ltr_line_with_an_rtl_word():
    assert logical("file شخب", rtl=False) == "file بخش"


# a font whose glyphs are presentation forms: alef final, heh initial, beh isolated, two digits
FORMS = {"space": 0x20, "alefFin": 0xFE8E, "hehIni": 0xFEEB, "behIso": 0xFE8F, "one": 0x06F1, "three": 0x06F3}


def forms_font():
    shapes = {
        "space": [],
        "alefFin": [square(100, 0, 100)],
        "hehIni": [square(100, 0, 300)],
        "behIso": [square(100, 0, 400)],
        "one": [square(100, 0, 150)],
        "three": [square(100, 0, 250)],
    }
    advances = dict.fromkeys(shapes, 500)
    advances["space"] = 250
    return make_font(shapes, cmap={v: k for k, v in FORMS.items()}, advances=advances, family="Forms")


def gid(name):
    return ["notdef", *FORMS].index(name)


def run(y, placed):
    """One glyph per Tm, at the given x: exact control of the gaps."""
    return b"".join(
        b"BT /F1 10 Tf 1 0 0 1 %s %d Tm <%04X> Tj ET\n" % (str(x).encode(), y, gid(n)) for n, x in placed
    )


@pytest.fixture(scope="module")
def lines(tmp_path_factory):
    root = tmp_path_factory.mktemp("text")
    (root / "fonts" / "s").mkdir(parents=True)
    forms_font().save(root / "fonts" / "s" / "f.ttf")
    build(root / "fonts", root)
    pdf = PDF()
    fonts = {"F1": type0_font(pdf, forms_font(), name=b"ABCDEE+Forms")}
    content = (
        # visual left to right: alef(final) heh(initial) beh(isolated); read: beh, heh, alef
        run(700, [("alefFin", 100), ("hehIni", 105), ("behIso", 110)])  # joined: half space
        + run(650, [("alefFin", 100), ("hehIni", 105), ("behIso", 113)])  # 3 pt gap: a space
        + run(600, [("alefFin", 100), ("hehIni", 105), ("behIso", 110.5)])  # 0.5 pt gap: narrow
        + run(550, [("one", 100), ("three", 105), ("space", 110), ("behIso", 112.5)])  # a number
        + run(500, [("alefFin", 100), ("behIso", 160)])  # 55 pt gap: two segments
    )
    path = root / "doc.pdf"
    path.write_bytes(page_pdf(fonts, content, pdf))
    bank = Bank(root)
    doc = read_pdf(path)
    fonts_df = identify_fonts(doc, bank)
    return root, page_lines(doc, bank, fonts_df, glyph_chars(doc, bank, fonts_df, mapping={}))


def line_at(lines, y):
    return lines.lines.filter((pl.col("baseline") - y).abs() < 1).to_dicts()[0]


def test_half_space_between_a_letter_left_open_and_the_next(lines):
    _, L = lines
    assert line_at(L, 700)["text"] == f"ب{ZWNJ}ها"
    w = L.words.filter(pl.col("line") == line_at(L, 700)["line"]).to_dicts()
    assert len(w) == 1 and w[0]["zwnj"] == 1 and w[0]["narrow"] == 0


def test_space_from_the_gap(lines):
    _, L = lines
    assert line_at(L, 650)["text"] == "ب ها"


def test_narrow_gap_is_a_half_space_and_recorded(lines):
    _, L = lines
    ln = line_at(L, 600)
    assert ln["text"] == f"ب{ZWNJ}ها"
    assert L.words.filter(pl.col("line") == ln["line"])["narrow"].to_list() == [1]


def test_number_after_a_space_glyph(lines):
    _, L = lines
    assert line_at(L, 550)["text"] == "ب ۱۳"


def test_big_gap_splits_segments(lines):
    _, L = lines
    ln = line_at(L, 500)
    assert ln["segments"] == 2 and ln["text"] == "ب\tا"
    after = L.words.filter(pl.col("line") == ln["line"]).sort("word")["after"].to_list()
    assert after == ["segment", "end"]


def test_lines_are_top_to_bottom_and_rtl(lines):
    _, L = lines
    assert L.lines["baseline"].to_list() == sorted(L.lines["baseline"].to_list(), reverse=True)
    assert set(L.lines["direction"]) == {"rtl"}


def test_text_command(lines, capsys):
    root, _ = lines
    assert main(["text", str(root / "doc.pdf"), "--bank", str(root)]) == 0
    assert "ب ها" in capsys.readouterr().out


# letters of a font no bank holds, whose glyph names say nothing: only the PDF's ToUnicode names them,
# as Sahel's does, with presentation forms for joined shapes and the plain letter for the isolated one
MAPPED = {
    "heh": "\u0647",
    "hehIni": "\ufeeb",
    "hehMed": "\ufeec",
    "hehFin": "\ufeea",
    "alef": "\u0627",
    "alefFin": "\ufe8e",
    "dal": "\u062f",
    "dalFin": "\ufeaa",
    "reh": "\u0631",
    "waw": "\u0648",
    "yehFin": "\ufbfd",
    "sheenIni": "\ufeb7",
    "tahIni": "\ufec3",
    "one": "\u06f1",
    "comma": "\u060c",
    "paren": "(",
    "hamza": "\u0621",
}


def mapped_line(tmp_path, names, gaps=None, tounicode=MAPPED, glyph_names=None):
    """The text of one line: glyphs named in reading order, set right to left with no gap between them
    but `gaps` (index of the glyph before the gap -> points). `glyph_names` gives some glyphs a name
    that decodes (key of MAPPED -> name in the font)."""
    (tmp_path / "fonts" / "s").mkdir(parents=True)
    make_font({"a": [square(0, 0, 50)]}, family="Other").save(tmp_path / "fonts" / "s" / "other.ttf")
    build(tmp_path / "fonts", tmp_path)
    order = list(MAPPED)
    # glyph names that decode to nothing: "noname00"...
    known = glyph_names or {}
    shapes = {known.get(n, f"noname{i:02}"): [square(100, 0, 110 + 20 * i)] for i, n in enumerate(order)}
    font = make_font(shapes, advances=dict.fromkeys(shapes, 500), family="Mapped")
    pdf = PDF()
    codes = {order.index(n) + 1: t for n, t in tounicode.items()}
    content, x = b"", 500.0
    for i, n in enumerate(names):
        x -= 5
        content += b"BT /F1 10 Tf 1 0 0 1 %s 700 Tm <%04X> Tj ET\n" % (str(x).encode(), order.index(n) + 1)
        x -= (gaps or {}).get(i, 0)
    path = tmp_path / "doc.pdf"
    path.write_bytes(page_pdf({"F1": type0_font(pdf, font, name=b"Mapped", tounicode=codes)}, content, pdf))
    bank = Bank(tmp_path)
    doc = read_pdf(path)
    fonts = identify_fonts(doc, bank)
    chars = glyph_chars(doc, bank, fonts)
    assert set(chars["char_status"]) == {"glyph-name" if n in known else "tounicode" for n in names}
    return page_lines(doc, bank, fonts, chars).lines["text"].to_list()


@pytest.mark.parametrize(
    ("names", "text"),
    [
        (["hehIni", "hehFin", "hehIni", "alefFin"], f"هه{ZWNJ}ها"),  # final, then initial: سه‌ماهه
        (["heh", "hehIni", "alefFin"], f"ه{ZWNJ}ها"),  # isolated, named by the plain letter: دستگاه‌های
        (["hehIni", "yehFin", "sheenIni", "hehFin"], f"هی{ZWNJ}شه"),  # می‌شود
        (["hehIni", "hehFin", "alef"], f"هه{ZWNJ}ا"),  # then an isolated letter: خانه‌ای
        (["hehIni", "hehMed", "hehFin"], "ههه"),  # joined throughout
    ],
)
def test_half_space_from_the_forms_tounicode_names(tmp_path, names, text):
    assert mapped_line(tmp_path, names) == [text]


def test_a_glyph_name_without_a_form_takes_the_form_the_map_names(tmp_path):
    # Sahel names the isolated heh uni0647: the letter is known, its form only from the map
    named = {"heh": "uni0647"}
    assert mapped_line(tmp_path / "a", ["heh", "hehIni", "alefFin"], glyph_names=named) == [f"ه{ZWNJ}ها"]
    assert mapped_line(tmp_path / "b", ["heh", "hehFin"], glyph_names=named) == ["هه"]  # contradiction
    plain = {"heh": "ه", "alef": "ا"}
    assert mapped_line(tmp_path / "c", ["heh", "alef"], tounicode=plain, glyph_names=named) == ["ها"]


@pytest.mark.parametrize("letter", ["alef", "dal", "reh", "waw", "alefFin", "dalFin", "hamza"])
def test_no_half_space_after_a_letter_that_never_joins(tmp_path, letter):
    [text] = mapped_line(tmp_path, ["hehIni", "hehFin", "comma", letter, "hehIni", "hehFin"])
    assert ZWNJ not in text


@pytest.mark.parametrize("other", ["one", "comma", "paren"])
def test_no_half_space_beside_a_digit_or_punctuation(tmp_path, other):
    [text] = mapped_line(tmp_path, ["hehIni", "hehFin", other, "hehIni", "hehFin"])
    assert ZWNJ not in text and " " not in text


def test_a_word_gap_after_a_final_form_is_a_space(tmp_path):
    assert mapped_line(tmp_path, ["hehIni", "hehFin", "hehIni", "alefFin"], {1: 2.5}) == ["هه ها"]


def test_a_gap_inside_a_joined_word_is_justification(tmp_path):
    assert mapped_line(tmp_path, ["hehIni", "alefFin"], {0: 2.5}) == ["ها"]


def test_a_word_gap_is_kept_where_the_named_forms_contradict_each_other(tmp_path):
    # tah is drawn alike in every form in many fonts, so its map may name the wrong one
    assert mapped_line(tmp_path, ["tahIni", "hehIni", "alefFin"], {0: 2.5}) == ["ط ها"]


def test_named_forms_that_contradict_each_other_give_no_half_space(tmp_path):
    assert mapped_line(tmp_path, ["hehFin", "hehFin"]) == ["هه"]


def test_a_map_of_plain_letters_says_nothing_about_forms(tmp_path):
    plain = {"heh": "ه", "alef": "ا", "dal": "د"}
    assert mapped_line(tmp_path, ["heh", "alef", "heh", "dal"], tounicode=plain) == ["هاهد"]


@pytest.mark.corpus
def test_the_1403_law_reads_with_its_half_spaces():
    path = Path(
        "C:/Users/amino/Work/Budget/data/pdf/03_ghanoun-boodjeh-1403-madeh-vahdeh-va-jadavel-kollan.pdf"
    )
    if not path.exists():
        pytest.skip("the 1403 budget law not present")
    doc = dabir.read(path, pages=[24, 150])
    text = doc.page_text(24)
    for word in ("دستگاه‌های", "می‌شود", "سه‌ماهه"):
        assert word in text and word.replace(ZWNJ, "") not in text
    # here the isolated heh is read from its glyph name, uni0647; one word is printed joined
    text = doc.page_text(150)
    assert text.count("دستگاه‌های") == 2 and text.count("دستگاههای") == 1


@pytest.mark.corpus
def test_1399_page_15_reads_correctly():
    if not (HIES / "questionnaire_1399.pdf").exists() or not (BANK / "glyphs.parquet").exists():
        pytest.skip("HIES PDFs or the bank not present")
    bank = Bank(BANK)
    doc = read_pdf(HIES / "questionnaire_1399.pdf", pages=[14])
    fonts = identify_fonts(doc, bank)
    text = page_lines(doc, bank, fonts, glyph_chars(doc, bank, fonts)).page_text(14)
    assert "ده در بخش" in text  # ToUnicode says "دو در لاوش"
    assert f"هزینه{ZWNJ}های خوراکی خانوار در ماه گذشته" in text
    assert "(ریال)" in text
