"""Tests for scripts/database/opponent_helmets.py: synthetic dumps and Marks helmets against the real configs.

The Postgres tests need TEST_DATABASE_URL (a server where the test may
create and drop databases); without it they skip.
"""

from pathlib import Path

import elements
import helpers
import opponent_helmets
import pytest
import yaml
from test_elements import write
from test_hs_uniforms import dump_tables

INVENTORY = [
    "Marks/Football/Mize/Helmets Left/2010 White/2010 White Classic.png",
    "Marks/Football/Mize/Helmets Right/2010 White/2010 White Classic.png",
    "Marks/Football/Mize/Helmets Left/2014 Blue/2014 Blue Speed.png",
    "Marks/Football/Mize/Helmets Right/2014 Blue/2014 Blue Speed.png",
    "Marks/Football/Mize/Helmets Left/2014 Blue/2014 Blue Speedflex 7.png",
    "Marks/Football/Mize/Helmets Right/2014 Blue/2014 Blue Speedflex 7.png",
    "Marks/Football/Taylorsville/Helmets Left/2015 Navy/2015 Navy Speed.png",
    "Marks/Football/Taylorsville/Helmets Right/2015 Navy/2015 Navy Speed.png",
    "Football/Mize/Jerseys Front/2014 Blue/2014 Blue.png",
]

COLUMNS = ["gameID", "gameday", "opponentName", "location", "away_helmet", "home_helmet"]
URL = "https://i.imgur.com/{}.png"
RALEIGH = [
    (1, "2015-09-04", "Mize", "home", "m1", "R1"),
    (2, "2016-09-02", "Mize", "road", "R2", "m1"),
    (3, "2019-09-06", "Mize", "home", "m2", "R1"),
    (4, "2019-11-15", "Mize", "playoffsFirstRound", "R1", "m3"),
    (5, "2020-12-04", "Mize", "playoffsStateChampionship", "x1", "x2"),
    (6, "2021-09-03", "Taylorsville", "home", "t1", "R1"),
]
TAYLORSVILLE = [(7, "2021-09-03", "Raleigh", "road", "T0", "r9")]

CONFIG = {
    "programs": [
        {"team": "Raleigh", "schema": "raleightabledata"},
        {"team": "Taylorsville", "schema": "taylorsvilletabledata"},
    ],
    "images": {
        "Mize": {"m1": "2014 Blue", "m2": "2014 Blue #7", "m3": None},
        "Taylorsville": {"t1": "2015 Navy"},
        "Raleigh": {"r9": None},
    },
    "games": {"Raleigh": {"2020-12-04": "2014 Blue #7"}},
}


def rows(games: list) -> list:
    """Legacy game rows with their image ids made URLs."""
    return [(*g[:4], URL.format(g[4]), URL.format(g[5])) for g in games]


def dump(folder: Path, raleigh=RALEIGH) -> None:
    """Both programs' dump files."""
    dump_tables(folder, "raleightabledata", {"game": (COLUMNS, rows(raleigh))})
    dump_tables(folder, "taylorsvilletabledata", {"game": (COLUMNS, rows(TAYLORSVILLE))})


def configure(site, **changes) -> None:
    """Write the config, with some top-level sections replaced."""
    (site["root"] / opponent_helmets.CONFIG).write_text(yaml.safe_dump({**CONFIG, **changes}))


@pytest.fixture
def site(project, tmp_path) -> dict:
    """A project with the inventory, the config and a dump folder."""
    write(project, INVENTORY)
    (project / "configs" / "imports").mkdir(exist_ok=True)
    folder = tmp_path / "dump"
    folder.mkdir()
    dump(folder)
    site = {"root": project, "dump": folder}
    configure(site)
    return site


def build(site) -> dict:
    """opponent_helmets.build on the site."""
    return opponent_helmets.build(site["root"], site["dump"], site["root"] / elements.INVENTORY)


def run(site, *args, **kw) -> int:
    """opponent_helmets.main with --root and --dump."""
    return opponent_helmets.main([*args, "--dump", str(site["dump"]), "--root", str(site["root"])], **kw)


def test_helpers():
    """Helmets parse with and without a number; a January game is the season before; neither-own images are undecided."""
    assert opponent_helmets.helmet("1961 Crimson #12") == ("1961 Crimson", "12")
    assert opponent_helmets.helmet("2013 White") == ("2013 White", None)
    assert opponent_helmets.helmet(None) is None
    assert opponent_helmets.image_id(None) is None
    assert opponent_helmets.season("2019-01-01") == 2018 and opponent_helmets.season("2019-12-31") == 2019
    game = {"location": "neutral", "away_helmet": URL.format("a"), "home_helmet": URL.format("b")}
    assert opponent_helmets.opponent_image(game, {"a"}) == "b"
    assert opponent_helmets.opponent_image(game, {"a", "b"}) is None
    assert opponent_helmets.opponent_image(game, set()) is None


def test_build_matches_every_game(site, capsys):
    """Home, road and playoff games take the opponent's column; a game entry wins; `~` is no helmet."""
    result = build(site)
    raleigh = {g["date"]: (g["team"], g["image"], g["helmet"], g["how"]) for g in result["programs"][0]["games"]}
    assert raleigh == {
        "2015-09-04": ("Mize", "m1", ("2014 Blue", None), "image"),
        "2016-09-02": ("Mize", "m1", ("2014 Blue", None), "image"),
        "2019-09-06": ("Mize", "m2", ("2014 Blue", "7"), "image"),
        "2019-11-15": ("Mize", "m3", None, "image"),
        "2020-12-04": ("Mize", None, ("2014 Blue", "7"), "game"),
        "2021-09-03": ("Taylorsville", "t1", ("2015 Navy", None), "image"),
    }
    opponent_helmets.report(result)
    out = capsys.readouterr().out
    assert "Raleigh: 6 games; 4 helmets from their image, 1 set by game, 2 with a number; 1 with none" in out
    assert "Taylorsville: 1 games; 0 helmets from their image, 0 set by game, 0 with a number; 1 with none" in out


def test_problems_are_listed_together(site):
    """Every unmatched, misplaced, undrawn or unused entry, and every unsettled game, is listed at once."""
    games = [*RALEIGH, (8, "2022-09-02", "Nowhere High", "home", "n1", "R1"), (9, "2022-09-09", "Mize", "home", "m9", "R1"),
             (10, "2022-09-16", "Mize", "home", "m4", "R1"), (11, "2022-09-23", "Mize", "home", "m5", "R1")]  # fmt: skip
    dump(site["dump"], games)
    configure(
        site,
        images={
            "Mize": {"m2": "2014 Blue #9", "m3": None, "m4": "1999 Red", "m5": "2014 Blue", "zz": None},
            "Taylorsville": {"t1": "2015 Navy", "m1": "2015 Navy", "m9": None},
            "Raleigh": {"r9": None},
        },
        games={"Raleigh": {"2030-01-01": None}},
    )
    with pytest.raises(opponent_helmets.Problems) as e:
        build(site)
    assert e.value.lines == [
        "Raleigh 2015-09-04 Mize: image m1 is not matched under Mize (it is under Taylorsville).",
        "Raleigh 2016-09-02 Mize: image m1 is not matched under Mize (it is under Taylorsville).",
        "Raleigh 2019-09-06: Mize 2014 Blue has no #9 drawn Speedflex (has #7).",
        "Raleigh 2020-12-04 Mize: neither image is clearly the opponent's: settle it in `games`.",
        "Raleigh 2022-09-02: opponent 'Nowhere High' is not in configs/teams.yaml.",
        "Raleigh 2022-09-09 Mize: image m9 is not matched under Mize (it is under Taylorsville).",
        "Raleigh 2022-09-16: Mize has no helmet '1999 Red' in Marks.",
        "Raleigh 2022-09-23: Mize 2014 Blue is drawn Speedflex only with numbers (#7): name one.",
        "games: Raleigh 2030-01-01 is no game of the program.",
        "images: Mize zz is used by no game.",
        "images: Taylorsville m1 is used by no game.",
        "images: Taylorsville m9 is used by no game.",
    ]


def test_an_unmatched_image_with_no_other_place(site):
    """An image under no team says so plainly."""
    configure(site, images={**CONFIG["images"], "Mize": {"m2": "2014 Blue #7", "m3": None}})
    with pytest.raises(opponent_helmets.Problems) as e:
        build(site)
    assert e.value.lines[0] == "Raleigh 2015-09-04 Mize: image m1 is not matched."


def test_an_unnumbered_shell_with_numbers_elsewhere(site):
    """With no numbered drawing in the shown shell, the problem says it has no numbers there."""
    configure(site, images={**CONFIG["images"], "Mize": {"m1": "2010 White #3", "m2": "2014 Blue #7", "m3": None}})
    with pytest.raises(opponent_helmets.Problems) as e:
        build(site)
    assert e.value.lines[0] == "Raleigh 2015-09-04: Mize 2010 White has no #3 drawn Classic (has no numbers)."


def test_a_program_with_no_shell_rule_takes_any_drawing(site):
    """A program whose team has no shell rule can show any shell's number."""
    assert opponent_helmets.number_problem([("left", "Speed", "7"), ("right", "Speed", "7")], None, [], "7") is None


@pytest.mark.parametrize("programs", [[], [{"schema": "x"}], [{"team": "Raleigh", "schema": "x", "other": 1}]])
def test_malformed_programs_are_refused(site, programs):
    """Programs must each name a team, and nothing but a schema and those left out besides."""
    configure(site, programs=programs)
    with pytest.raises(SystemExit, match="`programs`"):
        build(site)


LISTED = {
    "programs": [{"team": "Raleigh", "left_out": {"Taylorsville": 2020}}],
    "images": {},
    "games": {
        "Raleigh": {
            "2015-09-04": {"opponent": "Mize", "helmet": "2014 Blue"},
            "2016-09-02": {"opponent": "Mize", "helmet": None},
            "2019-09-06": {"opponent": "Mize", "helmet": "2014 Blue #7"},
            "2019-11-15": {"opponent": "Mize", "helmet": "2010 White"},
            "2020-12-04": {"opponent": "Mize", "helmet": "2010 White"},
        }
    },
}


def run_listed(site, *args) -> int:
    """opponent_helmets.main with --root and no --dump."""
    return opponent_helmets.main([*args, "--root", str(site["root"])])


def test_a_program_listed_by_game_needs_no_dump(site, capsys):
    """Its games come from the config; a wrong opponent, helmet or `left_out` is a problem, and a bare helmet is refused."""
    configure(site, **LISTED)
    assert run_listed(site, "check") == 0
    assert "Raleigh: 5 games; 0 helmets from their image, 4 set by game, 1 with a number; 1 with none" in (
        capsys.readouterr().out
    )
    configure(
        site,
        images={},
        programs=[{"team": "Raleigh", "left_out": {"Nobody": 2011}}, CONFIG["programs"][1]],
        games={
            "Raleigh": {
                "2015-09-04": {"opponent": "Nowhere", "helmet": None},
                "2016-09-02": {"opponent": "Mize", "helmet": "1999 Red"},
            }
        },
    )
    assert run_listed(site, "check") == 1
    assert capsys.readouterr().out.splitlines()[1:] == [
        "  Raleigh 2015-09-04: opponent 'Nowhere' is not in configs/teams.yaml.",
        "  Raleigh 2016-09-02: Mize has no helmet '1999 Red' in Marks.",
        "  Raleigh: `left_out` 'Nobody' is not in configs/teams.yaml.",
        "  Taylorsville: its games are in the legacy database: give --dump.",
    ]
    configure(site, **{**LISTED, "games": {"Raleigh": {"2015-09-04": "2014 Blue"}}})
    with pytest.raises(SystemExit, match="has an `opponent` and a `helmet`"):
        run_listed(site, "check")


def test_main_check_and_problems(site, capsys):
    """check prints the summary; problems are listed and exit 1."""
    assert run(site, "check") == 0
    assert "Raleigh: 6 games" in capsys.readouterr().out
    configure(site, games={})
    assert run(site, "check") == 1
    assert "1 problem(s) to settle in configs/imports/opponent_helmets.yaml:" in capsys.readouterr().out


def test_load_needs_a_database(site, monkeypatch):
    """load without DATABASE_URL or --database-url exits with a message."""
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(SystemExit, match="DATABASE_URL"):
        run(site, "load")


# ------------------------------------------------------------------ Postgres


def games(database: str) -> None:
    """Raleigh's legacy games 1 to 6 in the database, against their opponents; Taylorsville's game 7 is not linked."""
    with helpers.psycopg_connect(database) as conn:
        team = dict(
            conn.execute("SELECT name, id FROM teams WHERE name IN ('Raleigh', 'Mize', 'Taylorsville')").fetchall()
        )
        for legacy_id, day, opponent, *_ in RALEIGH:
            game = conn.execute(
                "INSERT INTO games (sport, played_on, source) VALUES ('football', %s, 'ahsfhs') RETURNING id", (day,)
            ).fetchone()[0]
            conn.execute(
                "INSERT INTO appearances (game_id, team_id, side) VALUES (%s, %s, 'home'), (%s, %s, 'away')",
                (game, team["Raleigh"], game, team[opponent]),
            )
            conn.execute(
                "INSERT INTO legacy_rows (schema, \"table\", legacy_id, game_id) VALUES ('raleightabledata', 'game', %s, %s)",
                (str(legacy_id), game),
            )


HELMETS = """
SELECT g.played_on, e.name, n.number FROM appearances a JOIN games g ON g.id = a.game_id JOIN teams t ON t.id = a.team_id
LEFT JOIN combination_elements ce ON ce.combination_id = a.combination_id AND ce.slot = 'helmet'
LEFT JOIN elements e ON e.id = ce.element_id LEFT JOIN appearance_numbers n ON n.appearance_id = a.id
WHERE t.name = 'Mize' ORDER BY 1
"""


def test_load_dry_run_then_apply_twice(site, database, capsys):
    """A dry run writes nothing; --apply writes; a rerun matches; a fuller combination is kept; unused ones go."""
    assert elements.main(["load", "--apply", "--root", str(site["root"])]) == 0
    games(database)
    with helpers.psycopg_connect(database) as conn:
        conn.execute(
            "WITH c AS (INSERT INTO combinations (program_id) SELECT id FROM programs WHERE team_id = "
            "(SELECT id FROM teams WHERE name = 'Mize') RETURNING id, program_id) "
            "INSERT INTO combination_elements (combination_id, slot, element_id) "
            "SELECT c.id, e.slot, e.id FROM c JOIN elements e ON e.program_id = c.program_id "
            "WHERE e.name = '2014 Blue'"
        )
        conn.execute(
            "UPDATE appearances SET combination_id = (SELECT max(id) FROM combinations) WHERE game_id = "
            "(SELECT id FROM games WHERE played_on = '2016-09-02') AND team_id = (SELECT id FROM teams WHERE name = 'Mize')"
        )
    assert run(site, "load") == 0
    assert "Dry run" in capsys.readouterr().out
    assert helpers.rows(database, "SELECT count(*) FROM number_rules") == [(0,)]
    assert run(site, "load", "--apply") == 0
    out = capsys.readouterr().out
    for line in ("combinations inserted: 1", "opponents given a helmet: 3", "opponents with no helmet: 1",
                 "numbers shown: 2", "opponents left to their own import: 1",
                 "appearances kept: they hold more than a helmet: 1", "legacy games not in the database: 1"):  # fmt: skip
        assert line in out
    first = helpers.rows(database, HELMETS)
    assert [(str(d), e, n) for d, e, n in first] == [
        ("2015-09-04", "2014 Blue", None),
        ("2016-09-02", "2014 Blue", None),
        ("2019-09-06", "2014 Blue", "7"),
        ("2019-11-15", None, None),
        ("2020-12-04", "2014 Blue", "7"),
    ]
    assert run(site, "load", "--apply") == 0
    assert "combinations inserted: 0" in capsys.readouterr().out
    assert helpers.rows(database, HELMETS) == first
    configure(
        site,
        images={**CONFIG["images"], "Mize": {"m1": "2010 White", "m2": "2010 White", "m3": None}},
        games={"Raleigh": {"2020-12-04": None}},
    )
    assert run(site, "load", "--apply") == 0
    out = capsys.readouterr().out
    assert "combinations deleted: 1" in out and "numbers shown: 0" in out
    assert helpers.rows(database, "SELECT count(*) FROM number_rules") == [(0,)]


def test_load_stops_on_a_missing_opponent_or_helmet(site, database, capsys, tmp_path):
    """An opponent not in the game, or a helmet not loaded, stops the load and writes nothing."""
    assert elements.main(["load", "--apply", "--root", str(site["root"])]) == 0
    games(database)
    with helpers.psycopg_connect(database) as conn:
        conn.execute(
            "DELETE FROM appearances WHERE game_id = (SELECT id FROM games WHERE played_on = '2015-09-04') "
            "AND team_id = (SELECT id FROM teams WHERE name = 'Mize')"
        )
    inventory = tmp_path / "more.tsv"
    write(site["root"], [*INVENTORY, "Marks/Football/Mize/Helmets Left/2016 Gold/2016 Gold Speed.png",
                         "Marks/Football/Mize/Helmets Right/2016 Gold/2016 Gold Speed.png"])  # fmt: skip
    (site["root"] / elements.INVENTORY).rename(inventory)
    configure(site, images={**CONFIG["images"], "Mize": {"m1": "2014 Blue", "m2": "2014 Blue #7", "m3": "2016 Gold"}})
    assert run(site, "load", "--apply", "--inventory", str(inventory)) == 1
    out = capsys.readouterr().out
    assert "2 problem(s) in the database; nothing written:" in out
    assert "Raleigh 2015-09-04: Mize is not in the game in the database." in out
    assert "Mize helmet '2016 Gold' is not in the database: run elements.py load." in out
    assert helpers.rows(database, "SELECT count(*) FROM combinations") == [(0,)]


def test_load_a_program_listed_by_game(site, database, capsys):
    """Its games are found by date and teams; one not listed stops the load unless its opponent is left out by then."""
    assert elements.main(["load", "--apply", "--root", str(site["root"])]) == 0
    games(database)
    configure(site, **LISTED)
    capsys.readouterr()
    assert run_listed(site, "load", "--apply") == 0
    assert "opponents given a helmet: 4" in capsys.readouterr().out
    assert [(e, n) for _, e, n in helpers.rows(database, HELMETS)] == [
        ("2014 Blue", None), (None, None), ("2014 Blue", "7"), ("2010 White", None), ("2010 White", None),
    ]  # fmt: skip
    assert run_listed(site, "load", "--apply") == 0
    assert "combinations inserted: 0" in capsys.readouterr().out
    moved = {k: v for k, v in LISTED["games"]["Raleigh"].items() if k != "2016-09-02"}
    moved["2016-09-03"] = {"opponent": "Mize", "helmet": None}
    configure(
        site,
        **{
            **LISTED,
            "programs": [{"team": "Raleigh", "left_out": {"Taylorsville": 2022}}],
            "games": {"Raleigh": moved},
        },
    )
    assert run_listed(site, "load", "--apply") == 1
    assert capsys.readouterr().out.splitlines()[-3:] == [
        "  Raleigh 2016-09-02 Mize: is in the database, but not listed in `games`.",
        "  Raleigh 2016-09-03: no game against Mize in the database.",
        "  Raleigh 2021-09-03 Taylorsville: is in the database, but not listed in `games`.",
    ]


def test_load_an_opponent_tracked_from_a_later_season(site, database, capsys):
    """An opponent listed beside the program is given its helmet before the season `left_out` names, and left alone from it."""
    assert elements.main(["load", "--apply", "--root", str(site["root"])]) == 0
    games(database)
    for first, given, left in ((2019, 1, 3), (2021, 4, 0)):
        configure(
            site,
            **{**LISTED, "programs": [
                {"team": "Raleigh", "left_out": {"Taylorsville": 2020, "Mize": first}},
                {"team": "Mize", "left_out": {"Raleigh": 2000}},
            ]},
        )  # fmt: skip
        capsys.readouterr()
        assert run_listed(site, "load", "--apply") == 0
        out = capsys.readouterr().out
        assert f"opponents given a helmet: {given}" in out
        assert f"opponents left to their own import: {left}" in out
