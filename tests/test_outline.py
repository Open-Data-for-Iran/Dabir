from fontmaker import bowl, make_font, square

from dabir.outline import outline_key


def key(font, name="a"):
    return outline_key(font.getGlyphSet(), name, font["head"].unitsPerEm)


def test_blank_glyph_has_no_key():
    f = make_font({"space": []})
    assert key(f, "space") is None


def test_start_point_does_not_matter():
    a = make_font({"a": [square(100, 100, 400, start=0)]})
    b = make_font({"a": [square(100, 100, 400, start=2)]})
    assert key(a) == key(b)


def test_direction_does_not_matter():
    a = make_font({"a": [square(100, 100, 400)]})
    b = make_font({"a": [square(100, 100, 400, ccw=True)]})
    assert key(a) == key(b)


def test_contour_order_does_not_matter():
    a = make_font({"a": [square(100, 100, 200), square(500, 100, 200)]})
    b = make_font({"a": [square(500, 100, 200), square(100, 100, 200)]})
    assert key(a) == key(b)


def test_units_per_em_does_not_matter():
    a = make_font({"a": [square(100, 100, 400), bowl(100, 600, 100)]}, upem=1000)
    b = make_font({"a": [square(200, 200, 800), bowl(200, 1200, 200)]}, upem=2000)
    assert key(a) == key(b)


def test_hole_direction_is_kept():
    # a square with a hole (inner contour reversed) is not the same as two filled squares
    hole = make_font({"a": [square(0, 0, 600), square(200, 200, 200, ccw=True)]})
    fill = make_font({"a": [square(0, 0, 600), square(200, 200, 200)]})
    assert key(hole) != key(fill)


def test_different_shapes_differ():
    a = make_font({"a": [square(100, 100, 400)]})
    b = make_font({"a": [square(100, 100, 401)]})
    assert key(a) != key(b)


def test_composite_equals_its_flattened_outline():
    from fontTools.pens.ttGlyphPen import TTGlyphPen

    def component(pen: TTGlyphPen) -> None:
        pen.addComponent("base", (1, 0, 0, 1, 0, 0))

    f = make_font({"base": [square(100, 100, 400)], "comp": [component], "flat": [square(100, 100, 400)]})
    assert key(f, "comp") == key(f, "flat") == key(f, "base")
