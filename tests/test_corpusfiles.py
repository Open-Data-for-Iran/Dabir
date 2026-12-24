from pathlib import Path

from corpusfiles import IN_CHECKOUT, find_hies


def test_the_questionnaires_are_found_beside_dabir_or_above_it(tmp_path):
    pdfs = tmp_path / IN_CHECKOUT
    pdfs.mkdir(parents=True)
    assert find_hies(tmp_path / "Dabir") == pdfs
    assert find_hies(tmp_path / "Dabir" / ".claude" / "worktrees" / "w") == pdfs


def test_a_named_folder_wins(tmp_path):
    assert find_hies(tmp_path / "Dabir", named="elsewhere") == Path("elsewhere")
