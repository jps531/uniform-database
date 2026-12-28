"""Tests for conferences.py: reading each college's conferences by school year, and writing them by season.

The load tests need a Postgres server (TEST_DATABASE_URL; see
conftest.database) and skip without one; they write their few games
directly.
"""

from datetime import date

import conferences
import helpers
import pytest
import yaml

TOP = [
    {"level": "University Division", "first": 1956, "last": 1972},
    {"level": "Division I", "first": 1973},
]
HISTORIES = {
    "top": TOP,
    "top_football": [TOP[0], {**TOP[1], "last": 1977}, {"level": "FBS", "first": 1978}],
}
LEVELS = {"all": "top", "football": "top_football"}
NAMES = {level: {"name": level} for level in conferences.LEVELS} | {
    "FBS": {"name": "Bowl", "short": "FBS", "former_names": [{"name": "Division I-A", "short": "I-A", "last": 2005}]}
}
LISTED = {
    "Metro Conference": {
        "short": "Metro",
        "former_names": [{"name": "Metro Atlantic Athletic Conference", "short": "MAAC", "last": 2025}],
        "levels": LEVELS,
    },
    "Metro Conference (1975-1995)": {"display": "Metro Conference", "levels": LEVELS},
    "Southeastern Conference": {"short": "SEC", "levels": LEVELS},
}
STATE = {
    "all": [{"conference": "Southeastern Conference", "first": 1932}],
    "sports": {"football": [{"first": 1941, "last": 1942}, {"first": 1944}], "baseball": 1990},
    "football": [{"conference": "Southeastern Conference", "division": "West", "first": 1992, "last": 2023}],
}


@pytest.fixture
def site(project):
    """A function that writes a conferences config of the schools given, and returns the project."""

    def write(schools, listed=LISTED, unconfirmed=None, independents=LEVELS, names=NAMES):
        """Write the config."""
        cfg = {"unconfirmed": unconfirmed, "conferences": listed, "schools": schools}
        cfg |= {"levels": HISTORIES, "independents": independents, "level_names": names}
        (project / conferences.CONFIG).write_text(yaml.safe_dump(cfg))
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
            (1941, 1942, sec, None, None),
            (1944, 1991, sec, None, None),
            (1992, 2023, sec, "West", None),
            (2024, None, sec, None, None),
        ],
        ("Mississippi State", "baseball"): [(1990, None, sec, None, None)],
    }


USM = [
    {"conference": "Independent", "first": 1980, "last": 1981},
    {"conference": "Southeastern Conference", "first": 1985, "last": 1990},
    {"conference": "Southeastern Conference", "first": 1992, "last": 1995},
]
DOUBTS = {
    "reasons": {"between": "The seasons either side.", "no_list": "No list."},
    "seasons": {"baseball": [{"first": 1986, "last": 1987, "reason": "no_list"}]},
}


def test_a_gap_stops_the_import(site):
    """A year with no conference is a problem, open-ended or not; an independent one isn't."""
    assert problems(site({"Southern Miss": {"all": USM, "sports": {"baseball": 1980}}})) == [
        f"Southern Miss, baseball: no conference {gap}; give one, Independent or Unknown."
        for gap in ("1982 to 1984", "1991", "from 1996")
    ]


def test_unknown_and_unconfirmed_are_said(site, capsys):
    """An unknown season is one of its own; an unconfirmed one keeps its conference with why, a school's own reason first."""
    unknown = [{"conference": "Unknown", "first": y, "last": z} for y, z in ((1982, 1984), (1991, 1991))]
    school = {
        "all": USM,
        "sports": {"baseball": [{"first": 1980, "last": 1995}], "softball": [{"first": 1986, "last": 1986}]},
        "baseball": unknown,
        "unconfirmed": {"baseball": [{"first": 1987, "last": 1988, "reason": "between"}]},
    }
    sure = {
        "all": USM[1:2],
        "sports": {"baseball": [{"first": 1985, "last": 1987}]},
        "confirmed": {"baseball": [{"first": 1986, "last": 1986}]},
    }
    root = site({"Southern Miss": school, "LSU": sure}, unconfirmed=DOUBTS)
    sec, either, none = "Southeastern Conference", "The seasons either side.", "No list."
    assert conferences.load_config(root)["programs"] == {
        ("Southern Miss", "baseball"): [
            (1980, 1981, "Independent", None, None),
            (1982, 1984, "Unknown", None, None),
            (1985, 1985, sec, None, None),
            (1986, 1986, sec, None, none),
            (1987, 1988, sec, None, either),
            (1989, 1990, sec, None, None),
            (1991, 1991, "Unknown", None, None),
            (1992, 1995, sec, None, None),
        ],
        ("Southern Miss", "softball"): [(1986, 1986, sec, None, None)],
        ("LSU", "baseball"): [(1985, 1986, sec, None, None), (1987, 1987, sec, None, none)],
    }
    assert conferences.main(["check", "--root", str(root)]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "3 conferences; 2 schools.",
        "  baseball: 2, 1 with a season unknown and 2 with one unconfirmed; 1 with a level unknown",
        "  softball: 1, 0 with a season unknown and 0 with one unconfirmed; 0 with a level unknown",
    ]


def test_an_unconfirmed_season_needs_a_reason_and_a_conference(site):
    """A reason not listed, a sport not recorded, and an unconfirmed year that is unknown or not recorded are problems."""
    school = {
        "all": [{"conference": "Unknown", "first": 1990, "last": 1990}, *USM[2:]],
        "sports": {"baseball": [{"first": 1990, "last": 1990}, {"first": 1992, "last": 1995}]},
        "unconfirmed": {"baseball": [{"first": 1990, "last": 1992, "reason": "between"}]},
    }
    other = {"all": USM[2:], "sports": {"baseball": [{"first": 1992, "last": 1995}]}}
    guessed = {**other, "unconfirmed": {"baseball": [{"first": 1993, "reason": "guess"}, 1994]}}
    doubts = {
        "reasons": {"between": "The seasons either side.", "empty": ""},
        "seasons": {"cricket": [{"first": 1990, "reason": "between"}]},
    }
    schools = {"Southern Miss": school, "Georgia": guessed, "LSU": {**other, "unconfirmed": {"soccer": []}}}
    schools["Tulane"] = {**other, "confirmed": {"baseball": [{"first": 1993}]}}
    sports = ", ".join(conferences.SPORTS)
    assert problems(site(schools, unconfirmed=doubts)) == [
        "unconfirmed: has `reasons`, each a key and its text, and `seasons`.",
        f"unconfirmed: cricket is not one of {sports}.",
        "Georgia, unconfirmed, baseball: {'first': 1993, 'reason': 'guess'} needs a `reason`, one of between, empty.",
        "Georgia, unconfirmed, baseball: 1994 needs a `reason`, one of between, empty.",
        f"LSU: `sports` lists each sport recorded, of {sports}, and any with its own spans.",
        "Southern Miss, baseball: 1990 is unconfirmed, but has no conference to confirm.",
        "Southern Miss, baseball: 1991 is unconfirmed, but has no conference to confirm.",
        "Tulane, baseball: 1993 is confirmed, but `unconfirmed` has no such season.",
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
            "Northwestern State": {"all": [{"conference": sec, "first": 1990}], "sports": {"football": 1990}},
            "Northwestern St.": {"all": [{"conference": sec, "first": 1990}], "sports": {"football": 1990}},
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
        "Mississippi State, football: Independent has no division (1960).",
        "Mississippi State, football: {'conference': 'Southeastern Conference', 'first': 1980, 'last': 1970} needs",
        "Mississippi State, sports, baseball: '1990' is not a list of spans.",
        "Mississippi State, sports, softball: {'last': 1990} needs",
        "Northwestern State: Northwestern State is listed twice.",
    ):
        assert sum(line.startswith(part) for line in found) == 1, (part, found)
    assert len(found) == 13
    assert conferences.main(["check", "--root", str(root)]) == 1
    assert "13 problem(s) to settle in configs/conferences.yaml:" in capsys.readouterr().out


def test_a_team_has_its_conferences_level_or_its_own(site):
    """Before 1956-57 there were none; a school's own wins for its years; an unknown conference has no level, bar its own."""
    school = {
        "all": [
            {"conference": "Southeastern Conference", "first": 1950, "last": 1980},
            {"conference": "Independent", "first": 1981, "last": 1984},
            {"conference": "Unknown", "first": 1985},
        ],
        "sports": {"football": 1950, "baseball": [{"first": 1970, "last": 1986}]},
        "levels": {
            "football": [
                {"level": "College Division", "first": 1960, "last": 1961},
                {"level": "Unknown", "first": 1962, "last": 1962},
                {"level": "FCS", "first": 1982, "last": 1986},
            ]
        },
    }
    cfg = conferences.load_config(site({"Southern Miss": school}))
    assert cfg["program_levels"] == {
        ("Southern Miss", "football"): [
            (1950, 1955, "none"),
            (1956, 1959, "university_division"),
            (1960, 1961, "college_division"),
            (1962, 1962, None),
            (1963, 1972, "university_division"),
            (1973, 1977, "division_1"),
            (1978, 1981, "fbs"),
            (1982, 1986, "fcs"),
            (1987, None, None),
        ],
        ("Southern Miss", "baseball"): [
            (1970, 1972, "university_division"),
            (1973, 1984, "division_1"),
            (1985, 1986, None),
        ],
    }
    assert cfg["conference_levels"] == {
        ("Southeastern Conference", "football"): [
            (1950, 1955, "none"),
            (1956, 1972, "university_division"),
            (1973, 1977, "division_1"),
            (1978, 1980, "fbs"),
        ],
        ("Southeastern Conference", "baseball"): [(1970, 1972, "university_division"), (1973, 1980, "division_1")],
    }


def test_a_level_alone_is_every_year_it_existed(site):
    """`FCS` starts in 1978 and is still open; `College Division` ends in 1972, so a later season has no level."""
    listed = {
        "A": {"levels": {"football": "FCS", "all": "College Division"}},
        "B": {"levels": {"all": "Division II"}},
    }
    school = {
        "all": [{"conference": "A", "first": 1970, "last": 1990}, {"conference": "B", "first": 1991}],
        "sports": {"football": 1990, "baseball": [{"first": 1970, "last": 1975}]},
    }
    assert problems(site({"LSU": school}, listed)) == [
        "A, baseball: no level in 1973 to 1975; give one, or Unknown.",
        "B, football: no level in 1991 to 1992; give one, or Unknown.",
    ]


def test_a_wrong_level_is_a_problem(site):
    """A level nobody has heard of, one outside its years or its sport, spans that overlap, and an unrecorded season."""
    sec = "Southeastern Conference"
    listed = {
        "A": {"levels": {"all": "Division 1"}},
        "B": {"levels": {"cricket": "Division I"}},
        "C": {"levels": {"baseball": "FBS", "football": [{"level": "Division I", "first": 1973}]}},
        "D": {"levels": {"football": [{"level": "FCS", "first": 1980}, {"level": "FBS", "first": 1990}]}},
        "E": {"levels": {"baseball": [{"level": "I-A", "first": 1980}, {"level": "FBS", "first": 1980}]}},
        sec: LISTED[sec],
    }
    school = {"all": [{"conference": sec, "first": 1990}], "sports": {"football": 1990}}
    found = problems(site({"LSU": school}, listed))
    known = ", ".join(conferences.LEVELS)
    for line in (
        "A, levels, baseball: 'Division 1' is not a level, one of `levels`, or a list of spans.",
        "B: `levels` are by sport, or for `all` but football.",
        "C, levels, baseball: FBS is football's alone.",
        "C, levels, football: there was no Division I in all of 1973 to now.",
        "D, levels, football: the level from 1990 overlaps the one before it, or is out of order.",
        f"E, levels, baseball: 'I-A' is not {known} or Unknown.",
        "E, levels, baseball: there was no FBS in all of 1980 to now.",
    ):
        assert found.count(line) == 1, (line, found)
    assert len(found) == 12  # A's is read once for each of six sports
    early = {**school, "levels": {"football": [{"level": "FCS", "first": 1989, "last": 1991}]}}
    assert problems(site({"LSU": early})) == ["LSU, football: has a level in 1989, a season it isn't recorded."]
    assert "`sports` lists each sport recorded" in problems(site({"LSU": {**school, "levels": {"soccer": TOP}}}))[0]


def test_a_wrong_level_name_is_a_problem(site):
    """Every level is named, and each former name has its last season, oldest first."""
    old = {"name": "I-A", "last": 2005}
    names = {
        **NAMES,
        "NAIA": None,
        "FBS": {"name": "Bowl", "former_names": [old, {"name": "Major", "last": 1980}]},
        "NCAA": {"name": "NCAA"},
    }
    path = site(
        {"LSU": {"all": [{"conference": "Independent", "first": 1990}], "sports": {"football": 1990}}}, names=names
    )
    found = problems(path)
    assert found[0].startswith("level_names: names each of University Division, ")
    assert found[1:] == [
        "level_names, FBS: a former name has a name and its last season, oldest first.",
        "level_names, NAIA: has a name, and any `short` and `former_names`.",
    ]


# ------------------------------------------------------------------ Postgres

LEVEL_ROWS = """
SELECT t.name, p.sport, l.year_start, l.year_end, l.level::text FROM program_levels l
JOIN programs p ON p.id = l.program_id JOIN teams t ON t.id = p.team_id ORDER BY 1, 2, 3
"""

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
    assert helpers.rows(database, LEVEL_ROWS) == [
        ("Mississippi State", "baseball", 2021, None, "division_1"),
        ("Mississippi State", "football", 2020, None, "fbs"),
        ("Southern Miss", "football", 1982, None, "fbs"),
    ]
    named = (
        "SELECT t.name, n.level::text, n.name, n.short_name, n.year_start, n.year_end FROM program_level_names n "
        "JOIN teams t ON t.id = n.team_id WHERE n.sport = 'football' ORDER BY 1, 5"
    )
    assert helpers.rows(database, named) == [
        ("Mississippi State", "fbs", "Bowl", "FBS", 2020, None),
        ("Southern Miss", "fbs", "Division I-A", "I-A", 1982, 2005),
        ("Southern Miss", "fbs", "Bowl", "FBS", 2006, None),
    ]
    league = (
        "SELECT c.name, l.sport, l.year_start, l.year_end, l.level::text FROM conference_levels l "
        "JOIN conferences c ON c.id = l.conference_id ORDER BY 1, 2"
    )
    assert helpers.rows(database, league) == [
        ("Metro Conference", "baseball", 2021, None, "division_1"),
        ("Metro Conference", "football", 2020, None, "fbs"),
        ("Metro Conference (1975-1995)", "football", 1982, 1994, "fbs"),
    ]
    site({"Mississippi State": STATE}, {"Southeastern Conference": LISTED["Southeastern Conference"]})
    assert conferences.main([*argv, "--apply"]) == 0
    assert helpers.rows(database, "SELECT name FROM conferences") == [("Southeastern Conference",)]
    assert {r[0] for r in helpers.rows(database, SHOWN)} == {"Mississippi State"}


def test_the_database_says_unknown_and_why_unconfirmed(site, database, capsys):
    """An unknown season shows as Unknown, never Independent, and stops no game; an unconfirmed one carries its reason."""
    school = {
        "all": [
            {"conference": "Unknown", "first": 1980, "last": 1984},
            {"conference": "Independent", "first": 1985, "last": 1985},
            {"conference": "Southeastern Conference", "first": 1986},
        ],
        "sports": {"baseball": 1980},
    }
    sec = {"all": [{"conference": "Southeastern Conference", "first": 1932}], "sports": {"baseball": 1932}}
    root = site({"Southern Miss": school, "LSU": sec}, unconfirmed=DOUBTS)
    argv = ["load", "--root", str(root), "--apply"]
    assert conferences.main(argv) == 0
    out = capsys.readouterr().out
    assert "of them unknown: 1" in out and "of them unconfirmed: 2" in out
    shown = (
        "SELECT c.name, c.year_start, c.year_end, c.known, c.unconfirmed_reason FROM program_conferences c "
        "JOIN teams t ON t.id = c.team_id WHERE t.name = 'Southern Miss' ORDER BY 2"
    )
    assert helpers.rows(database, shown) == [
        ("Unknown", 1981, 1985, False, None),
        ("Independent", 1986, 1986, True, None),
        ("Southeastern Conference", 1987, 1988, True, "No list."),
        ("Southeastern Conference", 1989, None, True, None),
    ]
    ours = [row[2:] for row in helpers.rows(database, LEVEL_ROWS) if row[0] == "Southern Miss"]
    assert ours == [(1981, 1985, None), (1986, None, "division_1")]
    game(database, "baseball", 1983, "LSU", "Southern Miss")
    game(database, "baseball", 1987, "LSU", "Southern Miss")
    capsys.readouterr()
    assert conferences.main(argv) == 0
    out = capsys.readouterr().out
    assert "conference games checked: 1" in out and "conference games not checked: 1" in out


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
    root = site(
        {"Mississippi State": sec, "LSU": sec, "Southern Miss": other, "Georgia": {**sec, "sports": {"baseball": 2000}}}
    )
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


def test_a_school_year_starts_on_july_1():
    """June is still the school year before."""
    assert [conferences.school_year(date(2027, m, d)) for m, d in ((6, 30), (7, 1), (12, 31))] == [2026, 2027, 2027]


def test_a_discontinued_program_ends_when_it_says(site):
    """Its last school year may be unknown, but it is one of the school's sports, a year, and none is recorded after it."""
    old = {
        "all": [{"conference": "Independent", "first": 1970}],
        "sports": {"football": [{"first": 1970, "last": 1974}]},
    }
    root = site({"Mississippi State": STATE, "Southern Miss": {**old, "discontinued": {"football": 1974}}})
    cfg = conferences.load_config(root)
    assert cfg["discontinued"] == {("Southern Miss", "football"): 1974}
    assert conferences.load_config(site({"Southern Miss": {**old, "discontinued": {"football": None}}}))[
        "discontinued"
    ] == {("Southern Miss", "football"): None}
    asked = [("Southern Miss", "football"), ("Mississippi State", "football"), ("Mississippi State", "softball")]
    assert conferences.unsettled(cfg, asked, 2026) == [("Mississippi State", "softball")]
    assert conferences.unsettled(conferences.load_config(site({"Southern Miss": old})), asked[:1], 2026) == asked[:1]
    where = "Southern Miss, discontinued, football"
    for last, said in ((1973, "it is recorded after its last school year."), ("1974", "'1974' isn't its last")):
        assert problems(site({"Southern Miss": {**old, "discontinued": {"football": last}}}))[0].startswith(
            f"{where}: {said}"
        )
    going = {**old, "sports": {"football": 1970}, "discontinued": {"football": 1974}}
    assert problems(site({"Southern Miss": going})) == [f"{where}: it is recorded after its last school year."]
    assert problems(site({"Southern Miss": {**old, "discontinued": {"soccer": 1974}}})) == [
        "Southern Miss, discontinued, soccer: isn't one of its `sports`."
    ]


TODAY = """
SELECT t.name, c.sport, c.status, c.name, c.last_season FROM current_conferences c
JOIN teams t ON t.id = c.team_id ORDER BY 1, 2
"""


def test_every_opponent_is_somewhere_today(site, database, capsys):
    """The load stops on a team played with no conference today; discontinued, or `Unknown`, is an answer."""
    sec = [{"conference": "Southeastern Conference", "first": 1932}]
    state = {"all": sec, "sports": {"football": 1944, "baseball": 1990}}
    then = {"all": [{**sec[0], "last": 1969}], "sports": {"football": [{"first": 1960, "last": 1969}]}}
    root = site({"Mississippi State": state, "Southern Miss": then})
    argv = ["load", "--root", str(root), "--apply"]
    assert conferences.main(argv) == 0
    game(database, "football", 1965, "Mississippi State", "Southern Miss")
    capsys.readouterr()
    assert conferences.main(argv) == 1
    assert "Southern Miss, football: has played, but isn't in a conference this school year; give one, or" in (
        capsys.readouterr().out
    )
    site({"Mississippi State": state, "Southern Miss": {**then, "discontinued": {"football": 1969}}})
    assert conferences.main(argv) == 0
    assert "discontinued programs: 1" in capsys.readouterr().out
    playing = [("Mississippi State", s, "active", "Southeastern Conference", None) for s in ("baseball", "football")]
    assert helpers.rows(database, TODAY) == [*playing, ("Southern Miss", "football", "discontinued", None, 1969)]
    unknown = {
        "all": [*then["all"], {"conference": "Unknown", "first": 2020}],
        "sports": {"football": [*then["sports"]["football"], {"first": 2020}]},
    }
    site({"Mississippi State": state, "Southern Miss": unknown})
    assert conferences.main(argv) == 0
    assert "opponents whose conference today is unknown: 1" in capsys.readouterr().out
    assert helpers.rows(database, TODAY) == [*playing, ("Southern Miss", "football", "unknown", None, None)]
