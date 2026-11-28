"""Minimal PDFs for tests: one page, embedded TrueType fonts, a hand-written content stream."""

from __future__ import annotations

import io

from fontTools.ttLib import TTFont


def _ttf_bytes(font: TTFont) -> bytes:
    buf = io.BytesIO()
    font.save(buf)
    return buf.getvalue()


class PDF:
    """Collects objects and writes a valid PDF with a cross-reference table."""

    def __init__(self) -> None:
        self.objects: list[bytes] = []

    def add(self, body: bytes) -> int:
        self.objects.append(body)
        return len(self.objects)

    def stream(self, data: bytes, extra: bytes = b"") -> int:
        return self.add(b"<< /Length %d %s>>\nstream\n" % (len(data), extra) + data + b"\nendstream")

    def bytes(self, root: int) -> bytes:
        out = bytearray(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n")
        offsets = []
        for i, body in enumerate(self.objects, 1):
            offsets.append(len(out))
            out += b"%d 0 obj\n" % i + body + b"\nendobj\n"
        xref = len(out)
        out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(self.objects) + 1)
        for off in offsets:
            out += b"%010d 00000 n \n" % off
        out += b"trailer\n<< /Size %d /Root %d 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
            len(self.objects) + 1,
            root,
            xref,
        )
        return bytes(out)


def tounicode_cmap(pdf: PDF, mapping: dict[int, str]) -> int:
    """A ToUnicode CMap stream: 2-byte code -> text."""
    pairs = b"\n".join(
        b"<%04X> <%s>" % (code, "".join(f"{ord(c):04X}" for c in text).encode())
        for code, text in mapping.items()
    )
    data = (
        b"/CIDInit /ProcSet findresource begin\n12 dict begin\nbegincmap\n"
        b"/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def\n"
        b"/CMapName /Adobe-Identity-UCS def\n/CMapType 2 def\n"
        b"1 begincodespacerange\n<0000> <FFFF>\nendcodespacerange\n"
        b"%d beginbfchar\n%s\nendbfchar\nendcmap\n"
        b"CMapName currentdict /CMap defineresource pop\nend\nend" % (len(mapping), pairs)
    )
    return pdf.stream(data)


def type0_font(
    pdf: PDF, font: TTFont, name: bytes = b"TestFont", tounicode: dict[int, str] | None = None
) -> int:
    """A Type0 / Identity-H font whose codes are glyph ids (as Word writes them), optionally with a
    ToUnicode map (code -> text), right or deliberately wrong."""
    upem = font["head"].unitsPerEm
    widths = b" ".join(b"%d" % round(font["hmtx"][g][0] * 1000 / upem) for g in font.getGlyphOrder())
    prog = pdf.stream(_ttf_bytes(font))
    desc = pdf.add(
        b"<< /Type /FontDescriptor /FontName /%s /Flags 4 /FontBBox [0 -200 1000 800] /ItalicAngle 0"
        b" /Ascent 800 /Descent -200 /CapHeight 700 /StemV 80 /FontFile2 %d 0 R >>" % (name, prog)
    )
    cid = pdf.add(
        b"<< /Type /Font /Subtype /CIDFontType2 /BaseFont /%s /CIDSystemInfo << /Registry (Adobe)"
        b" /Ordering (Identity) /Supplement 0 >> /FontDescriptor %d 0 R /CIDToGIDMap /Identity"
        b" /W [0 [%s]] >>" % (name, desc, widths)
    )
    tu = b" /ToUnicode %d 0 R" % tounicode_cmap(pdf, tounicode) if tounicode else b""
    return pdf.add(
        b"<< /Type /Font /Subtype /Type0 /BaseFont /%s /Encoding /Identity-H /DescendantFonts [%d 0 R]%s >>"
        % (name, cid, tu)
    )


def simple_font(pdf: PDF, font: TTFont, first: int, last: int, name: bytes = b"TTE000t00") -> int:
    """A simple, symbolic TrueType font without /Encoding (as the 1382 PDF has them)."""
    upem = font["head"].unitsPerEm
    cmap30 = next(t for t in font["cmap"].tables if (t.platformID, t.platEncID) == (3, 0)).cmap
    widths = []
    for code in range(first, last + 1):
        g = cmap30.get(0xF000 + code)
        widths.append(b"%d" % (round(font["hmtx"][g][0] * 1000 / upem) if g else 0))
    prog = pdf.stream(_ttf_bytes(font))
    desc = pdf.add(
        b"<< /Type /FontDescriptor /FontName /%s /Flags 4 /FontBBox [0 -200 1000 800] /ItalicAngle 0"
        b" /Ascent 800 /Descent -200 /CapHeight 700 /StemV 80 /FontFile2 %d 0 R >>" % (name, prog)
    )
    return pdf.add(
        b"<< /Type /Font /Subtype /TrueType /BaseFont /%s /FirstChar %d /LastChar %d /Widths [%s]"
        b" /FontDescriptor %d 0 R >>" % (name, first, last, b" ".join(widths), desc)
    )


def unembedded_font(pdf: PDF) -> int:
    return pdf.add(b"<< /Type /Font /Subtype /TrueType /BaseFont /Arial /Encoding /WinAnsiEncoding >>")


def page_pdf(
    fonts: dict[str, int], content: bytes, pdf: PDF, media: bytes = b"0 0 595 842", rotate: int = 0
) -> bytes:
    """A one-page PDF (A4 by default) with these font resources and this content stream."""
    res = b" ".join(b"/%s %d 0 R" % (k.encode(), v) for k, v in fonts.items())
    contents = pdf.stream(content)
    pages_id = len(pdf.objects) + 2
    page = pdf.add(
        b"<< /Type /Page /Parent %d 0 R /MediaBox [%s] /Rotate %d /Resources << /Font << %s >> >>"
        b" /Contents %d 0 R >>" % (pages_id, media, rotate, res, contents)
    )
    pages = pdf.add(b"<< /Type /Pages /Kids [%d 0 R] /Count 1 >>" % page)
    assert pages == pages_id
    root = pdf.add(b"<< /Type /Catalog /Pages %d 0 R >>" % pages)
    return pdf.bytes(root)
