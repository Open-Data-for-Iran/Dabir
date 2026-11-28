# Dabir style guide

Dabir is part of Open Data for Iran (داده‌ی باز برای ایران) and takes its look from the
organisation's visual profile (the `VisualProfile` folder: logo, palette 1.1.0, project icons). This
page says how Dabir uses that profile, and the few things Dabir adds to it.

The rule behind the rest: **one colour means one thing.** Dabir's promise is that it reads the text
correctly or says which part it could not verify, so the colours that mean "sure", "proposed" and "not
verified" are never used for decoration.

## Name

| | |
|---|---|
| The project | Dabir |
| In Persian | دبیر ("scribe") |
| The package, the command, code | `dabir` |

- Write "Dabir" with a capital D in prose, and `dabir` only as code.
- On first mention, give the Persian: Dabir (دبیر, "scribe").
- Not "DABIR", not "Dabir PDF", not "the Dabir".

## Icon

<img src="assets/icon-512.png" width="160" alt="The Dabir icon on white"> <img src="assets/icon-512-dark.png" width="160" alt="The Dabir icon on navy">

A page with Dabir's first letter on it, in both scripts at once.

- **The page** has its folded corner on the left, as a right-to-left page does.
- **The letter د** is a real hole in the page, so the background shows through. It is drawn as the
  bowl of a D: a round right side, and a foot that runs back a little further left than the top.
- **The stem** is turquoise and stands where the D's stem would. The hole alone reads د; the hole and
  the stem together read D. It is the icon's one turquoise element, as Tehran is the logo's.

It belongs to the same family as the `hiesir` icons: one solid shape in the logo's ink colour, holes
cut into it, and a single turquoise element.

### Files (`docs/assets/`)

| File | Use |
|---|---|
| `icon.svg`, `icon-dark.svg` | The regular drawing, for light and for dark backgrounds. 32 px and up. |
| `icon-small.svg`, `icon-small-dark.svg` | The small cut, for 24 px and under: no crease on the fold and a heavier letter. |
| `favicon.svg` | The small cut, switching between light and dark with the browser. |
| `favicon.ico` | 16 px (small cut), 32 and 48 px (regular). |
| `icon-512.png`, `icon-512-dark.png` | On white and on navy, with a margin: social cards, package pages. |
| `icon-180.png` | Touch icon. |

The viewer serves its own copies of `favicon.svg` and `favicon.ico` from `src/dabir/static/`.

### Using it

- Leave clear space around it of at least a tenth of the icon's width.
- Use the light drawing on white and light greys, the dark drawing on navy and dark greys. On a
  photograph or a mid-tone, put it on a white or navy tile first (the PNGs are that).
- Under 32 px, use the small cut.
- Do not recolour it, turn it, mirror it (the fold stays on the left), add a shadow or outline, or
  swap the letter for another, or drop the stem.
- Next to the name, set "Dabir" in Space Grotesk 600, the icon about 1.3 times the height of the
  capital D, as in the viewer's top bar.

### Changing it

The drawing is written out in the organisation's icon tool, `VisualProfile/tools/project_icons.py`
(the `dabir` entry). Edit it there, never the files here, then rebuild and copy:

```powershell
uv run --with pillow python tools/project_icons.py
```

```powershell
Copy-Item ..\VisualProfile\exports\projects\dabir\* docs\assets\; Copy-Item ..\VisualProfile\exports\projects\dabir\favicon.* src\dabir\static\
```

Run the first in `VisualProfile`, the second in `Dabir`.

## Colour

All colours come from the organisation's palette. `src/dabir/static/tokens.css` is an unedited copy
of `VisualProfile/palette/tokens.css`; to update it, copy the file again. Never write a palette
colour as a hex value in a page: use the `--od-*` role, so it follows light and dark.

`src/dabir/static/common.css` gives the viewer's own names to those roles:

### The interface

| Viewer name | Palette role | Light | Dark | Use |
|---|---|---|---|---|
| `--bg` | `--od-surface` | `#F3F5F7` | `#1D3146` | The window behind the panels |
| `--panel` | `--od-bg` | `#FFFFFF` | `#12263A` | Top bar, side panels, cards |
| `--ink` | `--od-fg` | `#12263A` | `#FFFFFF` | Text |
| `--muted` | `--od-fg-muted` | `#51606E` | `#A9B8C4` | Secondary text, labels |
| `--line` | `--od-rule` | `#DDE3E8` | `#2A3F54` | Borders |
| `--accent` | `--od-link` | `#0F6E70` | `#2CC2B7` | Links, the open tab, hover |
| `--sel` | `--od-accent` | `#12A19A` | `#2CC2B7` | The one thing selected |
| (main button) | `--od-accent` with `--od-on-accent` text | | | "Open PDF" |

Turquoise is the accent, as Tehran is in the logo: it marks the one thing in focus. Keep it scarce.
For turquoise *text* use `--accent` (6:1 on white); `--od-accent` itself is 3.2:1 on white and is for
fills and marks only.

### What Dabir read

These are the colours that carry Dabir's promise. Each always comes with a word (a pill, a flag, a
legend entry), never alone.

| Viewer name | Palette role | Light | Dark | Means |
|---|---|---|---|---|
| `--ok` | `--od-link` | `#0F6E70` | `#2CC2B7` | A box that was read: every character sure |
| `--good` | `--od-ok` | `#2D5A06` | `#A9F3B7` | Decided by shape or by a person (`shape`, `manual`); a font `identified`; a map `sound`, an entry that agrees |
| `--accent` | `--od-link` | `#0F6E70` | `#2CC2B7` | Taken from the PDF's own word: `tounicode`, `glyph-name`, ActualText, half spaces |
| `--warn` | `--od-warn` | `#89691B` | `#EBBD57` | A guess: `proposed` characters, a font `partial`, weak evidence, a map `suspect` |
| `--bad` | `--od-bad` | `#7F124C` | `#FF645F` | Not verified or wrong: `unverified` characters, a font `unidentified` or `not read`, a map `broken`, an entry that is wrong |
| `--nokey` | `--od-bad` | `#7F124C` | `#FF645F` | A glyph with no outline key |
| `--dup` | `--od-ord-4` | `#B03A06` | `#D2501C` | A duplicate glyph (fake bold) |
| `--hidden` | slate-700 / slate-300 | `#3D5568` | `#C9D6E0` | A hidden glyph, white fill |
| `--blank` | slate-400 / slate-600 | `#A9B8C4` | `#51606E` | A blank glyph (a space): box borders only, too faint for text |

- Amber is a guess and wine red is a failure, everywhere. Do not use either for emphasis.
- Grey (`--muted`) is no verdict: a ToUnicode map `unchecked` (nothing to check it against) or
  missing, a map entry nobody could check. It never stands for "fine": teal or green would.
- Unsure words in running text get a wavy underline in the same colour, so the meaning does not rest
  on colour alone.
- A selected box is told apart by form as well as colour: a thick turquoise border and a tint.

### On the page

A PDF page is white in either theme, so everything drawn on it uses the **light** values: the page's
wrapper sets `color-scheme: light`, and the same names resolve to their light colours there while the
legend beside it follows the theme.

### Dabir's own colours

The palette has no categorical set yet, and nothing for overlays, so Dabir adds these. They are the
only colours here that are not in the palette.

| Colour | Use |
|---|---|
| `--rule`: `#7A4FD6` (as text on dark: `#B79CFF`) | Drawn rules found on the page (table borders, underlines). A violet nothing else uses, because it lies on top of black lines. |
| `#2C7FB8` blue, `#C0398F` pink | Two of the eight font colours below |

**One colour per font** ("Colour by font"), in this order, then repeating:

| | Colour | From |
|---|---|---|
| 1 | `#3D5568` | slate-700 |
| 2 | `#C98512` | the ordinal amber |
| 3 | `#7F124C` | the wine red |
| 4 | `#2C7FB8` | Dabir's blue |
| 5 | `#B03A06` | the ordinal burnt orange |
| 6 | `#2D5A06` | the status green |
| 7 | `#C0398F` | Dabir's pink |
| 8 | `#3F7D86` | sea-deep |

- No turquoise, which is the selection.
- All are at least 3:1 on white (the amber is the lowest, 3.1:1). They are drawn on the white page
  only; a swatch elsewhere sits on a white ring.
- In this mode a colour means a font and nothing else; the status meanings above do not apply.
- The set has not been checked for colour-blind readers, so a font's name always stands next to its
  swatch. When the organisation's palette gets a categorical set, use that one.

## Type

| | Font | Token |
|---|---|---|
| The name, headings | Space Grotesk 600 | `--od-font-display` |
| Persian | Vazirmatn | `--od-font-persian` |
| Interface text | the system's font | |
| Codes, numbers, code points | the system's monospace | `--mono` |

- The viewer loads no web fonts: it runs on the reader's machine and may be offline. Where Space
  Grotesk or Vazirmatn are not installed, Segoe UI and Tahoma stand in.
- Text read from a PDF goes in a `<bdi>` element, so its direction cannot disturb the interface around
  it.
- Show Persian text larger than the interface text beside it (15 px and up against 14 px).
- Never show an invisible character as nothing. A half space, a control code or a private-use code is
  written as its code point, `‹U+200C›`, in the muted colour.
- Digits stay as the PDF has them (۱۴۰۳ or 1403); Dabir does not restyle what it reports.

## Shape

- Corners: 6 px for controls, 8 px for cards, 12 px for the drop area; pills are fully round.
- Borders are 1 px in `--line`. Depth comes from the border and the surface colour, not from shadows;
  the page itself is the only thing with a shadow.
- Focus shows as a 2 px turquoise ring (`--od-accent`).

## Words

- Say what Dabir did and how sure it is: "read", "proposed", "unverified". Do not soften a failure
  ("might be slightly off") or dress up a guess as a result.
- Plain words, short sentences, no slogans. A label names the thing ("Fonts here", "All glyphs").
- Fixed terms, not to be varied: *glyph* (a drawn shape), *character* (what it stands for), *half
  space* (ZWNJ, نیم‌فاصله), *bank* (the reference fonts), *outline key*, *rule* (a drawn line).
- British spelling in the docs and the viewer (colour, normalise), as in the organisation's profile.
  CSS and code keep their own spelling (`color`).
- Dabir does not use OCR, and the copy never suggests it does: a glyph it cannot identify is flagged.

## README and package pages

- The README opens with the icon at 96 px, light and dark, above the name.
- Link back to Open Data for Iran near the top.
- Badges, if any, come after the first paragraph, not before it.
