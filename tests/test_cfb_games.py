"""Tests for cfb_games.py: matching legacy games to CollegeFootballData's, settling differences, and loading Postgres.

Synthetic throughout: a small teams.yaml and import config in a throwaway
project, a dump file written by test_hs_games's helpers, and CFBD responses
built by test_cfbd's. The load test needs a Postgres server
(TEST_DATABASE_URL, as for test_hs_games) and skips without one.
"""

import json
from datetime import date

import cfb_games
import cfbd
import helpers
import hs_games
import pytest
import yaml
from pg import Problems
from test_cfbd import game
from test_hs_games import sql_value

TEAMS = {
    "teams": {
        "Southern Miss": None,
        "Houston Cougars": {"aliases": ["Houston"]},
        "Nevada": None,
        "Rice": None,
        "Memphis": None,
        "UAB": None,
        "Tulane": None,
        "Troy": None,
        "FIU": {"aliases": ["Florida International"]},
    }
}

# CFBD's line score for it has three periods: called early, as a person has checked.
STOPPED = {"team": "Southern Miss", "date": date(2011, 12, 3), "opponent": "Houston", "checked": ["score"]}

CONFIG = {
    "sport": "football",
    "programs": [{"team": "Southern Miss", "schema": "usmtabledata", "cfbd": "Southern Miss"}],
    "events": {"hawaiiBowl": "Hawaii Bowl", "cusaChampionship": "Conference USA Championship"},
    "decisions": [
        {"team": "Southern Miss", "date": date(2011, 9, 10), "opponent": "Rice", "field": "score", "keep": "cfbd"},
        {"team": "Southern Miss", "date": date(2011, 10, 1), "opponent": "Memphis", "field": "date", "keep": "legacy"},
        {"team": "Southern Miss", "date": date(2011, 10, 1), "opponent": "Memphis", "field": "side", "keep": "legacy"},
        {"team": "Southern Miss", "date": date(2011, 10, 15), "opponent": "UAB", "field": "score", "keep": "legacy"},
        {
            "team": "Southern Miss",
            "date": date(2011, 11, 5),
            "opponent": "Tulane",
            "field": "missing",
            "keep": "legacy",
        },
        {"team": "Southern Miss", "date": date(2011, 11, 12), "opponent": "Troy", "field": "missing", "keep": "cfbd"},
    ],
    "games": [
        {"team": "Southern Miss", "date": date(2011, 11, 19), "opponent": "FIU", "conference_game": True},
        {"team": "Southern Miss", "date": date(2011, 9, 10), "opponent": "Rice", "venue": "Rice Stadium"},
        {"team": "Southern Miss", "date": date(2011, 11, 19), "opponent": "FIU", "event": "Shreveport Classic"},
        STOPPED,
    ],
    "venues": {"Rice Stadium": {"city": "Houston", "state": "TX", "home_team": "Rice"}},
}

SEASON = ["yr", "head_coach", "wins", "losses", "cusa_wins", "cusa_losses"]
GAME = ["gameID", "yr", "gameday", "opponentName", "result", "points_for", "points_against", "location", "comboID"]

LEGACY_SEASONS = [(2011, "Larry Fedora", 9, 2, 9, 9), (2012, "Ellis Johnson", 0, 0, None, None)]
LEGACY_GAMES = [
    (1, 2011, "2011-09-10", "Rice", "Win", 31, 0, "road", 1),
    (2, 2011, "2011-10-01", "Memphis", "Win", 44, 7, "road", 1),
    (3, 2011, "2011-10-15", "UAB", "Win", 30, 3, "home", 1),
    (4, 2011, "2011-11-05", "Tulane", "Win", 20, 3, "hawaiiBowl", 1),
    (5, 2011, "2011-11-12", "Troy", "Win", 10, 0, "home", 1),
    (6, 2011, "2011-12-03", "Houston", "Win", 49, 28, "cusaChampionship", 1),
    (7, 2011, "2011-12-24", "Nevada", "Win", 24, 17, "hawaiiBowl", 1),
    (8, 2011, "2011-11-19", "Florida International", "Win", 7, 6, "home", 1),
    (9, 2012, "2012-09-01", "Rice", "Loss", 0, 7, "home", None),
]

CFBD_2011 = [
    game("2011-09-10T19:30:00.000Z", "Rice", "Southern Miss", 0, 30),
    game("2011-10-02T23:00:00.000Z", "Southern Miss", "Memphis", 44, 7, conference=True),
    game("2011-10-15T23:00:00.000Z", "Southern Miss", "UAB", 31, 3, conference=True, away_conference="Sun Belt"),
    game("2011-11-19T23:00:00.000Z", "Southern Miss", "FIU", 7, 6),
    game("2011-12-03T17:00:00.000Z", "Houston", "Southern Miss", 28, 49, venue=None, conference=True, lines=3),
    game("2011-12-25T01:00:00.000Z", "Southern Miss", "Nevada", 24, 17, venue=2, neutral=True,
         season_type="postseason", lines=5, conference=True),
    game("2011-12-31T01:00:00.000Z", "Southern Miss", "Tulane", None, None, completed=False, lines=0),
]  # fmt: skip


def dump_file(folder, seasons=LEGACY_SEASONS, games=LEGACY_GAMES) -> None:
    """Write usmtabledata's dump file with its season and game tables."""
    parts = []
    for table, cols, rows in (("season", SEASON, seasons), ("game", GAME, games)):
        body = ",\n".join(f"  `{c}` text" for c in cols)
        parts.append(f"CREATE TABLE `{table}` (\n{body}\n) ENGINE=InnoDB;")
        values = ",".join("(" + ",".join(sql_value(v) for v in r) + ")" for r in rows)
        parts.append(f"INSERT INTO `{table}` VALUES {values};")
    (folder / "dump-usmtabledata-202612171822.sql").write_text("\n".join(parts) + "\n")


@pytest.fixture
def site(project, tmp_path) -> dict:
    """A project with the small registry and config, a dump folder and cached CFBD responses."""
    (project / "configs" / "teams.yaml").write_text(yaml.safe_dump(TEAMS))
    with (project / "configs" / "venues.yaml").open("a") as venues:
        venues.write(
            "  Roberts Stadium: { city: Hattiesburg, state: MS, home: [Southern Miss] }\n  Shreveport Field: { city: Shreveport, state: LA, home: [Southern Miss] }\n"
        )
    (project / "configs" / "imports").mkdir(exist_ok=True)
    (project / cfb_games.CONFIG).write_text(yaml.safe_dump(CONFIG))
    dump = tmp_path / "dump"
    dump.mkdir()
    dump_file(dump)
    cache = project / cfbd.CACHE
    path = cfbd.games_path(cache, "southern_miss", 2011)
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(CFBD_2011))
    cfbd.venues_path(cache).write_text(
        json.dumps([{"id": 1, "timezone": "America/Chicago"}, {"id": 2, "timezone": "Pacific/Honolulu"}])
    )
    return {"root": project, "dump": dump, "cache": cache}


def config(site, **changes) -> None:
    """Rewrite the import config with `changes`."""
    (site["root"] / cfb_games.CONFIG).write_text(yaml.safe_dump({**CONFIG, **changes}))


def build(site) -> dict:
    """cfb_games.build on the site."""
    return cfb_games.build(site["root"], site["dump"], site["cache"])


def by_opponent(result) -> dict:
    """The built games by their opponent of Southern Miss."""
    return {g["away"] if g["home"] == "Southern Miss" else g["home"]: g for g in result["games"]}


def test_build_settles_every_difference(site):
    """Decisions and config entries settle each difference; events come from the legacy location."""
    result = build(site)
    games = by_opponent(result)
    assert sorted(games) == ["FIU", "Houston Cougars", "Memphis", "Nevada", "Rice", "Tulane", "UAB"]
    assert result["seasons"] == [{"team": "Southern Miss", "year": 2011, "coach": "Larry Fedora"}]
    assert result["dropped"] == [("usmtabledata", 5, "Troy")]
    assert result["source"] == "CFBD"
    rice = games["Rice"]
    assert (rice["home"], rice["away_score"], rice["home_score"], rice["venue"], rice["source"]) == (
        "Rice",
        30,
        0,
        "Rice Stadium",
        "cfbd",
    )
    memphis = games["Memphis"]
    assert (memphis["date"], memphis["home"], memphis["away"]) == (date(2011, 10, 1), "Memphis", "Southern Miss")
    assert games["UAB"]["home_score"] == 30
    tulane = games["Tulane"]
    assert (tulane["source"], tulane["neutral"], tulane["home"], tulane["event"]) == (
        "legacy",
        True,
        "Southern Miss",
        "Hawaii Bowl",
    )
    houston = games["Houston Cougars"]
    assert (houston["event"], houston["conference_game"], houston["neutral"]) == (
        "Conference USA Championship",
        False,
        False,
    )
    nevada = games["Nevada"]
    assert (nevada["date"], nevada["neutral"], nevada["overtimes"], nevada["event"]) == (
        date(2011, 12, 24),
        True,
        1,
        "Hawaii Bowl",
    )
    assert games["FIU"]["event"] == "Shreveport Classic"
    assert result["venues"] == {"Rice Stadium": {"city": "Houston", "state": "TX", "home_team": "Rice"}}
    notes = "\n".join(result["notes"])
    assert "Southern Miss 2011-12-30 vs. Tulane: not completed on CFBD; not loaded." in notes
    assert "Southern Miss 2011: the legacy database stored 9-2; the games give 7-0." in notes
    assert "the legacy database stored cusa 9-9; the conference games give 2-0." in notes


def test_conference_games_follow_the_rule(site):
    """Only CFBD conference games between members, in the regular season at no event, count; the config has the last word."""
    games = by_opponent(build(site))
    counted = sorted(name for name, g in games.items() if g["conference_game"])
    assert counted == ["FIU", "Memphis"]
    notes = "\n".join(build(site)["notes"])
    assert (
        "2011-10-15 UAB at Southern Miss: CFBD calls it a conference game, but it is between Conference USA and Sun Belt"
        in notes
    )
    assert (
        "2011-12-03 Southern Miss at Houston Cougars: CFBD calls it a conference game, but it is the Conference USA Championship"
        in notes
    )
    assert "2011-12-24 Nevada at Southern Miss: CFBD calls it a conference game, but it is the Hawaii Bowl" in notes
    assert (
        "2011-09-10 Southern Miss at Rice: both teams are in Conference USA, but CFBD doesn't call it a conference game."
        in notes
    )
    assert "FIU at Southern Miss: both teams" not in notes


def test_problems_are_listed_together(site):
    """Unknown names and locations, unsettled differences, a postseason game with no event and an unused decision."""
    config(
        site,
        decisions=CONFIG["decisions"][1:4] + [{**CONFIG["decisions"][0], "date": date(2011, 9, 9)}],
        events={"hawaiiBowl": "Hawaii Bowl"},
        games=[],
        venues={"Nowhere": {"home_team": "Nobody"}},
    )
    dump_file(site["dump"], games=LEGACY_GAMES + [(10, 2011, "2011-08-01", "Nobody", "Win", 1, 0, "home", 1)])
    response = CFBD_2011 + [game("2011-08-02T00:00:00.000Z", "Southern Miss", "Elsewhere", 1, 0)]
    cfbd.games_path(site["cache"], "southern_miss", 2011).write_text(json.dumps(response))
    with pytest.raises(Problems) as e:
        build(site)
    text = "\n".join(e.value.lines)
    assert "usmtabledata game 10: opponent 'Nobody' is not in configs/teams.yaml." in text
    assert "usmtabledata game 6: location 'cusaChampionship' is not a side or one of `events`." in text
    assert "CFBD Southern Miss 2011: opponent 'Elsewhere' is not in configs/teams.yaml." in text
    assert "Southern Miss 2011-09-10 vs. Rice: score is (31, 0) in the legacy database, (30, 0) on CFBD." in text
    assert "Southern Miss 2011-11-05 vs. Tulane: in the legacy database, not on CFBD." in text
    assert "Southern Miss 2011-11-12 vs. Troy: in the legacy database, not on CFBD." in text
    assert "2011-12-03 Southern Miss at Houston Cougars: a CFBD postseason game" not in text
    assert "Venue Nowhere: home team is not in configs/teams.yaml." in text
    assert "Decision for Southern Miss 2011-09-09 vs. Rice (score) matched no difference." in text


def test_a_postseason_game_needs_an_event(site):
    """A CFBD postseason game the legacy database names no event for stops the import."""
    dump_file(site["dump"], games=[g if g[0] != 7 else (*g[:7], "home", 1) for g in LEGACY_GAMES])
    with pytest.raises(Problems) as e:
        build(site)
    assert e.value.lines == [
        "Southern Miss 2011-12-24 vs. Nevada: side is home in the legacy database, neutral on CFBD.",
        "2011-12-24 Nevada at Southern Miss: a CFBD postseason game with no event; give it one in `games`.",
    ]


def test_missing_responses_and_bad_config(site):
    """No cached CFBD responses is a problem to fix by fetching; a malformed decision or venue stops at once."""
    cfbd.games_path(site["cache"], "southern_miss", 2011).unlink()
    cfbd.venues_path(site["cache"]).unlink()
    with pytest.raises(Problems) as e:
        build(site)
    assert e.value.lines[:2] == [
        "No CFBD venues: run `cfb_games.py fetch` first.",
        "No CFBD games for Southern Miss 2011: run `cfb_games.py fetch` first.",
    ]
    config(site, decisions=[{**CONFIG["decisions"][0], "keep": "ahsfhs"}])
    with pytest.raises(Problems, match="1 problem"):
        build(site)
    config(site, venues={"Rice Stadium": {"capacity": 1}})
    with pytest.raises(Problems) as e:
        build(site)
    assert e.value.lines[0].startswith("Venue Rice Stadium: keys must be among")


def run(site, *args, **kw) -> int:
    """cfb_games.main with --root and --dump."""
    return cfb_games.main([*args, "--dump", str(site["dump"]), "--root", str(site["root"])], **kw)


def test_main_fetch_check_and_problems(site, monkeypatch, capsys):
    """fetch asks for each season with a uniform; check prints the summary; problems exit 1."""
    asked = []
    monkeypatch.setattr(cfbd, "fetch", lambda cache, seasons: asked.extend(seasons) or 2)
    assert run(site, "fetch") == 0
    assert asked == [("Southern Miss", "southern_miss", 2011)]
    assert "Fetched 2 response(s)" in capsys.readouterr().out
    assert run(site, "check") == 0
    out = capsys.readouterr().out
    assert "1 seasons and 7 games." in out
    assert "game(s) at an event: Conference USA Championship, Hawaii Bowl, Shreveport Classic." in out
    config(site, decisions=[])
    assert run(site, "check") == 1
    assert "problem(s) to settle" in capsys.readouterr().out


class Connection:
    """A stand-in for a psycopg connection that records commit and rollback."""

    def __init__(self):
        """Nothing done yet."""
        self.done = []

    def __enter__(self):
        """Enter: return self."""
        return self

    def __exit__(self, *exc):
        """Exit: nothing to close."""
        return False

    def commit(self):
        """Record a commit."""
        self.done.append("commit")

    def rollback(self):
        """Record a rollback."""
        self.done.append("rollback")


def test_main_load_without_a_database(site, monkeypatch, capsys):
    """load hands the result to hs_games.load: rolled back without --apply, committed with; its problems roll back."""
    conn = Connection()
    loaded = []
    monkeypatch.setattr(hs_games, "load", lambda c, root, result, sport: loaded.append(sport) or {"games inserted": 7})
    monkeypatch.setattr(cfb_games, "rehome", lambda c, root, cfg: 0)
    monkeypatch.setenv("DATABASE_URL", "postgresql://unused")
    assert run(site, "load", connector=lambda url: conn) == 0
    assert run(site, "load", "--apply", connector=lambda url: conn) == 0
    assert conn.done == ["rollback", "commit"] and loaded == ["football", "football"]
    assert "games inserted: 7" in capsys.readouterr().out

    def refuse(c, root, result, sport):
        """Raise as hs_games.load does for a game whose sides have swapped."""
        raise Problems(["swapped"])

    monkeypatch.setattr(hs_games, "load", refuse)
    assert run(site, "load", "--apply", connector=lambda url: conn) == 1
    assert conn.done[-1] == "rollback" and "swapped" in capsys.readouterr().out


def test_a_college_opponent_recorded_as_a_high_school_is_moved(site, database, capsys):
    """An appearance first written under a high school of the same name moves to the college team, once."""
    teams = {"teams": {**TEAMS["teams"], "Rice": {"mshs": True}, "Rice Owls": {"aliases": ["Rice"]}}}
    registry = site["root"] / "configs" / "venues.yaml"
    registry.write_text(registry.read_text().replace("home: [Houston Cougars, Rice]", "home: [Rice Owls]"))
    (site["root"] / "configs" / "teams.yaml").write_text(yaml.safe_dump(teams))
    with helpers.psycopg_connect(database) as conn:
        conn.execute("INSERT INTO sports (slug, directory, label) VALUES ('football', 'Football', 'Football')")
        for name, mshs in (("Rice", True), ("Rice Owls", False), ("Southern Miss", False), ("Mize", True)):
            conn.execute(
                "INSERT INTO teams (name, slug, mshs) VALUES (%s, %s, %s)", (name, name.lower().replace(" ", "-"), mshs)
            )
        for day, other in (("2011-09-10", "Southern Miss"), ("2011-09-17", "Mize")):
            game = conn.execute(
                "INSERT INTO games (sport, played_on, source) VALUES ('football', %s, 'cfbd') RETURNING id", (day,)
            ).fetchone()[0]
            conn.execute(
                "INSERT INTO appearances (game_id, team_id, side) SELECT %s, id, CASE name WHEN 'Rice' THEN 'home'::side ELSE 'away'::side END "
                "FROM teams WHERE name IN ('Rice', %s)",
                (game, other),
            )
    assert run(site, "load", "--apply") == 0
    assert "appearances moved off a high school: 1" in capsys.readouterr().out
    # The high school's game against a high school stays its own.
    assert helpers.rows(database, "SELECT g.played_on::text, t.name FROM appearances a JOIN teams t ON t.id = a.team_id "
                                  "JOIN games g ON g.id = a.game_id WHERE t.name LIKE 'Rice%' ORDER BY 1") == [
        ("2011-09-10", "Rice Owls"), ("2011-09-17", "Rice"),
    ]  # fmt: skip
    assert run(site, "load", "--apply") == 0
    assert "appearances moved off a high school: 0" in capsys.readouterr().out


def test_load_writes_and_reruns(site, database, capsys):
    """--apply writes every game with its event and source; a second run updates the same games."""
    assert run(site, "load", "--apply") == 0
    assert "games inserted: 7" in capsys.readouterr().out
    assert run(site, "load", "--apply") == 0
    assert "games updated: 7" in capsys.readouterr().out
    assert helpers.rows(database, "SELECT count(*), count(event), count(*) FILTER (WHERE neutral_site) FROM games") == [
        (7, 4, 2)
    ]
    assert helpers.rows(database, "SELECT source, count(*) FROM games GROUP BY 1 ORDER BY 1") == [
        ("cfbd", 6),
        ("legacy", 1),
    ]
    assert helpers.rows(
        database, "SELECT legacy_id, game_id IS NULL, notes FROM legacy_rows WHERE legacy_id = '5'"
    ) == [("5", True, "Not imported: not on CFBD, and left out by decision.")]


def test_former_names_are_shown_for_their_seasons(site, database, capsys):
    """A former name is shown for games in its seasons, else a display name; an alias or display the registry drops is dropped."""
    teams = {"teams": {**TEAMS["teams"], "Rice": {"aliases": ["Rice Owls"], "display": "Rice U.",
                                                  "former_names": [{"name": "Rice Institute", "last": 2011}]},
                       "Nevada": {"display": "Nevada Wolf Pack", "former_names": [{"name": "Nevada-Reno", "first": 2012}]}}}  # fmt: skip
    (site["root"] / "configs" / "teams.yaml").write_text(yaml.safe_dump(teams))
    assert run(site, "load", "--apply") == 0
    names = "SELECT t.name, n.name FROM appearance_names n JOIN teams t ON t.id = n.team_id WHERE t.name IN ('Rice', 'Nevada')"
    assert sorted(helpers.rows(database, names)) == [("Nevada", "Nevada Wolf Pack"), ("Rice", "Rice Institute")]
    assert helpers.rows(database, "SELECT name, first_season, last_season FROM team_names ORDER BY 1") == [
        ("Nevada-Reno", 2012, None),
        ("Rice Institute", None, 2011),
    ]
    teams["teams"]["Rice"] = None
    (site["root"] / "configs" / "teams.yaml").write_text(yaml.safe_dump(teams))
    assert run(site, "load", "--apply") == 0
    assert helpers.rows(
        database, "SELECT count(*) FROM team_aliases a JOIN teams t ON t.id = a.team_id WHERE t.name = 'Rice'"
    ) == [(0,)]
    assert sorted(helpers.rows(database, names)) == [("Nevada", "Nevada Wolf Pack"), ("Rice", "Rice")]
    assert helpers.rows(database, "SELECT display_name FROM teams WHERE name = 'Rice'") == [(None,)]


# ------------------------------------------------------------------ seasons from a first year, neutral sites, venues


def test_seasons_from_a_first_year():
    """`from` adds every season from it to the last legacy one; a season the legacy database lacks has no coach or record."""
    legacy = {
        "season": [
            {"yr": 2011, "head_coach": "A", "wins": 1, "losses": 0},
            {"yr": 2013, "head_coach": "B", "wins": 0, "losses": 1},
        ],
        "game": [{"yr": 2011, "comboID": 1}, {"yr": 2013, "comboID": None}],
    }
    assert [s["yr"] for s in cfb_games.seasons(legacy)] == [2011]
    assert cfb_games.seasons(legacy, 2010) == [
        {"yr": 2010, "head_coach": None, "wins": None, "losses": None},
        legacy["season"][0],
        {"yr": 2012, "head_coach": None, "wins": None, "losses": None},
        legacy["season"][1],
    ]
    assert cfb_games.seasons({"season": [], "game": []}, 2010) == []


VENUES = [
    {"id": 1, "name": "Roberts Stadium", "city": "Hattiesburg", "state": "MS", "timezone": "America/Chicago", "latitude": 31.3, "longitude": -89.3},
    {"id": 2, "name": "Aloha Stadium", "city": "Honolulu", "state": "HI", "timezone": "Pacific/Honolulu"},
    {"id": 7, "name": "Shreveport Field", "city": "Shreveport", "state": "LA"},
]  # fmt: skip


def test_neutral_sites_and_venues(site):
    """A legacy side that differs from CFBD's site needs a decision; CFBD's venues go on its games, and an entry may name one."""
    cfbd.venues_path(site["cache"]).write_text(json.dumps(VENUES))
    response = [{**g, "neutralSite": True} if g["awayTeam"] == "UAB" else g for g in CFBD_2011]
    cfbd.games_path(site["cache"], "southern_miss", 2011).write_text(json.dumps(response))
    dump_file(site["dump"], games=[(*g[:7], "neutral", 1) if g[0] == 2 else g for g in LEGACY_GAMES])
    with pytest.raises(Problems) as e:
        build(site)
    assert e.value.lines == ["Southern Miss 2011-10-15 vs. UAB: side is home in the legacy database, neutral on CFBD."]
    # The config's own decision for Memphis's side (`keep: legacy`) keeps its legacy neutral site.
    decision = {
        "team": "Southern Miss",
        "date": date(2011, 10, 15),
        "opponent": "UAB",
        "field": "side",
        "keep": "legacy",
    }
    extra = {"team": "Southern Miss", "date": date(2011, 11, 19), "opponent": "FIU", "venue": "Shreveport Field"}
    config(site, decisions=[*CONFIG["decisions"], decision], games=[*CONFIG["games"], extra])
    result = build(site)
    games = by_opponent(result)
    assert (games["Memphis"]["neutral"], games["Memphis"]["home"]) == (True, "Southern Miss")
    assert (games["UAB"]["neutral"], games["UAB"]["home"], games["UAB"]["venue"]) == (
        False,
        "Southern Miss",
        "Roberts Stadium",
    )
    assert games["Nevada"]["venue"] == "Aloha Stadium" and games["FIU"]["venue"] == "Shreveport Field"
    assert result["venues"]["Roberts Stadium"] == {
        "city": "Hattiesburg",
        "state": "MS",
        "latitude": 31.3,
        "longitude": -89.3,
    }
    assert set(result["venues"]) == {"Roberts Stadium", "Aloha Stadium", "Shreveport Field", "Rice Stadium"}


def test_a_first_season_and_a_season_with_no_games(site):
    """With `from`, a season CFBD has no games for loads nothing and is noted; `from` must be a year."""
    config(site, programs=[{**CONFIG["programs"][0], "from": 2010}])
    cfbd.games_path(site["cache"], "southern_miss", 2010).write_text("[]")
    rice = game("2012-09-01T23:00:00.000Z", "Southern Miss", "Rice", 0, 7)
    cfbd.games_path(site["cache"], "southern_miss", 2012).write_text(json.dumps([rice]))
    result = build(site)
    assert [s["year"] for s in result["seasons"]] == [2011, 2012]
    assert "Southern Miss 2010: no games on CFBD or in the legacy database; no season loaded." in result["notes"]
    for bad in ("1936", True):
        config(site, programs=[{**CONFIG["programs"][0], "from": bad}])
        with pytest.raises(Problems, match="1 problem"):
            build(site)


def test_coaches_from_the_config(site):
    """`coaches` sets a season's coach, `coach_names` corrects a spelling; a coach for a season not imported is a problem."""
    config(site, coach_names={"Larry Fedora": "Larry Fedora Jr."})
    assert build(site)["seasons"][0]["coach"] == "Larry Fedora Jr."
    config(site, coaches={"Southern Miss": {2011: "June Jones"}})
    assert build(site)["seasons"][0]["coach"] == "June Jones"
    config(site, coaches={"Southern Miss": {2015: "June Jones"}})
    with pytest.raises(Problems) as e:
        build(site)
    assert "Coach for Southern Miss 2015: no such season is imported." in e.value.lines


def test_a_view_cfbd_alone_gives_defers_to_a_settled_one():
    """A tracked opponent's bare CFBD view takes the facts of the view the legacy database settled; two bare views are left."""
    settled = {"team": "Mississippi State", "date": "1987-10-17", "side": "away", "neutral": True, "score": (14, 18),
               "forfeit": False, "legacy": [("footballtabledata", 1, "x")]}  # fmt: skip
    bare = {"team": "Southern Miss", "date": "1987-10-17", "side": "home", "neutral": False, "score": (18, 14),
            "forfeit": False, "legacy": []}  # fmt: skip
    views = {"k": [bare, settled], "j": [dict(bare), dict(bare, team="X")]}
    cfb_games.defer(views)
    assert views["k"][0] is settled
    assert (bare["side"], bare["neutral"], bare["score"]) == ("home", True, (18, 14))
    assert views["j"][1]["team"] == "X" and not views["j"][1]["neutral"]


def test_a_cfbd_venue_takes_its_name_now(site):
    """`cfbd_venues` renames a CFBD venue whose name is out of date, on its games and in the venues."""
    cfbd.venues_path(site["cache"]).write_text(json.dumps(VENUES))
    # The Memphis game, moved to Memphis by its decision, keeps CFBD's venue for it: the visitor's own.
    at_home = {"team": "Southern Miss", "date": date(2011, 10, 1), "opponent": "Memphis", "checked": ["home"]}
    config(site, cfbd_venues={"Roberts Stadium": "Renasant Stadium"}, games=[*CONFIG["games"], at_home])
    result = build(site)
    assert by_opponent(result)["UAB"]["venue"] == "Renasant Stadium"
    assert "Renasant Stadium" in result["venues"] and "Roberts Stadium" not in result["venues"]


def test_a_season_with_more_than_one_coach(site):
    """A later coach's `from` must be a game of the season."""
    config(
        site, coaches={"Southern Miss": {2011: ["Larry Fedora", {"name": "June Jones", "from": date(2011, 12, 31)}]}}
    )
    with pytest.raises(Problems) as e:
        build(site)
    assert "Coach June Jones for Southern Miss 2011: `from` 2011-12-31 is no game of the season." in e.value.lines


def test_load_names_each_games_coach(site, database, capsys):
    """Each game names the coach in charge on its date; a reload with one coach drops the others."""
    staff = ["Larry Fedora", {"name": "June Jones", "note": "Interim", "from": date(2011, 11, 19)}]
    config(site, coaches={"Southern Miss": {2011: staff}})
    assert run(site, "load", "--apply") == 0
    capsys.readouterr()
    assert helpers.rows(
        database,
        "SELECT sc.ordinal, c.name, sc.note FROM season_coaches sc JOIN coaches c ON c.id = sc.coach_id ORDER BY 1",
    ) == [(1, "Larry Fedora", None), (2, "June Jones", "Interim")]
    worn = helpers.rows(
        database,
        "SELECT g.played_on::text, a.coach_ordinal FROM appearances a JOIN games g ON g.id = a.game_id "
        "JOIN teams t ON t.id = a.team_id WHERE t.name = 'Southern Miss' ORDER BY 1",
    )
    assert {o for d, o in worn if d < "2011-11-19"} == {1} and {o for d, o in worn if d >= "2011-11-19"} == {2}
    config(site, coaches={"Southern Miss": {2011: "Larry Fedora"}})
    assert run(site, "load", "--apply") == 0
    assert helpers.rows(database, "SELECT count(*) FROM season_coaches") == [(1,)]
    assert helpers.rows(database, "SELECT count(*) FROM appearances WHERE coach_ordinal IS NOT NULL") == [(0,)]


def test_independents_share_no_conference():
    """CFBD names every independent's conference `FBS Independents`: a game between two isn't a conference game."""
    game = {
        "date": "1993-10-16", "away": "Louisville Cardinals", "home": "Southern Miss", "event": None, "postseason": False,
        "conferences": ("FBS Independents", "FBS Independents"), "conference_game": True,
    }  # fmt: skip
    unflagged = {**game, "conference_game": False}
    (note,) = cfb_games.conference_games([game, unflagged])
    assert game["conference_game"] is False
    assert note.endswith("but it is between FBS Independents and FBS Independents; not counted as one.")
