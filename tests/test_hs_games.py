"""Tests for hs_games.py: matching legacy games to AHSFHS's, settling differences, and loading Postgres.

Synthetic throughout: a small teams.yaml and import config in a throwaway
project, dump files written here, and AHSFHS pages built by test_ahsfhs's
helpers. The load tests need a Postgres server: TEST_DATABASE_URL names one
(CI runs a service; locally, any server you can create databases on). Each
test gets a new database with db/migrations applied, dropped afterwards.
Without TEST_DATABASE_URL those tests skip, and the coverage gate notices.
"""

from datetime import date
from pathlib import Path

import ahsfhs
import helpers
import hs_games
import pytest
import yaml
from test_ahsfhs import PLAYOFFS, page, row

TEAMS = {
    "teams": {
        "Raleigh": {"mshs": True},
        "Taylorsville": {"mshs": True},
        "Mize": {"mshs": True, "aliases": ["Mize HS"]},
        "Amory": {"mshs": True},
        "Bay Springs": {"mshs": True},
        "Heidelberg": {"mshs": True},
        "Wayne County": {"mshs": True},
        "Bailey Magnet": {"mshs": True, "engine": False, "aliases": ["Bailey"]},
        "Alabama": None,
    }
}

CONFIG = {
    "sport": "football",
    "through": 2024,
    "programs": [
        {"team": "Raleigh", "schema": "raleightabledata"},
        {"team": "Taylorsville", "schema": "taylorsvilletabledata"},
    ],
    "decisions": [
        {"team": "Raleigh", "date": date(2019, 9, 6), "opponent": "Mize HS", "field": "score", "keep": "legacy"},
        {"team": "Raleigh", "date": date(2019, 9, 12), "opponent": "Bay Springs", "field": "date", "keep": "legacy"},
        {"team": "Raleigh", "date": date(2019, 9, 12), "opponent": "Bay Springs", "field": "side", "keep": "legacy"},
        {"team": "Taylorsville", "date": date(2019, 10, 9), "opponent": "Mize", "field": "side", "keep": "legacy"},
        {"team": "Taylorsville", "date": date(2019, 10, 20), "opponent": "Amory", "field": "missing", "keep": "legacy"},
        {"team": "Taylorsville", "date": date(2019, 11, 1), "opponent": "Mize", "field": "missing", "keep": "ahsfhs"},
        {"team": "Taylorsville", "date": date(2019, 8, 2), "opponent": "Bailey", "field": "date", "keep": "ahsfhs"},
    ],
    "games": [
        {"team": "Raleigh", "date": date(2019, 9, 12), "opponent": "Bay Springs", "venue": "Wayne County"},
        {"team": "Taylorsville", "date": date(2019, 10, 2), "opponent": "Heidelberg", "score": [12, 0]},
        {
            "team": "Taylorsville",
            "date": date(2019, 10, 9),
            "opponent": "Mize",
            "venue": "Wayne County",
            "checked": ["home"],
        },
        {"team": "Bailey Magnet", "date": date(2019, 8, 1), "opponent": "Taylorsville", "score": [0, 12]},
        {"team": "Raleigh", "date": date(2019, 11, 8), "opponent": "Amory", "venue": "Amory Stadium"},
    ],
    "venues": {
        "Amory Stadium": {
            "city": "Amory",
            "state": "MS",
            "latitude": 34.0,
            "longitude": -88.5,
            "home_team": "Amory",
            "engine_location": 7,
        }
    },
}

GAME_COLUMNS = [
    "gameID",
    "yr",
    "gameday",
    "opponentName",
    "result",
    "points_for",
    "points_against",
    "location",
    "comboID",
]


def sql_value(v) -> str:
    """One Python value as mysqldump writes it."""
    if v is None:
        return "NULL"
    if isinstance(v, str):
        return "'" + v.replace("\\", "\\\\").replace("'", "\\'") + "'"
    return str(v)


def dump_file(folder: Path, schema: str, seasons: list, games: list) -> None:
    """Write one schema's dump file with its season and game tables."""
    season_cols = ["yr", "head_coach", "wins", "losses"]
    parts = []
    for table, cols, rows in (("season", season_cols, seasons), ("game", GAME_COLUMNS, games)):
        body = ",\n".join(f"  `{c}` text" for c in cols)
        parts.append(f"CREATE TABLE `{table}` (\n{body}\n) ENGINE=InnoDB;")
        if rows:
            values = ",".join("(" + ",".join(sql_value(v) for v in r) + ")" for r in rows)
            parts.append(f"INSERT INTO `{table}` VALUES {values};")
    (folder / f"dump-{schema}-202612171821.sql").write_text("\n".join(parts) + "\n")


@pytest.fixture
def site(project, tmp_path) -> dict:
    """A project with the small registry and import config, a dump folder and cached AHSFHS pages."""
    (project / "configs" / "teams.yaml").write_text(yaml.safe_dump(TEAMS))
    with (project / "configs" / "venues.yaml").open("a") as venues:
        venues.write("  Amory Stadium: { city: Amory, state: MS, home: [Amory] }\n")
    (project / "configs" / "imports").mkdir(exist_ok=True)
    (project / hs_games.CONFIG).write_text(yaml.safe_dump(CONFIG))
    dump = tmp_path / "dump"
    dump.mkdir()
    dump_file(
        dump,
        "raleightabledata",
        [(2019, "Coach R", 3, 1), (2025, "Coach R", 0, 0)],
        [
            (1, 2019, "2019-08-29", "Taylorsville", "Loss", 8, 36, "home", 1),
            (2, 2019, "2019-09-06", "Mize HS", "Win", 21, 10, "road", 1),
            (3, 2019, "2019-09-12", "Bay Springs", "Win", 7, 6, "neutral", 1),
            (4, 2019, "2019-11-08", "Amory", "Loss", 0, 42, "playoffsSouthState", 1),
            (5, 2025, "2025-08-29", "Amory", "Win", 1, 0, "home", 1),
        ],
    )
    dump_file(
        dump,
        "taylorsvilletabledata",
        [(2019, None, 5, 0)],
        [
            (1, 2019, "2019-08-29", "Raleigh", "Win", 36, 8, "road", 1),
            (2, 2019, "2019-10-09", "Mize", "Win", 7, 0, "home", 1),
            (3, 2019, "2019-10-20", "Amory", "Win", 14, 7, "playoffsThirdRound", 1),
            (4, 2019, "2019-11-01", "Mize", "Win", 3, 0, "road", 1),
            (5, 2019, "2019-08-02", "Bailey", "Win", 30, 0, "home", 1),
        ],
    )
    cache = project / ahsfhs.CACHE
    cache.mkdir(parents=True)
    ahsfhs.page_path(cache, "Raleigh", 2019).write_text(
        page(
            2019,
            row("Thu., Aug. 29", "vs.", "Taylorsville", 8, 36, "L"),
            row("Fri., Sep. 6", "@", "Mize", 21, 14, "W", star=True),
            row("Fri., Sep. 13", "vs.", "Bay Springs", 7, 6, "W (OT)"),
            PLAYOFFS,
            row("Fri., Nov. 8", "@", "Amory", 0, 42, "L", site="Amory", note="1st Round Playoffs"),
        )
    )
    ahsfhs.page_path(cache, "Taylorsville", 2019).write_text(
        page(
            2019,
            row("Thu., Aug. 1", "vs.", "Bailey", 30, 0, "#Won"),
            row("Thu., Aug. 29", "@", "Raleigh", 36, 8, "W"),
            row("Wed., Oct. 2", "vs.", "Heidelberg", 1, 0, "#Won", site="Laurel", star=True),
            row("Wed., Oct. 9", "@", "Mize", 7, 0, "W", star=True),
        )
    )
    return {"root": project, "dump": dump, "cache": cache}


def by_date(result: dict) -> dict:
    """The built games keyed by date."""
    return {g["date"]: g for g in result["games"]}


def test_build_settles_every_difference(site):
    """Matched games take AHSFHS's facts except where a decision keeps the legacy one; extras apply; 2025 is skipped."""
    result = hs_games.build(site["root"], site["dump"], site["cache"])
    games = by_date(result)
    assert sorted(games) == [
        date(2019, 8, 1), date(2019, 8, 29), date(2019, 9, 6), date(2019, 9, 12),
        date(2019, 10, 2), date(2019, 10, 9), date(2019, 10, 20), date(2019, 11, 8),
    ]  # fmt: skip
    shared = games[date(2019, 8, 29)]
    assert (shared["home"], shared["home_score"], shared["away"], shared["away_score"]) == (
        "Raleigh",
        8,
        "Taylorsville",
        36,
    )
    assert shared["legacy"] == [("raleightabledata", 1, "Taylorsville"), ("taylorsvilletabledata", 1, "Raleigh")]
    assert shared["seasons"] == [("Raleigh", 2019), ("Taylorsville", 2019)]
    mize = games[date(2019, 9, 6)]
    assert (mize["home"], mize["home_score"], mize["away_score"], mize["conference_game"]) == ("Mize", 10, 21, True)
    bay = games[date(2019, 9, 12)]
    assert (bay["home"], bay["neutral"], bay["venue"], bay["overtimes"]) == ("Raleigh", True, "Wayne County", 1)
    forfeit = games[date(2019, 10, 2)]
    assert (forfeit["forfeit"], forfeit["home_score"], forfeit["away_score"]) == (True, 12, 0)
    assert games[date(2019, 10, 9)]["home"] == "Taylorsville"
    alone = games[date(2019, 10, 20)]
    assert (alone["source"], alone["neutral"], alone["home"], alone["playoffs"]) == ("legacy", True, "Amory", False)
    playoff = games[date(2019, 11, 8)]
    assert (playoff["round"], playoff["sub_event"], playoff["playoffs"]) == ("First Round", None, True)
    assert (playoff["site"], playoff["venue"]) == ("Amory", "Amory Stadium")
    assert result["venues"]["Amory Stadium"]["engine_location"] == 7
    bailey = games[date(2019, 8, 1)]
    assert (bailey["home_score"], bailey["away"], bailey["away_score"], bailey["legacy"][0][2]) == (
        12,
        "Bailey Magnet",
        0,
        "Bailey",
    )
    assert result["seasons"] == [
        {"team": "Raleigh", "year": 2019, "coach": "Coach R"},
        {"team": "Taylorsville", "year": 2019, "coach": None},
    ]
    assert result["notes"] == [
        "Raleigh 2019: the legacy database stored 3-1; the games give 2-2.",
        "2019-10-02 Heidelberg at Taylorsville: AHSFHS gives the site as Laurel; no venue is loaded.",
    ]


def test_quarterfinals_are_the_round_before_the_semifinals():
    """The third round of five or the second of four; a season whose rounds don't fit its bracket is listed."""

    def named(rounds: list, four: bool) -> tuple:
        """The rounds as named, and the problems."""
        views, problems = [{"round": r} for r in rounds], []
        hs_games.name_rounds(views, "Raleigh", 2019, four, problems)
        return [v["round"] for v in views], problems

    five = [None, "First Round", "Second Round", "Third Round", "Semifinals", "Championship Game"]
    assert named(five, False) == ([*five[:3], "Quarterfinals", *five[4:]], [])
    assert named(["First Round", "Second Round", "Semifinals"], True) == (
        ["First Round", "Quarterfinals", "Semifinals"], [],
    )  # fmt: skip
    assert named(["First Round", "Second Round"], False)[0] == ["First Round", "Second Round"]
    assert named(["Second Round", "Third Round"], True)[1] == [
        "Raleigh 2019: a third round, but `four_rounds` lists the season."
    ]
    assert "in the last rounds with no Quarterfinals" in named(["Second Round", "Semifinals"], False)[1][0]


def test_unsettled_problems_are_listed_together(site):
    """Without decisions, every difference is listed, plus unknown names, rounds, a missing page and stale entries."""
    cfg = dict(CONFIG, decisions=[CONFIG["decisions"][0], {**CONFIG["decisions"][0], "date": date(2019, 1, 1)}])
    cfg["games"] = CONFIG["games"] + [{"team": "Raleigh", "date": date(2019, 1, 1), "opponent": "Mize", "venue": "X"}]
    cfg["venues"] = {**CONFIG["venues"], "Nowhere Field": {"home_team": "Nowhere High"}, "Plain Field": None}
    cfg["programs"] = CONFIG["programs"] + [{"team": "Mize", "schema": "mizetabledata"}]
    (site["root"] / hs_games.CONFIG).write_text(yaml.safe_dump(cfg))
    dump_file(
        site["dump"],
        "mizetabledata",
        [(2019, None, 0, 0)],
        [(1, 2019, "2019-09-06", "Nowhere High", "Loss", 0, 1, "home", 1)],
    )
    text = ahsfhs.page_path(site["cache"], "Raleigh", 2019).read_text()
    text = text.replace(">Amory<", ">Unknown U<").replace("Team=Amory", "Team=Unknown U")
    text = text.replace("Fri., Nov. 8", "Fri., Nov. 15").replace(
        PLAYOFFS, PLAYOFFS + row("Fri., Nov. 8", "@", "Amory", 0, 42, "L", note="Bowl Game")
    )
    ahsfhs.page_path(site["cache"], "Raleigh", 2019).write_text(text)
    with pytest.raises(hs_games.Problems) as e:
        hs_games.build(site["root"], site["dump"], site["cache"])
    lines = e.value.lines
    assert "AHSFHS Raleigh 2019: opponent 'Unknown U' is not in configs/teams.yaml." in lines
    assert "AHSFHS Raleigh 2019: unknown round 'Bowl Game'." in lines
    assert "No AHSFHS page for Mize 2019: run `hs_games.py fetch` first." in lines
    assert (
        "Raleigh 2019-09-12 vs. Bay Springs: date is 2019-09-12 in the legacy database, 2019-09-13 on AHSFHS." in lines
    )
    assert "Raleigh 2019-09-12 vs. Bay Springs: side is neutral in the legacy database, home on AHSFHS." in lines
    assert "Raleigh 2019-11-08 vs. Amory: in the legacy database, not on AHSFHS." in lines
    assert "Decision for Raleigh 2019-01-01 vs. Mize HS (score) matched no difference." in lines
    assert "Game entry for Raleigh 2019-01-01 vs. Mize matches no game." in lines
    assert "Game entry for Raleigh 2019-01-01: venue 'X' is not in `venues` or configs/teams.yaml." in lines
    assert "Venue Nowhere Field: home team is not in configs/teams.yaml." in lines


def test_unknown_legacy_opponent(site):
    """A legacy opponent missing from teams.yaml is a problem, named with its schema and id."""
    teams = {"teams": {k: v for k, v in TEAMS["teams"].items() if k != "Heidelberg"}}
    (site["root"] / "configs" / "teams.yaml").write_text(yaml.safe_dump(teams))
    with pytest.raises(hs_games.Problems) as e:
        hs_games.build(site["root"], site["dump"], site["cache"])
    assert "AHSFHS Taylorsville 2019: opponent 'Heidelberg' is not in configs/teams.yaml." in e.value.lines
    dump_file(
        site["dump"],
        "taylorsvilletabledata",
        [(2019, None, 0, 0)],
        [(9, 2019, "2019-10-02", "Heidelberg", "Win", 1, 0, "home", 1)],
    )
    with pytest.raises(hs_games.Problems) as e:
        hs_games.build(site["root"], site["dump"], site["cache"])
    assert "taylorsvilletabledata game 9: opponent 'Heidelberg' is not in configs/teams.yaml." in e.value.lines


def test_tracked_teams_must_agree(site):
    """The two pages of a game between tracked teams must tell the same story."""
    path = ahsfhs.page_path(site["cache"], "Taylorsville", 2019)
    path.write_text(path.read_text().replace("&nbsp;36&nbsp;", "&nbsp;35&nbsp;"))
    with pytest.raises(hs_games.Problems) as e:
        hs_games.build(site["root"], site["dump"], site["cache"])
    assert "Raleigh and Taylorsville disagree about their game of 2019-08-29." in e.value.lines


def test_pair_falls_back_to_the_score():
    """Far apart dates still match on the same opponent and score; otherwise the legacy game is unmatched."""
    g = {"date": date(2014, 9, 22), "opponent": "Poplarville", "score": (6, 31)}
    w = {"date": date(2014, 8, 22), "opponent": "Poplarville", "points_for": 6, "points_against": 31}
    assert hs_games.pair([g], [w]) == ([(g, w)], [])
    assert hs_games.pair([g], [{**w, "points_for": 7}]) == ([], [g])


def test_bad_decision_is_refused(site):
    """A decision with an unknown field or keep is a problem before anything else runs."""
    cfg = dict(CONFIG, decisions=[{**CONFIG["decisions"][0], "keep": "both"}])
    (site["root"] / hs_games.CONFIG).write_text(yaml.safe_dump(cfg))
    with pytest.raises(hs_games.Problems, match="1 problem"):
        hs_games.load_config(site["root"])


def test_bad_venue_is_refused(site):
    """A venue with a key the load doesn't know is a problem before anything else runs."""
    cfg = dict(CONFIG, venues={"Somewhere": {"capacity": 9000}})
    (site["root"] / hs_games.CONFIG).write_text(yaml.safe_dump(cfg))
    with pytest.raises(hs_games.Problems) as e:
        hs_games.load_config(site["root"])
    assert e.value.lines == [
        "Venue Somewhere: keys must be among city, engine_location, home_team, latitude, longitude, state."
    ]


def run(site, *args, **kw) -> int:
    """hs_games.main with --root and --dump."""
    return hs_games.main([*args, "--dump", str(site["dump"]), "--root", str(site["root"])], **kw)


def test_main_check_and_problems(site, capsys):
    """check prints the summary; problems are listed and exit 1."""
    assert run(site, "check") == 0
    out = capsys.readouterr().out
    assert "2 seasons and 8 games." in out and "note: Raleigh 2019" in out
    cfg = dict(CONFIG, decisions=[{**CONFIG["decisions"][0], "keep": "both"}])
    (site["root"] / hs_games.CONFIG).write_text(yaml.safe_dump(cfg))
    assert run(site, "check") == 1
    assert "1 problem(s) to settle" in capsys.readouterr().out


def test_main_fetch(site, monkeypatch, capsys):
    """fetch asks for every legacy season through `through`, from each program's dump."""
    asked = []
    monkeypatch.setattr(ahsfhs, "fetch", lambda cache, pages: asked.extend(pages) or 1)
    assert run(site, "fetch") == 0
    assert asked == [("Raleigh", 2019), ("Taylorsville", 2019)]
    assert "Fetched 1 page(s)" in capsys.readouterr().out


def test_load_needs_a_database(site, monkeypatch):
    """load without DATABASE_URL or --database-url exits with a message."""
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(SystemExit, match="DATABASE_URL"):
        run(site, "load")


# ------------------------------------------------------------------ Postgres


GAMES = """
SELECT g.played_on, th.name, h.score, ta.name, a.score, g.neutral_site, v.name, g.forfeit, g.overtimes,
       g.event, g.sub_event, g.round, g.source, hs.year_start, aws.year_start
FROM games g
JOIN appearances h ON h.game_id = g.id AND h.side = 'home' JOIN teams th ON th.id = h.team_id
JOIN appearances a ON a.game_id = g.id AND a.side = 'away' JOIN teams ta ON ta.id = a.team_id
LEFT JOIN venues v ON v.id = g.venue_id
LEFT JOIN seasons hs ON hs.id = h.season_id LEFT JOIN seasons aws ON aws.id = a.season_id
ORDER BY g.played_on
"""


def test_load_dry_run_then_apply_twice(site, database, capsys):
    """A dry run writes nothing; --apply writes; a second --apply updates the same games."""
    assert run(site, "load") == 0
    assert "Dry run" in capsys.readouterr().out
    assert helpers.rows(database, "SELECT count(*) FROM games") == [(0,)]
    assert run(site, "load", "--apply") == 0
    assert "games inserted: 8" in capsys.readouterr().out
    first = helpers.rows(database, GAMES)
    assert run(site, "load", "--apply") == 0
    out = capsys.readouterr().out
    assert "games inserted: 0" in out and "games updated: 8" in out
    assert helpers.rows(database, GAMES) == first
    assert first[1] == (
        date(2019, 8, 29),
        "Raleigh",
        8,
        "Taylorsville",
        36,
        False,
        None,
        False,
        0,
        None,
        None,
        None,
        "ahsfhs",
        2019,
        2019,
    )
    assert first[3][:9] == (date(2019, 9, 12), "Raleigh", 7, "Bay Springs", 6, True, "Wayne County", False, 1)
    assert first[7][9:13] == ("MHSAA Playoffs", None, "First Round", "ahsfhs")
    assert helpers.rows(database, "SELECT count(*) FROM teams") == [(len(TEAMS["teams"]),)]
    assert helpers.rows(database, "SELECT count(*), count(game_id) FROM legacy_rows WHERE \"table\" = 'game'") == [
        (9, 8)
    ]
    assert helpers.rows(database, "SELECT t.name, s.schedule_complete, c.name FROM seasons s JOIN programs p ON p.id = s.program_id "
                "JOIN teams t ON t.id = p.team_id LEFT JOIN season_coaches sc ON sc.season_id = s.id "
                "LEFT JOIN coaches c ON c.id = sc.coach_id ORDER BY 1") == [("Raleigh", True, "Coach R"), ("Taylorsville", True, None)]  # fmt: skip
    assert helpers.rows(
        database,
        "SELECT v.name, v.city, v.state, v.latitude, v.longitude, t.name, v.engine_location_id "
        "FROM venues v JOIN teams t ON t.id = v.home_team_id ORDER BY 1",
    ) == [
        ("Amory Stadium", "Amory", "MS", 34.0, -88.5, "Amory", 7),
        ("Wayne County", None, None, None, None, "Wayne County", None),
    ]
    assert helpers.rows(database, "SELECT alias FROM team_aliases ORDER BY 1") == [("Bailey",), ("Mize HS",)]


def test_a_rerun_keeps_what_each_team_wore_and_swaps_sides(site, database, capsys):
    """Appearances are updated in place, keeping their combinations; a game whose sides have swapped is swapped back."""
    assert run(site, "load", "--apply") == 0
    worn = "SELECT count(*) FROM appearances WHERE combination_id IS NOT NULL"
    with helpers.psycopg_connect(database) as conn:
        raleigh = conn.execute("SELECT id FROM teams WHERE name = 'Raleigh'").fetchone()[0]
        program = conn.execute("SELECT id FROM programs WHERE team_id = %s", (raleigh,)).fetchone()[0]
        combo = conn.execute("INSERT INTO combinations (program_id) VALUES (%s) RETURNING id", (program,)).fetchone()[0]
        conn.execute("UPDATE appearances SET combination_id = %s WHERE team_id = %s", (combo, raleigh))
    before = helpers.rows(database, worn)
    assert before[0][0] > 0
    assert run(site, "load", "--apply") == 0
    assert helpers.rows(database, worn) == before
    with helpers.psycopg_connect(database) as conn:
        game, team, side, score = conn.execute(
            "SELECT game_id, team_id, side, score FROM appearances WHERE team_id = %s AND side = 'away' LIMIT 1",
            (raleigh,),
        ).fetchone()
        other = conn.execute(
            "SELECT team_id, score FROM appearances WHERE game_id = %s AND team_id <> %s", (game, team)
        ).fetchone()
        conn.execute("DELETE FROM appearances WHERE game_id = %s", (game,))
        conn.execute(
            "INSERT INTO appearances (game_id, team_id, side, score) VALUES (%s, %s, 'home', %s), (%s, %s, 'away', %s)",
            (game, team, score, game, other[0], other[1]),
        )
        conn.execute(
            "UPDATE appearances SET combination_id = %s WHERE game_id = %s AND team_id = %s", (combo, game, team)
        )
    capsys.readouterr()
    assert run(site, "load", "--apply") == 0
    assert "sides swapped: 1" in capsys.readouterr().out
    assert helpers.rows(
        database, f"SELECT side::text, combination_id FROM appearances WHERE game_id = {game} AND team_id = {team}"
    ) == [("away", combo)]


# ------------------------------------------------------------------ rulings

RULINGS = [
    {"team": "Taylorsville", "date": date(2019, 10, 2), "opponent": "Heidelberg", "score": [12, 0], "played": False},
    {
        "team": "Taylorsville",
        "date": date(2019, 10, 9),
        "opponent": "Mize",
        "official": {"Taylorsville": "vacated"},
        "ruling": "MHSAA: Taylorsville vacated its 2019 wins.",
    },
    {
        "team": "Raleigh",
        "date": date(2019, 9, 6),
        "opponent": "Mize",
        "forfeit": True,
        "official": {"Raleigh": "loss", "Mize": "win"},
        "ruling": "MHSAA: Raleigh forfeited.",
    },
]


def with_rulings(site, entries) -> None:
    """Replace the config's games entries with `entries`."""
    (site["root"] / hs_games.CONFIG).write_text(yaml.safe_dump(dict(CONFIG, games=entries)))


def test_rulings_set_official_results(site):
    """An unplayed forfeit has no result on the field; a vacated win and a forfeit the loser won count officially."""
    with_rulings(site, RULINGS)
    games = by_date(hs_games.build(site["root"], site["dump"], site["cache"]))
    unplayed, vacated, forfeit = games[date(2019, 10, 2)], games[date(2019, 10, 9)], games[date(2019, 9, 6)]
    assert (unplayed["played"], unplayed["forfeit"], unplayed["official"]) == (False, True, {})
    assert hs_games.result(unplayed, "Taylorsville") == "win"
    assert hs_games.result(unplayed, "Taylorsville", official=False) is None
    assert hs_games.result(vacated, "Taylorsville") == "vacated"
    assert hs_games.result(vacated, "Taylorsville", official=False) == "win"
    assert hs_games.result(vacated, "Mize") == "loss"
    assert (hs_games.result(forfeit, "Raleigh"), hs_games.result(forfeit, "Raleigh", official=False)) == ("loss", "win")
    assert forfeit["ruling"] == "MHSAA: Raleigh forfeited."
    tie = {"home": "A", "away": "B", "home_score": 7, "away_score": 7}
    assert hs_games.result(tie, "B") == "tie"


def test_bad_rulings_are_listed(site):
    """A stranger's result, an unknown result, an unplayed non-forfeit, no ruling, and a one-sided forfeit."""
    with_rulings(
        site,
        [
            {"team": "Raleigh", "date": date(2019, 9, 6), "opponent": "Mize", "official": {"Amory": "win"}},
            {"team": "Taylorsville", "date": date(2019, 10, 9), "opponent": "Mize", "official": {"Mize": "won"}},
            {"team": "Raleigh", "date": date(2019, 9, 12), "opponent": "Bay Springs", "played": False},
            {
                "team": "Taylorsville",
                "date": date(2019, 8, 29),
                "opponent": "Raleigh",
                "forfeit": True,
                "official": {"Raleigh": "win"},
            },
        ],
    )
    with pytest.raises(hs_games.Problems) as e:
        hs_games.build(site["root"], site["dump"], site["cache"])
    text = "\n".join(e.value.lines)
    assert "official result for 'Amory', who didn't play in it" in text
    assert "official result 'won' for Mize" in text
    assert "a game not played must be a forfeit" in text
    assert "an official result needs a `ruling`" in text
    assert "a forfeit's official result names both teams" in text


def test_rulings_are_loaded(site, database, capsys):
    """played, ruling and each appearance's official result are written."""
    with_rulings(site, RULINGS)
    assert run(site, "load", "--apply") == 0
    got = helpers.rows(
        database,
        "SELECT g.played_on, t.name, g.played, g.forfeit, g.ruling, a.official_result::text FROM games g "
        "JOIN appearances a ON a.game_id = g.id JOIN teams t ON t.id = a.team_id "
        "WHERE g.played_on IN ('2019-09-06', '2019-10-02', '2019-10-09') ORDER BY 1, 2",
    )
    assert got == [
        (date(2019, 9, 6), "Mize", True, True, "MHSAA: Raleigh forfeited.", "win"),
        (date(2019, 9, 6), "Raleigh", True, True, "MHSAA: Raleigh forfeited.", "loss"),
        (date(2019, 10, 2), "Heidelberg", False, True, None, None),
        (date(2019, 10, 2), "Taylorsville", False, True, None, None),
        (date(2019, 10, 9), "Mize", True, False, "MHSAA: Taylorsville vacated its 2019 wins.", None),
        (date(2019, 10, 9), "Taylorsville", True, False, "MHSAA: Taylorsville vacated its 2019 wins.", "vacated"),
    ]


def test_side_and_date_corrections(site):
    """`side` makes a team home or away (swapping sides and scores), or the site neutral or not known; `moved_to` sets the date."""
    with_rulings(
        site,
        [
            CONFIG["games"][1],
            {
                "team": "Raleigh",
                "date": date(2019, 9, 6),
                "opponent": "Mize",
                "side": "home",
                "moved_to": date(2019, 9, 7),
            },
            {"team": "Taylorsville", "date": date(2019, 10, 9), "opponent": "Mize", "side": "neutral"},
            {"team": "Raleigh", "date": date(2019, 8, 29), "opponent": "Taylorsville", "side": "home"},
        ],
    )
    games = by_date(hs_games.build(site["root"], site["dump"], site["cache"]))
    mize = games[date(2019, 9, 7)]
    assert (mize["home"], mize["home_score"], mize["away"], mize["away_score"], mize["neutral"]) == (
        "Raleigh", 21, "Mize", 10, False,
    )  # fmt: skip
    assert (games[date(2019, 10, 9)]["home"], games[date(2019, 10, 9)]["neutral"]) == ("Taylorsville", True)
    assert games[date(2019, 8, 29)]["home"] == "Raleigh"
    with_rulings(
        site, [CONFIG["games"][1], {"team": "Raleigh", "date": date(2019, 9, 6), "opponent": "Mize", "side": "unknown"}]
    )
    unknown = by_date(hs_games.build(site["root"], site["dump"], site["cache"]))[date(2019, 9, 6)]
    assert unknown["neutral"] is None and {unknown["home"], unknown["away"]} == {"Raleigh", "Mize"}
    with_rulings(site, [{"team": "Raleigh", "date": date(2019, 9, 6), "opponent": "Mize", "side": "road"}])
    with pytest.raises(hs_games.Problems) as e:
        hs_games.build(site["root"], site["dump"], site["cache"])
    assert "Game entry for Raleigh 2019-09-06: side 'road' is not home, away, neutral or unknown." in e.value.lines


def test_a_moved_game_is_found_at_its_old_date(site, database, capsys):
    """A game loaded at one date and then given `moved_to` is updated in place, not loaded again."""
    assert run(site, "load", "--apply") == 0
    with_rulings(
        site,
        [
            CONFIG["games"][1],
            {"team": "Raleigh", "date": date(2019, 9, 6), "opponent": "Mize", "moved_to": date(2019, 9, 7)},
        ],
    )
    capsys.readouterr()
    assert run(site, "load", "--apply") == 0
    assert "games inserted: 0" in capsys.readouterr().out
    assert helpers.rows(database, "SELECT played_on FROM games WHERE played_on IN ('2019-09-06', '2019-09-07')") == [
        (date(2019, 9, 7),)
    ]


def test_college_schedules_prefer_a_college_alias():
    """A high school's own name wins, unless a college team's alias names it and the schedule is a college one."""
    teams = {
        "Louisville": {"mshs": True, "aliases": []},
        "Louisville Cardinals": {"mshs": False, "aliases": ["Louisville"]},
        "Bay": {"mshs": True, "aliases": []},
    }
    assert hs_games.name_index(teams)["Louisville"] == "Louisville"
    college = hs_games.name_index(teams, college=True)
    assert (college["Louisville"], college["Bay"], college["Louisville Cardinals"]) == (
        "Louisville Cardinals", "Bay", "Louisville Cardinals",
    )  # fmt: skip


def test_coach_list_and_coach_for():
    """A name, a list of names, or entries with a note and a first game; each day's coach is the last one started by then."""
    assert hs_games.coach_list(None) == []
    assert hs_games.coach_list("A") == [{"name": "A", "note": None, "from": None}]
    staff = hs_games.coach_list(["A", {"name": "B", "note": "Interim", "from": "2020-10-31"}])
    assert staff[1] == {"name": "B", "note": "Interim", "from": "2020-10-31"}
    assert hs_games.coach_for(staff, "2020-10-30") == 1 and hs_games.coach_for(staff, "2020-10-31") == 2
    assert hs_games.coach_for(None, "2020-10-31") is None


def test_two_pages_overtimes_and_innings():
    """What only one page gives is taken; two different numbers are a problem."""
    view = {"team": "A", "opponent": "B", "date": date(2019, 9, 6), "side": "home", "neutral": False, "score": (3, 2),
            "forfeit": False, "legacy": [], "season": ("A", 2019)}  # fmt: skip
    other = {**view, "team": "B", "opponent": "A", "side": "away", "score": (2, 3), "season": ("B", 2019)}
    problems = []
    (game,) = hs_games.merge(
        {1: [{**view, "overtimes": None, "innings": 10}, {**other, "overtimes": 2}]}, problems
    ).values()
    assert (game["overtimes"], game["innings"], problems) == (2, 10, [])
    hs_games.merge({1: [{**view, "innings": 10}, {**other, "innings": 11}]}, problems)
    assert problems == ["A and B disagree about their game of 2019-09-06: 10 and 11 innings."]


def test_checked_names_a_check(site):
    """A games entry's `checked` must be one of game_checks.CHECKS."""
    with_rulings(site, [CONFIG["games"][1], {**CONFIG["games"][2], "checked": ["home", "weather"]}])
    with pytest.raises(hs_games.Problems) as e:
        hs_games.build(site["root"], site["dump"], site["cache"])
    assert (
        "Game entry for Taylorsville 2019-10-09: `checked` 'weather' is not one of home, day, score, overtimes, innings."
        in e.value.lines
    )
