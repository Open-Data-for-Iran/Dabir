from functools import cache

import pytest
from fontmaker import make_font, square
from pdfmaker import PDF, page_pdf, type0_font

pytest.importorskip("starlette")
from starlette.testclient import TestClient

from dabir.serve import make_app


@cache  # built once: the test font carries the time it was made, so two builds can differ
def one_page_pdf() -> bytes:
    font = make_font({"a": [square(100, 0, 400)]}, cmap={0x61: "a"}, advances={"a": 500})
    pdf = PDF()
    fonts = {"F1": type0_font(pdf, font)}
    content = b"BT /F1 10 Tf 1 0 0 1 100 700 Tm <00010001> Tj ET 0 G 1 w 50 690 m 300 690 l S"
    return page_pdf(fonts, content, pdf)


@pytest.fixture
def client(tmp_path):
    return TestClient(make_app(bank_dir=tmp_path))  # an empty folder: no bank


@pytest.fixture
def doc(client):
    r = client.post("/api/docs", content=one_page_pdf(), headers={"X-Filename": "t.pdf"})
    assert r.status_code == 200
    return r.json()


@pytest.mark.parametrize(
    ("path", "marker"), [("/", "Open PDF"), ("/pages", "pdf.js"), ("/fonts", "Dabir fonts")]
)
def test_html_pages(client, path, marker):
    r = client.get(path)
    assert r.status_code == 200 and marker in r.text


def test_static_files(client):
    assert "export function header" in client.get("/static/common.js").text
    assert client.get("/static/common.css").status_code == 200
    # the organisation's palette, and the icon (docs/design/style.md)
    assert "--od-accent" in client.get("/static/tokens.css").text
    assert client.get("/static/favicon.svg").headers["content-type"].startswith("image/svg")
    assert client.get("/static/favicon.ico").status_code == 200


def test_upload_list_page_and_pdf(client, doc):
    assert doc["pages"] == 1 and doc["name"] == "t.pdf"
    assert client.get("/api/docs").json() == [doc]
    assert client.get(f"/api/docs/{doc['id']}").json() == doc

    page = client.get(f"/api/docs/{doc['id']}/pages/0").json()
    assert page["mediabox"] == [0, 0, 595, 842] and page["rotate"] == 0
    assert page["ctm"] == pytest.approx([1, 0, 0, 1, 0, 0])
    assert len(page["glyphs"]) == 2 and page["glyphs"][0]["origin_x"] == pytest.approx(100)
    assert page["fonts"][0]["base_font"] == "TestFont"
    (r,) = page["rules"]
    assert r["orientation"] == "h" and (r["x0"], r["x1"]) == pytest.approx((50, 300))
    assert page["text"] is None  # words and lines need the characters, so the bank
    assert page["cells"] == []  # one rule makes no table

    assert client.get(f"/api/docs/{doc['id']}/pdf").content == one_page_pdf()
    assert client.get(f"/api/docs/{doc['id']}/pages/1").status_code == 404


def test_fonts_of_the_document(client, doc):
    fonts = client.get(f"/api/docs/{doc['id']}/fonts").json()
    assert fonts["bank"] is False
    (f,) = fonts["fonts"]
    assert f["base_font"] == "TestFont" and f["uses"] == 2 and f["distinct"] == 1 and f["pages"] == [0]

    one = client.get(f"/api/docs/{doc['id']}/fonts/{f['font']}").json()
    assert one["ident"] is None and one["units_per_em"] == 1000
    (g,) = one["glyphs"]
    assert g["gid"] == 1 and g["uses"] == 2 and g["codes"] == [1] and g["name"] == "a"
    assert g["path"].startswith("M") and g["where"] == [{"page": 0, "seq": 0}, {"page": 0, "seq": 1}]

    assert client.get(f"/api/docs/{doc['id']}/fonts/99999").status_code == 404


def test_rejects_non_pdf_and_unknown_doc(client):
    assert client.post("/api/docs", content=b"hello").status_code == 400
    for path in (
        "/api/docs/nope",
        "/api/docs/nope/pages/0",
        "/api/docs/nope/fonts",
        "/api/docs/nope/fonts/1",
    ):
        assert client.get(path).status_code == 404


def test_bank_lookup_without_bank(client):
    assert client.get("/api/bank/keys/abc").json() == []


def test_font_view_with_a_bank_shows_the_map_check(tmp_path):
    from test_identify import banked_font

    from dabir.bank import build

    (tmp_path / "fonts" / "s").mkdir(parents=True)
    banked_font().save(tmp_path / "fonts" / "s" / "banked.ttf")
    build(tmp_path / "fonts", tmp_path)
    pdf = PDF()
    # .notdef 0, a 1, b 2, c 3, d 4; the map calls glyph b "a"; only glyph 1 is drawn
    fonts = {"F1": type0_font(pdf, banked_font(), name=b"Broken", tounicode={1: "a", 2: "a", 3: "c", 4: "d"})}
    data = page_pdf(fonts, b"BT /F1 10 Tf 1 0 0 1 100 700 Tm <0001> Tj ET", pdf)
    client = TestClient(make_app(bank_dir=tmp_path))
    doc = client.post("/api/docs", content=data, headers={"X-Filename": "b.pdf"}).json()

    (f,) = client.get(f"/api/docs/{doc['id']}/fonts").json()["fonts"]
    assert (f["verdict"], f["map_wrong"], f["map_checked"]) == ("broken", 1, 4)

    one = client.get(f"/api/docs/{doc['id']}/fonts/{f['font']}").json()
    assert one["report"]["verdict"] == "broken" and one["report"]["examples"][0]["gid"] == 2
    by_gid = {g["gid"]: g for g in one["glyphs"]}
    assert by_gid[1]["uses"] == 1 and by_gid[1]["map"] == [{"code": 1, "text": "a", "check": "agrees"}]
    # glyph 2 is never drawn, but its wrong entry is shown, with its shape
    assert by_gid[2]["uses"] == 0 and by_gid[2]["map"][0]["check"] == "wrong"
    assert by_gid[2]["path"].startswith("M") and set(by_gid) == {1, 2, 3, 4}


def test_bank_pages_without_a_bank(client):
    assert client.get("/api/bank").json() == {"bank": False}
    assert client.get("/api/bank/fonts").json() == []
    assert client.get("/api/bank/fonts/abc").status_code == 404


def test_bank_pages(tmp_path):
    from test_identify import banked_font

    from dabir.bank import build

    (tmp_path / "fonts" / "s").mkdir(parents=True)
    banked_font().save(tmp_path / "fonts" / "s" / "banked.ttf")
    build(tmp_path / "fonts", tmp_path)
    client = TestClient(make_app(bank_dir=tmp_path, docs_root=None))
    info = client.get("/api/bank").json()
    assert (info["fonts"], info["families"], info["glyphs"]) == (1, 1, 5)
    (f,) = client.get("/api/bank/fonts").json()
    assert f["family"] == "Banked" and f["source"] == "s"
    one = client.get(f"/api/bank/fonts/{f['font_id']}").json()
    assert one["file"] is True and one["font"]["family"] == "Banked"
    a = next(g for g in one["glyphs"] if g["name"] == "a")
    assert a["path"].startswith("M") and a["bounds"] == [100, 0, 500, 400]
    assert {o["chars"] for o in a["origins"]} == {"a"}
    for page in ("/bank", "/manual"):
        assert client.get(page).status_code == 200


def test_documentation_pages(tmp_path):
    (tmp_path / "docs" / "guides").mkdir(parents=True)
    (tmp_path / "docs" / "assets").mkdir()
    (tmp_path / "docs" / "index.md").write_text(
        "# Docs\n\n## Guides\n\n| [The CLI](guides/cli.md) | x |\n| [Missing](guides/nope.md) | y |\n\n"
        "## Project\n\n[Contributing](../CONTRIBUTING.md)\n",
        encoding="utf-8",
    )
    (tmp_path / "docs" / "guides" / "cli.md").write_text("# CLI\n", encoding="utf-8")
    (tmp_path / "docs" / "assets" / "icon.svg").write_text("<svg/>", encoding="utf-8")
    (tmp_path / "CONTRIBUTING.md").write_text("# Contributing\n", encoding="utf-8")
    (tmp_path / "secret.md").write_text("no", encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text("no", encoding="utf-8")
    client = TestClient(make_app(bank_dir=tmp_path, docs_root=tmp_path))

    home = client.get("/api/manual").json()
    assert home["path"] == "docs/index.md" and home["markdown"].startswith("# Docs")
    nav = {s["title"]: [p["path"] for p in s["pages"]] for s in home["nav"]}
    assert nav == {
        "Start": ["docs/index.md"],
        "Guides": ["docs/guides/cli.md"],
        "Project": ["CONTRIBUTING.md"],
    }
    assert client.get("/api/manual/docs/guides/cli.md").json()["markdown"] == "# CLI\n"
    assert client.get("/api/manual/CONTRIBUTING.md").status_code == 200
    for bad in ("secret.md", "docs/../secret.md", "docs/../pyproject.toml", "docs/guides/nope.md"):
        assert client.get(f"/api/manual/{bad}").status_code == 404, bad
    assert client.get("/manual-files/docs/assets/icon.svg").headers["content-type"].startswith("image/svg")
    assert client.get("/manual-files/docs/index.md").status_code == 404


def test_no_documentation_outside_a_checkout(client):
    r = TestClient(make_app(docs_root=None)).get("/api/manual")
    assert r.status_code == 404 and "repository" in r.json()["error"]


def test_overview_without_a_bank(client, doc):
    d = client.get(f"/api/docs/{doc['id']}/overview").json()
    assert d["bank"] is False and d["text"] is None and d["chars"] == {}
    assert d["glyphs"]["total"] == 2 and d["glyphs"]["shown"] == 2 and d["rules"] == 1
    assert d["fonts"]["total"] == 1 and "status" not in d["fonts"]
    (p,) = d["pages"]
    assert (p["page"], p["glyphs"], p["fonts"]) == (0, 2, 1)
    assert client.get("/doc").status_code == 200
    assert client.get("/api/docs/nope/overview").status_code == 404


def test_overview_with_a_bank(tmp_path):
    from test_identify import banked_font

    from dabir.bank import build

    (tmp_path / "fonts" / "s").mkdir(parents=True)
    banked_font().save(tmp_path / "fonts" / "s" / "banked.ttf")
    build(tmp_path / "fonts", tmp_path)
    pdf = PDF()
    fonts = {"F1": type0_font(pdf, banked_font(), name=b"Broken", tounicode={1: "a", 2: "a", 3: "c", 4: "d"})}
    data = page_pdf(fonts, b"BT /F1 10 Tf 1 0 0 1 100 700 Tm <00010002> Tj ET", pdf)
    client = TestClient(make_app(bank_dir=tmp_path, docs_root=None))
    doc = client.post("/api/docs", content=data, headers={"X-Filename": "b.pdf"}).json()

    d = client.get(f"/api/docs/{doc['id']}/overview").json()
    assert d["chars"] == {"shape": 2} and d["fonts"]["status"] == {"identified": 1}
    assert d["fonts"]["verdict"] == {"broken": 1}
    (att,) = d["fonts"]["attention"]
    assert (att["base_font"], att["verdict"], att["wrong"], att["uses"]) == ("Broken", "broken", 1, 2)
    assert d["text"]["lines"] == 1 and d["text"]["words"] == 1 and d["text"]["first_lines"] == ["ab"]
    (p,) = d["pages"]
    assert (p["lines"], p["words"], p["unsure"], p["tounicode_wrong"]) == (1, 1, 0, 1)


def test_the_sample_document_opens(client):
    (s,) = client.get("/api/samples").json()
    assert s["file"] == "hies-1401-sample.pdf" and s["pages"] == 3 and s["bytes"] > 100_000
    first = client.post("/api/samples/hies-1401-sample.pdf").json()
    assert first["pages"] == 3 and first["name"] == "hies-1401-sample.pdf"
    assert client.post("/api/samples/hies-1401-sample.pdf").json()["id"] == first["id"]  # opened once
    assert client.post("/api/samples/nope.pdf").status_code == 404
    page = client.get(f"/api/docs/{first['id']}/pages/0").json()
    assert len(page["glyphs"]) > 1000
