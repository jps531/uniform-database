"""Tests for scripts/database/worn.py: the looks it finds in the games, and the file it writes."""

import datetime as dt

import graphics
import worn
from helpers import REPO

KIT = {"pants": "2012 White", "jersey": "2012 Maroon", "helmet": "2012 Maroon"}


def game(
    n,
    season=2012,
    team="Mississippi State",
    sport="football",
    els=KIT,
    number="10",
    keeper=(None, None, None, None),
    files=None,
    tokens=None,
):
    """One row of pictures.LOOKS."""
    return (n, 1, team, sport, season, dt.date(season, 9, n), 1, els, number, "Tyler Russell", *keeper, files, tokens)


def test_games_that_look_alike_are_one_look():
    """Counted, with every season and the first and last day; a patch makes another."""
    patch = [[False, "jersey", "Liberty Bowl"]]
    rows = [game(1), game(8), game(2, 2013), game(9, 2013, tokens=patch), game(15, 2013, number=None)]
    found = worn.looks(rows, REPO)
    assert [(e["seasons"], e["games"], e["first"], e["last"]) for e in found] == [
        ([2012, 2013], 3, "2012-09-01", "2013-09-02"),
        ([2013], 1, "2013-09-09", "2013-09-09"),
        ([2013], 1, "2013-09-15", "2013-09-15"),
    ]
    assert list(found[0])[:7] == ["team", "sport", "helmet", "jersey", "pants", "number", "player"]
    assert found[0]["player"] == "Russell" and found[1]["with"] == {"jersey": ["Liberty Bowl"]}


def test_a_helmet_shell_of_another_season_is_another_look():
    """Mississippi State went to Speedflex in 2015, so the same pieces look different after it."""
    assert [e["season"] for e in worn.looks([game(1, 2014), game(1, 2015), game(2, 2016)], REPO)] == [2014, 2015]


def test_a_keepers_kit_is_beside_the_teams_and_by_itself():
    """Two looks, the keeper's own files in its own."""
    files = [[True, "jersey", "front", "a.png"], [False, "jersey", "back", "b.png"]]
    keeper = (2, {"jersey": "2017 Green Keeper"}, "0", None)
    found = worn.looks([game(1, sport="soccer", els={"jersey": "2016 Black"}, keeper=keeper, files=files)], REPO)
    second = {"jersey": "2017 Green Keeper", "number": "0", "files": {"jersey front": "a.png"}}
    assert found[0]["second"] == second and found[0]["files"] == {"jersey back": "b.png"}
    assert {k: found[1][k] for k in second} == second and "second" not in found[1]


class Fake:
    """A connection and cursor that returns set rows."""

    def __init__(self, rows):
        """Keep the rows."""
        self.rows = rows

    def __enter__(self):
        """Itself."""
        return self

    def __exit__(self, *_):
        """Nothing to close."""

    def cursor(self):
        """Itself."""
        return self

    def execute(self, _):
        """Itself."""
        return self

    def fetchall(self):
        """The rows."""
        return self.rows


def test_main_writes_what_graphics_reads(project, capsys):
    """A dry run writes nothing; --apply writes the file; again changes nothing; graphics.py reads it back."""

    def run(*flags):
        """Run once with one game; return what it printed."""
        assert worn.main(["--root", str(project), "--database-url", "x", *flags], lambda url: Fake([game(1)])) == 0
        return capsys.readouterr().out

    path = project / worn.WORN
    assert "1 looks in 1 games" in run() and not path.exists()
    assert "commit it" in run("--apply") and "0 lines new or changed, 0 gone" in run("--apply")
    entry = graphics.read_list(path)[0]
    assert entry["number"] == "10" and entry["seasons"] == ["2012"] and entry["helmet"] == "2012 Maroon"
