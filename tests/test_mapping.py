import polars as pl
import pytest
from pdfmaker import PDF, page_pdf, type0_font
from test_identify import banked_font
from test_triage import nameless_font

import dabir
from dabir.bank import build
from dabir.cli import main
from dabir.mapping import Mapping, parse_char, show_char


def test_characters_as_text_or_code_points():
    assert parse_char("ی") == "ی"
    assert parse_char("U+0644 U+0627") == "لا"
    assert parse_char("U+200C") == "‌"
    assert show_char("‌") == "U+200C"  # invisible: written as its code point
    assert show_char("لا") == "لا"


def test_save_and_load_round_trip(tmp_path):
    m = Mapping(path=tmp_path / "m.csv")
    m.set("0123456789abcdef", "U+06CC", "Farsi yeh", font="ABCDEE+X", glyph="7")
    m.set("fedcba9876543210", "U+200C")
    m.save()
    back = Mapping.load(tmp_path / "m.csv")
    assert back.entries == {"0123456789abcdef": ("ی", "Farsi yeh"), "fedcba9876543210": ("‌", "")}
    assert back.where["0123456789abcdef"] == ("ABCDEE+X", "7")
    back.set("fedcba9876543210", "")  # an empty character removes the entry
    assert len(back) == 1
    assert len(Mapping.load(tmp_path / "missing.csv")) == 0


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setenv("DABIR_CACHE", str(tmp_path / "cache"))
    bank_dir = tmp_path / "bank"
    (bank_dir / "fonts" / "s").mkdir(parents=True)
    banked_font().save(bank_dir / "fonts" / "s" / "banked.ttf")
    build(bank_dir / "fonts", bank_dir)
    pdf = PDF()
    fonts = {
        "F1": type0_font(pdf, nameless_font(), name=b"Nobody"),  # no font covers it; names say nothing
        "F2": type0_font(pdf, banked_font(), name=b"Banked"),
    }
    content = (
        b"BT /F1 10 Tf 1 0 0 1 100 700 Tm <00010002> Tj ET\nBT /F2 10 Tf 1 0 0 1 100 650 Tm <0001> Tj ET"
    )
    path = tmp_path / "doc.pdf"
    path.write_bytes(page_pdf(fonts, content, pdf))
    before = dabir.read(path, bank=bank_dir)
    return bank_dir, path, before


def keys(r, font):
    f = r.fonts.filter(pl.col("base_font") == font)["font"].item()
    return r.chars.filter(pl.col("font") == f).sort("seq")


def test_a_mapping_gives_glyphs_no_font_covers_their_characters(setup, tmp_path):
    bank_dir, path, before = setup
    nobody = keys(before, "Nobody")
    assert set(nobody["char_status"]) == {"unverified"}
    m = Mapping(path=tmp_path / "map.csv")
    m.set(nobody["key"][0], "د", "looked at it")
    m.set(nobody["key"][1], "U+0628")
    m.save()
    r = dabir.read(path, bank=bank_dir, mapping=tmp_path / "map.csv")
    got = keys(r, "Nobody")
    assert got["char"].to_list() == ["د", "ب"] and set(got["char_status"]) == {"manual"}
    assert got["rule"].to_list() == ["looked at it", "mapped by hand"]
    assert r.page_text(0, lines=True).splitlines()[0] == "بد"  # read right to left


def test_a_glyph_the_font_settles_keeps_the_font_s_character(setup):
    bank_dir, path, before = setup
    a = keys(before, "Banked").to_dicts()[0]
    assert (a["char"], a["char_status"]) == ("a", "shape")
    r = dabir.read(path, bank=bank_dir, mapping=Mapping({a["key"]: ("z", "")}))
    got = keys(r, "Banked").to_dicts()[0]
    assert (got["char"], got["char_status"]) == ("a", "shape")
    assert "mapping says 'z'" in got["rule"]


def test_cli_map_option(setup, tmp_path, capsys):
    bank_dir, path, before = setup
    m = Mapping(path=tmp_path / "map.csv")
    for k, c in zip(keys(before, "Nobody")["key"], "دب", strict=True):
        m.set(k, c)
    m.save()
    assert (
        main(["text", str(path), "--bank", str(bank_dir), "--map", str(tmp_path / "map.csv"), "--lines"]) == 0
    )
    assert "بد" in capsys.readouterr().out
    assert main(["text", str(path), "--bank", str(bank_dir), "--map", str(tmp_path / "nope.csv")]) == 1


def test_the_viewer_maps_glyphs_and_saves_the_file(setup, tmp_path):
    pytest.importorskip("starlette")
    from starlette.testclient import TestClient

    from dabir.serve import make_app

    bank_dir, path, _ = setup
    map_file = tmp_path / "viewer-map.csv"
    client = TestClient(make_app(bank_dir=bank_dir, docs_root=None, map_file=map_file))
    doc = client.post("/api/docs", content=path.read_bytes(), headers={"X-Filename": "d.pdf"}).json()
    fonts = client.get(f"/api/docs/{doc['id']}/fonts").json()["fonts"]
    nobody = next(f for f in fonts if f["base_font"] == "Nobody")
    glyphs = client.get(f"/api/docs/{doc['id']}/fonts/{nobody['font']}").json()["glyphs"]
    first = next(g for g in glyphs if g["gid"] == 1)
    assert first["char_status"] == "unverified" and first["manual"] is None

    r = client.post(
        "/api/mapping", json={"key": first["key"], "char": "د", "note": "n", "font": "Nobody", "glyph": 1}
    )
    assert r.status_code == 200 and r.json()["count"] == 1
    assert map_file.read_text(encoding="utf-8").splitlines()[1].startswith(f"{first['key']},د,n,Nobody,1")
    again = client.get(f"/api/docs/{doc['id']}/fonts/{nobody['font']}").json()["glyphs"]
    g1 = next(g for g in again if g["gid"] == 1)
    assert (g1["char"], g1["char_status"], g1["manual"]["char"]) == ("د", "manual", "د")
    assert "د" in client.get("/api/mapping.csv").text
    assert client.post("/api/mapping", json={"key": "nothex", "char": "x"}).status_code == 400
    client.post("/api/mapping", json={"key": first["key"], "char": ""})  # removed
    assert client.get("/api/mapping").json()["count"] == 0
