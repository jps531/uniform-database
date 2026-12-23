"""Tests for conferences.py: reading each college's conferences by school year, and writing them by season.

The load tests need a Postgres server (TEST_DATABASE_URL; see
conftest.database) and skip without one; they write their few games
directly.
"""

import conferences
import helpers
import pytest
import yaml

LISTED = {
    "Metro Conference": {
        "short": "Metro",
        "former_names": [{"name": "Metro Atlantic Athletic Conference", "short": "MAAC", "last": 2025}],
    },
    "Metro Conference (1975-1995)": {"display": "Metro Conference"},
    "Southeastern Conference": {"short": "SEC"},
}
STATE = {
    "all": [{"conference": "Southeastern Conference", "first": 1932}],
    "sports": {"football": [{"first": 1941, "last": 1942}, {"first": 1944}], "baseball": 1990},
    "football": [{"conference": "Southeastern Conference", "division": "West", "first": 1992, "last": 2023}],
}


@pytest.fixture
def site(project):
    """A function that writes a conferences config of the schools given, and returns the project."""

    def write(schools, listed=LISTED):
        """Write the config."""
        (project / conferences.CONFIG).write_text(yaml.safe_dump({"conferences": listed, "schools": schools}))
        return project

    return write


def problems(root) -> list:
    """The problems load_config lists."""
    with pytest.raises(conferences.Problems) as e:
        conferences.load_config(root)
    return e.value.lines


def test_a_sports_own_span_wins_for_its_years(site):
    """`all` holds in every sport recorded, split where the sport's own span gives a division, and not in unplayed years."""
    cfg = conferences.load_config(site({"Mississippi State": STATE}))
    sec = "Southeastern Conference"
    assert cfg["programs"] == {
        ("Mississippi State", "football"): [
            (1941, 1942, sec, None),
            (1944, 1991, sec, None),
            (1992, 2023, sec, "West"),
            (2024, None, sec, None),
        ],
        ("Mississippi State", "baseball"): [(1990, None, sec, None)],
    }
    assert cfg["gaps"] == []


def test_gaps_are_reported_and_independence_is_said(site, capsys):
    """A year with no conference is a gap, open-ended or not; an independent one isn't."""
    root = site(
        {
            "Southern Miss": {
                "all": [
                    {"conference": "Independent", "first": 1980, "last": 1981},
                    {"conference": "Southeastern Conference", "first": 1985, "last": 1990},
                    {"conference": "Southeastern Conference", "first": 1992, "last": 1995},
                ],
                "sports": {"baseball": 1980},
            }
        }
    )
    assert conferences.load_config(root)["programs"][("Southern Miss", "baseball")] == [
        (1980, 1981, "Independent", None),
        (1985, 1990, "Southeastern Conference", None),
        (1992, 1995, "Southeastern Conference", None),
    ]
    assert conferences.main(["check", "--root", str(root)]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "3 conferences; 1 schools.",
        "  baseball: 1",
        "  gap: Southern Miss, baseball: no conference 1982 to 1984.",
        "  gap: Southern Miss, baseball: no conference 1991.",
        "  gap: Southern Miss, baseball: no conference from 1996.",
    ]


def test_config_problems_are_listed_together(site, capsys):
    """Unknown and repeated schools, unknown conferences, and malformed or overlapping spans are all listed."""
    sec = "Southeastern Conference"
    root = site(
        {
            "Nowhere Tech": {},
            "Raleigh": {},
            "LSU": {"all": [{"conference": sec, "first": 1932}]},
            "Georgia": {"sports": {"football": 1990}, "baseball": []},
            "Mississippi State": {
                "all": [{"conference": sec, "first": 1932}, {"conference": sec, "first": 1950}],
                "sports": {"football": 1940, "baseball": "1990", "softball": [{"last": 1990}]},
                "football": [
                    {"conference": "Big Nowhere", "first": 1950, "last": 1951},
                    {"conference": "Independent", "division": "West", "first": 1960, "last": 1961},
                    {"conference": sec, "first": 1980, "last": 1970},
                ],
            },
            "Northwestern State": {"sports": {"football": 1990}},
            "Northwestern St.": {"sports": {"football": 1990}},
        },
        {
            **LISTED,
            "Independent": {},
            "A": {"former_names": [{"name": "B", "last": 1990}, {"name": "C", "last": 1980}]},
        },
    )
    found = problems(root)
    for part in (
        "Independent: a conference has",
        "A: a former name has a name",
        "Nowhere Tech: is not a college",
        "Raleigh: is not a college",
        "LSU: `sports` lists each sport recorded",
        "Georgia: `sports` lists each sport recorded",
        "Mississippi State, all: the span from 1950 overlaps",
        "Mississippi State, football: 'Big Nowhere' is not one of `conferences`.",
        "Mississippi State, football: an independent has no division (1960).",
        "Mississippi State, football: {'conference': 'Southeastern Conference', 'first': 1980, 'last': 1970} needs",
        "Mississippi State, sports, baseball: '1990' is not a list of spans.",
        "Mississippi State, sports, softball: {'last': 1990} needs",
        "Northwestern State: Northwestern State is listed twice.",
    ):
        assert sum(line.startswith(part) for line in found) == 1, (part, found)
    assert len(found) == 13
    assert conferences.main(["check", "--root", str(root)]) == 1
    assert "13 problem(s) to settle in configs/conferences.yaml:" in capsys.readouterr().out


# ------------------------------------------------------------------ Postgres

SHOWN = """
SELECT t.name, c.sport, c.name, c.short_name, c.division, c.year_start, c.year_end FROM program_conferences c
JOIN teams t ON t.id = c.team_id ORDER BY 1, 2, 6
"""


def game(database: str, sport: str, year: int, home: str, away: str) -> None:
    """A conference game of `home`'s `year` season, `home`'s season alone known; the load has already made the teams."""
    with helpers.psycopg_connect(database) as conn:
        ids = {t: conn.execute("SELECT id FROM teams WHERE name = %s", (t,)).fetchone()[0] for t in (home, away)}
        program = conn.execute(
            "SELECT id FROM programs WHERE team_id = %s AND sport = %s", (ids[home], sport)
        ).fetchone()[0]
        season = conn.execute(
            "INSERT INTO seasons (program_id, year_start, label, schedule_complete) VALUES (%s, %s, %s, true) "
            "ON CONFLICT (program_id, year_start) DO UPDATE SET label = EXCLUDED.label RETURNING id",
            (program, year, str(year)),
        ).fetchone()[0]
        g = conn.execute(
            "INSERT INTO games (sport, played_on, conference_game, source) VALUES (%s, %s, true, 'legacy') RETURNING id",
            (sport, f"{year}-04-01"),
        ).fetchone()[0]
        conn.execute(
            "INSERT INTO appearances (game_id, team_id, side, season_id) VALUES (%s, %s, 'home', %s), (%s, %s, 'away', NULL)",
            (g, ids[home], season, g, ids[away]),
        )


def test_load_writes_each_sports_seasons_and_the_names_of_the_time(site, database, capsys):
    """A spring sport's seasons are a year later; a renamed conference shows its name then; a rerun replaces, a dry run doesn't."""
    metro = {"all": [{"conference": "Metro Conference", "first": 2020}], "sports": {"football": 2020, "baseball": 2020}}
    early = {
        "all": [
            {"conference": "Metro Conference (1975-1995)", "first": 1982, "last": 1994},
            {"conference": "Independent", "first": 1995},
        ],
        "sports": {"football": 1982},
    }
    root = site({"Mississippi State": metro, "Southern Miss": early})
    argv = ["load", "--root", str(root)]
    assert conferences.main(argv) == 0
    assert "memberships: 4" in (out := capsys.readouterr().out) and "Dry run" in out
    assert helpers.rows(database, SHOWN) == []
    assert conferences.main([*argv, "--apply"]) == 0
    assert "Written." in capsys.readouterr().out
    maac = ("Metro Atlantic Athletic Conference", "MAAC", None)
    assert helpers.rows(database, SHOWN) == [
        ("Mississippi State", "baseball", *maac, 2021, 2026),
        ("Mississippi State", "baseball", "Metro Conference", "Metro", None, 2027, None),
        ("Mississippi State", "football", *maac, 2020, 2025),
        ("Mississippi State", "football", "Metro Conference", "Metro", None, 2026, None),
        ("Southern Miss", "football", "Metro Conference", None, None, 1982, 1994),
        ("Southern Miss", "football", "Independent", None, None, 1995, None),
    ]
    site({"Mississippi State": STATE}, {"Southeastern Conference": {"short": "SEC"}})
    assert conferences.main([*argv, "--apply"]) == 0
    assert helpers.rows(database, "SELECT name FROM conferences") == [("Southeastern Conference",)]
    assert {r[0] for r in helpers.rows(database, SHOWN)} == {"Mississippi State"}


def test_conference_games_are_checked_against_it(site, database, capsys):
    """A conference game between two conferences stops the load; one with a team not recorded is counted as not checked."""
    sec = {"all": [{"conference": "Southeastern Conference", "first": 1932}], "sports": {"baseball": 1932}}
    other = {
        "all": [
            {"conference": "Metro Conference (1975-1995)", "first": 1982, "last": 1994},
            {"conference": "Southeastern Conference", "first": 1995},
        ],
        "sports": {"baseball": 1982},
    }
    root = site({"Mississippi State": sec, "LSU": sec, "Southern Miss": other})
    argv = ["load", "--root", str(root), "--apply"]
    assert conferences.main(argv) == 0
    game(database, "baseball", 1990, "Mississippi State", "LSU")
    game(database, "baseball", 1996, "Mississippi State", "Southern Miss")
    game(database, "baseball", 1990, "Mississippi State", "Georgia")
    capsys.readouterr()
    assert conferences.main(argv) == 0
    out = capsys.readouterr().out
    assert "conference games checked: 2" in out and "conference games not checked: 1" in out
    game(database, "baseball", 1995, "Mississippi State", "Southern Miss")
    assert conferences.main(argv) == 1
    assert capsys.readouterr().out.splitlines()[-2:] == [
        "1 problem(s) in the database; nothing written:",
        "  1995-04-01 baseball: Mississippi State (Southeastern Conference) and Southern Miss (Metro Conference)"
        " is counted as a conference game.",
    ]
