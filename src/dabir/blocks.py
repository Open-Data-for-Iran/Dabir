"""Level 3: text blocks (docs/design/as-seen.md §8.3, phase 5).

A block is a run of line segments read together: a paragraph, a heading, a table cell whose text
wraps. The unit is the segment, not the line, because one line of a table holds several cells and
a wrapped cell continues in the next line's segment below it.

`page_blocks(lines)` groups the segments of each page (from `page_lines`) and orders the blocks:

- **Grouping.** Segments are taken top to bottom. A segment continues the block of the nearest
  segment above it (the closest one whose span overlaps it) when: the baselines are at most
  `LEADING_EM` apart; the spans overlap by at least `OVERLAP_SHARE` of the narrower one; their start
  edges (the right edge for right-to-left text) or their centres line up within `ALIGN_EM`; their
  sizes differ by at most `SIZE_RATIO`; and direction and angle are the same. A segment below two
  cells of a row continues only the one above it, so table columns stay apart. A horizontal rule
  drawn between the two baselines across at least `RULE_SHARE` of the segment's width (a table's row
  border) ends the block: rows of a table are separate blocks, a cell's wrapped lines are not.
- **Order.** Blocks whose vertical extents overlap form a band (a table row, columns side by side);
  bands are read top to bottom, blocks within a band right to left on a right-to-left page and left
  to right otherwise.

The page's as-seen text is its blocks in that order, separated by a blank line, with the block's
lines on separate lines; `joined` gives a block's lines joined by a space, for search.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import polars as pl

from .text import Lines

LEADING_EM = 1.8  # baselines of consecutive lines of a block are at most this far apart, in em
OVERLAP_SHARE = 0.5  # spans overlap by at least this share of the narrower one
ALIGN_EM = 1.5  # start edges or centres line up within this
SIZE_RATIO = 1.15  # sizes differ by at most this factor
RULE_SHARE = 0.5  # a horizontal rule across this share of a segment's width separates it from above

BLOCK_SCHEMA = {
    "page": pl.Int32,
    "block": pl.Int32,  # reading order on the page
    "direction": pl.String,
    "angle": pl.Int16,
    "x0": pl.Float64,
    "y0": pl.Float64,
    "x1": pl.Float64,
    "y1": pl.Float64,
    "lines": pl.Int32,  # lines (segments) in the block
    "text": pl.String,  # its lines, separated by newlines
    "joined": pl.String,  # its lines joined by a space
    "members": pl.List(pl.Struct({"line": pl.Int32, "segment": pl.Int32})),  # its segments, in order
}


@dataclass
class Blocks:
    """The blocks of a document (paragraphs, headings, table cells) and each segment's block."""

    blocks: pl.DataFrame  # one row per block, in reading order (BLOCK_SCHEMA)
    segments: pl.DataFrame  # the segments with their `block`

    def page_text(self, page: int) -> str:
        """A page's blocks in reading order, page from 0, separated by a blank line."""
        p = self.blocks.filter(pl.col("page") == page).sort("block")
        return "\n\n".join(p["text"].to_list())


def _overlap(a: dict[str, Any], b: dict[str, Any]) -> float:
    return min(a["fx1"], b["fx1"]) - max(a["fx0"], b["fx0"])


def _continues(above: dict[str, Any], s: dict[str, Any]) -> bool:
    size = max(above["size"], s["size"])
    if above["direction"] != s["direction"] or above["angle"] != s["angle"]:
        return False
    if not 0 < above["baseline"] - s["baseline"] <= LEADING_EM * size:
        return False
    if max(above["size"], s["size"]) > SIZE_RATIO * min(above["size"], s["size"]):
        return False
    narrower = min(above["fx1"] - above["fx0"], s["fx1"] - s["fx0"])
    if narrower <= 0 or _overlap(above, s) < OVERLAP_SHARE * narrower:
        return False
    edge = "fx1" if s["direction"] == "rtl" else "fx0"
    centre = abs((above["fx0"] + above["fx1"]) / 2 - (s["fx0"] + s["fx1"]) / 2)
    return abs(above[edge] - s[edge]) <= ALIGN_EM * size or centre <= ALIGN_EM * size


def _ruled_off(above: dict[str, Any], s: dict[str, Any], rules: list[tuple[float, float, float]]) -> bool:
    """Whether a horizontal rule (y, x0, x1 in the frame) runs between the two baselines, across
    at least RULE_SHARE of `s`."""
    width = s["fx1"] - s["fx0"]
    return any(
        s["baseline"] < y < above["baseline"] and min(x1, s["fx1"]) - max(x0, s["fx0"]) >= RULE_SHARE * width
        for y, x0, x1 in rules
    )


def _spans_cells(above: dict[str, Any], s: dict[str, Any], segs: list[dict[str, Any]]) -> bool:
    """Whether one of the two spans several cells of the other's line: a heading over table
    columns, or a row of cells under a wide line. Then they are not one paragraph."""
    under = sum(1 for t in segs if t["line"] == s["line"] and _overlap(above, t) > 0)
    over = sum(1 for t in segs if t["line"] == above["line"] and _overlap(t, s) > 0)
    return under > 1 or over > 1


def _group(
    segs: list[dict[str, Any]], rules: list[tuple[float, float, float]] | None = None
) -> list[list[dict[str, Any]]]:
    """Segments of one page and angle (top to bottom) -> blocks. `rules` are the page's horizontal
    rules in the same frame, as (y, x0, x1)."""
    rules = rules or []
    segs = sorted(segs, key=lambda s: (-s["baseline"], s["fx0"]))
    block_of: dict[int, int] = {}  # index in segs -> block index
    last: dict[int, int] = {}  # block -> index of its last segment
    blocks: list[list[dict[str, Any]]] = []
    for i, s in enumerate(segs):
        above = [
            j
            for j in range(i)
            if segs[j]["line"] != s["line"]
            and segs[j]["baseline"] > s["baseline"]
            and _overlap(segs[j], s) > 0
            and segs[j]["baseline"] - s["baseline"] <= LEADING_EM * max(segs[j]["size"], s["size"])
        ]
        nearest = max(above, key=lambda j: segs[j]["baseline"], default=None)
        b = block_of.get(nearest) if nearest is not None else None
        if (
            b is not None
            and last[b] == nearest
            and _continues(segs[nearest], s)
            and not _ruled_off(segs[nearest], s, rules)
            and not _spans_cells(segs[nearest], s, segs)
        ):
            blocks[b].append(s)
        else:
            b = len(blocks)
            blocks.append([s])
        block_of[i] = b
        last[b] = i
    return blocks


def _order(blocks: list[list[dict[str, Any]]], rtl: bool) -> list[list[dict[str, Any]]]:
    """Blocks in reading order: bands top to bottom, then across each band."""

    def extent(b: list[dict[str, Any]]) -> tuple[float, float]:
        return min(s["baseline"] for s in b), max(s["baseline"] + s["size"] for s in b)

    items = sorted(blocks, key=lambda b: -extent(b)[1])
    bands: list[list[list[dict[str, Any]]]] = []
    band_low = None
    for b in items:
        lo, hi = extent(b)
        if bands and band_low is not None and hi > band_low:
            bands[-1].append(b)
            band_low = min(band_low, lo)
        else:
            bands.append([b])
            band_low = lo
    out = []
    for band in bands:
        if rtl:
            band.sort(key=lambda b: -max(s["fx1"] for s in b))
        else:
            band.sort(key=lambda b: min(s["fx0"] for s in b))
        out += band
    return out


def _frame_rules(rules: pl.DataFrame, page: int, angle: int) -> list[tuple[float, float, float]]:
    """The page's rules that run along the writing direction of `angle`, as (y, x0, x1) in its frame."""
    th = math.radians(angle)
    c, s_ = math.cos(th), math.sin(th)
    out = []
    for r in rules.filter(pl.col("page") == page).iter_rows(named=True):
        pts = [(x * c + y * s_, -x * s_ + y * c) for x, y in ((r["x0"], r["y0"]), (r["x1"], r["y1"]))]
        (ax, ay), (bx, by) = pts
        if abs(bx - ax) > abs(by - ay):  # along the writing direction: a row border in this frame
            out.append(((ay + by) / 2, min(ax, bx), max(ax, bx)))
    return out


def page_blocks(lines: Lines, rules: pl.DataFrame | None = None) -> Blocks:
    """The blocks of every page in `lines`, in reading order. `rules` (the document's drawn rules,
    `Document.rules`) let table rows be told from wrapped lines."""
    rows: list[dict[str, Any]] = []
    seg_block: list[dict[str, Any]] = []
    segments = lines.segments
    for (page,), pg in sorted(segments.partition_by("page", as_dict=True).items()):
        segs = pg.to_dicts()
        rtl = sum(s["direction"] == "rtl" for s in segs) * 2 >= len(segs)
        by_angle: dict[int, list[dict[str, Any]]] = {}
        for s in segs:
            by_angle.setdefault(s["angle"], []).append(s)
        ordered: list[list[dict[str, Any]]] = []
        for angle in sorted(by_angle, key=lambda a: -len(by_angle[a])):
            frame = _frame_rules(rules, page, angle) if rules is not None else []
            ordered += _order(_group(by_angle[angle], frame), rtl)
        for bi, b in enumerate(ordered):
            texts = [s["text"] for s in b]
            rows.append(
                {
                    "page": page,
                    "block": bi,
                    "direction": b[0]["direction"],
                    "angle": b[0]["angle"],
                    "x0": min(s["x0"] for s in b),
                    "y0": min(s["y0"] for s in b),
                    "x1": max(s["x1"] for s in b),
                    "y1": max(s["y1"] for s in b),
                    "lines": len(b),
                    "text": "\n".join(texts),
                    "joined": " ".join(texts),
                    "members": [{"line": s["line"], "segment": s["segment"]} for s in b],
                }
            )
            seg_block += [{"page": page, "line": s["line"], "segment": s["segment"], "block": bi} for s in b]
    blocks = pl.DataFrame(rows, schema=BLOCK_SCHEMA, orient="row")
    sb = pl.DataFrame(
        seg_block,
        schema={"page": pl.Int32, "line": pl.Int32, "segment": pl.Int32, "block": pl.Int32},
        orient="row",
    )
    return Blocks(blocks=blocks, segments=segments.join(sb, on=["page", "line", "segment"], how="left"))
