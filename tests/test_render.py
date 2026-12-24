"""The render check (docs/design/as-seen.md §9, §12)."""

from pathlib import Path

import polars as pl
import pytest
from pdfmaker import PDF, page_pdf, type0_font
from shapefont import glyph_ids, shape_font

from dabir.bank import Bank, build
from dabir.chars import glyph_chars
from dabir.cli import main
from dabir.identify import identify_fonts
from dabir.pdf import read_pdf
from dabir.render import bidi_layout, check_lines, line_checks
from dabir.text import page_lines

HIES = Path("C:/Users/amino/Work/HIESIR-Codebook/data/pdf")
BANK = Path(__file__).resolve().parents[1] / "bank"
GID = glyph_ids()


def drawn(y, glyphs, x=100.0, size=10):
    """Glyphs in visual order, left to right, each at the pen; None is a space (a 2.5 pt gap)."""
    out = b""
    for name in glyphs:
        if name is None:
            x += 0.25 * size
            continue
        out += b"BT /F1 %d Tf 1 0 0 1 %.2f %d Tm <%04X> Tj ET\n" % (size, x, y, GID[name])
        x += 0.5 * size
    return out


# logical "با ۱۲-۰۱ (AB)": a Persian word, a number with a hyphen, a Latin word in brackets
MIXED = ["parenleft", "A", "B", "parenright", None, "one", "two", "hyphen", "zero", "one", None]
MIXED += ["alef.fina", "beh.init"]
LONE_KEHEH = ["keheh"]  # ک alone (isolated); the same glyph is ك's final form


def setup(root: Path, content: bytes, mapping=None):
    (root / "fonts" / "s").mkdir(parents=True, exist_ok=True)
    shape_font().save(root / "fonts" / "s" / "shape.ttf")
    build(root / "fonts", root)
    pdf = PDF()
    path = root / "doc.pdf"
    path.write_bytes(page_pdf({"F1": type0_font(pdf, shape_font(), name=b"ABCDEE+Shape")}, content, pdf))
    bank = Bank(root)
    doc = read_pdf(path)
    fonts = identify_fonts(doc, bank)
    chars = glyph_chars(doc, bank, fonts, mapping=mapping or {})
    lines = page_lines(doc, bank, fonts, chars)
    return lines, chars, fonts, bank


def by_line(lines, checks):
    out = checks.join(lines.lines.select("page", "line", "baseline", "text"), on=["page", "line"])
    return {round(r["baseline"]): r for r in out.iter_rows(named=True)}


def test_a_mixed_line_redraws_the_page(tmp_path):
    lines, chars, fonts, bank = setup(tmp_path, drawn(700, MIXED))
    checks = check_lines(lines, chars, fonts, bank)
    row = by_line(lines, checks)[700]
    assert row["text"] == "با ۱۲-۰۱ (AB)"
    assert row["check"] == "verified", row
    assert row["glyphs"] == 11


def test_a_wrong_mapping_fails_on_that_glyph(tmp_path):
    chars = setup(tmp_path, drawn(700, LONE_KEHEH))[1]
    key = chars.filter(pl.col("gid") == GID["keheh"])["key"][0]
    assert sorted(chars.filter(pl.col("gid") == GID["keheh"])["candidates"][0]) == ["ك", "ک"]
    seq = chars.filter(pl.col("gid") == GID["keheh"])["seq"][0]

    right = setup(tmp_path / "right", drawn(700, LONE_KEHEH), mapping={key: ("ک", "test")})
    assert by_line(right[0], check_lines(*right))[700]["check"] == "verified"

    wrong = setup(tmp_path / "wrong", drawn(700, LONE_KEHEH), mapping={key: ("ك", "test")})
    row = by_line(wrong[0], check_lines(*wrong))[700]
    assert (row["check"], row["reason"], row["seq"]) == ("failed", "glyph", seq)
    assert row["expected"].startswith("kaf")


def test_a_wrong_order_fails(tmp_path):
    # a number with a hyphen is one number: read as drawn, and redrawn the same way
    swapped = ["one", "two", "hyphen", "zero", "one", None, "alef.fina", "beh.init"]
    lines, chars, fonts, bank = setup(tmp_path, drawn(700, swapped))
    row = by_line(lines, check_lines(lines, chars, fonts, bank))[700]
    assert row["text"] == "با ۱۲-۰۱" and row["check"] == "verified"
    # the same glyphs read in the other order give other text, and fail
    lines.tokens[(0, 0)][0].reverse()
    bad = check_lines(lines, chars, fonts, bank).to_dicts()[0]
    assert bad["check"] == "failed"


def test_a_hyphenated_number_in_text_and_in_a_table_cell(tmp_path):
    # drawn ۰۱۲-۰۱۲۱ after a Persian word, in a line and in the right cell of a ruled row, whose left
    # cell holds the number alone
    digits = {"0": "zero", "1": "one", "2": "two", "-": "hyphen"}
    number = [digits[c] for c in "012-0121"]
    word = [None, "alef.fina", "beh.init"]
    table = b"90 490 200 30 re S 190 490 m 190 520 l S\n"
    content = drawn(700, number + word) + table + drawn(500, number) + drawn(500, number + word, x=200)
    lines, chars, fonts, bank = setup(tmp_path, content)
    assert lines.lines.sort("line")["text"].to_list() == ["با ۰۱۲-۰۱۲۱", "با ۰۱۲-۰۱۲۱\t۰۱۲-۰۱۲۱"]
    assert set(check_lines(lines, chars, fonts, bank)["check"]) == {"verified"}


def test_a_gap_inside_a_word_is_counted_not_failed(tmp_path):
    # justification spreads letters: 0.5 pt (0.05 em) between alef and beh is layout, not text
    content = drawn(700, ["alef.fina"], x=100) + drawn(700, ["beh.init"], x=105.5)
    lines, chars, fonts, bank = setup(tmp_path, content)
    row = by_line(lines, check_lines(lines, chars, fonts, bank))[700]
    assert (row["check"], row["spaced"]) == ("verified", 1)


def mark_line(y, fatha_dx=0.0):
    """بَا as HarfBuzz lays it out: alef, beh, and the fatha on the beh's anchor (250, 0)."""
    out = drawn(y, ["alef.fina", "beh.init"])
    fatha = b"BT /F1 10 Tf 1 0 0 1 %.2f %d Tm <%04X> Tj ET\n" % (107.5 + fatha_dx, y, GID["fatha"])
    return out + fatha


def test_a_mark_where_the_font_puts_it_is_verified(tmp_path):
    lines, chars, fonts, bank = setup(tmp_path, mark_line(700))
    row = by_line(lines, check_lines(lines, chars, fonts, bank))[700]
    assert row["text"] == "بَا" and (row["check"], row["glyphs"]) == ("verified", 3)


def test_a_mark_elsewhere_fails_on_position(tmp_path):
    lines, chars, fonts, bank = setup(
        tmp_path, mark_line(700, fatha_dx=-0.5)
    )  # on the beh, 0.05 em off the anchor
    row = by_line(lines, check_lines(lines, chars, fonts, bank))[700]
    assert (row["check"], row["reason"]) == ("failed", "position")
    assert row["seq"] == chars.filter(pl.col("gid") == GID["fatha"])["seq"][0]


def test_unidentified_fonts_are_skipped(tmp_path):
    lines, chars, fonts, bank = setup(tmp_path, drawn(700, MIXED))
    none = fonts.with_columns(pl.lit("unidentified").alias("status"))
    checks = check_lines(lines, chars, none, bank)
    assert set(checks["check"]) == {"skipped"} and set(checks["reason"]) == {"unidentified"}
    assert line_checks(checks)["check"].to_list() == ["skipped"]


def test_bidi_layout_levels_and_order():
    levels, order = bidi_layout("ب ۱-۲", rtl=True)
    assert levels == [1, 1, 2, 1, 2]  # Arabic numbers: the hyphen between them stays RTL
    assert order == [4, 3, 2, 1, 0]
    levels, order = bidi_layout("AB ب", rtl=False)
    assert levels == [0, 0, 0, 1] and order == [0, 1, 2, 3]


def test_check_command(tmp_path, capsys):
    setup(tmp_path, drawn(700, MIXED))
    assert main(["check", str(tmp_path / "doc.pdf"), "--bank", str(tmp_path)]) == 0
    assert "1 verified" in capsys.readouterr().out


@pytest.mark.corpus
def test_1399_page_15_is_verified():
    if not (HIES / "questionnaire_1399.pdf").exists() or not (BANK / "fonts").is_dir():
        pytest.skip("HIES PDFs or the bank's font files not present")
    bank = Bank(BANK)
    doc = read_pdf(HIES / "questionnaire_1399.pdf", pages=[14])
    fonts = identify_fonts(doc, bank)
    chars = glyph_chars(doc, bank, fonts)
    lines = page_lines(doc, bank, fonts, chars)
    checks = check_lines(lines, chars, fonts, bank)
    done = checks.filter(pl.col("check") != "skipped")
    assert done.height > 50 and (done["check"] == "verified").mean() > 0.95
