from pathlib import Path

import polars as pl
import pytest
from fontmaker import bowl, make_font, square
from fontTools.ttLib.tables._c_m_a_p import CmapSubtable
from pdfmaker import PDF, page_pdf, simple_font, type0_font, unembedded_font

from dabir.bank import font_pairs
from dabir.outline import outline_key
from dabir.pdf import read_pdf

HIES = Path("C:/Users/amino/Work/HIESIR-Codebook/data/pdf")


def sample_font():
    # glyph ids: .notdef 0, space 1, a 2, b 3, c 4
    return make_font(
        {"space": [], "a": [square(100, 0, 400)], "b": [square(100, 0, 300)], "c": [bowl(100, 0, 200)]},
        cmap={0x20: "space", 0x61: "a", 0x62: "b", 0x63: "c"},
        advances={"space": 250, "a": 500, "b": 600, "c": 700},
    )


def symbolic_font():
    f = sample_font()
    st = CmapSubtable.newSubtable(4)
    st.platformID, st.platEncID, st.language = 3, 0, 0
    st.cmap = {0xF001: "a", 0xF002: "b"}
    f["cmap"].tables.append(st)
    return f


CONTENT = b"""
BT /F1 10 Tf 1 0 0 1 100 700 Tm <00020003> Tj ET
BT 3 Tr /F1 10 Tf 1 0 0 1 100 600 Tm <0002> Tj ET
BT 0 Tr /F1 10 Tf 1 0 0 1 100 500 Tm <0004> Tj ET
BT /F1 10 Tf 1 0 0 1 100.2 500 Tm <0004> Tj ET
/Span << /ActualText (xyz) >> BDC BT /F1 10 Tf 1 0 0 1 100 450 Tm <0003> Tj ET EMC
BT /F2 10 Tf 1 0 0 1 100 400 Tm <0102> Tj ET
BT /F3 10 Tf 1 0 0 1 100 300 Tm (A) Tj ET
1 g BT /F1 10 Tf 1 0 0 1 100 200 Tm <0002> Tj ET
0 g BT /F1 10 Tf 1 0 0 1 100 150 Tm <0001> Tj ET
BT /F1 10 Tf 1 0 0 1 100 100 Tm <0063> Tj ET
"""


@pytest.fixture(scope="module")
def doc(tmp_path_factory):
    pdf = PDF()
    fonts = {
        "F1": type0_font(pdf, sample_font()),
        "F2": simple_font(pdf, symbolic_font(), 1, 2),
        "F3": unembedded_font(pdf),
    }
    path = tmp_path_factory.mktemp("pdf") / "test.pdf"
    path.write_bytes(page_pdf(fonts, CONTENT, pdf))
    return read_pdf(path)


def rows_at(doc, y):
    return doc.glyphs.filter((pl.col("origin_y") - y).abs() < 0.01).sort("seq").to_dicts()


def test_type0_codes_glyphs_keys_and_pen(doc):
    a, b = rows_at(doc, 700)
    font = sample_font()
    gs, upem = font.getGlyphSet(), font["head"].unitsPerEm
    assert (a["code"], a["gid"], b["code"], b["gid"]) == (2, 2, 3, 3)
    assert a["key"] == outline_key(gs, "a", upem) and b["key"] == outline_key(gs, "b", upem)
    assert a["advance"] == 500 and a["size"] == 10
    assert a["origin_x"] == pytest.approx(100) and b["origin_x"] == pytest.approx(105)  # 100 + 500/1000 * 10
    assert a["displacement"] == pytest.approx(5)
    assert a["ink_x0"] == pytest.approx(101) and a["ink_x1"] == pytest.approx(105)  # square 100..500 units
    assert a["visible"] and not a["fill_white"] and a["duplicate_of"] is None


def test_outline_states(doc):
    a, _ = rows_at(doc, 700)
    assert a["outline"] == "ink"
    (space,) = rows_at(doc, 150)  # the font's space glyph: drawn on purpose, empty outline
    assert (space["gid"], space["key"], space["outline"]) == (1, None, "blank")
    assert space["ink_x0"] is None and space["advance"] == 250
    (missing,) = rows_at(doc, 100)  # CID 99 is past the end of the 5-glyph program
    assert (missing["gid"], missing["key"], missing["outline"]) == (None, None, "no glyph")


def test_invisible_text(doc):
    (r,) = rows_at(doc, 600)
    assert r["render_mode"] == 3 and not r["visible"]


def test_overprinted_glyph_is_a_duplicate(doc):
    first, second = rows_at(doc, 500)
    assert first["duplicate_of"] is None and second["duplicate_of"] == first["seq"]


def test_actual_text(doc):
    (r,) = rows_at(doc, 450)
    assert r["actual_text"] == "xyz"


def test_simple_symbolic_truetype_maps_codes_through_f000(doc):
    a, b = rows_at(doc, 400)
    assert (a["code"], a["gid"], b["code"], b["gid"]) == (1, 2, 2, 3)
    assert a["key"] is not None


def test_unembedded_font_has_no_glyph_ids(doc):
    (r,) = rows_at(doc, 300)
    assert r["gid"] is None and r["key"] is None and r["outline"] == "no program"
    font = doc.fonts.filter(pl.col("font") == r["font"]).to_dicts()[0]
    assert font["program"] == "" and font["base_font"] == "Arial"


def test_white_fill(doc):
    (r,) = rows_at(doc, 200)
    assert r["fill_white"]


def test_fonts_table(doc):
    kinds = dict(zip(doc.fonts["base_font"], doc.fonts["program"], strict=True))
    assert kinds == {"TestFont": "TrueType", "TTE000t00": "TrueType", "Arial": ""}
    assert doc.fonts.filter(pl.col("base_font") == "TestFont")["encoding"].item() == "Identity-H"


def test_keys_agree_with_bank_side_pairs(doc):
    # the keys a PDF gives are the keys the bank computes for the same font
    pdf_keys = set(doc.glyphs.filter(pl.col("font") == doc.glyphs["font"][0])["key"].drop_nulls())
    assert pdf_keys <= {k for k, _ in font_pairs(sample_font())}


@pytest.mark.corpus
def test_1399_page_15_glyph_122():
    path = HIES / "questionnaire_1399.pdf"
    if not path.exists():
        pytest.skip("HIES PDFs not present")
    doc = read_pdf(path, pages=[14])
    r = (
        doc.glyphs.filter((pl.col("origin_x") - 229.13).abs() < 0.01)
        .filter(pl.col("code") == 122)
        .to_dicts()[0]
    )
    assert (r["gid"], r["key"], r["advance"], r["tounicode"]) == (122, "d480996ca89eb175", 603, "و")


@pytest.mark.corpus
def test_1382_simple_fonts_get_glyph_ids():
    path = HIES / "questionnaire_1382.pdf"
    if not path.exists():
        pytest.skip("HIES PDFs not present")
    doc = read_pdf(path, pages=[1])
    embedded = doc.fonts.filter(pl.col("program") == "TrueType")["font"]
    g = doc.glyphs.filter(pl.col("font").is_in(embedded.to_list()))
    assert g.height > 500 and g["gid"].null_count() == 0


def test_rotated_page_uses_displayed_space(tmp_path):
    # a landscape media box shown rotated 90 degrees: a portrait page, as in 1399's last pages
    pdf = PDF()
    fonts = {"F1": type0_font(pdf, sample_font())}
    content = b"BT /F1 10 Tf 0 1 -1 0 500 100 Tm <0002> Tj ET"  # near the right edge of the landscape box
    path = tmp_path / "rotated.pdf"
    path.write_bytes(page_pdf(fonts, content, pdf, media=b"0 0 842 595", rotate=90))
    doc = read_pdf(path)
    (info,) = doc.page_info.to_dicts()
    assert info["rotate"] == 90 and (round(info["width"]), round(info["height"])) == (595, 842)
    (g,) = doc.glyphs.to_dicts()
    assert g["visible"]  # inside the displayed page, though outside the unrotated box's y range
    assert 0 <= g["origin_x"] <= 595 and 0 <= g["origin_y"] <= 842


def test_damaged_xref_is_repaired(tmp_path):
    pdf = PDF()
    fonts = {"F1": type0_font(pdf, sample_font())}
    data = page_pdf(fonts, b"BT /F1 10 Tf 1 0 0 1 100 700 Tm <00020003> Tj ET", pdf)
    # shift every offset in the cross-reference table: the file must be rebuilt to be read
    head, xref = data.split(b"xref\n", 1)
    entries = xref.split(b"\n")
    fixed = [b"%010d 00000 n " % (int(e[:10]) + 7) if e.endswith(b" n ") else e for e in entries]
    path = tmp_path / "damaged.pdf"
    path.write_bytes(head + b"xref\n" + b"\n".join(fixed))
    doc = read_pdf(path)
    assert doc.repaired and doc.warnings
    assert doc.glyphs["gid"].to_list() == [2, 3]
    assert doc.glyphs["origin_x"].round(2).to_list() == [100.0, 105.0]


def _sample_pdf() -> bytes:
    pdf = PDF()
    fonts = {
        "F1": type0_font(pdf, sample_font(), tounicode={2: "x", 3: "y"}),
        "F2": simple_font(pdf, symbolic_font(), 1, 2),
        "F3": unembedded_font(pdf),
    }
    return page_pdf(fonts, CONTENT, pdf)


def _rewrite(data: bytes, path: Path, change) -> Path:
    import io

    import pikepdf

    with pikepdf.open(io.BytesIO(data)) as p:
        change(p)
        p.save(path)
    return path


def _inline_fonts(p) -> None:
    import pikepdf

    fd = p.pages[0].Resources.Font
    for k in list(fd.keys()):
        fd[k] = pikepdf.Dictionary(dict(fd[k].items()))  # the font dictionary written into the page


def test_inline_fonts_get_distinct_numbers(tmp_path):
    doc = read_pdf(_rewrite(_sample_pdf(), tmp_path / "inline.pdf", _inline_fonts))
    fonts = doc.fonts.to_dicts()
    assert len({f["font"] for f in fonts}) == 3 and all(f["font"] < 0 for f in fonts)
    by_name = {f["base_font"]: f for f in fonts}
    assert set(by_name) == {"TestFont", "TTE000t00", "Arial"}
    assert by_name["TestFont"]["tounicode"] and not by_name["TTE000t00"]["tounicode"]
    # every glyph points at exactly one font row
    per_font = doc.glyphs.group_by("font").len()
    assert per_font.join(doc.fonts, on="font", how="anti").height == 0
    assert doc.glyphs.filter(pl.col("font") == by_name["TTE000t00"]["font"])["gid"].to_list() == [2, 3]


def test_inline_font_drawn_on_two_pages_is_one_font(tmp_path):
    def two_pages(p) -> None:
        _inline_fonts(p)
        p.pages.append(p.pages[0])

    doc = read_pdf(_rewrite(_sample_pdf(), tmp_path / "inline2.pdf", two_pages))
    assert doc.fonts.height == 3
    assert doc.glyphs.group_by("page").agg(pl.col("font").n_unique())["font"].to_list() == [3, 3]


def test_font_used_inside_a_form_keeps_its_object_number(tmp_path):
    import pikepdf

    def into_form(p) -> None:
        page = p.pages[0]
        form = pikepdf.Stream(p, page.Contents.read_bytes())
        form.Type, form.Subtype = pikepdf.Name.XObject, pikepdf.Name.Form
        form.BBox = page.MediaBox
        form.Resources = pikepdf.Dictionary(Font=page.Resources.Font)
        page.Resources = pikepdf.Dictionary(XObject=pikepdf.Dictionary(Fm0=form))
        page.Contents = pikepdf.Stream(p, b"/Fm0 Do")

    doc = read_pdf(_rewrite(_sample_pdf(), tmp_path / "form.pdf", into_form))
    numbers = dict(zip(doc.fonts["base_font"], doc.fonts["font"], strict=True))
    assert set(numbers) == {"TestFont", "TTE000t00", "Arial"} and all(n > 0 for n in numbers.values())
    assert doc.fonts.filter(pl.col("base_font") == "TestFont")["tounicode"].item()
    assert doc.glyphs.filter(pl.col("font") == numbers["TTE000t00"])["gid"].to_list() == [2, 3]


def test_clean_file_is_not_repaired(doc):
    assert not doc.repaired


def test_bare_cff_program_gives_the_same_keys_as_the_otf_in_the_bank():
    import io

    from fontmaker import make_otf
    from fontTools.ttLib import TTFont

    from dabir.bank import describe
    from dabir.pdf import parse_program

    otf = make_otf({"a": [(100, 0, 300)], "b": [(50, 0, 200)]}, family="Cubic Sans")
    buf = io.BytesIO()
    otf.save(buf)
    bare_cff = TTFont(io.BytesIO(buf.getvalue())).reader["CFF "]  # what a PDF embeds as FontFile3
    prog = parse_program(bare_cff, "CFF")
    assert not prog.error and prog.units_per_em == 1000
    bank_keys = {g.name: g.key for g in describe(otf, sha256="0" * 64, file="x.otf", source="x").glyphs}
    pdf_keys = dict(zip(prog.names, prog.keys, strict=True))
    assert pdf_keys["a"] == bank_keys["a"] and pdf_keys["b"] == bank_keys["b"] and bank_keys["a"]
    assert dict(zip(prog.names, prog.advances, strict=True))["a"] == 500


def test_the_same_glyph_at_two_sizes_far_apart_is_no_duplicate(tmp_path):
    # the duplicate check's grid follows the font size: these two land in buckets with the same
    # numbers (387.61 / 0.648 and 329.68 / 0.552 both round to 597-598, as do the y's), though they
    # are 130 points apart. Found on HIES 1401, page 14, where two letters of a heading vanished.
    pdf = PDF()
    content = (
        b"BT /F1 12.96 Tf 1 0 0 1 387.61 771.6 Tm <0002> Tj ET\n"
        b"BT /F1 11.04 Tf 1 0 0 1 329.68 657.1 Tm <0002> Tj ET\n"
    )
    path = tmp_path / "sizes.pdf"
    path.write_bytes(page_pdf({"F1": type0_font(pdf, sample_font())}, content, pdf))
    a, b = read_pdf(path).glyphs.sort("seq").to_dicts()
    assert (a["size"], b["size"]) == (12.96, 11.04)
    assert a["duplicate_of"] is None and b["duplicate_of"] is None


def _clip_doc(tmp_path, content: bytes):
    pdf = PDF()
    path = tmp_path / "clip.pdf"
    path.write_bytes(page_pdf({"F1": type0_font(pdf, sample_font())}, content, pdf))
    return read_pdf(path)


def test_glyphs_wholly_outside_the_clip_are_hidden(tmp_path):
    # as in the footer of HIES 1403, page 62: a table cell's text drawn far below the cell it is clipped to
    doc = _clip_doc(
        tmp_path,
        b"""
q 200 200 100 300 re W n
q 200 210 m 200 490 l 290 490 l 290 210 l W n
BT /F1 10 Tf 1 0 0 1 210 400 Tm <0002> Tj ET
BT /F1 10 Tf 1 0 0 1 210 42 Tm <00020001> Tj ET
Q
BT /F1 10 Tf 1 0 0 1 292 390 Tm <0002> Tj ET
Q
BT /F1 10 Tf 1 0 0 1 210 60 Tm <0002> Tj ET
""",
    )
    assert [r["visible"] for r in rows_at(doc, 400)] == [True]
    assert [r["visible"] for r in rows_at(doc, 42)] == [False, False]  # the letter and the space
    assert [r["visible"] for r in rows_at(doc, 390)] == [True]  # Q: back to the outer clip
    assert [r["visible"] for r in rows_at(doc, 60)] == [True]  # Q: no clip


def test_a_glyph_partly_inside_the_clip_stays_visible(tmp_path):
    # glyph 2's ink is x 101..105, y 400..404
    doc = _clip_doc(
        tmp_path,
        b"""
q 104 300 50 200 re W* n BT /F1 10 Tf 1 0 0 1 100 400 Tm <0002> Tj ET Q
q 106 300 50 200 re W* n BT /F1 10 Tf 1 0 0 1 100 350 Tm <0002> Tj ET Q
q 106 300 50 200 re W* n 4 w 2 Tr BT /F1 10 Tf 1 0 0 1 100 320 Tm <0002> Tj ET Q
""",
    )
    assert [rows_at(doc, y)[0]["visible"] for y in (400, 350, 320)] == [True, False, True]  # last: stroked


def test_clips_that_do_not_meet_hide_everything(tmp_path):
    doc = _clip_doc(
        tmp_path,
        b"q 50 50 52 500 re W n 104 50 90 500 re W n BT /F1 10 Tf 1 0 0 1 100 400 Tm <0002> Tj ET Q",
    )
    assert not rows_at(doc, 400)[0]["visible"]


def test_the_clip_follows_the_matrix_in_force(tmp_path):
    doc = _clip_doc(
        tmp_path,
        b"""
q 2 0 0 2 100 100 cm 0 0 50 50 re W n
BT /F1 5 Tf 1 0 0 1 40 40 Tm <0002> Tj ET
BT /F1 5 Tf 1 0 0 1 60 40.5 Tm <0002> Tj ET Q
""",
    )
    assert rows_at(doc, 180)[0]["visible"] and not rows_at(doc, 181)[0]["visible"]


def test_a_visible_glyph_is_no_copy_of_a_hidden_one(tmp_path):
    draw = b" re W n BT /F1 10 Tf 1 0 0 1 100 400 Tm <0002> Tj ET Q\n"
    doc = _clip_doc(tmp_path, b"q 300 300 50 200" + draw + b"q 90 300 50 200" + draw)
    hidden, shown = rows_at(doc, 400)
    assert not hidden["visible"] and shown["visible"] and shown["duplicate_of"] is None


def test_a_form_clips_to_its_box_and_to_the_clip_it_is_drawn_under(tmp_path):
    import pikepdf

    def into_form(p) -> None:
        page = p.pages[0]
        form = pikepdf.Stream(p, page.Contents.read_bytes())
        form.Type, form.Subtype = pikepdf.Name.XObject, pikepdf.Name.Form
        form.BBox = pikepdf.Array([0, 180, 595, 842])
        form.Resources = page.Resources
        page.Resources = pikepdf.Dictionary(XObject=pikepdf.Dictionary(Fm0=form))
        page.Contents = pikepdf.Stream(p, b"q 0 0 595 650 re W n /Fm0 Do Q")

    doc = read_pdf(_rewrite(_sample_pdf(), tmp_path / "form.pdf", into_form))
    seen = {y: rows_at(doc, y)[0]["visible"] for y in (700, 500, 400, 200, 150, 100)}
    assert seen == {700: False, 500: True, 400: True, 200: True, 150: False, 100: False}


@pytest.mark.corpus
def test_1403_footer_leaves_out_two_clipped_digits():
    path = HIES / "questionnaire_1403.pdf"
    if not path.exists():
        pytest.skip("HIES PDFs not present")
    g = read_pdf(path, pages=[61]).glyphs
    assert g.filter(~pl.col("visible"))["seq"].to_list() == [731, 732]
