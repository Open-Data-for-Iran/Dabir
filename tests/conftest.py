"""Say when the corpus is missing: a skipped corpus test must not pass unnoticed."""

import os

import pytest
from corpusfiles import BANK, HIES


def pytest_configure(config):
    if os.environ.get("DABIR_HIES") and not HIES.is_dir():
        raise pytest.UsageError(f"DABIR_HIES names no folder: {HIES}")


def pytest_terminal_summary(terminalreporter):
    missing = [
        f"{what} not found at {path}"
        for what, path in (("the HIES questionnaires", HIES), ("the bank", BANK))
        if not path.is_dir()
    ]
    skipped = [r for r in terminalreporter.stats.get("skipped", []) if "corpus" in r.keywords]
    if missing and skipped:
        terminalreporter.section("corpus", yellow=True)
        terminalreporter.line(f"{len(skipped)} corpus tests skipped: {'; '.join(missing)}", yellow=True)
        terminalreporter.line("Set DABIR_HIES to the questionnaires' folder (CONTRIBUTING.md).", yellow=True)
