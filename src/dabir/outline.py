"""Glyph outline keys: one short hash per glyph shape, the same however the outline was stored.

The key is computed from the outline after normalising what converters and subsetters change
without changing the shape (docs/design/as-seen.md §5.1):

- composite glyphs are decomposed into their components' outlines;
- coordinates are scaled to 1000 units per em and rounded;
- zero-length lines are dropped;
- each contour starts at its lowest, then leftmost on-curve point;
- if the largest contour runs counter-clockwise, every contour is reversed, which keeps the
  relative direction of holes and fills;
- contours are sorted.

Two glyphs with the same key draw the same shape. TrueType (quadratic) and CFF (cubic) versions of
one design get different keys; matching those is the tolerant key's job (phase 7).
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from typing import Any

from fontTools.pens.basePen import decomposeQuadraticSegment
from fontTools.pens.recordingPen import DecomposingRecordingPen

UNITS = 1000  # outlines are scaled to this many units per em before hashing

# A contour is a cyclic sequence of nodes (x, y, kind): kind "on" for on-curve points, "q" for a
# quadratic control point, "c" for a cubic control point. The sequence always starts on-curve.
Node = tuple[int, int, str]
Contour = tuple[Node, ...]


def _contours(value: list[tuple[str, tuple[Any, ...]]], scale: float) -> list[list[Node]]:
    """Recorded pen operations -> contours as node lists (scaled and rounded)."""

    def pt(p: tuple[float, float]) -> tuple[int, int]:
        return round(p[0] * scale), round(p[1] * scale)

    out: list[list[Node]] = []
    cur: list[Node] | None = None
    for op, args in value:
        if op == "moveTo":
            cur = [(*pt(args[0]), "on")]
            out.append(cur)
        elif op == "lineTo" and cur is not None:
            cur.append((*pt(args[0]), "on"))
        elif op == "qCurveTo":
            pts = list(args)
            if pts[-1] is None:  # a closed contour made only of off-curve points
                pts = pts[:-1]
                first = ((pts[-1][0] + pts[0][0]) / 2, (pts[-1][1] + pts[0][1]) / 2)
                cur = [(*pt(first), "on")]
                out.append(cur)
                pts = [*pts, first]
            if cur is None:
                continue
            for off, on in decomposeQuadraticSegment(pts):
                cur.append((*pt(off), "q"))
                cur.append((*pt(on), "on"))
        elif op == "curveTo" and cur is not None:
            c1, c2, end = args
            cur += [(*pt(c1), "c"), (*pt(c2), "c"), (*pt(end), "on")]
        elif op in ("closePath", "endPath"):
            cur = None
    return out


def _clean(nodes: list[Node]) -> list[Node]:
    """Drop the closing point that repeats the start, and zero-length lines."""
    if len(nodes) > 1 and nodes[-1] == nodes[0]:
        nodes = nodes[:-1]
    out: list[Node] = []
    for n in nodes:
        if out and n[2] == "on" and out[-1] == n:
            continue
        out.append(n)
    if len(out) > 1 and out[-1] == out[0]:
        out = out[:-1]
    return out


def _area(nodes: list[Node]) -> float:
    """Twice the signed area of the polygon through all nodes (positive = counter-clockwise)."""
    s = 0.0
    for i, (x0, y0, _) in enumerate(nodes):
        x1, y1, _ = nodes[(i + 1) % len(nodes)]
        s += x0 * y1 - x1 * y0
    return s


def _rotate(nodes: list[Node]) -> Contour:
    """Start at the lowest, then leftmost on-curve point (ties: the smallest rotation)."""
    ons = [i for i, n in enumerate(nodes) if n[2] == "on"]
    if not ons:
        return tuple(nodes)
    low = min((nodes[i][1], nodes[i][0]) for i in ons)
    starts = [i for i in ons if (nodes[i][1], nodes[i][0]) == low]
    return min(tuple(nodes[i:] + nodes[:i]) for i in starts)


def canonical_contours(glyphset: Mapping[str, Any], name: str, upem: int) -> tuple[Contour, ...]:
    """The glyph's outline in canonical form (empty for blank glyphs)."""
    pen = DecomposingRecordingPen(glyphset)
    glyphset[name].draw(pen)
    contours = [c for c in (_clean(c) for c in _contours(pen.value, UNITS / upem)) if len(c) > 1]
    if not contours:
        return ()
    largest = max(contours, key=lambda c: abs(_area(c)))
    if _area(largest) > 0:
        contours = [list(reversed(c)) for c in contours]
    return tuple(sorted(_rotate(c) for c in contours))


def outline_key(glyphset: Mapping[str, Any], name: str, upem: int) -> str | None:
    """The glyph's outline key: 16 hex digits, or None for a blank glyph (space, ZWNJ)."""
    contours = canonical_contours(glyphset, name, upem)
    if not contours:
        return None
    return hashlib.sha1(repr(contours).encode()).hexdigest()[:16]
