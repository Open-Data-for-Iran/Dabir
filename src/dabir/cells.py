"""Table cells: the rectangles a page's drawn rules enclose, and the text inside each.

Not table extraction: no header rows, no column names, no tables found from text alignment alone.
Cells are geometry, taken from the rules (`Document.rules`) and nothing else, so a cell is either
right or visibly wrong in the viewer.

`page_cells(rules, segments)` works page by page:

- **Tables.** Horizontal and vertical rules that meet (within `CELL_SNAP` points) are joined into
  groups; a group of at least three rules, both horizontal and vertical, is a table. An underline
  or a lone separator is not.
- **Grid.** The table's rule positions (within `CELL_SNAP` of each other they are one) cut its box
  into a grid. The box's own edges are grid lines too, so a table drawn without its outer left or
  right border still has cells there.
- **Cells.** Two neighbouring grid squares are one cell when no rule covers at least `COVER_SHARE`
  of the side between them: cells drawn across several rows or columns stay whole (`rows`,
  `cols`). Squares joined into a shape that is not a rectangle (rules drawn only in part) stay
  separate cells instead, so no cell's box covers another's. A cell's side that no rule covers is
  listed in `open`. Cells open on three or four sides
  are not cells (the space around an irregular table), and slivers thinner than `CELL_MIN` points
  (between the two lines of a double border) are left out.
- **Text.** Each line segment (from `page_lines`) goes to the cell that holds its centre, the
  smallest one if several do.

Rows are counted from the top of the table and columns in the page's reading direction, from the
right on a right-to-left page; `cell` numbers the cells of a page in that order, table by table,
top to bottom.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import polars as pl

CELL_SNAP = 2.0  # rules this close (points) meet, and grid lines this close are one
COVER_SHARE = 0.5  # a rule closes a cell's side when it covers at least this share of it
CELL_MIN = 4.0  # cells narrower or lower than this (points) are slivers, left out

CELL_SCHEMA = {
    "page": pl.Int32,
    "cell": pl.Int32,  # on the page: table by table, rows top to bottom, columns in reading order
    "table": pl.Int32,  # on the page, top to bottom
    "row": pl.Int32,  # of the table's grid, from the top
    "col": pl.Int32,  # of the table's grid, in the page's reading direction
    "rows": pl.Int32,  # grid rows the cell spans
    "cols": pl.Int32,  # grid columns the cell spans
    "x0": pl.Float64,  # box in page space, on the rules' centre lines: left
    "y0": pl.Float64,  # bottom
    "x1": pl.Float64,  # right
    "y1": pl.Float64,  # top
    "open": pl.List(pl.String),  # sides no rule covers: top, bottom, left, right
    "segments": pl.Int32,  # line segments inside
    "text": pl.String,  # their text, a segment per line, in reading order
}
SEGMENT_CELL_SCHEMA = {"page": pl.Int32, "line": pl.Int32, "segment": pl.Int32, "cell": pl.Int32}

H = tuple[float, float, float]  # a horizontal rule: y, x0, x1 (its centre line)
V = tuple[float, float, float]  # a vertical rule: x, y0, y1


@dataclass
class Cells:
    """The table cells of a document, and the cell of each line segment."""

    cells: pl.DataFrame  # one row per cell (CELL_SCHEMA)
    segments: pl.DataFrame  # page, line, segment, cell: segments inside a cell only


def _snap(values: list[float]) -> list[float]:
    """Positions within CELL_SNAP of the previous one are one line: their mean."""
    groups: list[list[float]] = []
    for v in sorted(values):
        if groups and v - groups[-1][-1] <= CELL_SNAP:
            groups[-1].append(v)
        else:
            groups.append([v])
    return [sum(g) / len(g) for g in groups]


def _covered(rules: list[tuple[float, float, float]], at: float, lo: float, hi: float) -> bool:
    """Whether rules on the line `at` (within CELL_SNAP) cover COVER_SHARE of `lo`..`hi`."""
    spans = sorted((max(a, lo), min(b, hi)) for pos, a, b in rules if abs(pos - at) <= CELL_SNAP)
    total, end = 0.0, lo
    for a, b in spans:
        a = max(a, end)
        if b > a:
            total, end = total + b - a, b
    return total >= COVER_SHARE * (hi - lo)


def _tables(hs: list[H], vs: list[V]) -> list[tuple[list[H], list[V]]]:
    """Rules that meet, grouped; groups of three or more rules of both orientations."""
    parent = list(range(len(hs) + len(vs)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i, (y, a, b) in enumerate(hs):
        for j, (x, c, d) in enumerate(vs):
            if a - CELL_SNAP <= x <= b + CELL_SNAP and c - CELL_SNAP <= y <= d + CELL_SNAP:
                parent[find(i)] = find(len(hs) + j)
    groups: dict[int, tuple[list[H], list[V]]] = {}
    for i, h in enumerate(hs):
        groups.setdefault(find(i), ([], []))[0].append(h)
    for j, v in enumerate(vs):
        groups.setdefault(find(len(hs) + j), ([], []))[1].append(v)
    return [(h, v) for h, v in groups.values() if h and v and len(h) + len(v) >= 3]


def _table_cells(hs: list[H], vs: list[V]) -> list[dict[str, Any]]:
    """The cells of one table, with row and column counted from the top left of its grid."""
    xs = _snap([x for x, _, _ in vs] + [min(a for _, a, _ in hs), max(b for _, _, b in hs)])
    ys = _snap([y for y, _, _ in hs] + [min(c for _, c, _ in vs), max(d for _, _, d in vs)])
    ys.reverse()  # top first
    rows, cols = len(ys) - 1, len(xs) - 1
    if rows < 1 or cols < 1:
        return []
    parent = list(range(rows * cols))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i in range(rows):
        for j in range(cols):
            if j + 1 < cols and not _covered(vs, xs[j + 1], ys[i + 1], ys[i]):
                parent[find(i * cols + j)] = find(i * cols + j + 1)
            if i + 1 < rows and not _covered(hs, ys[i + 1], xs[j], xs[j + 1]):
                parent[find(i * cols + j)] = find((i + 1) * cols + j)
    squares: dict[int, list[tuple[int, int]]] = {}
    for i in range(rows):
        for j in range(cols):
            squares.setdefault(find(i * cols + j), []).append((i, j))
    boxes = []
    for sq in squares.values():
        r0, r1 = min(i for i, _ in sq), max(i for i, _ in sq)
        c0, c1 = min(j for _, j in sq), max(j for _, j in sq)
        if len(sq) == (r1 - r0 + 1) * (c1 - c0 + 1):
            boxes.append((r0, r1, c0, c1))
        else:  # not a rectangle (rules drawn only in part): its box would overlap other cells
            boxes += [(i, i, j, j) for i, j in sq]
    out = []
    for r0, r1, c0, c1 in boxes:
        x0, x1, y0, y1 = xs[c0], xs[c1 + 1], ys[r1 + 1], ys[r0]
        if x1 - x0 < CELL_MIN or y1 - y0 < CELL_MIN:
            continue
        sides = {
            "top": _covered(hs, y1, x0, x1),
            "bottom": _covered(hs, y0, x0, x1),
            "left": _covered(vs, x0, y0, y1),
            "right": _covered(vs, x1, y0, y1),
        }
        open_ = [s for s, closed in sides.items() if not closed]
        if len(open_) >= 3:
            continue
        out.append(
            {
                "row": r0,
                "c0": c0,
                "c1": c1,
                "grid_cols": cols,
                "rows": r1 - r0 + 1,
                "cols": c1 - c0 + 1,
                "x0": x0,
                "y0": y0,
                "x1": x1,
                "y1": y1,
                "open": open_,
            }
        )
    return out


def page_cells(rules: pl.DataFrame, segments: pl.DataFrame | None = None) -> Cells:
    """The table cells of every page with rules, and the cell of each segment in `segments` (the
    segments of `page_lines` or `page_blocks`; without them the cells have no text, and columns
    are counted from the left)."""
    rows: list[dict[str, Any]] = []
    seg_cell: list[dict[str, Any]] = []
    by_page = segments.partition_by("page", as_dict=True) if segments is not None else {}
    for (page,), pr in sorted(rules.partition_by("page", as_dict=True).items()):
        hs = [
            ((r["y0"] + r["y1"]) / 2, r["x0"], r["x1"])
            for r in pr.iter_rows(named=True)
            if r["orientation"] == "h"
        ]
        vs = [
            ((r["x0"] + r["x1"]) / 2, r["y0"], r["y1"])
            for r in pr.iter_rows(named=True)
            if r["orientation"] == "v"
        ]
        segs = by_page[(page,)].sort("line", "segment").to_dicts() if (page,) in by_page else []
        rtl = bool(segs) and sum(s["direction"] == "rtl" for s in segs) * 2 >= len(segs)
        tables = sorted(_tables(hs, vs), key=lambda t: -max(y for y, _, _ in t[0]))
        cells = []
        for th, tv in tables:
            found = _table_cells(th, tv)
            for c in found:
                c["table"] = len({x["table"] for x in cells})  # tables with cells, top to bottom
                c["col"] = c["grid_cols"] - 1 - c["c1"] if rtl else c["c0"]
            cells += found
        cells.sort(key=lambda c: (c["table"], c["row"], c["col"]))
        inside: dict[int, list[dict[str, Any]]] = {}
        for s in segs:
            cx, cy = (s["x0"] + s["x1"]) / 2, (s["y0"] + s["y1"]) / 2
            holding = [
                k
                for k, c in enumerate(cells)
                if c["x0"] - CELL_SNAP <= cx <= c["x1"] + CELL_SNAP
                and c["y0"] - CELL_SNAP <= cy <= c["y1"] + CELL_SNAP
            ]
            if holding:
                k = min(
                    holding,
                    key=lambda k: (cells[k]["x1"] - cells[k]["x0"]) * (cells[k]["y1"] - cells[k]["y0"]),
                )
                inside.setdefault(k, []).append(s)
                seg_cell.append({"page": page, "line": s["line"], "segment": s["segment"], "cell": k})
        for k, c in enumerate(cells):
            texts = [s["text"] for s in inside.get(k, [])]
            rows.append(
                {
                    "page": page,
                    "cell": k,
                    "table": c["table"],
                    "row": c["row"],
                    "col": c["col"],
                    "rows": c["rows"],
                    "cols": c["cols"],
                    "x0": c["x0"],
                    "y0": c["y0"],
                    "x1": c["x1"],
                    "y1": c["y1"],
                    "open": c["open"],
                    "segments": len(texts),
                    "text": "\n".join(texts),
                }
            )
    return Cells(
        cells=pl.DataFrame(rows, schema=CELL_SCHEMA, orient="row"),
        segments=pl.DataFrame(seg_cell, schema=SEGMENT_CELL_SCHEMA, orient="row"),
    )
