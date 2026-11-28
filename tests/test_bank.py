import csv
import datetime

import polars as pl
import pytest
from fontmaker import make_font, square

from dabir.bank import Bank, Origin, build, code_origin, describe, format_glyphs, readable
from dabir.cli import main

BEH, LAM, ALEF = 0x0628, 0x0644, 0x0627
FEATURES = """
languagesystem arab dflt;
feature init { sub beh by beh.init; } init;
feature liga { sub lam alef by lam_alef; } liga;
"""


def arabic_font(family="Test", beh_size=300):
    return make_font(
        {
            "space": [],
            "beh": [square(100, 0, beh_size)],
            "beh.init": [square(0, 0, 300)],
            "lam": [square(100, 0, 100)],
            "alef": [square(100, 0, 50)],
            "lam_alef": [square(100, 0, 500)],
            "four": [square(100, 100, 250)],
        },
        cmap={
            0x20: "space",
            BEH: "beh",
            LAM: "lam",
            ALEF: "alef",
            0x34: "four",
            0x0664: "four",
            0x06F4: "four",
        },
        advances={"space": 215, "beh": 400},
        features=FEATURES,
        family=family,
    )


def glyphs_by_name(rec):
    return {g.name: g for g in rec.glyphs}


def test_code_origin_turns_presentation_forms_into_base_letters():
    assert code_origin(0xFEA8) == Origin("خ", "medial", "cmap")
    assert code_origin(0xFEFB) == Origin("لا", "isolated", "cmap")
    assert code_origin(0x06F4) == Origin("۴", "", "cmap")


def test_shared_glyph_lists_every_character():
    g = glyphs_by_name(describe(arabic_font(), sha256="0" * 64, file="x/t.ttf", source="x"))["four"]
    assert g.cmap == [0x34, 0x0664, 0x06F4]
    assert {o.chars for o in g.origins} == {"4", "٤", "۴"}


def test_gsub_forms_are_walked_backwards():
    g = glyphs_by_name(describe(arabic_font(), sha256="0" * 64, file="x/t.ttf", source="x"))
    assert Origin("ب", "initial", "gsub:init") in g["beh.init"].origins
    assert Origin("لا", "", "gsub:liga") in g["lam_alef"].origins
    assert g["beh.init"].cmap == []  # reachable only through GSUB


def test_identity_and_metrics():
    rec = describe(arabic_font(), sha256="ab" * 32, file="x/t.ttf", source="x")
    assert rec.id == "abababababab"
    assert rec.meta["family"] == "Test"
    assert rec.meta["space_advance"] == 215
    assert isinstance(rec.meta["created"], datetime.date)
    assert "copyright" not in rec.meta
    assert glyphs_by_name(rec)["beh"].advance == 400


def test_readable_marks_invisible_characters():
    assert readable(" ") == "U+0020"
    assert readable("") == "U+E818"
    assert readable("لا") == "لا"


@pytest.fixture
def bank_dir(tmp_path):
    fonts = tmp_path / "fonts" / "src1"
    fonts.mkdir(parents=True)
    arabic_font().save(fonts / "a.ttf")
    (fonts / "copy.ttf").write_bytes((fonts / "a.ttf").read_bytes())  # the same file twice
    return tmp_path


def test_build_writes_two_tables(bank_dir):
    report = build(bank_dir / "fonts", bank_dir)
    assert report.fonts == 1 and report.files == 2 and len(report.duplicates) == 1
    fonts = pl.read_parquet(bank_dir / "fonts.parquet")
    glyphs = pl.read_parquet(bank_dir / "glyphs.parquet")
    (font,) = fonts.to_dicts()
    assert font["family"] == "Test" and font["source"] == "src1" and font["file"] == "src1/a.ttf"
    by_name = {r["name"]: r for r in glyphs.to_dicts()}
    assert set(glyphs["font_id"]) == {font["font_id"]}
    assert by_name["four"]["cmap"] == [0x34, 0x0664, 0x06F4]
    assert by_name["space"]["key"] is None
    assert {"chars": "ب", "form": "initial", "via": "gsub:init"} in by_name["beh.init"]["origins"]


def test_build_reports_changes(bank_dir):
    first = build(bank_dir / "fonts", bank_dir)
    assert len(first.added) == 1 and not first.removed
    again = build(bank_dir / "fonts", bank_dir)
    assert not again.added and not again.removed and again.glyphs_changed == 0
    arabic_font(family="Other", beh_size=310).save(bank_dir / "fonts" / "src1" / "b.ttf")
    third = build(bank_dir / "fonts", bank_dir)
    assert len(third.added) == 1 and not third.removed


def test_rebuild_drops_removed_fonts(bank_dir):
    build(bank_dir / "fonts", bank_dir)
    for p in (bank_dir / "fonts" / "src1").iterdir():
        p.unlink()
    report = build(bank_dir / "fonts", bank_dir)
    assert report.fonts == 0 and len(report.removed) == 1
    assert pl.read_parquet(bank_dir / "glyphs.parquet").height == 0


def test_bank_ranks_the_font_that_has_the_glyphs(bank_dir):
    arabic_font(family="Other", beh_size=310).save(bank_dir / "fonts" / "src1" / "b.ttf")
    build(bank_dir / "fonts", bank_dir)
    bank = Bank(bank_dir)
    rec = describe(arabic_font(), sha256="0" * 64, file="x/t.ttf", source="x")
    pairs = [(g.key, g.advance) for g in rec.glyphs]
    ranked = bank.rank_fonts(pairs)
    (best, hits, total), (second, hits2, _) = ranked
    assert hits == total == sum(1 for k, _ in pairs if k)
    assert bank.font(best)["family"] == "Test"
    assert bank.font(second)["family"] == "Other" and hits2 == total - 1  # its beh differs


def test_find_and_show(bank_dir, capsys):
    build(bank_dir / "fonts", bank_dir)
    bank = Bank(bank_dir)
    fid = bank.find("test regular")["font_id"].item()
    assert bank.find(fid[:6])["font_id"].item() == fid
    text = format_glyphs(bank.glyph_table(fid))
    assert "U+0034 U+0664 U+06F4" in text and "gsub:init" in text
    assert main(["bank", "show", "test", "--bank", str(bank_dir)]) == 0
    assert "four" in capsys.readouterr().out


def test_contact_details_are_not_kept():
    from dabir.bank import no_contact

    assert no_contact("Version 2.01 - Build 1379") == "Version 2.01 - Build 1379"
    assert (
        no_contact("Modified:1995-2010 MRT www.win2farsi.com") == "Modified:1995-2010 MRT www.win2farsi.com"
    )
    assert no_contact("Email:someone@example.com") == ""
    assert no_contact("Name Mob: 0912 000 0000") == ""


def test_name_key_and_similarity():
    from dabir.bank import name_key, name_similarity

    assert name_key("/ABCDEE+B Nazanin,Bold") == "bnazaninbold"
    assert name_key("BMitra") == name_key("B Mitra Regular") == "bmitra"
    assert name_key("TimesNewRomanPSMT") == "timesnewroman"
    assert name_similarity("ABCDEE+BMitra,Bold", "B Mitra", "Bold") == 1.0
    assert name_similarity("BMitra,Bold", "B Mitra", "Bold") > name_similarity(
        "BMitra,Bold", "2  Mitra", "Bold"
    )


def test_identify_picks_the_tied_font_whose_name_is_like_the_pdfs(tmp_path):
    from dabir.bank import font_pairs

    src = tmp_path / "fonts" / "s"
    src.mkdir(parents=True)
    arabic_font(family="B Test").save(src / "b.ttf")  # same shapes, different names
    arabic_font(family="Test").save(src / "t.ttf")
    build(tmp_path / "fonts", tmp_path)
    bank = Bank(tmp_path)
    pairs = font_pairs(arabic_font())
    for pdf_name, family in (("ABCDEE+BTest", "B Test"), ("XYZABC+Test", "Test")):
        ident = bank.identify(pairs, pdf_name)
        assert len(ident.group) == 2 and ident.hits == ident.total == len(pairs)
        assert bank.font(ident.font_id)["family"] == family
        assert ident.name_score == 1.0
    assert bank.identify(pairs).name_score == 0.0  # no name given: still one choice, from the group


def test_notdef_is_no_evidence(tmp_path):
    from dabir.bank import font_pairs

    box = square(50, 0, 600)
    src = tmp_path / "fonts" / "s"
    src.mkdir(parents=True)
    make_font({".notdef": [box], "a": [square(100, 100, 123)]}, family="Bank").save(src / "bank.ttf")
    build(tmp_path / "fonts", tmp_path)
    bank = Bank(tmp_path)
    embedded = make_font({".notdef": [box], "b": [square(100, 100, 321)]}, family="Other")
    assert all(name != ".notdef" for name in bank._keyed["name"])
    assert len(font_pairs(embedded)) == 1  # only "b"
    assert bank.identify(font_pairs(embedded)) is None


def _bank_with_one_font(tmp_path):
    (tmp_path / "bank" / "fonts" / "first").mkdir(parents=True)
    arabic_font().save(tmp_path / "bank" / "fonts" / "first" / "a.ttf")
    build(tmp_path / "bank" / "fonts", tmp_path / "bank")
    return tmp_path / "bank"


def _folder_to_add(tmp_path, bank):
    src = tmp_path / "incoming"
    (src / "deep" / "deeper").mkdir(parents=True)
    arabic_font(family="Second", beh_size=310).save(src / "deep" / "b.ttf")
    arabic_font(family="Third", beh_size=320).save(src / "deep" / "deeper" / "c.TTF")  # any case
    (src / "copy.ttf").write_bytes((bank / "fonts" / "first" / "a.ttf").read_bytes())  # already banked
    (src / "broken.ttf").write_bytes(b"not a font")
    (src / "readme.txt").write_text("ignored")
    return src


def test_add_packs_the_folder_into_a_collection_and_adds_new_fonts(tmp_path):
    from dabir.bank import add_directory
    from dabir.collection import collection_info, read_collection

    bank = _bank_with_one_font(tmp_path)
    r = add_directory(_folder_to_add(tmp_path, bank), bank, "second-src", page="https://example.org/fonts")
    # the collection holds the whole source (the copy of a banked font too); broken files are left out
    assert r.collection == bank / "fonts" / "second-src.parquet"
    coll = read_collection(r.collection, with_data=False)
    assert sorted(coll["path"]) == ["copy.ttf", "deep/b.ttf", "deep/deeper/c.TTF"]
    assert collection_info(r.collection)["page"] == "https://example.org/fonts"
    assert [f for f, _ in r.errors] == ["broken.ttf"]
    # the tables get each file once: the copy of the banked font is a duplicate
    assert r.found == 3 and r.fonts == 2
    assert sorted(r.added) == ["second-src/deep/b.ttf", "second-src/deep/deeper/c.TTF"]
    assert r.duplicates == ["second-src/copy.ttf"]
    fonts = pl.read_parquet(bank / "fonts.parquet")
    assert sorted(fonts["family"]) == ["Second", "Test", "Third"]
    assert set(fonts.filter(pl.col("family") != "Test")["source"]) == {"second-src"}
    with open(bank / "sources.csv", newline="", encoding="utf-8") as f:
        rows = {r["source"]: r for r in csv.DictReader(f)}
    assert rows["first"]["in_bank"] == "yes"  # the source already there stays in the bank
    new = rows["second-src"]
    assert (new["in_bank"], new["collection"], new["fonts"]) == ("yes", "second-src.parquet", "3")
    assert new["page"] == "https://example.org/fonts" and len(new["collection_sha256"]) == 64


def test_add_gives_the_same_tables_as_a_full_build(tmp_path):
    from dabir.bank import add_directory

    bank = _bank_with_one_font(tmp_path)
    add_directory(_folder_to_add(tmp_path, bank), bank, "second-src")
    added = {n: (bank / n).read_bytes() for n in ("fonts.parquet", "glyphs.parquet")}
    build(bank / "fonts", bank)
    rebuilt = {n: (bank / n).read_bytes() for n in ("fonts.parquet", "glyphs.parquet")}
    assert added == rebuilt


def test_add_refuses_an_existing_source_and_a_bad_name(tmp_path):
    from dabir.bank import add_directory

    bank = _bank_with_one_font(tmp_path)
    src = _folder_to_add(tmp_path, bank)
    with pytest.raises(ValueError, match="exists"):
        add_directory(src, bank, "first")
    with pytest.raises(ValueError, match="source name"):
        add_directory(src, bank, "../escape")


def test_add_with_nothing_new_keeps_the_collection_and_the_tables(tmp_path):
    from dabir.bank import add_directory

    bank = _bank_with_one_font(tmp_path)
    before = (bank / "glyphs.parquet").read_bytes()
    src = tmp_path / "dupes"
    src.mkdir()
    (src / "same.ttf").write_bytes((bank / "fonts" / "first" / "a.ttf").read_bytes())
    r = add_directory(src, bank, "dupes")
    assert not r.added and r.duplicates == ["dupes/same.ttf"]
    assert (bank / "fonts" / "dupes.parquet").exists()
    assert (bank / "glyphs.parquet").read_bytes() == before


def test_a_source_left_out_of_the_bank_is_kept_but_not_built(tmp_path):
    from dabir.bank import add_directory

    bank = _bank_with_one_font(tmp_path)
    r = add_directory(_folder_to_add(tmp_path, bank), bank, "extra", include=False)
    assert r.collection.exists() and not r.added
    assert sorted(pl.read_parquet(bank / "fonts.parquet")["family"]) == ["Test"]
    report = build(bank / "fonts", bank)
    assert report.left_out == ["extra"] and report.sources == ["first"]
    assert sorted(pl.read_parquet(bank / "fonts.parquet")["family"]) == ["Test"]


def test_build_reads_collections_like_folders(tmp_path):
    from dabir.collection import pack

    folder = tmp_path / "f" / "src1"
    folder.mkdir(parents=True)
    arabic_font().save(folder / "a.ttf")
    build(tmp_path / "f", tmp_path / "from_folder")
    (tmp_path / "c").mkdir()
    pack(folder, tmp_path / "c" / "src1.parquet", "src1")
    build(tmp_path / "c", tmp_path / "from_collection")
    for name in ("fonts.parquet", "glyphs.parquet"):
        a = pl.read_parquet(tmp_path / "from_folder" / name)
        b = pl.read_parquet(tmp_path / "from_collection" / name)
        assert a.equals(b)


def test_bank_add_command(tmp_path, capsys):
    bank = _bank_with_one_font(tmp_path)
    src = _folder_to_add(tmp_path, bank)
    assert main(["bank", "add", str(src), "--source", "cli-src", "--bank", str(bank)]) == 0
    out = capsys.readouterr().out
    assert "3 font files packed" in out and "2 added to the bank" in out and "1 already in the bank" in out


def test_add_reads_otf_fonts_with_cff_outlines(tmp_path):
    from fontmaker import make_otf

    from dabir.bank import add_directory

    bank = _bank_with_one_font(tmp_path)
    src = tmp_path / "otf"
    (src / "sub").mkdir(parents=True)
    make_otf({"a": [(100, 0, 300)], "b": [(50, 0, 200)]}, family="Cubic Sans").save(src / "sub" / "cubic.otf")
    r = add_directory(src, bank, "otf-src")
    assert r.added == ["otf-src/sub/cubic.otf"] and r.fonts == 1 and not r.errors
    font = pl.read_parquet(bank / "fonts.parquet").filter(pl.col("family") == "Cubic Sans").to_dicts()[0]
    assert font["outlines"] == "CFF"
    glyphs = pl.read_parquet(bank / "glyphs.parquet").filter(pl.col("font_id") == font["font_id"])
    assert glyphs.filter(pl.col("name").is_in(["a", "b"]))["key"].null_count() == 0
