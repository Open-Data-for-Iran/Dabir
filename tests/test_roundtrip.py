"""Persian text drawn with the fonts that ship with Dabir, as HarfBuzz sets it, and read back."""

import io

import pytest
import uharfbuzz as hb
from fontTools.ttLib import TTFont
from pdfmaker import PDF, page_pdf, type0_font

import dabir
from dabir.bank import default_fonts_dir
from dabir.text import bidi_layout, one_number

FONTS = ["vazirmatn/Vazirmatn-Regular.ttf", "mrt-384/BNazanin.ttf"]
TEXTS = [
    "سلام دنیا",
    "سال ۱۴۰۳ شد",
    "قیمت (ریال) است",
    "می‌رود",
    "محمّد",  # a mark in the middle of a word
    "مُدَرِّس",  # several, two of them on one letter
    "کتابِ خوب",  # the last letter's mark, then a space
    "حتماً",
    "مؤسّسه",
    "تعلّم",  # raised high above a lam
    "عَلَم",
    "خانه‌هایِ بزرگ",
    "گُل‌ها",  # a mark, then a half space
]


@pytest.fixture(scope="module")
def bank():
    return dabir.Bank.default()


def drawn(font_file, text, size=20):
    """A one-page PDF with `text` as one right-to-left line."""
    data = font_file.read_bytes()
    font = hb.Font(hb.Face(data))
    em = font.face.upem / size
    levels, order = bidi_layout(one_number(text), True)
    starts = [i for i in range(len(text)) if i == 0 or levels[i] != levels[i - 1]]
    runs = list(zip(starts, [*starts[1:], len(text)], strict=True))
    runs.sort(key=lambda run: min((order.index(i) for i in range(*run) if i in order), default=0))
    content, x = b"", 100.0
    for a, b in runs:
        buf = hb.Buffer()
        buf.add_codepoints([ord(c) for c in text], a, b - a)
        buf.direction = "rtl" if levels[a] % 2 else "ltr"
        buf.guess_segment_properties()
        hb.shape(font, buf, {})
        for g, p in zip(buf.glyph_infos, buf.glyph_positions, strict=True):
            assert g.codepoint, f"{font_file.name} has no glyph for a character of {text}"
            at = (x + p.x_offset / em, 700 + p.y_offset / em, g.codepoint)
            content += b"BT /F1 %d Tf 1 0 0 1 " % size + b"%.3f %.3f Tm <%04X> Tj ET\n" % at
            x += p.x_advance / em
    pdf = PDF()
    return page_pdf({"F1": type0_font(pdf, TTFont(io.BytesIO(data)))}, content, pdf)


@pytest.mark.parametrize("font", FONTS)
@pytest.mark.parametrize("text", TEXTS)
def test_text_reads_back_as_it_was_typed(tmp_path, bank, font, text):
    path = tmp_path / "doc.pdf"
    path.write_bytes(drawn(default_fonts_dir() / font, text))
    r = dabir.read(path, bank)
    assert r.page_text(0) == text
    assert set(r.check()["check"]) == {"verified"}
