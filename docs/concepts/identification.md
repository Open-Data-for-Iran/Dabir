# Font identification

Dabir takes characters from a reference copy of each font, so it first has to know which font drew
each part of the page. PDF font names do not settle it: subset prefixes change (`ABCDEE+`), names vary
(`B Nazanin,Bold`, `BNazanin,Bold`), and some fonts have none. Dabir identifies fonts by their shapes.

## Outline keys

Each glyph's outline is reduced to a short hash, its **outline key**, that is the same however the
outline was stored:

- composite glyphs are taken apart into their pieces;
- coordinates are scaled to 1000 units per em and rounded;
- each contour starts at the same point, runs in the same direction, and contours are sorted.

Two glyphs with the same key draw the same shape. A font subset embedded in a PDF and the full font
file it came from give the same keys. A TrueType and a CFF version of one design do not (yet).

## Matching a font

For each font of the PDF, Dabir takes its glyphs as (outline key, advance width) pairs, leaving out
empty glyphs and `.notdef`, and looks them up in the bank. The bank font matching the most is the
answer:

| Status | When |
|---|---|
| `identified` | at least 95% of the glyphs match one bank font |
| `partial` | some match, fewer than 95% |
| `unidentified` | none match any bank font |

Several bank fonts often tie, because they draw this subset's glyphs the same way (B Mitra in two
builds, say). They are all kept as the `group`, and the one whose name is most like the PDF's is
reported. A glyph the chosen font lacks is looked for in close runners-up.

Fewer than four glyphs to compare is too little to be sure; such a font is marked `weak`.

## The bank

The bank is a set of reference fonts described glyph by glyph: for every glyph, its outline key,
advance, and every character it can stand for, from the font's cmap and from its OpenType
substitutions (letter forms, ligatures) walked backwards. The default is the handful of common fonts that
ship with Dabir (six B font families and Vazirmatn); the fonts a PDF was made with are supplied next to it (`--fonts`),
and described the same way. Supplied fonts are tried first: a PDF font one of them draws is matched
to it; the rest fall back to the default bank. The font files that ship are in git and in the package.
See [The font bank](../guides/bank.md).

The full design is [as-seen.md §5](../design/as-seen.md).
