"""Tests for scripts/database/previews.py: which drawings are chosen, their colors, and the zips."""

import hashlib
import io
import zipfile

import previews
import pytest
from helpers import REPO, art, assets_of, blank
from PIL import Image, ImageDraw

MSU = "Mississippi State"
COLUMNS = (
    "path kind bytes sha256 width height mode dpi exif_orientation content_w content_h content_x content_y era".split()
)


@pytest.fixture
def go(project, tmp_path, capsys):
    """A runner: draw these files (path: seed), write the inventory of them, run main(), and return (status, output, {zip: names})."""

    def run(files, *flags, change=(), leave_out=()):
        """Run once; `change` are redrawn after the inventory, and `leave_out` deleted."""
        assets, lines = assets_of(project), []
        for i, path in enumerate(files):
            art(assets / path, (90, 70), content=(80, 60), top=2, seed=i)
            sha = hashlib.sha256((assets / path).read_bytes()).hexdigest()[:16]
            lines.append(f"{path}\tpng\t1\t{sha}\t90\t70\tRGBA\t300\t\t80\t60\t5\t2\tA")
        (assets / "inventory.tsv").write_text("\n".join(["\t".join(COLUMNS), *lines]) + "\n")
        for path in change:
            art(assets / path, (90, 70), seed=99)
        for path in leave_out:
            (assets / path).unlink()
        capsys.readouterr()
        status = previews.main(["--root", str(project), "--out", str(tmp_path / "out"), *flags])
        zips = {p.name: zipfile.ZipFile(p).namelist() for p in sorted((tmp_path / "out").iterdir())}
        return status, capsys.readouterr().out, zips

    return run


def test_one_drawing_of_each_view_and_variation(go):
    """A plain file with the lowest number, each variation and lettered version, an icon only where there is nothing else, and no opponents."""
    jersey, helmet = f"Football/{MSU}/Jerseys Back/2023 Maroon/2023 Maroon", f"Football/{MSU}/Helmets Front/2004 White"
    pants = f"Football/{MSU}/Pants Icon/2009 Gray/2009 Gray"
    _, out, zips = go(
        [
            f"{jersey} 1 Liberty Bowl.png",
            f"{jersey} 12.png",
            f"{jersey} 2.png",
            f"{jersey}.png",
            f"{jersey} 1 NoName.png",
            f"{helmet}/2004 White Classic Dawgs.png",
            f"{helmet}/2004 White Classic State.png",
            f"{helmet}/2004 White Classic A.png",
            f"Football/{MSU}/Helmets Icon/2004 White/2004 White.png",
            f"{pants}.png",
            "Marks/Football/Alabama/Helmets Left/2020 Crimson/2020 Crimson.png",
        ]
    )
    assert "3 pieces, 6 drawings." in out
    assert zips["previews-football-1.zip"] == [
        "index.tsv",
        f"{helmet}/2004 White Classic A.webp",
        f"{helmet}/2004 White Classic Dawgs.webp",
        f"{helmet}/2004 White Classic State.webp",
        f"{jersey} 1 NoName.webp",
        f"{jersey} 2.webp",
        f"{pants}.webp",
    ]


def test_each_helmet_type_has_its_own_drawing(go):
    """A Speedflex isn't taken for the Classic with the same bumper, and an extra number is still left out."""
    front, back = (f"Football/{MSU}/Helmets {v}/1996 Maroon/1996 Maroon" for v in ("Front", "Back"))
    _, out, zips = go(
        [
            f"{front} Classic State.png",
            f"{front} Speedflex State.png",
            f"{front} Speedflex Stacked.png",
            f"{back} Speedflex C 2.png",
            f"{back} Speedflex C 14.png",
        ]
    )
    assert "1 pieces, 4 drawings." in out
    assert zips["previews-football-1.zip"] == [
        "index.tsv",
        f"{back} Speedflex C 2.webp",
        f"{front} Classic State.webp",
        f"{front} Speedflex Stacked.webp",
        f"{front} Speedflex State.webp",
    ]


def test_zips_are_by_sport_and_size(go, monkeypatch, tmp_path):
    """A full zip starts another; a rerun of one sport replaces its own and leaves the rest."""
    files = [f"Football/{MSU}/Helmets Front/20{y} Black/20{y} Black.png" for y in (11, 12, 13)]
    files.append(f"Baseball/{MSU}/Hats Front/2011 Black/2011 Black.png")
    monkeypatch.setattr(previews, "PART", 1)
    names = ["previews-baseball-1.zip", "previews-football-1.zip", "previews-football-2.zip", "previews-football-3.zip"]
    status, out, zips = go(files)
    assert status == 0 and list(zips) == names and all(len(v) == 2 for v in zips.values())
    monkeypatch.setattr(previews, "PART", 10**9)
    before = (tmp_path / "out" / names[0]).stat().st_mtime_ns
    status, _, zips = go(files, "--sport", "football", "--team", MSU)
    assert list(zips) == names[:2] and len(zips[names[1]]) == 4
    assert (tmp_path / "out" / names[0]).stat().st_mtime_ns == before
    with zipfile.ZipFile(tmp_path / "out" / names[1]) as z:
        index = z.read("index.tsv").decode().splitlines()
        assert index[0] == "path\tsha256\tcolors" and index[1].startswith(files[0] + "\t")
        with Image.open(z.open(z.namelist()[1])) as im:
            assert im.size == (80, 60) and im.format == "WEBP"  # cropped to the drawing
    with pytest.raises(SystemExit, match="No pieces match"):
        go(files, "--team", "Nobody")


def test_a_drawing_that_is_not_the_inventorys(go):
    """Missing ones stop it before it starts; a changed one is left out and said."""
    files = [f"Football/{MSU}/Helmets Front/20{y} Black/20{y} Black.png" for y in (11, 12)]
    with pytest.raises(SystemExit, match="1 drawings are missing"):
        go(files, leave_out=files[:1])
    status, out, zips = go(files, change=files[:1])
    assert status == 1 and "Left out, as they differ from the inventory (1):\n  " + files[0] in out
    assert len(zips["previews-football-1.zip"]) == 2
    status, _, zips = go(files, change=files)
    assert status == 1 and zips == {}


def test_a_name_that_does_not_parse_stops_it(go):
    """As elements.py says it."""
    with pytest.raises(SystemExit, match="no colorway"):
        go([f"Football/{MSU}/Helmets Front/2011 Plaid/2011 Plaid.png"])


def test_colors():
    """Shades of one color are counted as one, see-through pixels not at all, and a trace is left out."""
    im = Image.new("RGBA", (100, 100), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, 99, 49), (66, 23, 36, 255))
    d.rectangle((0, 50, 99, 59), (67, 24, 36, 255))
    d.rectangle((0, 60, 99, 79), (255, 255, 255, 255))
    d.rectangle((0, 80, 99, 89), (0, 0, 255, 100))
    d.point((0, 0), (255, 180, 0, 255))
    assert previews.colors(im) == "#421724 75.0, #ffffff 25.0"
    many = Image.new("RGBA", (40, 1))
    for x in range(40):
        many.putpixel((x, 0), (0, 0, 0, 255) if x > 20 else (0, 12 * x + 10, 0, 255))
    assert len(previews.colors(many).split(", ")) == previews.COLORS


def test_a_large_drawing_is_made_smaller(tmp_path):
    """Its longer side is SIZE."""
    path = tmp_path / "x.png"
    Image.new("RGBA", (1600, 1200), (66, 23, 36, 255)).save(path)
    data, found = previews.preview(path, hashlib.sha256(path.read_bytes()).hexdigest()[:16])
    with Image.open(io.BytesIO(data)) as im:
        assert im.size == (640, 480)
    assert found == "#421724 100.0"


def test_an_empty_drawing(tmp_path):
    """A blank one is a preview of nothing, not an error."""
    path = blank(tmp_path / "x.png")
    sha = hashlib.sha256(path.read_bytes()).hexdigest()[:16]
    data, found = previews.preview(path, sha)
    assert data and found == ""


def test_the_real_inventory_has_a_drawing_of_every_piece():
    """Every piece with its own artwork is in the previews."""
    built = previews.elements.build(REPO, REPO / previews.elements.INVENTORY)
    files = previews.chosen(built, set(), set())
    assert {f["element"] for f in files} == {f["element"] for f in built["files"] if f["tree"] == "uniform"}
