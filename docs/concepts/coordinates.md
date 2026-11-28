# Coordinates

Every position in Dabir's tables is in **page space as displayed**:

- in points (1/72 inch);
- with the page's `/Rotate` applied, so a landscape page rotated for display is landscape here;
- origin at the **lower left** of the displayed page, y increasing **upwards**.

That is PDF's convention, not an image's: to draw a box on a rendered page image, flip y with the
page height, `top = height - y1`. Page sizes are in `r.doc.page_info` (`width`, `height`, `rotate`,
and `ctm`, the matrix from the PDF's own user space).

## Glyphs

| Columns | Meaning |
|---|---|
| `origin_x`, `origin_y` | the pen position on the baseline where the glyph is drawn |
| `ink_x0`, `ink_y0`, `ink_x1`, `ink_y1` | the box around the glyph's outline; null for empty glyphs |
| `size` | the font size, in points |
| `matrix` | from the glyph's own space (1 = 1 em) to page space: scaling, rotation, skew |
| `displacement` | the glyph's width in page space, from the PDF's widths: how far the pen moves after it, less the character and word spacing |
| `advance` | the glyph's width in the font itself, in 1000 units per em |

`displacement` is what gaps between glyphs are measured from; `advance` is what identification
compares, because PDF producers round the widths they store. The spacing is left out because some
producers set right-to-left text with a negative character spacing that moves the pen backwards,
which says nothing of where a glyph ends.

## Lines, segments, words, blocks

`x0`, `y0`, `x1`, `y1` are boxes in page space. Rotated text is handled by the angle of its writing
direction (`angle`, in degrees, 0 for left-to-right on the page): a line's `baseline`, and a
segment's `fx0` and `fx1` (its extent along the line), are measured in a frame turned by that angle,
which is page space when the angle is 0.
