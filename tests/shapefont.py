"""A small font that HarfBuzz shapes like an Arabic-script font, for render check tests.

Every glyph is a square of a different size (so every glyph has its own outline key), all advances
are 500 units except the space (250). GSUB gives beh an initial form, alef a final form, and kaf a
final form drawn like keheh's isolated form, so that glyph has two candidate characters (ک
isolated, ك final): the case a mapping settles. A fatha attaches to beh by an anchor.
"""

from __future__ import annotations

from fontmaker import make_font, square

CMAP = {
    "space": 0x20,
    "hyphen": 0x2D,
    "parenleft": 0x28,
    "parenright": 0x29,
    "A": 0x41,
    "B": 0x42,
    "beh": 0x0628,
    "alef": 0x0627,
    "kaf": 0x0643,
    "keheh": 0x06A9,
    "zero": 0x06F0,
    "one": 0x06F1,
    "two": 0x06F2,
    "fatha": 0x064E,
}
SHAPED = ["beh.init", "alef.fina"]  # reached through GSUB only
FEATURES = """
languagesystem DFLT dflt;
languagesystem arab dflt;
feature init { sub beh by beh.init; } init;
feature fina { sub alef by alef.fina; sub kaf by keheh; } fina;
markClass fatha <anchor 0 0> @TOP;
feature mark { pos base [beh beh.init] <anchor 250 0> mark @TOP; } mark;
table GDEF { GlyphClassDef [beh beh.init alef alef.fina kaf keheh], , [fatha], ; } GDEF;
"""


def shape_font():
    names = [*CMAP, *SHAPED]
    shapes = {n: ([] if n == "space" else [square(50, 0, 100 + 20 * i)]) for i, n in enumerate(names)}
    advances = dict.fromkeys(names, 500)
    advances["space"] = 250
    return make_font(
        shapes,
        cmap={cp: n for n, cp in CMAP.items()},
        advances=advances,
        features=FEATURES,
        family="Shape",
    )


def glyph_ids():
    return {n: i for i, n in enumerate(shape_font().getGlyphOrder())}
