"""Level 1, glyph -> character (docs/design/as-seen.md §6, phase 3).

`glyph_chars(doc, bank, fonts)` adds to every glyph record the character a reader sees:

- `candidates`: every character the matched bank glyph can stand for (its cmap entries and GSUB
  origins, presentation forms as base letters);
- `form`: its letter form, when the bank knows exactly one (isolated, initial, medial, final); for a
  `tounicode` character, or a `glyph-name` one whose name gives no form, the form the PDF's map names
  (`map_form`);
- `char`: the as-seen character; `char_status` says how it was decided:

  | status | meaning |
  |---|---|
  | `shape` | the bank glyph stands for exactly one character |
  | `manual` | several candidates, or no bank glyph: a person's entry in a mapping (`mapping.py`) |
  | `proposed` | several candidates, or a digit known by name (`named_digits`): `rule` says what proposed it |
  | `glyph-name` | no bank glyph or mapping; the embedded glyph's name decoded |
  | `tounicode` | no bank glyph or name; the PDF's ToUnicode, from a font whose map looks sound |
  | `unverified` | none of the above; ToUnicode's text is shown, but nothing checked it |
  | `blank` | an empty glyph (space, ZWNJ): characters for it are decided from geometry (phase 4) |

- `tounicode_check`: the PDF's ToUnicode text against the character Dabir reads:

  | value | meaning |
  |---|---|
  | `agrees` | ToUnicode names it (one of the candidates) |
  | `variant` | another form of the same letter or digit (ي for ی, ٤ for ۴): a reader sees the same |
  | `wrong` | something else, where a font Dabir holds (or a mapping) says what the glyph is |
  | `differs` | something else than the glyph's name, and no font says which is right |

  A `wrong` glyph is a broken map caught in the act: the 1399 B Nazanin Bold glyph drawn as ﺨ that
  ToUnicode calls و. A `differs` glyph is two unverified sources disagreeing.
  | `missing` | the PDF gives no text for the glyph |
"""

from __future__ import annotations

import unicodedata
from typing import Any

import polars as pl

from .bank import Bank, code_origin
from .glyphnames import name_to_text
from .identify import bank_candidates, bank_glyphs
from .mapping import Mapping
from .pdf import Document

# Persian letters preferred over the Arabic letters a font draws with the same glyph (as seen in a
# Persian font). Keys are the Arabic letters, values the Persian ones.
PERSIAN_FOR = {"ي": "ی", "ى": "ی", "ك": "ک", "ة": "ۀ", "ہ": "ه"}

CHAR_COLUMNS = {
    "candidates": pl.List(pl.String),  # every character the bank glyph can stand for, as base letters
    # isolated, initial, medial or final, when the bank names exactly one; for a glyph-name or
    # tounicode character, the form the PDF names
    "form": pl.String,
    "char": pl.String,  # the character a reader sees
    "char_status": pl.String,  # shape, manual, proposed, glyph-name, tounicode, unverified or blank
    "rule": pl.String,  # for proposed and manual: why this character; for shape, a mapping that disagrees
    # agrees, variant, wrong, differs or missing: the PDF's ToUnicode against the character read
    "tounicode_check": pl.String,
}


def base_text(text: str) -> str:
    """Presentation forms as base letters, as the bank keeps characters."""
    return "".join(
        unicodedata.normalize("NFKC", c) if 0xFB50 <= ord(c) <= 0xFDFF or 0xFE70 <= ord(c) <= 0xFEFF else c
        for c in text
    )


def _letter_form(text: str) -> tuple[str, str]:
    """(base letters, letter form) of a ToUnicode text; the form is "" unless it is one presentation form."""
    return base_text(text), code_origin(ord(text)).form if len(text) == 1 else ""


def isolated_letters(maps: pl.DataFrame) -> set[tuple[int, str]]:
    """(font, letter) pairs whose plain code point in the font's ToUnicode map means the isolated form.

    A font often has no code point of its own for an isolated glyph but the letter's: its map names ﻫ, ﻬ
    and ﻪ as presentation forms and the isolated heh as plain ه. So where a map names a letter's joined
    forms (initial, medial or final) and gives the plain letter to one glyph only, that glyph is the
    isolated one. A map with plain letters alone says nothing about forms."""
    plain: dict[tuple[int, str], set[int]] = {}
    joined: set[tuple[int, str]] = set()
    for font, code, gid, text in maps.select("font", "code", "gid", "tounicode").iter_rows():
        letter, form = _letter_form(text or "")
        if form in ("initial", "medial", "final"):
            joined.add((font, letter))
        elif letter and letter == text:
            plain.setdefault((font, letter), set()).add(code if gid is None else gid)
    return {k for k, glyphs in plain.items() if len(glyphs) == 1 and k in joined}


def map_form(font: int, text: str, isolated: set[tuple[int, str]]) -> str:
    """The letter form a font's ToUnicode text names: that of a presentation form, "isolated" for a plain
    letter in `isolated` (`isolated_letters`), else ""."""
    return _letter_form(text)[1] or ("isolated" if (font, text) in isolated else "")


def same_reading(a: str, b: str) -> bool:
    """Two texts a reader sees as the same: equal once Arabic letters are taken as their Persian
    counterparts (PERSIAN_FOR), or the same decimal digit in any script."""
    if len(a) == len(b) == 1:
        da, db = unicodedata.decimal(a, None), unicodedata.decimal(b, None)
        if da is not None and da == db:
            return True
    persian = str.maketrans(PERSIAN_FOR)
    return a.translate(persian) == b.translate(persian)


def tounicode_check(tu: str, chars: list[str], settled: bool) -> str:
    """The `tounicode_check` value: the PDF's ToUnicode text `tu` against the characters Dabir reads
    the glyph as. `settled` says whether a font Dabir holds (or a person) says what the glyph is;
    without that, a disagreement is `differs`, not `wrong`: two unverified sources disagree."""
    if not tu.strip():
        return "missing"
    if tu in chars:
        return "agrees"
    if any(same_reading(tu, c) for c in chars):
        return "variant"
    return "wrong" if settled else "differs"


def bare_marks(text: str) -> str:
    """A spacing form of combining marks (ﹼ, ﱢ) without the space Unicode writes it with: on a page
    it is the marks alone, and the space would split the word."""
    rest = text[1:]
    return rest if text[:1] == " " and rest and all(unicodedata.category(c) == "Mn" for c in rest) else text


def _digit(text: str) -> int | None:
    return unicodedata.decimal(text, None) if len(text) == 1 else None


def propose(routes: list[tuple[str, str]]) -> tuple[str, str]:
    """(character, rule) for a glyph with several candidates. `routes` are (characters, route).

    The rules state how the B fonts draw: digits in Persian shapes, keheh rather than kaf, Farsi yeh
    rather than Arabic yeh, heh with yeh above rather than teh marbuta. They are proposals; a person
    settles them per glyph in a mapping (`mapping.py`).
    """
    cands = sorted({c for c, _ in routes})
    digits = {_digit(c) for c in cands}
    if len(digits) == 1 and None not in digits:
        persian = [c for c in cands if 0x06F0 <= ord(c) <= 0x06F9]
        if persian:
            return persian[0], "digit drawn in a Persian font: Persian digit"
    persian_letters = {PERSIAN_FOR.get(c, c) for c in cands}
    if len(persian_letters) == 1 and len(cands) > 1:
        return persian_letters.pop(), "Arabic and Persian letter on one glyph: the Persian letter"
    via_cmap = sorted({c for c, v in routes if v == "cmap"})
    if len(via_cmap) == 1:
        return via_cmap[0], "the character the font's cmap gives (GSUB origins differ)"
    if "·" in cands:
        return "·", "middle dot"
    return cands[0], "first candidate (no rule applies)"


def named_digits(bank: Bank, fonts: pl.DataFrame) -> dict[tuple[int, str], str]:
    """(font, glyph name) -> the Persian digit the glyph of that name stands for in the bank font the
    PDF font was identified as.

    A PDF can embed a build of a font that draws one digit a little otherwise than the build the bank
    holds, and then only the glyph's name is left. The B fonts call their Persian digits `zero`,
    `one`…, so the name alone would put a Latin 0 inside ۱۴۰۳. Fonts that draw Latin digits under
    those names (Vazirmatn) give none."""
    known = fonts.filter(pl.col("status") == "identified").select(
        "font", pl.col("bank_font").alias("font_id")
    )
    glyphs = (
        known.join(bank.glyphs.select("font_id", "name", "origins"), on="font_id")
        .explode("origins")
        .drop_nulls("origins")
        .unnest("origins")
        .filter(pl.col("chars").str.contains(r"^\p{Nd}$"))
        .group_by("font", "name")
        .agg(pl.col("chars").unique())
    )
    out = {}
    for font, name, chars in glyphs.iter_rows():
        persian = [c for c in chars if "۰" <= c <= "۹"]
        if len(persian) == 1 and len({_digit(c) for c in chars}) == 1:
            out[(font, name)] = persian[0]
    return out


def glyph_chars(
    doc: Document,
    bank: Bank,
    fonts: pl.DataFrame,
    mapping: Mapping | dict[str, tuple[str, str]] | None = None,
    report: pl.DataFrame | None = None,
) -> pl.DataFrame:
    """The document's glyph records (with their bank glyphs) and the character each one shows.

    `mapping` is glyphs mapped by hand (`Mapping`, or outline key -> (character, note)): it settles a
    glyph with several candidates and gives one no font covers its character (`manual`); a glyph with
    one candidate keeps it, and a mapping that disagrees is noted in `rule`.

    `report` is font triage's verdict per font (`font_report`, computed when not given): a glyph
    nothing else decides takes its ToUnicode text as `tounicode` only from a font whose map triage
    did not find broken or suspect."""
    manual = mapping.entries if isinstance(mapping, Mapping) else dict(mapping or {})
    if report is None:
        from .triage import font_report

        report = font_report(doc, bank, fonts)
    g = (
        bank_candidates(bank_glyphs(doc, bank, fonts), bank)
        .with_row_index("_row")
        .join(
            doc.fonts.select("font", _text_has_source().alias("_has_map")).unique("font"),
            on="font",
            how="left",
        )
    )

    names = {}  # font -> glyph names of its program
    for f in doc.fonts.iter_rows(named=True):
        prog = doc.programs.get(f["program_sha256"]) if f["program_sha256"] else None
        if prog is not None:
            names[f["font"]] = prog.names
    trusted = _trusted_fonts(g, report)
    isolated = isolated_letters(doc.maps)
    digits = named_digits(bank, fonts)

    proposals: dict[tuple[tuple[str, str], ...], tuple[str, str]] = {}
    out: list[dict[str, Any]] = []
    for r in g.select(
        "_row", "font", "gid", "key", "outline", "tounicode", "candidates", "forms", "routes", "_has_map"
    ).iter_rows(named=True):
        # without a ToUnicode map, the text column is playa's guess from a standard encoding
        tu = base_text(r["tounicode"] or "") if r["_has_map"] else ""
        tu = bare_marks(tu.replace("�", ""))  # the replacement character: the map had nothing
        cands = r["candidates"] and sorted({bare_marks(c) for c in r["candidates"]})
        row: dict[str, Any] = {
            "_row": r["_row"],
            "candidates": cands,
            "form": "",
            "rule": "",
            "tounicode_check": "",
        }
        if cands:
            forms = r["forms"] or []
            row["form"] = forms[0] if len(forms) == 1 else ""
            if len(cands) == 1:
                row["char"], row["char_status"] = cands[0], "shape"
                said = manual.get(r["key"])
                if said and base_text(said[0]) != cands[0]:
                    row["rule"] = f"the mapping says {said[0]!r}; the font's glyph is {cands[0]!r}"
            elif r["key"] in manual:
                row["char"], note = manual[r["key"]]
                row["rule"] = note or "mapped by hand"
                row["char_status"] = "manual"
            else:
                routes = tuple(sorted({(bare_marks(c), v) for c, v in r["routes"]}))
                if routes not in proposals:
                    proposals[routes] = propose(list(routes))
                row["char"], row["rule"] = proposals[routes]
                row["char_status"] = "proposed"
            row["tounicode_check"] = tounicode_check(tu, cands, settled=True)
        elif r["outline"] == "blank" or (tu and not tu.strip()):  # empty glyph, or a space by its text
            row["char"] = r["tounicode"] if r["tounicode"] and not r["tounicode"].strip() else " "
            row["char_status"] = "blank"
        elif r["key"] in manual:  # no font covers it; a person said what it shows
            row["char"], note = manual[r["key"]]
            row["rule"] = note or "mapped by hand"
            row["char_status"] = "manual"
            row["tounicode_check"] = tounicode_check(tu, [base_text(row["char"])], settled=True)
        else:
            decoded = None
            gnames = names.get(r["font"])
            name = gnames[r["gid"]] if gnames is not None and 0 <= (r["gid"] or 0) < len(gnames) else ""
            if name and r["gid"] is not None:
                decoded = name_to_text(name)
            persian = digits.get((r["font"], name))
            if decoded and persian and _digit(decoded[0]) == _digit(persian):
                row["char"], row["char_status"] = persian, "proposed"
                row["rule"] = "digit by its name, which the identified font draws as a Persian digit"
                row["tounicode_check"] = tounicode_check(tu, [persian, decoded[0]], settled=False)
            elif decoded and decoded[0].strip():
                row["char"], row["form"] = bare_marks(decoded[0]), decoded[1]
                row["char_status"] = "glyph-name"
                row["tounicode_check"] = tounicode_check(tu, [decoded[0]], settled=False)
                # a name such as uni0647 gives the letter alone; the map may say which form it is
                if not row["form"] and tu == decoded[0] and r["font"] in trusted:
                    row["form"] = map_form(r["font"], r["tounicode"], isolated)
            else:
                row["char"] = tu
                row["char_status"] = "tounicode" if r["font"] in trusted and tu.strip() else "unverified"
                if row["char_status"] == "tounicode":  # the reduction to base letters loses the form
                    row["form"] = map_form(r["font"], r["tounicode"], isolated)
        out.append(row)
    chars = pl.DataFrame(out, schema={"_row": pl.UInt32, **CHAR_COLUMNS}, orient="row")
    return (
        g.drop("candidates", "forms", "routes", "_has_map")
        .join(chars, on="_row", how="left")
        .sort("_row")
        .drop("_row")
    )


def _text_has_source() -> pl.Expr:
    """Whether a font's text column comes from the PDF: a ToUnicode map, or a named encoding of a
    simple font (WinAnsi, MacRoman, /Differences glyph names). Without either (Identity-H, or a
    symbolic font with no /Encoding, as in 1382), playa's text is a guess and is not checked."""
    named = (pl.col("encoding") != "") & ~pl.col("encoding").str.starts_with("Identity")
    return pl.col("tounicode") | named


def _trusted_fonts(g: pl.DataFrame, report: pl.DataFrame) -> set[int]:
    """Fonts whose ToUnicode text may stand for a glyph nothing else decides. With a map of its own,
    font triage's verdict says (`sound` or `unchecked`); without one (the text is playa's reading of
    a named encoding), the drawn glyphs must not give one character to two glyphs."""
    verdict = dict(zip(report["font"], report["verdict"], strict=True))
    by_drawn = _sound_tounicode_fonts(g)
    return {
        f
        for f in g["font"].unique()
        if (verdict.get(f) in ("sound", "unchecked"))
        or (verdict.get(f) in (None, "no map") and f in by_drawn)
    }


def _sound_tounicode_fonts(g: pl.DataFrame) -> set[int]:
    """Fonts whose ToUnicode map looks sound: no character (other than spaces) is given to two
    different glyphs (or codes, for fonts without a program). Duplicate targets are the mark of the
    broken maps in the corpus (problem.md, class 3)."""
    ident = pl.coalesce(pl.col("gid").cast(pl.Int64), pl.col("code"))
    dup = (
        g.filter(pl.col("tounicode").str.strip_chars() != "")
        .group_by("font", "tounicode")
        .agg(ident.n_unique().alias("n"))
        .group_by("font")
        .agg((pl.col("n") > 1).any().alias("dup"))
    )
    fonts = set(g["font"].unique())
    return fonts - set(dup.filter(pl.col("dup"))["font"])


def format_chars(chars: pl.DataFrame, page: int, limit: int | None = None) -> str:
    """A page's glyphs with their characters, as aligned text, plus counts by status."""
    from .bank import readable

    p = chars.filter(pl.col("page") == page).sort("seq")
    if limit:
        p = p.head(limit)
    lines = [f"{'seq':>5} {'x':>8} {'y':>8}  {'char':<6} {'status':<11} {'form':<9} {'ToUnicode':<10} check"]
    for r in p.iter_rows(named=True):
        lines.append(
            f"{r['seq']:>5} {r['origin_x']:>8.2f} {r['origin_y']:>8.2f}  {readable(r['char'] or ''):<6} "
            f"{r['char_status'] or '':<11} {r['form'] or '':<9} {readable(r['tounicode'] or ''):<10} "
            f"{r['tounicode_check'] or ''}"
        )
    counts = p.group_by("char_status").len().sort("len", descending=True)
    checks = (
        p.filter(pl.col("tounicode_check") != "")
        .group_by("tounicode_check")
        .len()
        .sort("len", descending=True)
    )
    lines.append("")
    lines.append("status: " + ", ".join(f"{n} {s}" for s, n in counts.iter_rows()))
    lines.append("ToUnicode: " + ", ".join(f"{n} {s}" for s, n in checks.iter_rows()))
    return "\n".join(lines)
