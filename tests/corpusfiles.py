"""Where the files that are not in git are: the HIES questionnaires and the bank.

The questionnaires are looked for in the folder `DABIR_HIES` names, else in a checkout of
HIESIR-Codebook beside Dabir's or beside any folder above it (so a worktree finds them too)."""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BANK = ROOT / "bank"
IN_CHECKOUT = Path("HIESIR-Codebook/data/pdf")


def find_hies(root: Path = ROOT, named: str | None = None) -> Path:
    """The questionnaires' folder. It need not exist when no folder is `named` and none is found."""
    if named:
        return Path(named)
    places = [p / IN_CHECKOUT for p in root.parents]
    return next((p for p in places if p.is_dir()), places[0])


HIES = find_hies(named=os.environ.get("DABIR_HIES"))
