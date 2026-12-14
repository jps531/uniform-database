"""Tests for scripts/migration/inventory.py: the committed listing of every artwork file, its cache and --check."""

import json
import os

import inventory
import pytest
from helpers import art, blank, canvas_size, era, main, mark, scaled
from PIL import Image

STD = "Football/Testers/Helmets Left/2020 Maroon/2020 Maroon.png"
MARK = "Marks/Football/Testers/Helmets Left/1990 White/1990 White.png"


def rows(project) -> dict:
    """The written inventory as {path: {column: value}}."""
    lines = (project / "assets" / "inventory.tsv").read_text().splitlines()
    assert lines[0] == inventory.HEADER
    return {r["path"]: r for r in (dict(zip(inventory.COLUMNS, ln.split("\t"), strict=True)) for ln in lines[1:])}


def rotated(path, canvas, content, orientation=6):
    """Draw a PNG with content at the top-left corner and an EXIF Orientation tag; returns the path."""
    art(path, canvas, content, left=0)
    with Image.open(path) as im:
        im.load()
        exif = im.getexif()
        exif[inventory.ORIENTATION] = orientation
        im.save(path, exif=exif, dpi=(300, 300))
    return path


@pytest.fixture
def tree(small, project, assets):
    """A small assets/ tree with one file of every kind; returns the scaled-down cfg."""
    a = era(small, "football-helmet-left", "A")
    art(assets / STD, canvas_size(small, "football_helmet_profile"), scaled(a))
    mark(project, small, "Left", "1990 White", "B")
    blank(assets / "Football/Testers/Helmets Left/Blank/Blank.png")
    rotated(assets / "temp/Testers/r.png", (40, 30), (30, 20))
    (assets / "Football/Testers/Helmets Left/.generated").write_text("")
    (assets / "Football/Testers/Helmets Left/2020 Maroon/.Old.png.icloud").write_bytes(b"plist")
    (assets / "Football/Testers/Helmets Left/2020 Maroon/._2020 Maroon.png").write_bytes(b"\0\5")
    (assets / "Football/Testers/.hidden").write_text("x")
    (assets / "Football/Testers/.trash").mkdir()
    (assets / "Football/Testers/.trash/x.png").write_bytes(b"x")
    (assets / "Football/Testers/source.psd").write_bytes(b"8BPS")
    (assets / "Football/Testers/notes.txt").write_text("hi\n")
    (assets / "Football/Testers/broken.png").write_bytes(b"not a png")
    (assets / ".DS_Store").write_bytes(b"x")
    (assets / "Football/.DS_Store").write_bytes(b"x")
    art(assets / "temp/Testers/Jerseys Front/x.png", (12, 12), (10, 10))
    return small


def test_rows_for_every_kind(tree, project, assets, monkeypatch, capsys):
    """Each kind of file gets its kind and only the columns that apply to it; .DS_Store is left out."""
    out = main(monkeypatch, inventory)
    r = rows(project)
    assert ".DS_Store" not in r and "Football/.DS_Store" not in r and "inventory.tsv" not in r
    assert not any(k.endswith(".inventory-cache.json") for k in r)

    std = r[STD]
    a = scaled(era(tree, "football-helmet-left", "A"))
    cw, ch = canvas_size(tree, "football_helmet_profile")
    assert std["kind"] == "png" and std["era"] == "A"
    assert (std["width"], std["height"], std["mode"], std["dpi"]) == (str(cw), str(ch), "RGBA", "300x300")
    assert (std["content_w"], std["content_h"], std["content_y"]) == (str(a[0]), str(a[1]), "0")
    assert std["content_x"] == str((cw - a[0]) // 2) and std["exif_orientation"] == ""
    assert std["bytes"] == str((assets / STD).stat().st_size) and len(std["sha256"]) == 16

    base = "Football/Testers/Helmets Left"
    assert r[f"{base}/Blank/Blank.png"]["content_w"] == "blank"
    assert r[f"{base}/Blank/Blank.png"]["content_h"] == "" and r[f"{base}/Blank/Blank.png"]["era"] == "none"
    assert r[f"{base}/.generated"]["kind"] == "marker"
    ic = r[f"{base}/2020 Maroon/.Old.png.icloud"]
    assert ic["kind"] == "icloud-evicted" and ic["bytes"] == ic["sha256"] == ic["width"] == ""
    assert r[f"{base}/2020 Maroon/._2020 Maroon.png"]["kind"] == "appledouble"
    assert r["Football/Testers/.hidden"]["kind"] == "hidden"
    assert r["Football/Testers/.trash/x.png"]["kind"] == "hidden"
    assert r["Football/Testers/source.psd"]["kind"] == "psd"
    other = r["Football/Testers/notes.txt"]
    assert other["kind"] == "other" and other["bytes"] == "3" and other["width"] == ""

    err = r["Football/Testers/broken.png"]
    assert err["kind"] == "error" and "Football/Testers/broken.png" in err["width"]
    assert str(assets) not in err["width"] and err["height"] == ""

    assert r["temp/Testers/Jerseys Front/x.png"]["era"] == ""

    err_out = capsys.readouterr().err
    assert "1 iCloud placeholders" in err_out and 'find assets -name "*.icloud"' in err_out
    assert "13 files (" in out and "png 5" in out and "0 reused, 13 measured" in out
    assert "-> assets/inventory.tsv" in out


def test_native_helmet_mark_matches_pre_scale(tree, project, monkeypatch):
    """A football helmet mark is native source: its pre-scale size matches its era."""
    main(monkeypatch, inventory)
    m = rows(project)[MARK]
    b = era(tree, "football-helmet-left", "B")
    assert (m["content_w"], m["content_h"]) == tuple(str(v) for v in b["size"])
    assert m["era"] == "B"


def test_standardized_helmet_at_pre_scale_size_matches_nothing(small, project, assets, monkeypatch):
    """Under Football/, helmets are standardized, so a file still at an era's pre-scale size is `none`."""
    a = era(small, "football-helmet-left", "A")
    art(assets / STD, tuple(a["size"]))
    main(monkeypatch, inventory)
    assert rows(project)[STD]["era"] == "none"


def test_exif_orientation_is_applied(tree, project, monkeypatch):
    """A rotated PNG reports its tag, and its size and content box after the rotation."""
    main(monkeypatch, inventory)
    r = rows(project)["temp/Testers/r.png"]
    assert r["exif_orientation"] == "6"
    assert (r["width"], r["height"]) == ("30", "40")
    assert (r["content_w"], r["content_h"]) == ("20", "30")
    assert r["era"] == ""


def test_untagged_dpi(assets, project, monkeypatch):
    """A PNG with no DPI tag reads "untagged"."""
    p = assets / "temp/u.png"
    p.parent.mkdir(parents=True)
    Image.new("RGBA", (4, 4), (1, 2, 3, 255)).save(p)
    main(monkeypatch, inventory)
    assert rows(project)["temp/u.png"]["dpi"] == "untagged"


def test_sorted_and_deterministic(tree, project, assets, monkeypatch):
    """Rows are sorted by path; a second run, cached or not, is byte-identical with "\\n" line endings."""
    main(monkeypatch, inventory)
    tsv = assets / "inventory.tsv"
    first = tsv.read_bytes()
    paths = list(rows(project))
    assert paths == sorted(paths)
    assert b"\r" not in first and str(project).encode() not in first
    main(monkeypatch, inventory)
    assert tsv.read_bytes() == first
    main(monkeypatch, inventory, "--full")
    assert tsv.read_bytes() == first


def test_clean_escapes_separators():
    """Tabs, newlines and backslashes in a value are escaped so a row stays one line."""
    assert inventory.clean("a\tb\nc\rd\\e") == "a\\tb\\nc\\rd\\\\e"


def count_measures(monkeypatch) -> list:
    """Wrap inventory.measure so each call records the path it measured; returns that list."""
    calls, real = [], inventory.measure

    def counted(rel, *a):
        """Record the path, then measure it."""
        calls.append(rel.as_posix())
        return real(rel, *a)

    monkeypatch.setattr(inventory, "measure", counted)
    return calls


def test_cache_reuses_unchanged_files(tree, project, assets, monkeypatch):
    """A re-run measures nothing that is unchanged, and re-measures a file whose size or mtime changed."""
    main(monkeypatch, inventory)
    assert (assets / inventory.CACHE).is_file()
    calls = count_measures(monkeypatch)
    out = main(monkeypatch, inventory)
    assert calls == [] and "13 reused, 0 measured" in out

    notes = assets / "Football/Testers/notes.txt"
    notes.write_text("changed\n")
    st = (assets / STD).stat()
    os.utime(assets / STD, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000_000))
    out = main(monkeypatch, inventory)
    assert sorted(calls) == sorted(["Football/Testers/notes.txt", STD])
    assert "11 reused, 2 measured" in out
    assert rows(project)["Football/Testers/notes.txt"]["bytes"] == "8"


def test_full_ignores_the_cache(tree, project, monkeypatch):
    """--full measures every file even when the cache is current."""
    main(monkeypatch, inventory)
    calls = count_measures(monkeypatch)
    main(monkeypatch, inventory, "--full")
    assert len(calls) == 13


def test_config_change_discards_the_cache(tree, project, assets, monkeypatch):
    """A changed canvas_definitions.yaml invalidates every cached row, since eras come from it."""
    main(monkeypatch, inventory)
    cfg = project / "configs/canvas_definitions.yaml"
    cfg.write_text(cfg.read_text() + "\n# touched\n")
    calls = count_measures(monkeypatch)
    main(monkeypatch, inventory)
    assert len(calls) == 13


def test_unreadable_cache_is_ignored(tree, project, assets, monkeypatch):
    """A corrupt or foreign cache file is treated as empty, not an error."""
    (assets / inventory.CACHE).write_text("{not json")
    calls = count_measures(monkeypatch)
    main(monkeypatch, inventory)
    assert len(calls) == 13
    (assets / inventory.CACHE).write_text(json.dumps(["a list"]))
    calls.clear()
    main(monkeypatch, inventory)
    assert len(calls) == 13


def test_progress_every_500(assets, project, monkeypatch, capsys):
    """Progress lines go to stderr every PROGRESS_EVERY files."""
    monkeypatch.setattr(inventory, "PROGRESS_EVERY", 2)
    for i in range(4):
        (assets / f"f{i}.txt").write_text(str(i))
    main(monkeypatch, inventory)
    err = capsys.readouterr().err
    assert "  2/4 files" in err and "  4/4 files" in err


def test_check_identical(tree, project, assets, monkeypatch):
    """--check exits 0 and writes nothing when the inventory matches."""
    main(monkeypatch, inventory)
    before = (assets / "inventory.tsv").read_bytes(), (assets / inventory.CACHE).read_bytes()
    out = main(monkeypatch, inventory, "--check")
    assert "; identical" in out
    assert ((assets / "inventory.tsv").read_bytes(), (assets / inventory.CACHE).read_bytes()) == before


def test_check_reports_added_removed_changed(tree, project, assets, monkeypatch):
    """--check lists added, removed and changed paths, and exits 1."""
    main(monkeypatch, inventory)
    committed = (assets / "inventory.tsv").read_bytes()
    (assets / "Football/Testers/new.txt").write_text("new")
    (assets / "Football/Testers/source.psd").unlink()
    (assets / "Football/Testers/notes.txt").write_text("different")
    with pytest.raises(SystemExit) as e:
        main(monkeypatch, inventory, "--check")
    assert e.value.code == 1
    assert (assets / "inventory.tsv").read_bytes() == committed


def test_check_output_lists_paths(tree, project, assets, monkeypatch, capsys):
    """Each kind of difference is printed with its count and paths, at most SHOW of each."""
    monkeypatch.setattr(inventory, "SHOW", 1)
    main(monkeypatch, inventory)
    (assets / "Football/Testers/new1.txt").write_text("1")
    (assets / "Football/Testers/new2.txt").write_text("2")
    (assets / "Football/Testers/source.psd").unlink()
    (assets / "Football/Testers/notes.txt").write_text("different")
    capsys.readouterr()
    with pytest.raises(SystemExit):
        main(monkeypatch, inventory, "--check")
    out = capsys.readouterr().out
    assert "2 added:\n  Football/Testers/new1.txt\n  … and 1 more\n" in out
    assert "1 removed:\n  Football/Testers/source.psd\n" in out
    assert "1 changed:\n  Football/Testers/notes.txt\n" in out
    assert "DIFFERS from the committed inventory" in out


def test_check_header_differs(tree, project, assets, monkeypatch, capsys):
    """A committed inventory with another header is reported as from another version, exit 1."""
    main(monkeypatch, inventory)
    tsv = assets / "inventory.tsv"
    tsv.write_text("path\tkind\n" + tsv.read_text().split("\n", 1)[1])
    with pytest.raises(SystemExit) as e:
        main(monkeypatch, inventory, "--check")
    assert e.value.code == 1
    assert "header differs" in capsys.readouterr().out


def test_check_without_committed_inventory(assets, project, monkeypatch):
    """--check with no committed inventory exits with a message saying how to write one."""
    with pytest.raises(SystemExit, match="No committed inventory"):
        main(monkeypatch, inventory, "--check")
    assert not (assets / "inventory.tsv").exists() and not (assets / inventory.CACHE).exists()


def test_out_writes_elsewhere(tree, project, assets, monkeypatch):
    """--out writes the inventory there (relative to the project root) and leaves assets/inventory.tsv alone."""
    out = main(monkeypatch, inventory, "--out", "listing/inv.tsv")
    written = (project / "listing/inv.tsv").read_text()
    assert written.startswith(inventory.HEADER + "\n") and STD in written
    assert not (assets / "inventory.tsv").exists()
    assert "-> listing/inv.tsv" in out


def test_out_inside_assets_is_not_listed(tree, project, assets, monkeypatch):
    """An --out file under assets/ is skipped by the walk, so it never lists itself."""
    main(monkeypatch, inventory, "--out", "assets/other.tsv")
    main(monkeypatch, inventory, "--out", "assets/other.tsv")
    assert "other.tsv" not in (assets / "other.tsv").read_text()


def test_out_outside_the_root(tree, project, tmp_path, monkeypatch):
    """An absolute --out outside the project is written and named in full."""
    target = tmp_path / "elsewhere.tsv"
    out = main(monkeypatch, inventory, "--out", str(target))
    assert target.is_file() and f"-> {target}" in out


def test_missing_assets_exits(project, monkeypatch):
    """A project without assets/ stops with a message rather than writing an empty listing."""
    (project / "assets").rmdir()
    with pytest.raises(SystemExit, match="No artwork root"):
        main(monkeypatch, inventory)


def test_empty_assets(project, monkeypatch):
    """An empty assets/ writes just the header."""
    out = main(monkeypatch, inventory)
    assert (project / "assets/inventory.tsv").read_text() == inventory.HEADER + "\n"
    assert "0 files (none)" in out


def test_venue_and_icon_profiles(cfg, project, assets, monkeypatch):
    """Venues/ resolves like a sport tree, and icons have a profile of their own."""
    art(assets / "Football/Testers/Helmets Icon/2020 Maroon/2020 Maroon.png", canvas_size(cfg, "football_icon"))
    art(assets / "Venues/Football/Testers/Fields Cropped/Turf/Turf.png", (40, 40))
    main(monkeypatch, inventory)
    r = rows(project)
    assert r["Football/Testers/Helmets Icon/2020 Maroon/2020 Maroon.png"]["era"] == "all"
    assert r["Venues/Football/Testers/Fields Cropped/Turf/Turf.png"]["era"] == "none"
