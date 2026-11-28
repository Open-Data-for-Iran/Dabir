import polars as pl
import pytest
from fontmaker import make_font, square
from pdfmaker import PDF, page_pdf, type0_font
from test_identify import banked_font

import dabir
from dabir.bank import Bank, build
from dabir.cli import main


def own_font():
    # a font the bank does not hold: .notdef 0, x 1, y 2
    return make_font(
        {"x": [square(10, 10, 77)], "y": [square(20, 20, 33)]},
        cmap={0x78: "x", 0x79: "y"},
        advances={"x": 400, "y": 450},
        family="Own",
    )


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setenv("DABIR_CACHE", str(tmp_path / "cache"))
    bank_dir = tmp_path / "bank"
    (bank_dir / "fonts" / "s").mkdir(parents=True)
    banked_font().save(bank_dir / "fonts" / "s" / "banked.ttf")
    build(bank_dir / "fonts", bank_dir)
    supplied = tmp_path / "my-fonts"
    (supplied / "sub").mkdir(parents=True)
    own_font().save(supplied / "sub" / "own.ttf")
    (supplied / "copy.ttf").write_bytes((bank_dir / "fonts" / "s" / "banked.ttf").read_bytes())
    (supplied / "notes.ttf").write_bytes(b"not a font")
    pdf = PDF()
    fonts = {
        "F1": type0_font(pdf, own_font(), name=b"Own"),
        "F2": type0_font(pdf, banked_font(), name=b"Banked"),
    }
    content = (
        b"BT /F1 10 Tf 1 0 0 1 100 700 Tm <00010002> Tj ET\nBT /F2 10 Tf 1 0 0 1 100 650 Tm <0001> Tj ET"
    )
    path = tmp_path / "doc.pdf"
    path.write_bytes(page_pdf(fonts, content, pdf))
    return bank_dir, supplied, path, tmp_path / "cache"


def test_with_fonts_adds_new_fonts_and_files(setup):
    bank_dir, supplied, _, cache = setup
    bank = Bank(bank_dir)
    more = bank.with_fonts(supplied)
    assert bank.fonts.height == 1 and more.fonts.height == 2  # the copy of the banked font adds no row
    own = more.fonts.filter(pl.col("source") == "user").to_dicts()[0]
    assert own["family"] == "Own" and own["file"] == "user/sub/own.ttf"
    assert set(more.files) == {own["font_id"], bank.fonts["font_id"][0]}  # both files are now readable
    data, index = more.font_file(own["font_id"])
    assert data == (supplied / "sub" / "own.ttf").read_bytes() and index == 0
    cached = sorted(cache.glob("*.fonts.parquet"))
    assert any(p.name.startswith(own["sha256"]) for p in cached)  # described once, cached
    again = bank.with_fonts(supplied)
    assert again.fonts.equals(more.fonts) and sorted(cache.glob("*.fonts.parquet")) == cached


def test_read_with_fonts_identifies_the_supplied_font(setup):
    bank_dir, supplied, path, _ = setup
    without = dabir.read(path, bank=bank_dir)
    status = dict(zip(without.fonts["base_font"], without.fonts["status"], strict=True))
    assert status == {"Own": "unidentified", "Banked": "identified"}
    with_fonts = dabir.read(path, bank=bank_dir, fonts=supplied)
    status = dict(zip(with_fonts.fonts["base_font"], with_fonts.fonts["status"], strict=True))
    assert status == {"Own": "identified", "Banked": "identified"}
    assert with_fonts.chars.filter(pl.col("font") == with_fonts.fonts["font"][0])["char"].to_list() == [
        "x",
        "y",
    ]


def test_cli_fonts_option(setup, capsys):
    bank_dir, supplied, path, _ = setup
    assert main(["fonts", str(path), "--bank", str(bank_dir), "--fonts", str(supplied)]) == 0
    out = capsys.readouterr().out
    assert "Own" in out and "2 identified" in out
    assert main(["fonts", str(path), "--bank", str(bank_dir), "--fonts", str(supplied / "nope")]) == 1


def test_missing_fonts_folder(setup):
    bank_dir, supplied, _, _ = setup
    with pytest.raises(FileNotFoundError):
        Bank(bank_dir).with_fonts(supplied / "nope")


def test_tables_are_built_from_the_sources_when_missing_or_stale(setup):
    from dabir.bank import add_directory, tables_current

    bank_dir, supplied, _, _ = setup
    (bank_dir / "fonts.parquet").unlink()
    (bank_dir / "glyphs.parquet").unlink()
    assert not tables_current(bank_dir)
    assert Bank(bank_dir).fonts["family"].to_list() == ["Banked"]  # built on first use
    assert tables_current(bank_dir)
    # a new source in the bank makes the tables stale; the next load rebuilds them
    (supplied / "copy.ttf").unlink()
    (supplied / "notes.ttf").unlink()
    add_directory(supplied, bank_dir, "extra", include=False)
    assert tables_current(bank_dir)  # left out of the bank: the tables still match
    rows = (bank_dir / "sources.csv").read_text(encoding="utf-8").replace("extra,no,", "extra,yes,")
    (bank_dir / "sources.csv").write_text(rows, encoding="utf-8")
    assert not tables_current(bank_dir)
    assert sorted(Bank(bank_dir).fonts["family"]) == ["Banked", "Own"]
    assert tables_current(bank_dir)


def test_a_new_description_version_rebuilds_the_tables(setup, monkeypatch):
    import dabir.bank as bank_module

    bank_dir, *_ = setup
    Bank(bank_dir)
    assert bank_module.tables_current(bank_dir)
    monkeypatch.setattr(bank_module, "DESCRIBE_VERSION", bank_module.DESCRIBE_VERSION + 1)
    assert not bank_module.tables_current(bank_dir)
    Bank(bank_dir)
    assert bank_module.tables_current(bank_dir)


def _layers(r):
    return {
        row["base_font"]: (row["family"], row["layer"], row["status"])
        for row in r.fonts.iter_rows(named=True)
    }


def test_a_supplied_font_is_preferred_over_the_default_bank(setup, tmp_path):
    bank_dir, _, path, _ = setup
    twin = tmp_path / "twin"
    twin.mkdir()
    banked_font("Twin").save(twin / "twin.ttf")  # the same shapes as the bank's "Banked", another file
    # by name alone the PDF's "Banked" would pick the bank's own font; the supplied one wins
    assert _layers(dabir.read(path, bank=bank_dir))["Banked"] == ("Banked", "default", "identified")
    r = dabir.read(path, bank=bank_dir, fonts=twin)
    assert _layers(r)["Banked"] == ("Twin", "supplied", "identified")
    row = r.fonts.filter(pl.col("base_font") == "Banked").to_dicts()[0]
    assert row["close"] == [r.bank.fonts.filter(pl.col("family") == "Banked")["font_id"].item()]


def test_the_default_bank_draws_what_the_supplied_fonts_do_not(setup, tmp_path):
    bank_dir, _, path, _ = setup
    only_own = tmp_path / "only-own"
    only_own.mkdir()
    own_font().save(only_own / "own.ttf")
    layers = _layers(dabir.read(path, bank=bank_dir, fonts=only_own))
    assert layers == {
        "Own": ("Own", "supplied", "identified"),
        "Banked": ("Banked", "default", "identified"),
    }


def test_format_fonts_says_where_fonts_came_from(setup, capsys):
    bank_dir, supplied, path, _ = setup
    assert main(["fonts", str(path), "--bank", str(bank_dir), "--fonts", str(supplied)]) == 0
    out = capsys.readouterr().out
    assert "(supplied)" in out and "identified from: 2 supplied fonts" in out
