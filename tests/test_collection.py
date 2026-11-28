"""Collections: font files packed byte for byte into one Parquet file."""

from __future__ import annotations

import hashlib

import pytest
from fontmaker import make_font, square

from dabir.cli import main
from dabir.collection import (
    collection_info,
    export,
    font_bytes,
    font_format,
    pack,
    read_collection,
)


def _font(path, family):
    path.parent.mkdir(parents=True, exist_ok=True)
    make_font({"a": [square(0, 0, 500)]}, cmap={0x0627: "a"}, family=family).save(path)
    return path


@pytest.fixture
def folder(tmp_path):
    src = tmp_path / "src"
    _font(src / "A.TTF", "Alpha")
    _font(src / "sub" / "b.ttf", "Beta")
    (src / "sub" / "copy.ttf").write_bytes((src / "A.TTF").read_bytes())
    (src / "broken.ttf").write_bytes(b"\x00\x01\x00\x00 not really")
    (src / "readme.txt").write_text("not a font")
    return src


def test_pack_keeps_each_file_once_with_its_provenance(folder, tmp_path):
    out = tmp_path / "c.parquet"
    r = pack(folder, out, "demo", page="https://example.org", archive_sha256="ab" * 32, notes="")
    assert r.files == 2 and r.duplicates == ["sub/copy.ttf"] and [f for f, _ in r.errors] == ["broken.ttf"]
    info = collection_info(out)
    assert info["source"] == "demo" and info["page"] == "https://example.org" and info["files"] == 2
    assert "notes" not in info and info["dabir"] and info["packed"]
    rows = read_collection(out, with_data=False)
    assert "data" not in rows.columns
    assert rows["sha256"].to_list() == sorted(rows["sha256"])
    assert sorted(rows["family"]) == ["Alpha", "Beta"] and set(rows["format"]) == {"ttf"}


def test_export_gives_back_the_same_bytes(folder, tmp_path):
    out = tmp_path / "c.parquet"
    pack(folder, out, "demo")
    n = export(out, tmp_path / "back")
    assert n == 2
    for rel in ("A.TTF", "sub/b.ttf"):
        assert (tmp_path / "back" / rel).read_bytes() == (folder / rel).read_bytes()


def test_one_font_can_be_read_alone(folder, tmp_path):
    out = tmp_path / "c.parquet"
    pack(folder, out, "demo")
    data = (folder / "sub" / "b.ttf").read_bytes()
    assert font_bytes(out, hashlib.sha256(data).hexdigest()) == data
    with pytest.raises(KeyError):
        font_bytes(out, "0" * 64)


def test_font_format_reads_the_header():
    assert font_format(b"\x00\x01\x00\x00....") == "ttf"
    assert font_format(b"OTTO....") == "otf"
    assert font_format(b"ttcf....") == "ttc"
    assert font_format(b"PK\x03\x04") is None


def test_pack_export_and_info_commands(folder, tmp_path, capsys):
    out = tmp_path / "c.parquet"
    assert main(["bank", "pack", str(folder), str(out), "--source", "demo", "--page", "https://x.org"]) == 0
    assert "2 font files" in capsys.readouterr().out
    assert main(["bank", "pack", str(folder), str(out), "--source", "demo"]) == 1  # written once
    assert main(["bank", "info", str(out), "--files"]) == 0
    printed = capsys.readouterr().out
    assert "source: demo" in printed and "page: https://x.org" in printed and "Beta" in printed
    assert main(["bank", "export", str(out), str(tmp_path / "back")]) == 0
    assert (tmp_path / "back" / "sub" / "b.ttf").exists()
