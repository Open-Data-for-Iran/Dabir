import re
import tomllib
from pathlib import Path

import dabir
from dabir.cli import main


def plain(text: str) -> str:
    """Without colour codes, which Typer writes on GitHub Actions even when the output is captured."""
    return re.sub(r"\x1b\[[0-9;]*m", "", text)


def test_version(capsys):
    assert dabir.__version__
    assert main(["--version"]) == 0
    assert dabir.__version__ in capsys.readouterr().out


def test_version_is_the_packages():
    pyproject = Path(__file__).resolve().parents[1] / "pyproject.toml"
    assert dabir.__version__ == tomllib.loads(pyproject.read_text("utf-8"))["project"]["version"]


def test_help_without_command(capsys):
    assert main([]) == 0
    assert "Usage: dabir" in plain(capsys.readouterr().out)
    assert main(["bank"]) == 0
    assert "pack" in plain(capsys.readouterr().out)


def test_cannot_run_and_usage_error(capsys, tmp_path):
    assert main(["text", str(tmp_path / "missing.pdf")]) == 1
    assert "no file" in capsys.readouterr().err
    assert main(["text"]) == 2
