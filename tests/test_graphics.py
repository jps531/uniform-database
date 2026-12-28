"""Tests for scripts/pipeline/graphics.py: reading a list, naming, choosing layouts, and drawing full-size graphics."""

import compose
import graphics
import pytest
import yaml
from helpers import REPO, art, assets_of
from PIL import Image

MSU = "Mississippi State"
FULL = [("Helmets", ("Front", "Right", "Back")), ("Jerseys", ("Front", "Back")), ("Pants", ("Front", "Left"))]


def put(project, element, *files, slots=("Helmets", "Jerseys", "Pants")):
    """Draw an element's football files, as `full` needs them, in these slots."""
    for slot, views in FULL:
        for v in views if slot in slots else ():
            for i, f in enumerate(files or (element,)):
                path = assets_of(project) / "Football" / MSU / f"{slot} {v}" / element / f"{f}.png"
                art(path, (60, 60), seed=len(element) + i)


@pytest.fixture
def go(project, tmp_path, capsys):
    """A runner: write `entries` as a list (or data/worn.yaml with --worn), run main(), and return (status, output, files made)."""
    put(project, "2025 Black"), put(project, "2012 White")

    def run(entries, *flags):
        """Run once."""
        path = project / "data" / "worn.yaml" if "--worn" in flags else tmp_path / "list.yaml"
        path.parent.mkdir(exist_ok=True)
        path.write_text(entries if isinstance(entries, str) else yaml.safe_dump(entries))
        given = [] if "--worn" in flags else [str(path)]
        capsys.readouterr()
        status = graphics.main([*given, "--root", str(project), "--out", str(tmp_path / "out"), *flags])
        made = sorted(p.relative_to(tmp_path / "out").as_posix() for p in (tmp_path / "out").rglob("*.*"))
        return status, capsys.readouterr().out, made

    return run


def look(helmet="2025 Black", jersey="2025 Black", pants="2025 Black", **more) -> dict:
    """An entry for a Mississippi State football uniform."""
    return {"team": MSU, "sport": "football", "helmet": helmet, "jersey": jersey, "pants": pants} | more


def test_a_list_with_its_team_and_sport_at_the_top(go, tmp_path):
    """Entries take the list's own team, sport and view; the graphic is compose.py's, at full size and 300 DPI."""
    text = """
    team: Mississippi State
    sport: Football
    combinations:
      - {helmet: 2025 Black, jersey: 2012 White, pants: 2025 Black}
      - {name: 'What if: 1/2', helmet: 2025 Black, jersey: 2025 Black, pants: 2025 Black, view: [full, condensed]}
    """
    status, out, made = go(text)
    folder = f"Football/{MSU}/"
    assert status == 0 and made == [
        folder + "2025 Black helmet, 2012 White jersey, 2025 Black pants full.png",
        folder + "What if 12 condensed.png",
        folder + "What if 12 full.png",
    ]
    assert "Drew 3 of 3." in out
    with Image.open(tmp_path / "out" / made[0]) as im:
        tpl = compose.Composer(REPO, "football").template("full")["output"]
        assert im.size == (tpl["width"], tpl["height"]) and im.mode == "RGBA" and round(im.info["dpi"][0]) == 300


def test_a_second_run_draws_only_what_is_missing(go, tmp_path):
    """A graphic already there is left alone, unless --overwrite; --dry-run draws nothing."""
    assert go([look()], "--dry-run")[2] == []
    _, _, made = go([look()])
    (tmp_path / "out" / made[0]).write_text("mine")
    assert "0 to draw, 1 already in" in go([look()])[1]
    assert (tmp_path / "out" / made[0]).read_text() == "mine"
    assert "Drew 1 of 1." in go([look()], "--overwrite")[1]


def test_numbers_are_text(go, project):
    """An unquoted 07 is `07`, never 7."""
    put(project, "2025 Black", "2025 Black 07", "2025 Black 7", slots=("Jerseys",))
    status, out, made = go(
        f"[{{team: {MSU}, sport: football, helmet: 2025 Black, jersey: 2025 Black, pants: 2025 Black, number: 07}}]"
    )
    assert made == [f"Football/{MSU}/2025 Black 07 full.png"] and "Drawn, but" not in out


def test_what_cannot_be_drawn_is_listed_and_the_rest_is_drawn(go, project):
    """Each entry that is wrong says why, and the others are still made."""
    (assets_of(project) / "Football" / MSU / "Jerseys Front" / "2012 White" / ".x.png.icloud").touch()
    put(project, "2020 Gray", slots=("Helmets",))
    (assets_of(project) / "Football" / MSU / "Jerseys Icon" / "2020 Gray").mkdir(parents=True)
    status, out, made = go(
        [
            look(helmet="2025 Blak"),
            look(helmet="Zzz"),
            look(jersey="2012 White"),
            look(jersey="2020 Gray", view="full"),
            look(colour="red"),
            look(**{"with": "Mayo Bowel"}),
            look(sport="curling"),
            look(team="Nobody"),
            look(team=""),
            {"team": MSU, "sport": "football", "helmet": "2025 Black", "jersey": "2025 Black"},
            {"team": MSU, "sport": "football", "number": "7"},
            {"team": MSU, "sport": "football", "jersey": "2025 Black", "view": "full"},
            look(number={"hat": "1"}),
            look(name="Good"),
        ]
    )
    assert status == 1 and made == [f"Football/{MSU}/Good full.png"]
    for line in (
        "Can't be drawn (13):",
        "1. Mississippi State: no helmet called 2025 Blak; did you mean 2025 Black?",
        "2. Mississippi State: no helmet called Zzz\n",
        "3. Mississippi State: 1 drawings of the 2012 White jersey are still in iCloud",
        "4. Mississippi State, full: jersey/front: ",
        "5. Mississippi State: unknown: colour (its pieces are helmet, jersey, pants)",
        "6. Mississippi State: no patch or variation is called Mayo Bowel",
        "7. Mississippi State: no artwork for a sport called curling",
        "8. Nobody: no football artwork for Nobody",
        "9. : no team",
        "10. Mississippi State: no layout shows exactly these pieces: name a view",
        "11. Mississippi State: name at least one of helmet, jersey, pants",
        "12. Mississippi State: it doesn't suit full",
        "13. Mississippi State: a number for hat, which it doesn't have",
    ):
        assert line in out


def test_what_was_asked_for_but_is_not_drawn_is_said(go, project):
    """A number or a patch no file has is noted; one that is there isn't."""
    put(project, "2025 Black", "2025 Black", "2025 Black 7 Mayo Bowl", slots=("Jerseys",))
    out = go([look(number="25", **{"with": "Liberty Bowl"}), look(number="7", **{"with": {"jersey": "Mayo Bowl"}})])[1]
    assert "Drawn, but (2):" in out
    assert "2025 Black 25 Liberty Bowl: no #25 is drawn, so it has no number" in out
    assert "2025 Black 25 Liberty Bowl: no drawing here has Liberty Bowl" in out


def test_a_number_for_each_piece(go, project):
    """A mix of years can take a different number on each piece; the name has the jersey's."""
    put(project, "2020 Gold", "2020 Gold 1", slots=("Helmets",))
    put(project, "2021 Gray", "2021 Gray 15", slots=("Jerseys",))
    mix = {"helmet": "2020 Gold", "jersey": "2021 Gray"}
    status, out, made = go([look(**mix, number={"helmet": "1", "jersey": "15"})])
    assert status == 0 and "Drawn, but" not in out
    assert made == [f"Football/{MSU}/2020 Gold helmet, 2021 Gray jersey, 2025 Black pants 15 full.png"]
    assert "no #15 or unnumbered file" in go([look(**mix, number="15")])[1]


def test_worn_is_narrowed_by_the_options_and_names_stay_the_same(go, project):
    """--team, --sport, --season and --element choose; looks with one name are numbered whichever are chosen."""
    put(project, "2025 Black", "2025 Black", "2025 Black 7 Heck", "2025 Black 7 Allen", slots=("Jerseys",))
    back = f"Football/{MSU}/Jerseys Back/2025 Black/2025 Black 7"
    worn = [
        look(number="7", files={"jersey back": f"{back} Allen.png"}, seasons=[2025]),
        look(number="7", files={"jersey back": f"{back} Heck.png"}, seasons=[2025], games=2),
        look(jersey="2012 White", seasons=[2012, 2014], season=2012),
    ]
    names = [
        "2012-2014 - 2025 Black helmet, 2012 White jersey, 2025 Black pants",
        "2025 - 2025 Black 7",
        "2025 - 2025 Black 7 (2)",
    ]
    listed = go(worn, "--worn", "--dry-run", "--view", "all")[1]
    assert all(f"{n} full.png" in listed for n in names)
    assert (
        "2025 - 2025 Black 7 condensed.png" in listed and "(2) condensed" not in listed
    )  # no back in it: the same drawing

    def chosen(*flags):
        """How many graphics these options leave."""
        return int(go(worn, "--worn", "--dry-run", *flags)[1].splitlines()[-1].split(" ")[0])

    assert [chosen("--season", y) for y in ("2012", "2013", "2025")] == [1, 0, 2]
    assert [chosen("--team", t) for t in (MSU, "Jones")] == [3, 0]
    assert [chosen("--sport", s) for s in ("football", "Soccer")] == [3, 0]
    assert [chosen("--element", e) for e in ("2012 White", "2025 Black")] == [1, 3]
    assert chosen("--view", "tall") == 0  # a baseball layout
    with pytest.raises(SystemExit, match="No layout is called condesed"):
        go(worn, "--worn", "--view", "condesed")
    # one left out still counts towards the number, and what is wrong with it isn't reported
    worn[0]["pants"], worn[1]["pants"] = "2012 White", "2012 White"
    worn[0]["helmet"] = worn[1]["helmet"] = "2012 White"
    worn[0]["last"], bad = "2012 Gold", look(colour="red", seasons=[2025])
    status, out, _ = go(
        [worn[0], worn[1] | {"last": "2013 Gold"}, bad], "--worn", "--dry-run", "--element", "2013 Gold"
    )
    assert status == 0 and "7 (2) full.png" in out


def test_a_graphic_is_made_once(go):
    """Two entries that come to the same drawing in the same layout make one file."""
    assert len(go([look(), look(name="Again")])[2]) == 1


def test_layouts_are_found_by_a_short_name_in_the_right_cut(project):
    """`condensed` finds each sport's own; a keeper's kit beside a team's is only in the layouts that ask for both."""
    eras = {}
    for team_files in (("Baseball", "Jerseys Front", "2015 Natural", "tq"), ("Soccer", "Jerseys Front", "2024 White", "ss"),
                       ("Soccer", "Jerseys Front", "2024 Green Keeper", "ls")):  # fmt: skip
        sport, folder, element, cut = team_files
        rel = f"{sport}/{MSU}/{folder}/{element}/{element}.png"
        art(assets_of(project) / rel, (20, 20))
        eras[rel] = cut
    maker = graphics.Maker(project)
    maker.composers = {s: compose.Composer(project, s, eras) for s in ("baseball", "soccer")}
    hat = {"hat": "2015 Natural", "jersey": "2015 Natural", "pants": "2015 Natural"}
    one = graphics.Look(MSU, "baseball", {1: compose.Kit(hat)}, "")
    assert maker.views(one, []) == ["baseball-full-tq"]
    assert maker.views(one, ["condensed", "baseball-tall"]) == ["baseball-condensed-tq", "baseball-tall-tq"]
    kits = {
        1: compose.Kit({"jersey": "2024 White", "shorts": "a"}),
        2: compose.Kit({"jersey": "2024 Green Keeper", "shorts": "a"}),
    }
    two = graphics.Look(MSU, "soccer", kits, "")
    assert maker.views(two, []) == ["soccer-full"]
    assert maker.views(two, ["combo"]) == ["soccer-combo-ls"]
    assert set(maker.views(two, ["all"])) >= {"soccer-full", "soccer-combo-ls"}


def test_a_second_kit_and_a_basketball_season_are_named(project):
    """`second` is read as its own kit; a basketball season is written across its two years."""
    (assets_of(project) / "Soccer").mkdir()
    (assets_of(project) / "Men's Basketball").mkdir()
    maker = graphics.Maker(project)
    second = {"jersey": "2024 Green Keeper", "number": "0", "player": "DeCrane"}
    it = maker.look({"team": MSU, "sport": "soccer", "jersey": "2024 White", "number": "8", "second": second})
    assert it.name == "2024 White 8 with 2024 Green Keeper 0 DeCrane"
    hoops = {"team": MSU, "sport": "Men's Basketball", "jersey": "2000 White", "season": "1999"}
    assert graphics.span(maker.look(hoops | {"seasons": ["1999"]})) == "1999-00 - "
    assert graphics.span(maker.look(hoops | {"seasons": ["1999", "2001"]})) == "1999-00 to 2001-02 - "
    assert graphics.span(maker.look(hoops)) == ""


def test_a_failure_stops_the_run_and_leaves_no_half_graphic(go, monkeypatch, tmp_path):
    """An error while drawing isn't swallowed."""

    def broken(plan):
        """Fail."""
        raise OSError("disk full")

    monkeypatch.setattr(graphics, "draw", broken)
    with pytest.raises(OSError, match="disk full"):
        go([look()])
    assert not list((tmp_path / "out").rglob("*.png"))


def test_lists_that_cannot_be_read(go, tmp_path, project):
    """Bad YAML, no combinations, no file, and neither or both of a list and --worn."""
    for text, why in (("{a: [", "isn't a list"), ("team: x", "needs a list"), ("[a, b]", "needs a list")):
        with pytest.raises(SystemExit, match=why):
            go(text)
    with pytest.raises(SystemExit, match="No list at"):
        graphics.main([str(tmp_path / "none.yaml"), "--root", str(project)])
    for argv in ([], ["x.yaml", "--worn"]):
        with pytest.raises(SystemExit) as e:
            graphics.main([*argv, "--root", str(project)])
        assert e.value.code == 2


def test_the_committed_worn_list_can_be_read():
    """Every look in data/worn.yaml names a registered team, pieces of its sport and known patches."""
    entries = graphics.read_list(REPO / graphics.WORN)
    composers = {s: compose.Composer(REPO, s) for s in {e["sport"] for e in entries}}
    teams = next(iter(composers.values())).teams
    for e in entries:
        c = composers[e["sport"]]
        for part, known in ((e, graphics.ENTRY_KEYS), (e.get("second"), graphics.KIT_KEYS)):
            if part:
                graphics.read_kit(part, [s for s in graphics.ORDER if s in c.slots], c.vocab[0], known)
        assert e["team"] in teams and e["seasons"] and int(e["games"]) > 0
