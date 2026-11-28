# As-seen text

> The as-seen text is the Unicode string that, shown by an ordinary text renderer with the same
> font, looks the same as the page.

Every rule in Dabir follows from that definition.

## Why not the PDF's own text?

A PDF page stores **glyphs**, not characters: "font F8, 11 pt, at (215.6, 184.2), draw codes 3, 138,
122". Drawing uses the shapes in the font. Copying text uses a separate, optional table, the
ToUnicode map, that says which character each code stands for.

Nothing checks that table against the shapes. In the HIES questionnaire of 1399, B Nazanin Bold's map
is wrong on 45 of its 138 glyphs: the page shows `ده در بخش` and every PDF tool tested reads
`دو در لاوش`. The page looks right, so the shapes are right. Dabir reads the shapes.

## What follows from the definition

- **Characters come from shapes.** Each glyph is matched to a reference font by its outline, and its
  character is what the reference font draws there. See [font identification](identification.md).
- **One shape, one choice.** Where a font draws one glyph for several characters (4, ٤ and ۴), the
  as-seen character is the one the shape looks like. See [Map glyphs by hand](../guides/mapping.md).
- **Base letters, not forms.** خ, not the medial form ﺨ: a renderer picks the form itself.
- **Order from geometry.** Reading order comes from where glyphs sit on the page, not from the order
  the PDF happens to draw them in. Right-to-left text, numbers inside it, and mirrored brackets are
  written in the logical order that a renderer lays out to look like the page.
- **Spaces from gaps.** A space is where the gap between glyphs is wide enough; a half space (ZWNJ)
  is where a letter that could join the next one does not.
- **It can be checked.** Since the text must draw the page, drawing it again tests it, without OCR.
  See [the render check](../guides/render-check.md).
- **Every character says where it came from.** See [statuses](statuses.md).

## Not as typed, not normalised

As-seen text keeps what is drawn: Persian or Latin digits as shown, tatweel where it is drawn. What
the author typed, or a copy normalised for search, would be separate outputs and are not built yet.

The full specification is [as-seen.md](../design/as-seen.md).
