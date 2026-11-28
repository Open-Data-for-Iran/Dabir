"""Glyphs mapped by hand: the character a glyph shows, entered by a person (docs/design/as-seen.md §6.6).

The fonts we hold give each glyph its character (`chars.py`). For a font nobody has, a person looks at
its glyphs and says what each one shows; that is a **mapping**: a CSV file, one row per glyph shape.

| column | meaning |
|---|---|
| `key` | the glyph's outline key (`outline.py`): one entry serves that shape in every PDF and subset |
| `char` | the character(s) it shows, as text or as code points (`U+06CC`, `U+0644 U+0627`) |
| `note` | why, or anything worth keeping |
| `font`, `glyph` | where it was entered (the PDF's font name, the glyph id): for people only |

`glyph_chars` uses it, in this order: a glyph a font we hold maps to one character keeps the font's
character (a mapping that disagrees is noted in `rule`); a glyph the font maps to several characters,
or no font covers, takes the mapping's character, with status `manual`.

The viewer writes one (`dabir serve --map FILE`): every glyph of every font can be given its character
there.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from pathlib import Path

MAPPING_COLUMNS = ["key", "char", "note", "font", "glyph"]
_CODEPOINTS = re.compile(r"^\s*(?:U\+[0-9A-Fa-f]{4,6}\s*)+$")


def parse_char(text: str) -> str:
    """The characters an entry stands for: `U+XXXX` code points (space separated) are decoded, so an
    invisible or combining character can be written; anything else is taken as it is."""
    if _CODEPOINTS.match(text):
        return "".join(chr(int(c[2:], 16)) for c in text.split())
    return text


def show_char(text: str) -> str:
    """The way an entry is written back: as text, or as code points when it holds a character that
    would not survive being edited by hand (controls, format characters, spaces, combining marks
    alone)."""
    import unicodedata

    odd = any(unicodedata.category(c)[0] in "CZ" for c in text) or (
        text and all(unicodedata.category(c).startswith("M") for c in text)
    )
    return " ".join(f"U+{ord(c):04X}" for c in text) if odd else text


@dataclass
class Mapping:
    """A mapping: outline key -> (character, note), and where each entry was entered. With a `path`,
    `save` writes it there."""

    entries: dict[str, tuple[str, str]] = field(default_factory=dict)
    where: dict[str, tuple[str, str]] = field(default_factory=dict)  # key -> (font, glyph)
    path: Path | None = None

    @classmethod
    def load(cls, path: Path | str) -> Mapping:
        """The mapping in this CSV file (an empty one when the file does not exist yet)."""
        path = Path(path)
        m = cls(path=path)
        if path.is_file():
            with open(path, newline="", encoding="utf-8-sig") as f:
                for r in csv.DictReader(f):
                    key = (r.get("key") or "").strip()
                    if key and r.get("char"):
                        m.entries[key] = (parse_char(r["char"]), r.get("note") or "")
                        m.where[key] = (r.get("font") or "", r.get("glyph") or "")
        return m

    def __contains__(self, key: object) -> bool:
        return key in self.entries

    def __len__(self) -> int:
        return len(self.entries)

    def get(self, key: str | None) -> tuple[str, str] | None:
        """(character, note) for an outline key, or None when the glyph is not mapped."""
        return self.entries.get(key) if key else None

    def set(self, key: str, char: str, note: str = "", font: str = "", glyph: str = "") -> None:
        """Map a glyph shape to a character (written as text or code points); an empty `char`
        removes the entry."""
        char = parse_char(char)
        if not char:
            self.entries.pop(key, None)
            self.where.pop(key, None)
            return
        self.entries[key] = (char, note)
        self.where[key] = (font, glyph)

    def rows(self) -> list[dict[str, str]]:
        """The entries as rows of the CSV file (MAPPING_COLUMNS), sorted by key."""
        return [
            {
                "key": k,
                "char": show_char(c),
                "note": n,
                "font": self.where.get(k, ("", ""))[0],
                "glyph": str(self.where.get(k, ("", ""))[1]),
            }
            for k, (c, n) in sorted(self.entries.items())
        ]

    def save(self, path: Path | str | None = None) -> Path:
        """Write the mapping as CSV (to `path`, or where it was loaded from)."""
        target = Path(path) if path is not None else self.path
        if target is None:
            raise ValueError("no file to save the mapping to")
        target.parent.mkdir(parents=True, exist_ok=True)
        with open(target, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=MAPPING_COLUMNS, lineterminator="\n")
            w.writeheader()
            w.writerows(self.rows())
        return target
