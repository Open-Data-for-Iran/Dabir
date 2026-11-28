"""Table cells from drawn rules (cells.py), on rules and segments made by hand."""

from __future__ import annotations

import polars as pl

from dabir.cells import CELL_SCHEMA, page_cells
from dabir.pdf import RULE_SCHEMA


def rules(*specs: tuple[str, float, float, float]) -> pl.DataFrame:
    """Rules on page 0: ("h", y, x0, x1) or ("v", x, y0, y1), half a point thick."""
    rows = []
    for o, at, a, b in specs:
        if o == "h":
            rows.append({"page": 0, "orientation": "h", "x0": a, "y0": at - 0.25, "x1": b, "y1": at + 0.25})
        else:
            rows.append({"page": 0, "orientation": "v", "x0": at - 0.25, "y0": a, "x1": at + 0.25, "y1": b})
    return pl.DataFrame(rows, schema=RULE_SCHEMA, orient="row")


def segments(*specs: tuple[int, str, float, float, float, float], direction: str = "rtl") -> pl.DataFrame:
    """Segments on page 0: (line, text, x0, y0, x1, y1)."""
    return pl.DataFrame(
        [
            {
                "page": 0,
                "line": ln,
                "segment": 0,
                "text": t,
                "direction": direction,
                "x0": x0,
                "y0": y0,
                "x1": x1,
                "y1": y1,
            }
            for ln, t, x0, y0, x1, y1 in specs
        ],
        schema={
            "page": pl.Int32,
            "line": pl.Int32,
            "segment": pl.Int32,
            "text": pl.String,
            "direction": pl.String,
            "x0": pl.Float64,
            "y0": pl.Float64,
            "x1": pl.Float64,
            "y1": pl.Float64,
        },
        orient="row",
    )


# a 2 x 2 table: x 0..100..200, y 0..50..100
GRID = [
    ("h", 0, 0, 200),
    ("h", 50, 0, 200),
    ("h", 100, 0, 200),
    ("v", 0, 0, 100),
    ("v", 100, 0, 100),
    ("v", 200, 0, 100),
]


def test_a_ruled_grid_gives_one_cell_per_square():
    c = page_cells(rules(*GRID)).cells
    assert c.schema == pl.Schema(CELL_SCHEMA)
    assert c.height == 4
    assert set(c["table"]) == {0}
    assert c["open"].to_list() == [[]] * 4
    assert c.sort("row", "col").select("row", "col", "x0", "y1").rows() == [
        (0, 0, 0.0, 100.0),
        (0, 1, 100.0, 100.0),
        (1, 0, 0.0, 50.0),
        (1, 1, 100.0, 50.0),
    ]


def test_columns_follow_the_reading_direction_and_text_goes_to_its_cell():
    segs = segments((0, "یک", 150, 70, 190, 80), (0, "دو", 10, 70, 90, 80), (1, "سه", 150, 20, 190, 30))
    got = page_cells(rules(*GRID), segs)
    c = got.cells.sort("cell")
    # right to left: column 0 is the right-hand one, and the cells are numbered in reading order
    assert c.select("row", "col", "x0", "text").rows() == [
        (0, 0, 100.0, "یک"),
        (0, 1, 0.0, "دو"),
        (1, 0, 100.0, "سه"),
        (1, 1, 0.0, ""),
    ]
    assert c["segments"].to_list() == [1, 1, 1, 0]
    assert got.segments.sort("line", "segment")["cell"].to_list() == [0, 1, 2]
    ltr = page_cells(rules(*GRID), segs.with_columns(pl.lit("ltr").alias("direction"))).cells.sort("cell")
    assert ltr["x0"].to_list() == [0.0, 100.0, 0.0, 100.0]


def test_a_cell_drawn_across_two_columns_stays_whole():
    # no vertical rule between the two columns of the top row
    c = page_cells(rules(*GRID[:4], ("v", 100, 0, 50), GRID[5])).cells.sort("row", "col")
    assert c.height == 3
    top = c.row(0, named=True)
    assert (top["row"], top["cols"], top["rows"], top["x0"], top["x1"]) == (0, 2, 1, 0.0, 200.0)


def test_a_table_without_outer_borders_has_open_sides():
    # three row borders and one column border: no left or right edge drawn
    c = page_cells(rules(("h", 0, 0, 200), ("h", 50, 0, 200), ("h", 100, 0, 200), ("v", 100, 0, 100))).cells
    assert c.height == 4
    assert sorted(map(tuple, c["open"].to_list())) == [("left",), ("left",), ("right",), ("right",)]


def test_rules_that_make_no_table_give_no_cells():
    underline = rules(("h", 40, 10, 120))
    cross = rules(("h", 40, 10, 120), ("v", 60, 0, 80))  # two rules meet, but enclose nothing
    apart = rules(("h", 0, 0, 100), ("h", 50, 0, 100), ("v", 300, 0, 50))  # the vertical one meets neither
    for r in (underline, cross, apart):
        assert page_cells(r).cells.height == 0


def test_the_sliver_of_a_double_border_is_not_a_cell():
    double = [*GRID, ("h", 97, 0, 200)]  # a second rule 3 points under the top one
    c = page_cells(rules(*double)).cells
    assert c.height == 4
    assert c["y1"].max() <= 97.5


def test_tables_are_numbered_top_to_bottom():
    lower = [
        (o, at - 300 if o == "h" else at, a - 300 if o == "v" else a, b - 300 if o == "v" else b)
        for o, at, a, b in GRID
    ]
    c = page_cells(rules(*lower, *GRID)).cells
    assert c.group_by("table").agg(pl.col("y1").max()).sort("table")["y1"].to_list() == [100.0, -200.0]


def test_no_rules_no_cells():
    got = page_cells(pl.DataFrame(schema=RULE_SCHEMA), segments((0, "x", 0, 0, 10, 10)))
    assert got.cells.height == 0 and got.segments.height == 0


def test_squares_that_make_no_rectangle_stay_apart():
    # no rule between the top two squares, nor between the top-right and bottom-right ones: the
    # three make an L, whose box would cover the bottom-left cell
    c = page_cells(
        rules(
            ("h", 0, 0, 200),
            ("h", 50, 0, 100),
            ("h", 100, 0, 200),
            ("v", 0, 0, 100),
            ("v", 100, 0, 50),
            ("v", 200, 0, 100),
        )
    ).cells
    assert c.height == 4
    assert set(c["rows"]) == {1} and set(c["cols"]) == {1}
    top_right = c.filter((c["row"] == 0) & (c["x0"] == 100.0)).row(0, named=True)
    assert sorted(top_right["open"]) == ["bottom", "left"]
