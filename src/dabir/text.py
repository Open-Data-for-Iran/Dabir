"""Level 2 and 3 (lines): words and lines in reading order (docs/design/as-seen.md §7, §8.1, §8.2, phase 4).

`page_lines(doc, bank, fonts, chars)` groups the visible glyphs of each page into lines, orders them
from their geometry, finds word boundaries and half spaces from the gaps between glyphs, and writes
each line's text in logical order: the Unicode string that a renderer, given the same font, draws
the way the page looks.

- **Lines.** Glyphs with the same writing direction (from their text matrix, so rotated text works)
  and baselines within `BASELINE_EM` of each other form a line. Invisible and duplicate glyphs are
  left out.
- **Gaps.** Between two neighbours, the pen gap is how far the next glyph starts beyond the previous
  glyph's displacement (the PDF's own width). It is compared with the font's space width, from the
  bank or the embedded program: under `SPACE_SHARE` of a space, the same word; up to `SEGMENT_SPACES`
  spaces, one space; beyond, a segment break (a table column). A drawn rule across the line between
  the two (a table's column border, from `Document.rules`) is a segment break whatever the gap, so
  a code and the text beside it in the next column stay apart. Space glyphs only add to the gap, so
  runs of them become one space. A letter drawn joined to the next (initial or medial form, or a
  tatweel before a final or medial form) never ends a word: the gap after it is justification.
- **Marks** (short vowels, tashdid, tanwin) sit on a letter and are no neighbours of their own: gaps
  are measured between the letters, and each mark then goes to the letter it sits on, also when it
  is raised beyond `BASELINE_EM` (up to `MARK_RISE_EM`).
- **Half spaces.** A ZWNJ is written where the gap is under half a space, the glyph read first is a
  dual-joining letter drawn in a final or isolated form (it could have joined and did not), and the
  next is a letter. A form known only from the PDF's glyph names or ToUnicode map is weaker evidence: the next
  letter must not be named medial or final. A visible narrow gap there is recorded (`narrow`).
- **Order.** Visual order is left to right by position. A line is right to left when its Persian and
  Arabic letters outnumber its Latin ones. The logical text is the order that the Unicode bidi
  algorithm lays out as the visual one (`visual_to_logical`): Latin words and numbers run left to
  right inside RTL text. A number with separators inside it (`NUMBER_SEPARATORS`, no spaces) is one
  number and is written as drawn, `۱۲۳-۴۵۶۷`, although the algorithm by itself would lay its parts
  out the other way round after Persian letters (`one_number`). Brackets at RTL
  levels are mirrored: the glyph drawn at the right end of an RTL parenthesis looks like ")" and is
  logically "(".
"""

from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

import polars as pl
from bidi import algorithm as uba

from .bank import Bank
from .pdf import Document

BASELINE_EM = 0.25  # glyphs whose baselines differ by less than this (in em) share a line
MARK_RISE_EM = 0.6  # a combining mark joins the line of a letter it sits on when raised or lowered by less
SPACE_SHARE = 0.5  # a gap of at least this share of the font's space width is a word break
BORDER_EM = 0.3  # a rule splits a line when it crosses the line this high above the baseline (em)
SEGMENT_SPACES = 4.0  # a gap of more than this many spaces splits the line into segments
NARROW_SHARE = 0.05  # a gap between this and SPACE_SHARE spaces at a half space is recorded as narrow
DEFAULT_SPACE_EM = 0.25  # space width when neither the bank nor the PDF gives one

ZWNJ = "‌"
RIGHT_JOINING = set("اآأإٱدذرزژوؤةۀ")  # letters that never join to the next letter
NUMBER_SEPARATORS = ".,/:-+٫٬‐‑–−_\\*×~#%=|"  # between digits or Latin letters, part of the number
MAX_BIDI_ROUNDS = 4  # attempts to find the logical order that bidi lays out as the visual one
MIRROR = str.maketrans("()[]{}<>«»", ")(][}{><»«")

LINE_SCHEMA = {
    "page": pl.Int32,
    "line": pl.Int32,  # index on the page, top to bottom
    "direction": pl.String,  # rtl or ltr
    "angle": pl.Int16,  # writing direction in degrees (0 = left to right on the page)
    "baseline": pl.Float64,  # in the rotated frame of `angle` (page space when angle is 0)
    "x0": pl.Float64,
    "y0": pl.Float64,
    "x1": pl.Float64,
    "y1": pl.Float64,
    "segments": pl.Int32,  # segments in the line
    "text": pl.String,  # segments joined by a tab
    "glyphs": pl.Int32,  # visible glyphs in the line
    "unsure": pl.Int32,  # glyphs whose character is proposed or unverified
}
SEGMENT_SCHEMA = {
    "page": pl.Int32,
    "line": pl.Int32,
    "segment": pl.Int32,  # in logical order within the line
    "text": pl.String,
    "direction": pl.String,  # rtl or ltr
    "angle": pl.Int16,
    "baseline": pl.Float64,  # in the rotated frame of `angle`
    "fx0": pl.Float64,  # extent along the writing direction, in that frame
    "fx1": pl.Float64,  # end of that extent
    "size": pl.Float64,  # median font size of its glyphs
    "x0": pl.Float64,  # box in page space
    "y0": pl.Float64,
    "x1": pl.Float64,
    "y1": pl.Float64,
}
WORD_SCHEMA = {
    "page": pl.Int32,
    "line": pl.Int32,
    "segment": pl.Int32,  # in logical order
    "word": pl.Int32,  # in logical order within the line
    "text": pl.String,
    "after": pl.String,  # space, segment, end
    "zwnj": pl.Int32,  # half spaces inside the word
    "narrow": pl.Int32,  # of those, the ones drawn as a visible narrow gap
    "seqs": pl.List(pl.Int32),  # the glyphs of the word, in logical order
}


@dataclass
class Token:
    text: str
    kind: str  # glyph, space, zwnj
    seq: int | None = None
    narrow: bool = False


@dataclass
class Lines:
    """The lines and words of a document, and every glyph's place in them."""

    lines: pl.DataFrame  # one row per line (LINE_SCHEMA)
    words: pl.DataFrame  # one row per word (WORD_SCHEMA)
    places: pl.DataFrame  # page, seq, line, word (null for glyphs not in a word: blank, hidden)
    space_em: dict[int, float] = field(default_factory=dict)  # PDF font -> its space width, in em
    # one row per segment of a line (SEGMENT_SCHEMA)
    segments: pl.DataFrame = field(default_factory=lambda: pl.DataFrame(schema=SEGMENT_SCHEMA))
    # (page, line) -> its segments in logical order, each as tokens in logical order (for the
    # render check, which needs every character's glyph)
    tokens: dict[tuple[int, int], list[list[Token]]] = field(default_factory=dict)

    def page_text(self, page: int) -> str:
        """A page's lines top to bottom, page from 0; a line's segments separated by a tab."""
        p = self.lines.filter(pl.col("page") == page).sort("line")
        return "\n".join(p["text"].to_list())


# --- characters --------------------------------------------------------------------------


def _bidi(text: str) -> str:
    """R (right to left letter), L (left to right letter), N (digit) or W (anything else)."""
    for c in text:
        b = unicodedata.bidirectional(c)
        if b in ("R", "AL"):
            return "R"
        if b == "L":
            return "L"
        if b in ("EN", "AN"):
            return "N"
    return "W"


def _is_letter(text: str) -> bool:
    return bool(text) and unicodedata.category(text[0]).startswith("L")


def _dual_joining(text: str) -> bool:
    c = text[-1:] if text else ""
    return (
        bool(c)
        and unicodedata.bidirectional(c) == "AL"
        and _is_letter(c)
        and c not in RIGHT_JOINING
        and c != "ء"
    )


def bidi_layout(text: str, rtl: bool) -> tuple[list[int], list[int]]:
    """(embedding level of every character, character indices in visual order, left to right) by
    the Unicode bidi algorithm (python-bidi), for a paragraph of direction `rtl`. Characters the
    algorithm removes (ZWNJ and other boundary neutrals) take the level of the character before them
    and are left out of the visual order."""
    if not text:
        return [], []
    st = uba.get_empty_storage()
    st["base_level"] = 1 if rtl else 0
    st["base_dir"] = "R" if rtl else "L"
    uba.get_embedding_levels(text, st, False, False)
    for i, c in enumerate(st["chars"]):
        c["index"] = i
    for step in (
        uba.explicit_embed_and_overrides,
        uba.resolve_weak_types,
        uba.resolve_neutral_types,
        uba.resolve_implicit_levels,
        uba.reorder_resolved_levels,
    ):
        step(st, False)
    levels: list[int | None] = [None] * len(text)
    order = []
    for c in st["chars"]:
        levels[c["index"]] = c["level"]
        order.append(c["index"])
    out: list[int] = []
    for lv in levels:
        out.append(lv if lv is not None else (out[-1] if out else st["base_level"]))
    return out, order


# one separator between the parts, or a doubled dash or slash: a row of dots is a contents page's leader
_NUMBER = re.compile(
    r"(?=[A-Za-z0-9۰-۹٠-٩{0}]*[0-9۰-۹٠-٩])[A-Za-z0-9۰-۹٠-٩]+(?:(?:--|//|[{0}])[A-Za-z0-9۰-۹٠-٩]+)+".format(
        re.escape(NUMBER_SEPARATORS)
    )
)


def one_number(text: str) -> str:
    """`text` with every number or code that has separators inside it (`۱۲۳-۴۵۶۷`, `FO-۰۱-۱۷`)
    replaced by as many copies of one digit (or one Latin letter, if it has any), so that the bidi
    algorithm lays it out as a single number, left to right. Same length as `text`."""

    def unit(m: re.Match[str]) -> str:
        return ("A" if re.search("[A-Za-z]", m[0]) else m[0][0]) * len(m[0])

    return _NUMBER.sub(unit, text)


def _grouped_guess(tokens: list[Token], rtl: bool) -> list[int]:
    """Visual indices in the order a reader expects: in an RTL line, right to left, except that
    stretches of Latin letters and digits (with the separators inside a number, and neutrals between
    two Latin words) keep their left to right order; in an LTR line the same with the roles swapped."""
    kinds = [_bidi(t.text) if t.kind == "glyph" else "W" for t in tokens]
    for m in _NUMBER.finditer("".join(map(_stand_in, tokens))):  # a separator belongs to its number
        for i in range(*m.span()):
            if kinds[i] == "W":
                kinds[i] = "N"
    marks = []
    for i, k in enumerate(kinds):
        if k != "W":
            marks.append("L" if k == "N" else k)
            continue
        left = next((kinds[j] for j in range(i - 1, -1, -1) if kinds[j] != "W"), None)
        right = next((kinds[j] for j in range(i + 1, len(kinds)) if kinds[j] != "W"), None)
        if not rtl:
            marks.append("R" if left == right == "R" else "L")
        else:  # between two Latin words: a space, a bracket
            marks.append("L" if left == right == "L" else "R")
    order = list(range(len(tokens)))
    flip = "L" if rtl else "R"
    if rtl:
        order, marks = order[::-1], marks[::-1]
    out: list[int] = []
    i = 0
    while i < len(order):
        j = i
        while j < len(order) and marks[j] == flip:
            j += 1
        if j > i:
            out += order[i:j][::-1]
            i = j
        else:
            out.append(order[i])
            i += 1
    return out


def _stand_in(t: Token) -> str:
    """One character standing for a token in the bidi algorithm."""
    if t.kind == "space":
        return " "
    c = t.text[:1] or "?"
    if t.kind == "zwnj" or unicodedata.bidirectional(c) == "BN":
        return "ـ"  # a ZWNJ sits between two Arabic letters; the algorithm would drop it
    return c


def _find_order(tokens: list[Token], rtl: bool, before: str = "", after: str = "") -> list[int] | None:
    """The logical order (visual indices) that the bidi algorithm lays out as `tokens` are drawn, or
    None if the search finds none. `before` and `after` are the characters read just before and just
    after the tokens, when these are a part of an RTL line."""
    n, k = len(tokens), len(before)
    guess = _grouped_guess(tokens, rtl)
    context = [*range(k + n, k + n + len(after))][::-1], [*range(k)][::-1]
    for _ in range(MAX_BIDI_ROUNDS + 1):  # the last round's guess is checked too
        text = before + "".join(_stand_in(tokens[v]) for v in guess) + after
        _, order = bidi_layout(one_number(text), rtl)
        inner = [i - k for i in order if k <= i < k + n]
        if [guess[i] for i in inner] == list(range(n)):
            whole = [*context[0], *(k + i for i in inner), *context[1]]
            if not (before or after) or order == whole:
                return guess
        nxt = [0] * n
        for vpos, i in enumerate(inner):
            nxt[i] = vpos
        if nxt == guess:
            break
        guess = nxt
    return None


def _order_by_parts(tokens: list[Token]) -> list[int]:
    """The logical order of an RTL line that no order lays out as a whole: each stretch between
    right-to-left letters is solved by itself, and one that has no order either stays as it is
    drawn, left to right."""
    strong = [unicodedata.bidirectional(_stand_in(t)) in ("R", "AL") for t in tokens]
    out: list[int] = []
    end = len(tokens)
    while end > 0:  # from the right end of the line, where reading starts
        start = end - 1
        if not strong[start]:
            while start > 0 and not strong[start - 1]:
                start -= 1
            part = tokens[start:end]
            before = _stand_in(tokens[end]) if end < len(tokens) else ""
            after = _stand_in(tokens[start - 1]) if start > 0 else ""
            order = _find_order(part, True, before, after) or _grouped_guess(part, True)
            out += [start + v for v in order]
        else:
            out.append(start)
        end = start
    return out


def visual_to_logical(tokens: list[Token], rtl: bool) -> list[Token]:
    """Tokens in visual order (left to right) -> logical order: the order whose layout by the
    Unicode bidi algorithm is the visual one. Brackets at right-to-left levels are mirrored (the
    glyph drawn at the right end of an RTL parenthesis looks like ")" and is logically "(").

    A number or code with separators inside it is one unit for the algorithm (`one_number`), so it is
    always written as drawn. The first guess is the one a reader expects: the visual order reversed
    for an RTL line, with every left-to-right stretch (Latin words, numbers) kept as it is. When the
    algorithm lays that out otherwise, its reordering of the current guess, inverted and applied to
    the visual order, is the next guess, until the guess lays out as the visual order.

    Some lines have no such order (the producer placed the runs by other rules). A guess the search
    gave up on is never used, since its digits may be mixed up: only the stretch that has no order
    is kept as drawn, and the render check does not verify the line.
    """
    if not tokens:
        return []
    guess = _find_order(tokens, rtl)  # guess[i] = visual index of logical token i
    if guess is None:
        guess = _order_by_parts(tokens) if rtl else _grouped_guess(tokens, rtl)
    levels, _ = bidi_layout(one_number("".join(_stand_in(tokens[v]) for v in guess)), rtl)
    out = []
    for i, v in enumerate(guess):
        t = tokens[v]
        out.append(Token(t.text.translate(MIRROR), t.kind, t.seq, t.narrow) if levels[i] % 2 else t)
    return out


# --- lines -------------------------------------------------------------------------------


def space_widths(doc: Document, bank: Bank, fonts: pl.DataFrame) -> dict[int, float]:
    """PDF font -> its space width in em: from the bank font it was identified as, else from the
    embedded program's `space` glyph, else from its drawn blank glyphs, else DEFAULT_SPACE_EM."""
    out: dict[int, float] = {}
    bank_space = dict(zip(bank.fonts["font_id"], bank.fonts["space_advance"], strict=True))
    chosen = dict(zip(fonts["font"], fonts["bank_font"], strict=True))
    for f in doc.fonts.iter_rows(named=True):
        fid = f["font"]
        adv = bank_space.get(chosen.get(fid))
        if adv is None and f["program_sha256"] in doc.programs:
            prog = doc.programs[f["program_sha256"]]
            if "space" in prog.gid_by_name:
                adv = prog.advances[prog.gid_by_name["space"]]
        out[fid] = adv / 1000 if adv else 0.0
    blanks = (
        doc.glyphs.filter((pl.col("tounicode") == " ") & (pl.col("size") > 0))
        .group_by("font")
        .agg((pl.col("displacement") / pl.col("size")).median().alias("em"))
    )
    for fid, em in blanks.iter_rows():
        if not out.get(fid) and em:
            out[fid] = em
    return {k: (v if v else DEFAULT_SPACE_EM) for k, v in out.items()}


def page_lines(doc: Document, bank: Bank, fonts: pl.DataFrame, chars: pl.DataFrame) -> Lines:
    """Lines, words and glyph places for every page in `chars` (the output of `glyph_chars`)."""
    space_em = space_widths(doc, bank, fonts)
    g = chars.filter(pl.col("visible") & pl.col("duplicate_of").is_null()).with_columns(
        angle=pl.struct("matrix").map_elements(
            lambda s: round(math.degrees(math.atan2(s["matrix"][1], s["matrix"][0]))) % 360,
            return_dtype=pl.Int16,
        )
    )
    line_rows: list[dict[str, Any]] = []
    word_rows: list[dict[str, Any]] = []
    seg_rows: list[dict[str, Any]] = []
    places: list[dict[str, Any]] = []
    tokens: dict[tuple[int, int], list[list[Token]]] = {}
    for (page,), pg in sorted(g.partition_by("page", as_dict=True).items()):
        lines = _group_lines(pg)
        lines.sort(key=lambda ln: (-ln["count_angle"], ln["angle"], -ln["baseline"]))
        page_rules = doc.rules.filter(pl.col("page") == page)
        borders: dict[int, list[tuple[float, float, float]]] = {}
        for li, ln in enumerate(lines):
            if ln["angle"] not in borders:
                borders[ln["angle"]] = _borders(page_rules, ln["angle"])
            row, words, segs, logical = _line_text(ln, space_em, borders[ln["angle"]])
            row.update(page=page, line=li)
            tokens[(page, li)] = logical
            line_rows.append(row)
            for sg in segs:
                sg.update(page=page, line=li)
                seg_rows.append(sg)
            for w in words:
                w.update(page=page, line=li)
                word_rows.append(w)
                for s in w["seqs"]:
                    places.append({"page": page, "seq": s, "line": li, "word": w["word"]})
    return Lines(
        lines=pl.DataFrame(line_rows, schema=LINE_SCHEMA, orient="row"),
        words=pl.DataFrame(word_rows, schema=WORD_SCHEMA, orient="row"),
        places=pl.DataFrame(
            places,
            schema={"page": pl.Int32, "seq": pl.Int32, "line": pl.Int32, "word": pl.Int32},
            orient="row",
        ),
        space_em=space_em,
        segments=pl.DataFrame(seg_rows, schema=SEGMENT_SCHEMA, orient="row"),
        tokens=tokens,
    )


def _group_lines(pg: pl.DataFrame) -> list[dict[str, Any]]:
    """The glyphs of one page grouped into lines, in each writing direction's rotated frame."""
    out: list[dict[str, Any]] = []
    for (angle,), grp in grp_by_angle(pg):
        th = math.radians(angle)
        c, s = math.cos(th), math.sin(th)
        rows = grp.to_dicts()
        for r in rows:
            r["_x"] = r["origin_x"] * c + r["origin_y"] * s
            r["_y"] = -r["origin_x"] * s + r["origin_y"] * c
        rows.sort(key=lambda r: -r["_y"])
        marks = [r for r in rows if _is_mark(r["char"] or "")]
        letters = [r for r in rows if not _is_mark(r["char"] or "")]
        placed = _marks_by_letter(marks, letters, angle)
        on_letter = {id(m) for m, _ in placed}
        first = len(out)
        current: list[dict[str, Any]] = []
        for r in rows:
            if id(r) in on_letter:
                continue
            if current and abs(r["_y"] - current[0]["_y"]) > BASELINE_EM * max(r["size"], current[0]["size"]):
                out.append(
                    {
                        "angle": angle,
                        "baseline": current[0]["_y"],
                        "glyphs": current,
                        "count_angle": len(rows),
                    }
                )
                current = []
            current.append(r)
        if current:
            out.append(
                {"angle": angle, "baseline": current[0]["_y"], "glyphs": current, "count_angle": len(rows)}
            )
        line_of = {id(r): ln["glyphs"] for ln in out[first:] for r in ln["glyphs"]}
        for m, letter in placed:
            line_of[id(letter)].append(m)
    return out


def _marks_by_letter(
    marks: list[dict[str, Any]], letters: list[dict[str, Any]], angle: int
) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """Each mark that sits on a letter, with that letter: of those whose width covers the mark's ink
    and whose baseline is within MARK_RISE_EM, the one on the nearest baseline."""
    out = []
    for m in marks:
        cx = _centre(m, angle)
        on = [
            (abs(r["_y"] - m["_y"]), abs(cx - r["_x"] - r["displacement"] / 2), i)
            for i, r in enumerate(letters)
            if abs(r["_y"] - m["_y"]) <= MARK_RISE_EM * r["size"]
            and _covers(r, cx)
            and r["char_status"] != "blank"
        ]
        if on:
            out.append((m, letters[min(on)[2]]))
    return out


def _centre(r: dict[str, Any], angle: int) -> float:
    """The middle of a glyph along the line: of its ink, or of its width where the ink box (which is
    in page space) does not say."""
    if angle == 0 and r["ink_x0"] is not None:
        return (r["ink_x0"] + r["ink_x1"]) / 2
    return r["_x"] + r["displacement"] / 2


def _covers(r: dict[str, Any], x: float) -> bool:
    return r["_x"] - 0.01 <= x <= r["_x"] + r["displacement"] + 0.01


def _borders(rules: pl.DataFrame, angle: int) -> list[tuple[float, float, float]]:
    """The rules that cross the writing direction of `angle` (column borders in its frame), as
    (x, y0, y1) in that frame."""
    th = math.radians(angle)
    c, s = math.cos(th), math.sin(th)
    out = []
    for r in rules.iter_rows(named=True):
        (ax, ay), (bx, by) = [
            (x * c + y * s, -x * s + y * c) for x, y in ((r["x0"], r["y0"]), (r["x1"], r["y1"]))
        ]
        if abs(by - ay) > abs(bx - ax):
            out.append(((ax + bx) / 2, min(ay, by), max(ay, by)))
    return out


def _border_between(
    prev: dict[str, Any], r: dict[str, Any], borders: list[tuple[float, float, float]]
) -> bool:
    """Whether a column border runs between two neighbours of a line: across the line, after the
    first glyph's pen has moved on and before the next one starts."""
    lo, hi = prev["_x"] + prev["displacement"], r["_x"]
    y = (prev["_y"] + r["_y"]) / 2 + BORDER_EM * max(prev["size"], r["size"])
    return any(lo < x < hi and y0 <= y <= y1 for x, y0, y1 in borders)


def grp_by_angle(pg: pl.DataFrame) -> list[tuple[tuple[int], pl.DataFrame]]:
    return sorted(pg.partition_by("angle", as_dict=True).items(), key=lambda kv: -kv[1].height)


def _line_text(
    ln: dict[str, Any], space_em: dict[int, float], borders: list[tuple[float, float, float]] | None = None
) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]], list[list[Token]]]:
    glyphs = sorted(ln["glyphs"], key=lambda r: (r["_x"], r["seq"]))
    letters = [r["char"] or "" for r in glyphs if r["char_status"] != "blank"]
    rtl = sum(_bidi(t) == "R" for t in letters) >= max(1, sum(_bidi(t) == "L" for t in letters))
    segments: list[list[Token]] = [[]]
    seg_glyphs: list[list[dict[str, Any]]] = [[]]
    inked = [r for r in glyphs if r["char_status"] != "blank" and r["char"]]
    marks = [r for r in inked if _is_mark(r["char"])]
    if len(marks) == len(inked):
        marks = []  # marks alone: nothing to sit on
    prev: dict[str, Any] | None = None
    pen = 0.0  # where the previous letter's width ends, or that of a mark with a width after it
    for r in inked:
        if marks and _is_mark(r["char"]):
            if r["displacement"] > 0:
                pen = max(pen, r["_x"] + r["displacement"])
            continue
        if prev is not None:
            space = space_em.get(prev["font"], DEFAULT_SPACE_EM) * prev["size"]
            gap = r["_x"] - pen
            if borders and _border_between(prev, r, borders):
                segments.append([])  # a table's column border runs between them
                seg_glyphs.append([])
            elif _joins(first=r, second=prev):
                pass  # joined letters are one word, however far justification spreads them
            elif gap > SEGMENT_SPACES * space:
                segments.append([])
                seg_glyphs.append([])
            elif gap >= SPACE_SHARE * space:
                segments[-1].append(Token(" ", "space"))
            elif _half_space(first=r, second=prev):
                segments[-1].append(Token(ZWNJ, "zwnj", narrow=gap >= NARROW_SHARE * space))
        segments[-1].append(Token(r["char"], "glyph", r["seq"]))
        seg_glyphs[-1].append(r)
        prev, pen = r, r["_x"] + r["displacement"]
    _place_marks(marks, segments, seg_glyphs, ln["angle"])
    kept = [(t, g) for t, g in zip(segments, seg_glyphs, strict=True) if t]
    logical = [visual_to_logical(t, rtl) for t, _ in kept]
    members = [g for _, g in kept]
    if rtl:
        logical, members = logical[::-1], members[::-1]
    words: list[dict[str, Any]] = []
    for si, seg in enumerate(logical):
        current: list[Token] = []
        for t in [*seg, Token(" ", "space")]:
            if t.kind == "space":
                if current:
                    words.append(_word(current, si, len(words), "space"))
                    current = []
            else:
                current.append(t)
        if words and words[-1]["segment"] == si:
            words[-1]["after"] = "segment" if si < len(logical) - 1 else "end"
    text = "\t".join("".join(t.text for t in seg) for seg in logical)
    xs = [v for r in glyphs for v in (r["ink_x0"], r["ink_x1"]) if v is not None] or [
        r["origin_x"] for r in glyphs
    ]
    ys = [v for r in glyphs for v in (r["ink_y0"], r["ink_y1"]) if v is not None] or [
        r["origin_y"] for r in glyphs
    ]
    row = {
        "direction": "rtl" if rtl else "ltr",
        "angle": ln["angle"],
        "baseline": ln["baseline"],
        "x0": min(xs),
        "y0": min(ys),
        "x1": max(xs),
        "y1": max(ys),
        "segments": len(logical),
        "text": text,
        "glyphs": len(glyphs),
        "unsure": sum(r["char_status"] in ("proposed", "unverified") for r in glyphs),
    }
    segs = [
        _segment_row(si, "".join(t.text for t in seg), mem, row["direction"], ln)
        for si, (seg, mem) in enumerate(zip(logical, members, strict=True))
    ]
    return row, words, segs, logical


def _is_mark(text: str) -> bool:
    return bool(text) and all(unicodedata.category(c) in ("Mn", "Me") for c in text)


def _place_marks(
    marks: list[dict[str, Any]],
    segments: list[list[Token]],
    seg_glyphs: list[list[dict[str, Any]]],
    angle: int,
) -> None:
    """Put every combining mark into the segment and next to the letter it sits on: the letter whose
    width covers the mark's ink, else the nearest one. It goes just left of a right-to-left letter and
    just right of another, so that in logical order the mark follows its letter whatever x its
    origin has."""
    letters = [(r, si) for si, seg in enumerate(seg_glyphs) for r in seg]
    for m in marks:
        cx = _centre(m, angle)
        letter, si = min(
            letters, key=lambda b: (not _covers(b[0], cx), abs(cx - b[0]["_x"] - b[0]["displacement"] / 2))
        )
        i = next(i for i, t in enumerate(segments[si]) if t.seq == letter["seq"])
        at = i if _bidi(letter["char"]) == "R" else i + 1
        segments[si].insert(at, Token(m["char"], "glyph", m["seq"]))
        seg_glyphs[si].append(m)


def _box(glyphs: list[dict[str, Any]]) -> tuple[float, float, float, float]:
    xs = [v for r in glyphs for v in (r["ink_x0"], r["ink_x1"]) if v is not None] or [
        r["origin_x"] for r in glyphs
    ]
    ys = [v for r in glyphs for v in (r["ink_y0"], r["ink_y1"]) if v is not None] or [
        r["origin_y"] for r in glyphs
    ]
    return min(xs), min(ys), max(xs), max(ys)


def _segment_row(
    index: int, text: str, glyphs: list[dict[str, Any]], direction: str, ln: dict[str, Any]
) -> dict[str, Any]:
    x0, y0, x1, y1 = _box(glyphs)
    sizes = sorted(r["size"] for r in glyphs)
    return {
        "segment": index,
        "text": text,
        "direction": direction,
        "angle": ln["angle"],
        "baseline": ln["baseline"],
        "fx0": min(r["_x"] for r in glyphs),
        "fx1": max(r["_x"] + r["displacement"] for r in glyphs),
        "size": sizes[len(sizes) // 2],
        "x0": x0,
        "y0": y0,
        "x1": x1,
        "y1": y1,
    }


# statuses of a character that no font confirms: its letter form is only what the PDF says
_PDF_WORD = ("glyph-name", "tounicode")


def _joins(first: dict[str, Any], second: dict[str, Any]) -> bool:
    """Whether `first` (read first) is drawn joined to `second`: an Arabic letter in its initial or
    medial form before another Arabic glyph, or a tatweel before a letter in its final or medial
    form (a tatweel after a number is a dash, and the letter after it starts a word). Where the form
    of `first` is only the PDF's word (`_PDF_WORD`), `second` must be named medial or final too."""
    if _bidi(second["char"] or "") != "R":
        return False
    if first["form"] in ("initial", "medial"):
        return first["char_status"] not in _PDF_WORD or second["form"] in ("medial", "final")
    return first["char"] == "ـ" and second["form"] in ("final", "medial")


def _half_space(first: dict[str, Any], second: dict[str, Any]) -> bool:
    """Whether a ZWNJ stands between `first` (read first) and `second`: `first` is a dual-joining
    letter drawn in a final or isolated form, and `second` is a letter. Where the form of `first` is
    only the PDF's word (`_PDF_WORD`), a `second` named medial or final contradicts it: no ZWNJ."""
    if first["char_status"] in _PDF_WORD and second["form"] in ("medial", "final"):
        return False
    return (
        first["form"] in ("final", "isolated")
        and _dual_joining(first["char"] or "")
        and _is_letter(second["char"] or "")
        and _bidi(second["char"] or "") == "R"
    )


def _word(tokens: list[Token], segment: int, index: int, after: str) -> dict[str, Any]:
    return {
        "segment": segment,
        "word": index,
        "text": "".join(t.text for t in tokens),
        "after": after,
        "zwnj": sum(t.kind == "zwnj" for t in tokens),
        "narrow": sum(t.kind == "zwnj" and t.narrow for t in tokens),
        "seqs": [t.seq for t in tokens if t.seq is not None],
    }
