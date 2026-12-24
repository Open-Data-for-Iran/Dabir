"""Numbers with separators inside Persian text, on real pages (corpus/corpus.csv: budget-*.pdf)."""

import re
from pathlib import Path

import pytest

import dabir

CORPUS = Path(__file__).resolve().parents[1] / "corpus"
LATIN = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")

pytestmark = pytest.mark.corpus


def page(name: str, number: int = 0) -> str:
    """A page's text, line by line, with Latin digits."""
    return as_read(name, number).translate(LATIN)


def as_read(name: str, number: int = 0) -> str:
    path = CORPUS / f"{name}.pdf"
    if not path.exists():
        pytest.skip(f"{path.name} not present")
    return dabir.read(path, pages=[number]).page_text(number, lines=True)


@pytest.mark.parametrize(("name", "count"), [("budget-1405-law", 6), ("budget-1404-annex3", 5)])
def test_isbns_keep_their_order(name, count):
    isbns = re.findall(r"\d+(?:-\d+){4}", page(name))
    assert len(isbns) == count
    for isbn in isbns:
        digits = [int(c) for c in isbn if c != "-"]
        assert isbn.startswith("978-622-") and len(digits) == 13
        assert sum(d * (3 if i % 2 else 1) for i, d in enumerate(digits)) % 10 == 0, isbn


@pytest.mark.parametrize("name", ["budget-1403-law", "budget-1403-law-contents"])
def test_a_row_code_after_persian_text(name):
    assert "موضوع ردیف 550000-81 در سال" in re.sub(r"[يى]", "ی", page(name))


def test_short_table_numbers_are_read_as_drawn():
    # tables 22-1 to 22-4, drawn with the 22 at the right: as drawn, whatever is meant
    text = page("budget-1403-law-contents")
    assert re.findall(r"جدول شماره (\d-22)-", text) == ["1-22", "2-22", "3-22", "4-22"]


def test_codes_alone_in_table_cells():
    codes = [c for c in re.split(r"[\t\n]", page("budget-1405-codes")) if re.fullmatch(r"\d+-\d+", c)]
    assert "0284-136" in codes and len(codes) > 5
    assert all(re.fullmatch(r"\d{4}-\d{3}", c) for c in codes), codes


def test_a_year_range():
    assert "2005-2027" in page("budget-1405-support1")


def test_dot_leaders_do_not_join_a_year_and_a_page_number():
    text = page("budget-1405-support2")
    assert re.search(r"بودجه سال 1405\.{4,} ?26", text)
    assert not re.search(r"\.{4,} ?1405", text)


@pytest.mark.parametrize("name", ["budget-1403-law-contents", "budget-1404-annex3", "budget-1405-law"])
def test_no_number_mixes_persian_and_latin_digits(name):
    numbers = re.findall(r"\d+", as_read(name))
    assert any(re.search("[۰-۹]", n) for n in numbers)
    assert [n for n in numbers if re.search("[0-9]", n) and re.search("[۰-۹]", n)] == []
