"""Tests for scripts/migration/rename_team.py: planning, merging, swaps and every refusal, on a small registry."""

import pytest
import rename_team
from helpers import main, override_configs

REGISTRY = {
    "teams": {
        "Arkansas State": {"aliases": ["Arkanas State"]},
        "St. Andrew's": {"aliases": ["St Andrew's"]},
        "Louisville": {"aliases": ["Louisville Wildcats"]},
        "Louisville Cardinals": {"aliases": ["Louisville"]},
        "Testers": {"aliases": ["Old Testers"]},
    }
}


@pytest.fixture
def teams(project):
    """The project with the small registry above in place of the real one."""
    override_configs(project, {"teams.yaml": REGISTRY})
    return project


def put(assets, rel: str, data: bytes = b"x") -> None:
    """Write a file of `data` at `rel` under the artwork root."""
    p = assets / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)


def tree(assets) -> set:
    """Every file under the artwork root, relative to it."""
    return {p.relative_to(assets).as_posix() for p in assets.rglob("*") if p.is_file()}


HL = "Helmets Left/2020 Red/2020 Red Speedflex.png"


def test_dry_run_changes_nothing(teams, assets, monkeypatch):
    """Without --apply the plan is printed and no file moves."""
    put(assets, f"Marks/Football/Arkanas State/{HL}")
    before = tree(assets)
    out = main(monkeypatch, rename_team, "Arkanas State", "Arkansas State")
    assert "Arkanas State -> Arkansas State\n  Marks/Football: 1 files moved" in out
    assert "DRY RUN: 1 files would move" in out
    assert tree(assets) == before


def test_apply_moves_and_cleans_up(teams, assets, monkeypatch):
    """--apply moves every file in Marks and Venues, deletes .DS_Store and removes the emptied folders."""
    put(assets, f"Marks/Football/Arkanas State/{HL}")
    put(assets, "Marks/Football/Arkanas State/.DS_Store")
    put(assets, "Marks/Baseball/Arkanas State/Hats Front/Red/Red.png")
    put(assets, "Venues/Football/Arkanas State/Fields Full/2020.png")
    out = main(monkeypatch, rename_team, "Arkanas State", "Arkansas State", "--apply")
    assert "Moved 3 files" in out
    assert tree(assets) == {
        f"Marks/Football/Arkansas State/{HL}",
        "Marks/Baseball/Arkansas State/Hats Front/Red/Red.png",
        "Venues/Football/Arkansas State/Fields Full/2020.png",
    }
    assert not (assets / "Marks/Football/Arkanas State").exists()


def test_merge_drops_identical_and_refuses_conflicts(teams, assets, monkeypatch):
    """Merging into an existing folder drops byte-identical files and refuses a differing one."""
    put(assets, "Marks/Football/St Andrew's/Helmets Left/2011 Navy/2011 Navy Speed.png", b"a")
    put(assets, "Marks/Football/St. Andrew's/Helmets Left/2011 Navy/2011 Navy Speed.png", b"a")
    put(assets, "Marks/Football/St Andrew's/Helmets Left/2012 Navy/2012 Navy Speed.png", b"b")
    put(assets, "Marks/Football/St. Andrew's/Helmets Left/2019 Navy/2019 Navy Speed.png", b"c")
    out = main(monkeypatch, rename_team, "St Andrew's", "St. Andrew's", "--apply")
    assert "1 files merged into the existing folder, 1 identical already there" in out
    assert tree(assets) == {
        "Marks/Football/St. Andrew's/Helmets Left/2011 Navy/2011 Navy Speed.png",
        "Marks/Football/St. Andrew's/Helmets Left/2012 Navy/2012 Navy Speed.png",
        "Marks/Football/St. Andrew's/Helmets Left/2019 Navy/2019 Navy Speed.png",
    }

    put(assets, "Marks/Football/St Andrew's/Helmets Left/2019 Navy/2019 Navy Speed.png", b"different")
    with pytest.raises(SystemExit, match="1 conflicts: nothing renamed"):
        main(monkeypatch, rename_team, "St Andrew's", "St. Andrew's", "--apply")
    assert (assets / "Marks/Football/St Andrew's/Helmets Left/2019 Navy/2019 Navy Speed.png").exists()


def test_swap_in_order(teams, assets, monkeypatch):
    """Two pairs run in order: the college moves aside, then the high school takes the plain name."""
    put(assets, f"Marks/Football/Louisville/{HL}", b"cardinals")
    put(assets, "Marks/Baseball/Louisville/Hats Front/Red/Red.png", b"hat")
    put(assets, f"Marks/Football/Louisville Wildcats/{HL}", b"wildcats")
    argv = ["Louisville", "Louisville Cardinals", "Louisville Wildcats", "Louisville"]
    dry = main(monkeypatch, rename_team, *argv)
    assert "DRY RUN: 3 files would move" in dry
    assert "Louisville Wildcats -> Louisville\n  Marks/Football: 1 files moved" in dry
    main(monkeypatch, rename_team, *argv, "--apply")
    assert (assets / f"Marks/Football/Louisville Cardinals/{HL}").read_bytes() == b"cardinals"
    assert (assets / "Marks/Baseball/Louisville Cardinals/Hats Front/Red/Red.png").read_bytes() == b"hat"
    assert (assets / f"Marks/Football/Louisville/{HL}").read_bytes() == b"wildcats"
    assert not (assets / "Marks/Football/Louisville Wildcats").exists()
    assert not (assets / "Marks/Baseball/Louisville").exists()


def test_nothing_to_rename(teams, assets, monkeypatch):
    """A pair with no folders says so and moves nothing."""
    out = main(monkeypatch, rename_team, "Arkanas State", "Arkansas State")
    assert "nothing under Marks/ or Venues/ is named 'Arkanas State'" in out
    assert "DRY RUN: 0 files would move" in out


@pytest.mark.parametrize(
    ("argv", "message"),
    [
        (["Arkanas State"], "Names come in pairs"),
        (["Arkanas State", "Nowhere"], "'Nowhere' is not a team"),
        (["Arkansas", "Arkansas State"], "'Arkansas' is not an alias of 'Arkansas State'"),
    ],
)
def test_bad_pairs(teams, assets, monkeypatch, argv, message):
    """Odd names, an unregistered NEW and an OLD that is not NEW's alias all exit before planning."""
    with pytest.raises(SystemExit, match=message):
        main(monkeypatch, rename_team, *argv)


def test_refuses_uniform_data(teams, assets, monkeypatch):
    """A team with a sport tree is renamed by hand."""
    put(assets, "Football/Old Testers/Jerseys Front/2020 Maroon/2020 Maroon.png")
    put(assets, "temp/Old Testers/x.png")
    with pytest.raises(SystemExit, match=r"has uniform data \(Football/Old Testers\)"):
        main(monkeypatch, rename_team, "Old Testers", "Testers")


def test_refuses_icloud_placeholders(teams, assets, monkeypatch, capsys):
    """An evicted iCloud file is reported as a conflict: download first."""
    put(assets, "Marks/Football/Arkanas State/Helmets Left/2020 Red/.2020 Red Speedflex.png.icloud")
    with pytest.raises(SystemExit, match="1 conflicts"):
        main(monkeypatch, rename_team, "Arkanas State", "Arkansas State", "--apply")
    assert "an iCloud placeholder; download it first" in capsys.readouterr().out


def test_apply_stops_if_a_target_appears(assets):
    """A destination created between planning and applying stops the run rather than overwrite it."""
    put(assets, "Marks/Football/A/x.png")
    put(assets, "Marks/Football/B/x.png")
    with pytest.raises(SystemExit, match="appeared since planning"):
        rename_team.apply(assets, [("A", "B")], [("move", "Marks/Football/A/x.png", "Marks/Football/B/x.png")])


def test_glob_escape():
    """Glob metacharacters in a team name are bracketed."""
    assert rename_team.glob_escape("A*B?[C]") == "A[*]B[?][[]C]"
