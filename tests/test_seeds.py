"""Tests for seeds.py: reading a sport's reviewed tournament seeds, and putting them on both sides of each game.

The load tests need a Postgres server (TEST_DATABASE_URL; see
conftest.database) and skip without one; they write their few games
directly.
"""

import helpers
import pytest
import seeds
import yaml
from publish import slug

NCAA = {
    "event": "NCAA Tournament",
    "season": 2019,
    "regional": {
        "Baton Rouge Regional": {"LSU": 1, "Southern Miss": 3},
        "Starkville Regional": {"Mississippi State": 1},
    },
    "national": {"LSU": 13, "Mississippi State": 6},
}
SEC = {"event": "SEC Tournament", "season": 2019, "tournament": {"Mississippi State": 4, "LSU": 5}}
EARLY = {"event": "NCAA Tournament", "season": 1971, "unseeded": True}


@pytest.fixture
def site(project):
    """A function that writes a seeds config of the tournaments given, and returns the project."""
    (project / "configs" / "imports").mkdir(exist_ok=True)

    def write(*tournaments):
        """Write the config."""
        (project / seeds.CONFIG).write_text(yaml.safe_dump({"sport": "baseball", "tournaments": list(tournaments)}))
        return project

    return write


def problems(root) -> list:
    """The problems load_config lists."""
    with pytest.raises(seeds.Problems) as e:
        seeds.load_config(root)
    return e.value.lines


def test_config(site, capsys):
    """A team can have a regional and a national seed; check prints each tournament."""
    root = site(
        NCAA, {**SEC, "unknown": ["Georgia"]}, EARLY, {**SEC, "season": 2020, "tournament": None, "unknown": ["LSU"]}
    )
    cfg = seeds.load_config(root)
    ncaa = cfg["tournaments"][("NCAA Tournament", 2019)]
    assert ncaa["seeds"]["LSU"] == [("national", 13, None), ("regional", 1, "Baton Rouge Regional")]
    assert ncaa["seeds"]["Southern Miss"] == [("regional", 3, "Baton Rouge Regional")]
    assert seeds.main(["check", "--root", str(root)]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "  1971 NCAA Tournament: unseeded",
        "  2019 NCAA Tournament: 2 national, 3 regional",
        "  2019 SEC Tournament: 2 tournament; unknown: Georgia",
        "  2020 SEC Tournament: no seeds; unknown: LSU",
    ]


def test_a_shared_name_is_the_college_except_by_region(site):
    """`Louisville` is the Cardinals in the NCAA Tournament, and the high school in the state playoffs."""
    root = site(
        {"event": "NCAA Tournament", "season": 2019, "national": {"Louisville": 7}},
        {"event": "MHSAA Playoffs", "season": 2019, "region": {"Region 2-5A": {"Louisville": 1}}},
    )
    found = seeds.load_config(root)["tournaments"]
    (college,), (school,) = (found[(e, 2019)]["seeds"] for e in ("NCAA Tournament", "MHSAA Playoffs"))
    assert college != "Louisville" and school == "Louisville"


def test_config_problems_are_listed_together(site, capsys):
    """Unknown teams, repeats, bad seeds, contradictions and empty tournaments are all listed."""
    root = site(
        {"event": "NCAA Tournament"},
        {**SEC, "seeds": {}},
        {**NCAA, "regional": {"A": {"LSU": 1, "Nowhere Tech": 2}, "B": {"LSU": 0}}, "unseeded": ["LSU"]},
        NCAA,
        {**EARLY, "tournament": {"LSU": "1"}},
        {"event": "SEC Tournament", "season": 1980},
    )
    assert problems(root) == [
        "None NCAA Tournament: give an event, a season and seeds by kind (tournament, national, world_series, regional, region, division).",
        "2019 SEC Tournament: give an event, a season and seeds by kind (tournament, national, world_series, regional, region, division).",
        "2019 NCAA Tournament: 'Nowhere Tech' is not in configs/teams.yaml.",
        "2019 NCAA Tournament: LSU's regional seed 0 is not a whole number above 0.",
        "2019 NCAA Tournament: LSU has two regional seeds.",
        "2019 NCAA Tournament: LSU has a seed, and is listed without one.",
        "2019 NCAA Tournament is listed twice.",
        "1971 NCAA Tournament: LSU's tournament seed '1' is not a whole number above 0.",
        "1971 NCAA Tournament: is unseeded, but gives seeds.",
        "1980 SEC Tournament: gives no seeds; say `unseeded: true` if it had none.",
    ]
    assert seeds.main(["check", "--root", str(root)]) == 1
    assert "10 problem(s) to settle" in capsys.readouterr().out


# ------------------------------------------------------------------ Postgres

GAMES = [
    ("1971-06-11", "NCAA Tournament", "Tulsa"),
    ("1998-05-23", "NCAA Tournament", "Washington"),
    ("1998-05-30", "NCAA Tournament", "Florida", "College World Series"),
    ("2019-03-01", None, "LSU"),
    ("2019-05-22", "SEC Tournament", "LSU"),
    ("2019-06-01", "NCAA Tournament", "LSU"),
]
SEEDS = """
SELECT g.played_on::text, t.name, s.kind::text, s.seed, s.group_name FROM appearance_seeds s
JOIN appearances a ON a.id = s.appearance_id JOIN games g ON g.id = a.game_id JOIN teams t ON t.id = a.team_id
ORDER BY 1, 2, 3
"""


def games(database: str, played=(GAMES[0], *GAMES[3:])) -> None:
    """Mississippi State's games in the database, each with its season on State's side alone."""
    with helpers.psycopg_connect(database) as conn:
        conn.execute("INSERT INTO sports (slug, directory, label) VALUES ('baseball', 'Baseball', 'Baseball')")
        ids = {
            t: conn.execute(
                "INSERT INTO teams (name, slug, level) VALUES (%s, %s, 'college') RETURNING id", (t, slug(t))
            ).fetchone()[0]
            for t in ("Mississippi State", *sorted({g[2] for g in played}))
        }
        state = ids["Mississippi State"]
        program = conn.execute(
            "INSERT INTO programs (team_id, sport) VALUES (%s, 'baseball') RETURNING id", (state,)
        ).fetchone()[0]
        seasons = {
            y: conn.execute(
                "INSERT INTO seasons (program_id, year_start, label, schedule_complete) VALUES (%s, %s, %s, true) RETURNING id",
                (program, int(y), y),
            ).fetchone()[0]
            for y in sorted({g[0][:4] for g in played})
        }
        for day, event, opponent, *part in played:
            game = conn.execute(
                "INSERT INTO games (sport, played_on, event, sub_event, source) VALUES ('baseball', %s, %s, %s, 'legacy') RETURNING id",
                (day, event, part[0] if part else None),
            ).fetchone()[0]
            conn.execute(
                "INSERT INTO appearances (game_id, team_id, side, season_id) VALUES (%s, %s, 'home', %s), (%s, %s, 'away', NULL)",
                (game, state, seasons[day[:4]], game, ids[opponent]),
            )


def test_load(site, database, capsys):
    """Both sides get their seeds, in tournament games alone; a dry run writes nothing, and a rerun replaces them."""
    games(database)
    root = site(NCAA, EARLY)
    argv = ["load", "--root", str(root)]
    assert seeds.main(argv) == 0
    out = capsys.readouterr().out
    assert "tournament games: 2" in out and "seeds recorded: 4" in out and "Dry run" in out
    assert "tournaments with no seeds listed: 2019 SEC Tournament" in out
    assert helpers.rows(database, SEEDS) == []
    site(NCAA, EARLY, {**SEC, "tournament": {"Mississippi State": 4}, "unknown": ["LSU"]})
    assert seeds.main([*argv, "--apply"]) == 0
    out = capsys.readouterr().out
    assert "teams with an unknown seed: 1" in out and "no seeds listed" not in out and "Written." in out
    ncaa = [
        ("2019-06-01", "LSU", "national", 13, None),
        ("2019-06-01", "LSU", "regional", 1, "Baton Rouge Regional"),
        ("2019-06-01", "Mississippi State", "national", 6, None),
        ("2019-06-01", "Mississippi State", "regional", 1, "Starkville Regional"),
    ]
    assert helpers.rows(database, SEEDS) == [("2019-05-22", "Mississippi State", "tournament", 4, None), *ncaa]
    site(NCAA, EARLY, {**SEC, "tournament": {"LSU": 5}, "unseeded": ["Mississippi State"]})
    assert seeds.main([*argv, "--apply"]) == 0
    assert helpers.rows(database, SEEDS) == [("2019-05-22", "LSU", "tournament", 5, None), *ncaa]


def test_a_missing_seed_or_game_stops_the_load(site, database, capsys):
    """A team with a game and no seed, and a tournament with no game, are listed, and nothing is written."""
    games(database)
    root = site({**SEC, "tournament": {"LSU": 5}}, {**SEC, "season": 2018})
    assert seeds.main(["load", "--apply", "--root", str(root)]) == 1
    assert capsys.readouterr().out.splitlines()[-3:] == [
        "2 problem(s); nothing written:",
        "  2019 SEC Tournament: Mississippi State has a game, but no seed is given.",
        "  2018 SEC Tournament: the database has no game of it.",
    ]
    assert helpers.rows(database, SEEDS) == []


def test_a_world_series_seed_is_only_in_its_games(site, database):
    """The College World Series' own seeds go on its games, beside the regional ones, and not on the regional's."""
    games(database, GAMES[1:3])
    state = {"Central Regional": {"Mississippi State": 4, "Washington": 3}, "South I Regional": {"Florida": 1}}
    ncaa = {"event": "NCAA Tournament", "season": 1998, "regional": state}
    root = site({**ncaa, "world_series": {"Florida": 1, "Mississippi State": 8}})
    assert seeds.main(["load", "--apply", "--root", str(root)]) == 0
    assert helpers.rows(database, SEEDS) == [
        ("1998-05-23", "Mississippi State", "regional", 4, "Central Regional"),
        ("1998-05-23", "Washington", "regional", 3, "Central Regional"),
        ("1998-05-30", "Florida", "regional", 1, "South I Regional"),
        ("1998-05-30", "Florida", "world_series", 1, None),
        ("1998-05-30", "Mississippi State", "regional", 4, "Central Regional"),
        ("1998-05-30", "Mississippi State", "world_series", 8, None),
    ]
