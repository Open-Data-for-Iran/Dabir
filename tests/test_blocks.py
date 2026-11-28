from pathlib import Path

import polars as pl
import pytest
from fontmaker import make_font, square
from pdfmaker import PDF, page_pdf, type0_font

from dabir.bank import Bank
from dabir.blocks import page_blocks
from dabir.chars import glyph_chars
from dabir.identify import identify_fonts
from dabir.pdf import RULE_SCHEMA, read_pdf
from dabir.text import SEGMENT_SCHEMA, Lines, page_lines

HIES = Path("C:/Users/amino/Work/HIESIR-Codebook/data/pdf")
BANK = Path(__file__).resolve().parents[1] / "bank"


def seg(line, segment, text, baseline, fx0, fx1, size=10.0, direction="rtl"):
    return {
        "page": 0,
        "line": line,
        "segment": segment,
        "text": text,
        "direction": direction,
        "angle": 0,
        "baseline": baseline,
        "fx0": fx0,
        "fx1": fx1,
        "size": size,
        "x0": fx0,
        "y0": baseline - 2,
        "x1": fx1,
        "y1": baseline + size,
    }


def blocks_of(segments, rules=()):
    lines = Lines(
        lines=pl.DataFrame(),
        words=pl.DataFrame(),
        places=pl.DataFrame(),
        segments=pl.DataFrame(segments, schema=SEGMENT_SCHEMA, orient="row"),
    )
    rules_df = pl.DataFrame(
        [{"page": 0, "orientation": "h", "x0": a, "y0": y, "x1": b, "y1": y + 0.5} for y, a, b in rules],
        schema=RULE_SCHEMA,
        orient="row",
    )
    return page_blocks(lines, rules_df)


def test_wrapped_lines_of_a_cell_are_one_block():
    b = blocks_of([seg(0, 0, "قیمت واحد", 700, 300, 360), seg(1, 0, "(ریال)", 688, 320, 360)])
    assert b.blocks["text"].to_list() == ["قیمت واحد\n(ریال)"]
    assert b.blocks["joined"].to_list() == ["قیمت واحد (ریال)"]


def test_rows_with_a_rule_between_are_separate_blocks():
    rows = [seg(0, 0, "انواع چای داخلی", 700, 300, 400), seg(1, 0, "انواع چای خارجی", 688, 300, 400)]
    assert blocks_of(rows).blocks.height == 1  # without the rule they read as one paragraph
    b = blocks_of(rows, rules=[(695, 50, 550)])
    assert b.blocks["text"].to_list() == ["انواع چای داخلی", "انواع چای خارجی"]


def test_columns_stay_apart_and_read_right_to_left():
    b = blocks_of(
        [
            seg(0, 0, "راست", 700, 400, 500),
            seg(0, 1, "چپ", 700, 100, 200),
            seg(1, 0, "راست دو", 688, 400, 500),
            seg(1, 1, "چپ دو", 688, 100, 200),
        ]
    )
    assert b.blocks.sort("block")["text"].to_list() == ["راست\nراست دو", "چپ\nچپ دو"]


def test_heading_over_columns_is_its_own_block():
    b = blocks_of(
        [
            seg(0, 0, "عنوان بلند جدول", 715, 100, 500),
            seg(1, 0, "راست", 700, 420, 500),
            seg(1, 1, "چپ", 700, 100, 180),
        ]
    )
    assert b.blocks.sort("block")["text"].to_list() == ["عنوان بلند جدول", "راست", "چپ"]


def test_a_bigger_size_starts_a_new_block():
    b = blocks_of([seg(0, 0, "تیتر", 700, 300, 400, size=16), seg(1, 0, "متن", 684, 300, 400, size=10)])
    assert b.blocks.height == 2


def test_ltr_page_reads_left_to_right():
    b = blocks_of(
        [
            seg(0, 0, "left", 700, 100, 200, direction="ltr"),
            seg(0, 1, "right", 700, 400, 500, direction="ltr"),
        ]
    )
    assert b.blocks.sort("block")["text"].to_list() == ["left", "right"]


def test_rules_are_read_from_the_pdf(tmp_path):
    pdf = PDF()
    font = make_font({"a": [square(100, 0, 400)]})
    fonts = {"F1": type0_font(pdf, font)}
    content = (
        b"0 g 50 600 400 1 re f\n"  # a thin filled rectangle: a horizontal rule
        b"0 G 1 w 300 100 m 300 500 l S\n"  # a stroked vertical line
        b"0 g 50 50 300 200 re f\n"  # a big filled box: not a rule
        b"BT /F1 10 Tf 1 0 0 1 100 700 Tm <0001> Tj ET\n"
    )
    path = tmp_path / "ruled.pdf"
    path.write_bytes(page_pdf(fonts, content, pdf))
    rules = read_pdf(path).rules.sort("orientation")
    assert rules["orientation"].to_list() == ["h", "v"]
    h = rules.row(0, named=True)
    assert (round(h["x0"]), round(h["x1"]), round(h["y0"])) == (50, 450, 600)


def rules_of(tmp_path, content):
    path = tmp_path / "drawn.pdf"
    path.write_bytes(page_pdf({}, content, PDF()))
    rules = read_pdf(path).rules.sort("orientation", "y0", "x0")
    return [
        (r["orientation"], round(r["x0"]), round(r["y0"]), round(r["x1"]), round(r["y1"]))
        for r in rules.iter_rows(named=True)
    ]


def test_every_side_of_a_stroked_box_is_a_rule(tmp_path):
    # re expands to m l l l h: the left side is only drawn by the closepath
    assert rules_of(tmp_path, b"0 G 1 w 100 200 300 100 re S\n") == [
        ("h", 100, 200, 400, 200),
        ("h", 100, 300, 400, 300),
        ("v", 100, 200, 100, 300),
        ("v", 400, 200, 400, 300),
    ]


def test_closepath_edge_of_a_polyline_is_a_rule(tmp_path):
    assert rules_of(tmp_path, b"0 G 1 w 100 100 m 300 100 l 300 400 l 100 400 l h S\n") == [
        ("h", 100, 100, 300, 100),
        ("h", 100, 400, 300, 400),
        ("v", 100, 100, 100, 400),
        ("v", 300, 100, 300, 400),
    ]


def test_a_border_drawn_in_pieces_is_one_rule(tmp_path):
    content = (
        b"0 G 1 w 100 500 m 200 500 l S 200 500 m 350 500 l S\n"  # stroked, end to end
        b"0 g 100 400 3 0.5 re f 103.5 400 3 0.5 re f 107 400 3 0.5 re f\n"  # filled, each too short alone
        b"0 g 300 100 0.5 100 re f 300.2 199 0.5 100 re f\n"  # vertical, overlapping, slightly offset
    )
    assert rules_of(tmp_path, content) == [
        ("h", 100, 400, 110, 400),
        ("h", 100, 500, 350, 500),
        ("v", 300, 100, 301, 299),
    ]


def test_separate_lines_are_not_merged(tmp_path):
    content = (
        b"0 G 1 w 100 500 m 200 500 l S 210 500 m 300 500 l S\n"  # a 10 pt gap along the line
        b"100 300 m 300 300 l S 100 305 m 300 305 l S\n"  # parallel, 5 pt apart
    )
    assert rules_of(tmp_path, content) == [
        ("h", 100, 300, 300, 300),
        ("h", 100, 305, 300, 305),
        ("h", 100, 500, 200, 500),
        ("h", 210, 500, 300, 500),
    ]


@pytest.mark.corpus
def test_1399_page_15_rows_and_wrapped_cells():
    if not (HIES / "questionnaire_1399.pdf").exists() or not (BANK / "glyphs.parquet").exists():
        pytest.skip("HIES PDFs or the bank not present")
    bank = Bank(BANK)
    doc = read_pdf(HIES / "questionnaire_1399.pdf", pages=[14])
    fonts = identify_fonts(doc, bank)
    b = page_blocks(page_lines(doc, bank, fonts, glyph_chars(doc, bank, fonts)), doc.rules)
    texts = b.blocks["text"].to_list()
    assert "قیمت واحد\n(ریال)" in texts
    assert "انواع چای داخلی" in texts and "انواع چای خارجی" in texts  # rows apart
    assert any(t.startswith("انواع کنسرو") and "\nقبل (شامل" in t for t in texts)  # a wrapped cell together


def test_each_thin_rectangle_of_one_filled_path_is_a_rule(tmp_path):
    # one path, one fill, a whole table's borders: its box is thick, its subpaths thin (HIES 1393)
    content = b"0 g 100 100 1 200 re 300 100 1 200 re 100 300 201 1 re f\n"
    assert rules_of(tmp_path, content) == [
        ("h", 100, 300, 301, 301),
        ("v", 100, 100, 101, 300),
        ("v", 300, 100, 301, 300),
    ]
