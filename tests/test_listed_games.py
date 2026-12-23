"""Tests for listed_games.py: reading a config that lists every game, everything it refuses, and loading Postgres."""

from datetime import date

import helpers
import listed_games
import pytest
import yaml
from pg import Problems

TEAMS = {
    "teams": {
        "Taylorsville": {"mshs": True},
        "Union": {"mshs": True},
        "Sacred Heart": {"mshs": True},
        "Sacred Heart Pioneers": {"aliases": ["Sacred Heart"]},
    }
}
VENUES = (
    "venues:\n  Trustmark Park: { city: Pearl, state: MS }\n  Union Field: { city: Union, state: MS, home: [Union] }\n"
)
GAMES = [
    {"date": date(2012, 4, 26), "opponent": "Union", "side": "home", "score": [2, 0], "sub_event": "Second Round", "round": "Game 1"},
    {"date": date(2012, 4, 27), "opponent": "Union", "side": "away", "score": [0, 4], "venue": "Union Field"},
    {"date": date(2012, 5, 19), "game": 1, "opponent": "Sacred Heart", "side": "home", "score": [2, 3],
     "venue": "Trustmark Park", "innings": 9},
    {"date": date(2012, 5, 19), "game": 2, "opponent": "Sacred Heart", "side": "away", "score": [3, 1],
     "venue": "Trustmark Park", "status": "suspended", "event": "Exhibition"},
]  # fmt: skip


def config(**changes) -> dict:
    """The import config, with its one season changed."""
    season = {"record": [26, 7], "coach": "Dusty Hillman", "games": GAMES, **changes}
    program = {"team": "Taylorsville", "level": "high_school", "source": "owner", "event": "MHSAA Playoffs"}
    return {"sport": "baseball", "programs": [{**program, "seasons": {2012: season}}]}


@pytest.fixture
def site(project):
    """A function that writes a config (the plain one by default) into a project with a small registry, and gives its root."""
    (project / "configs" / "teams.yaml").write_text(yaml.safe_dump(TEAMS))
    (project / "configs" / "venues.yaml").write_text(VENUES)
    (project / "configs" / "imports").mkdir(exist_ok=True)

    def write(cfg: dict | None = None):
        """Write the config; the project's root."""
        (project / listed_games.CONFIG).write_text(yaml.safe_dump(cfg or config()))
        return project

    return write


def problems(site, cfg: dict) -> list:
    """What build finds wrong with a config."""
    with pytest.raises(Problems) as e:
        listed_games.build(site(cfg))
    return e.value.lines


def test_build_reads_every_game(site):
    """Sides, scores, neutral sites, events and the stored record come from the config; a shared name is the high school."""
    result = listed_games.build(site())
    home, away, first, second = result["games"]
    assert (home["home"], home["home_score"], home["away_score"], home["neutral"]) == ("Taylorsville", 2, 0, False)
    assert (away["home"], away["home_score"], away["venue"], away["neutral"]) == ("Union", 4, "Union Field", False)
    assert (first["away"], first["neutral"], first["innings"], first["event"]) == (
        "Sacred Heart", True, 9, "MHSAA Playoffs",
    )  # fmt: skip
    assert (second["home"], second["status"], second["event"], second["game_of_day"]) == (
        "Sacred Heart", "suspended", "Exhibition", 2,
    )  # fmt: skip
    assert result["seasons"][0]["record"] == {"wins": 26, "losses": 7, "ties": 0}
    assert home["conference_game"] is False and home["seasons"] == [("Taylorsville", 2012)]


def test_a_full_season_derives_its_record(site):
    """Without a `record` the season stores none, and a game with no event may be a conference game."""
    cfg = config()
    del cfg["programs"][0]["event"], cfg["programs"][0]["seasons"][2012]["record"]
    result = listed_games.build(site(cfg))
    assert "record" not in result["seasons"][0] and result["games"][0]["conference_game"] is None
    assert listed_games.build(site(config(record=[28, 11, 1])))["seasons"][0]["record"]["ties"] == 1


def test_a_game_that_cannot_be_read(site):
    """A misspelled or missing key, a bad date, score, side or check, and an unknown opponent are all listed."""
    good = GAMES[0]
    bad = [
        {**good, "inings": 5},
        {k: v for k, v in good.items() if k != "score"},
        {**good, "score": "2-0"},
        {**good, "side": "road"},
        {**good, "opponent": "Nobody"},
        {**good, "checked": ["weather"]},
    ]
    where = "Taylorsville 2012-04-26 vs. Union: "
    assert problems(site, config(games=bad)) == [
        where + "unknown inings.",
        where + "no score.",
        where + "give a date, and a score as [ours, theirs].",
        where + "side 'road' is not home or away.",
        "Taylorsville 2012-04-26 vs. Nobody: the opponent is not in configs/teams.yaml.",
        where + "`checked` 'weather' is not one of home, day, score, overtimes, innings.",
    ]


def test_seasons_and_programs_that_do_not_fit(site):
    """A record the games contradict or that isn't one, days numbered wrong, unknown keys, and a program with no source."""
    assert problems(site, config(record=[0, 7])) == [
        "Taylorsville 2012: the record has 0 win(s), but the games listed have 1."
    ]
    assert "`record` is [wins, losses]" in problems(site, config(record="26-7"))[0]
    twice = problems(site, config(games=[GAMES[0], GAMES[0]]))
    assert twice == ["Taylorsville 2012-04-26: 2 game(s) listed, numbered None, None."]
    assert "numbered 2" in problems(site, config(games=[GAMES[3]]))[0]
    assert problems(site, config(coaches="X")) == ["Taylorsville 2012: unknown coaches."]
    cfg = config()
    del cfg["programs"][0]["source"]
    assert problems(site, cfg) == ["Taylorsville: give a team in configs/teams.yaml, and its `source`."]


def test_the_shared_checks_run(site):
    """A game game_checks.py doubts stops the import until it is `checked`."""
    short = {**GAMES[0], "score": [10, 0], "innings": 1}
    assert "ended after 1 of 7 innings" in problems(site, config(games=[short]))[0]
    assert listed_games.build(site(config(games=[{**short, "checked": ["innings"]}])))["games"]


def test_main(site, capsys):
    """check reports; a problem exits 1; load rolls back without --apply."""
    root = str(site())
    assert listed_games.main(["check", "--root", root]) == 0
    assert "Taylorsville baseball: 1 season(s), 4 game(s): 1-2-0," in capsys.readouterr().out
    site(config(record=[0, 0]))
    assert listed_games.main(["check", "--root", root]) == 1
    assert "2 problem(s) to settle" in capsys.readouterr().out


def test_load(site, database, capsys):
    """A dry run writes nothing; --apply writes each game once, with the season's stored record, and can run again."""
    args = ["load", "--root", str(site()), "--database-url", database]
    assert listed_games.main(args) == 0 and "Dry run" in capsys.readouterr().out
    assert helpers.rows(database, "SELECT count(*) FROM games") == [(0,)]
    assert listed_games.main([*args, "--apply"]) == 0 and "games inserted: 4" in capsys.readouterr().out
    assert listed_games.main([*args, "--apply"]) == 0 and "games inserted: 0" in capsys.readouterr().out
    assert helpers.rows(database, "SELECT schedule_complete, wins, losses, ties FROM seasons") == [(False, 26, 7, 0)]
    assert helpers.rows(database, "SELECT game_of_day, status::text, innings FROM games WHERE neutral_site ORDER BY 1") == [
        (1, "final", 9), (2, "suspended", None),
    ]  # fmt: skip
