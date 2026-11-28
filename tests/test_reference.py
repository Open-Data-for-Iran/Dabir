"""The generated reference pages (docs/reference/) must match the source."""

import importlib.util
from pathlib import Path

GEN = Path(__file__).resolve().parents[1] / "docs" / "gen_reference.py"


def _gen():
    spec = importlib.util.spec_from_file_location("gen_reference", GEN)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_reference_pages_are_up_to_date():
    gen = _gen()
    stale = gen.stale(gen.render_all())
    assert not stale, f"run `uv run python docs/gen_reference.py`: {[p.name for p in stale]} out of date"


def test_every_command_and_table_is_documented():
    gen = _gen()
    pages = {p.name: text for p, text in gen.render_all().items()}
    for command in ("bank build", "bank add", "glyphs", "fonts", "chars", "text", "check", "serve"):
        assert f"`dabir {command}`" in pages["cli.md"]
    for title, *_ in gen.TABLES:
        assert f"## {title}" in pages["tables.md"]
    assert "MIN_SHARE" in pages["thresholds.md"]
    assert "/api/docs" in pages["viewer-api.md"]
