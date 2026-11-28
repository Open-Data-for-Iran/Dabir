"""Small synthetic fonts for tests, built with fontTools' FontBuilder."""

from __future__ import annotations

import io
from collections.abc import Callable

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont

Draw = Callable[[TTGlyphPen], None]


def square(x0: int, y0: int, size: int, *, ccw: bool = False, start: int = 0) -> Draw:
    """A square contour; `ccw` reverses its direction, `start` rotates its first point."""

    def draw(pen: TTGlyphPen) -> None:
        pts = [(x0, y0), (x0, y0 + size), (x0 + size, y0 + size), (x0 + size, y0)]
        if ccw:
            pts = pts[::-1]
        pts = pts[start:] + pts[:start]
        pen.moveTo(pts[0])
        for p in pts[1:]:
            pen.lineTo(p)
        pen.closePath()

    return draw


def bowl(x0: int, y0: int, r: int) -> Draw:
    """A contour with quadratic curves."""

    def draw(pen: TTGlyphPen) -> None:
        pen.moveTo((x0, y0))
        pen.qCurveTo((x0, y0 + r), (x0 + r, y0 + r))
        pen.qCurveTo((x0 + 2 * r, y0 + r), (x0 + 2 * r, y0))
        pen.closePath()

    return draw


def make_font(
    glyphs: dict[str, list[Draw]],
    *,
    upem: int = 1000,
    cmap: dict[int, str] | None = None,
    advances: dict[str, int] | None = None,
    features: str = "",
    family: str = "Test",
) -> TTFont:
    order = list(glyphs) if ".notdef" in glyphs else [".notdef", *glyphs]
    fb = FontBuilder(upem, isTTF=True)
    fb.setupGlyphOrder(order)
    fb.setupCharacterMap(cmap or {})
    drawn = {}
    for name in order:
        pen = TTGlyphPen(dict.fromkeys(order))  # names only: components refer to glyphs by name
        for d in glyphs.get(name, []):
            d(pen)
        drawn[name] = pen.glyph()
    fb.setupGlyf(drawn)
    glyf = fb.font["glyf"]
    lsb = {}
    for n in order:  # as in real fonts, the left side bearing equals the glyph's xMin
        glyf[n].recalcBounds(glyf)
        lsb[n] = getattr(glyf[n], "xMin", 0)
    adv = advances or {}
    fb.setupHorizontalMetrics({n: (adv.get(n, upem // 2), lsb[n]) for n in order})
    fb.setupHorizontalHeader(ascent=upem * 8 // 10, descent=-(upem // 5))
    fb.setupNameTable({"familyName": family, "styleName": "Regular", "version": "Version 1.0"})
    fb.setupOS2()
    fb.setupPost()
    if features:
        fb.addOpenTypeFeatures(features)
    buf = io.BytesIO()
    fb.save(buf)
    buf.seek(0)
    return TTFont(buf)


def make_otf(
    glyphs: dict[str, list[tuple[int, int, int]]], *, family: str = "OTFTest", upem: int = 1000
) -> TTFont:
    """An OpenType font with CFF (cubic) outlines. Each glyph is a list of squares (x0, y0, size)."""
    from fontTools.pens.t2CharStringPen import T2CharStringPen

    order = [".notdef", *glyphs]
    fb = FontBuilder(upem, isTTF=False)
    fb.setupGlyphOrder(order)
    fb.setupCharacterMap({})
    charstrings = {}
    for name in order:
        pen = T2CharStringPen(500, None)
        for x0, y0, size in glyphs.get(name, []):
            pen.moveTo((x0, y0))
            pen.lineTo((x0, y0 + size))
            pen.curveTo(
                (x0 + size // 3, y0 + size + 50), (x0 + 2 * size // 3, y0 + size + 50), (x0 + size, y0 + size)
            )
            pen.lineTo((x0 + size, y0))
            pen.closePath()
        charstrings[name] = pen.getCharString()
    fb.setupCFF(family.replace(" ", ""), {"FullName": family}, charstrings, {})
    fb.setupHorizontalMetrics(dict.fromkeys(order, (500, 0)))
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({"familyName": family, "styleName": "Regular", "version": "Version 1.0"})
    fb.setupOS2()
    fb.setupPost()
    buf = io.BytesIO()
    fb.save(buf)
    buf.seek(0)
    return TTFont(buf)
