"""Tests for cbb_games.py: matching legacy basketball games to the media guide's and CBBD's, settling, and loading.

Synthetic throughout: a small teams.yaml and import config in a throwaway
project, a dump file written with test_hs_games's helpers, a guide whose
text stands in for pdftotext's, and CBBD responses built by test_cbbd's
helper. The load tests need a Postgres server (TEST_DATABASE_URL) and skip
without one.
"""

import json
from datetime import date

import cbb_games
import cbbd
import helpers
import hs_games
import media_guide
import pytest
import wikipedia
import yaml
from pg import Problems
from test_cbbd import game
from test_cfb_games import Connection
from test_hs_games import sql_value

TEAMS = {
    "teams": {
        "Mississippi State": None,
        "Troy": None,
        "LSU": None,
        "Georgia": None,
        "Utah": None,
        "Florida": None,
        "Kentucky": {"aliases": ["UK"]},
        "Alabama": None,
    }
}

MS = "Mississippi State"
CONFIG = {
    "sport": "mens_basketball",
    "programs": [
        {
            "team": MS,
            "schema": "mbktabledata",
            "through": 2009,
            "guides": [{"url": "https://example.com/pdf/Guide.pdf", "pages": [1, 2],
                        "source": "msu-mens-basketball-record-book"}],
        }
    ],
    "types": {
        "SEC": {"conference_game": True},
        "Non-Conference": {"conference_game": False},
        "SECT Quarterfinals": {"event": "SEC Tournament", "round": "Quarterfinals"},
        "NCAA Round of 64": {"event": "NCAA Tournament", "round": "Round of 64"},
    },
    "vacated": {2009: "NCAA: vacated."},
    "decisions": [
        {"team": MS, "date": date(2009, 11, 20), "opponent": "Troy", "field": "score", "keep": "source"},
        {"team": MS, "date": date(2010, 2, 1), "opponent": "Florida", "field": "missing", "keep": "source"},
        {"team": MS, "date": date(2010, 11, 12), "opponent": "Kentucky", "field": "side", "keep": "source"},
    ],
    "cancelled": [
        {"team": MS, "date": date(2011, 3, 10), "note": "Cancelled.", "event": "SEC Tournament", "round": "Quarterfinals"}
    ],
    "games": [{"team": MS, "date": date(2010, 3, 11), "opponent": "Georgia", "event": "SEC Tournament", "round": "Quarterfinals"}],
    "venues": {"Humphrey Coliseum": {"city": "Starkville", "state": "MS", "home_team": MS}},
}  # fmt: skip

GUIDE = """\
2009-10 \u2022 3-1 \u2022 1-0 SEC
DATE OPPONENT                              RANK W/L    SCORE MARGIN       RECORD
11/20 Troy                                        W       80-60    +20           1-0
01/05 LSU [SEC]                                   W [V]   70-60    +10     2-0 \u2022 1-0
SEC TOURNAMENT \u2022 QUARTERFINALS \u2022 NASHVILLE, TENNESSEE
03/11 vs. Georgia                                 W       65-60     +5           3-0
NCAA TOURNAMENT \u2022 1ST ROUND
03/18 vs. Utah                                    L       70-60    -10           3-1
"""

SEASON = ["yr", "head_coach", "wins", "losses", "sec_wins", "sec_losses"]
GAME = ["gameID", "yr", "gameday", "opponentName", "result", "points_for", "points_against", "type", "location",
        "uniformID"]  # fmt: skip
LEGACY_SEASONS = [("09-2010", "Rick Stansbury", 3, 1, 1, 0), ("10-2011", "Rick Stansbury", 2, 0, 2, 0)]
LEGACY_GAMES = [
    (1, "09-2010", "2009-11-20", "Troy", "Win", 80, 61, "Non-Conference", "home", 1),
    (2, "09-2010", "2010-01-05", "LSU", "Win", 70, 60, "SEC", "home", 1),
    (3, "09-2010", "2010-03-18", "Utah", "Loss", 60, 70, "NCAA Round of 64", "ncaa", 1),
    (4, "09-2010", "2010-02-01", "Florida", "Win", 1, 0, "SEC", "home", None),
    (5, "10-2011", "2010-11-12", "UK", "Win", 70, 50, "SEC", "road", 1),
    (6, "10-2011", "2011-03-11", "Alabama", "Win", 60, 55, "SECT Quarterfinals", "secT", 1),
]
CBBD_2011 = [
    game("2010-11-13T01:00:00.000Z", MS, "Kentucky", 70, 50, conference=True),
    game("2011-02-01T01:00:00.000Z", "Alabama", MS, None, None, status="postponed"),
    game("2011-03-10T18:00:00.000Z", MS, "TBD", None, None, neutral=True, status="cancelled", periods=0),
    game("2011-03-11T18:00:00.000Z", "Alabama", MS, 55, 60, neutral=True, conference=True, periods=3,
         notes="SEC Tournament - Quarterfinal", venue="Bridgestone Arena", city="Nashville", state="TN"),
    game("2011-03-20T18:00:00.000Z", MS, "Kentucky", None, None, status="scheduled"),
]  # fmt: skip


def dump_file(folder, seasons=LEGACY_SEASONS, games=LEGACY_GAMES) -> None:
    """Write mbktabledata's dump file with its season and game tables."""
    parts = []
    for table, cols, rows in (("season", SEASON, seasons), ("game", GAME, games)):
        body = ",\n".join(f"  `{c}` text" for c in cols)
        parts.append(f"CREATE TABLE `{table}` (\n{body}\n) ENGINE=InnoDB;")
        values = ",".join("(" + ",".join(sql_value(v) for v in r) + ")" for r in rows)
        parts.append(f"INSERT INTO `{table}` VALUES {values};")
    (folder / "dump-mbktabledata-202612171821.sql").write_text("\n".join(parts) + "\n")


@pytest.fixture
def site(project, tmp_path, monkeypatch) -> dict:
    """A project with the small registry and config, a dump folder, a cached guide and a CBBD response."""
    (project / "configs" / "teams.yaml").write_text(yaml.safe_dump(TEAMS))
    (project / "configs" / "imports").mkdir(exist_ok=True)
    (project / cbb_games.CONFIG).write_text(yaml.safe_dump(CONFIG))
    dump = tmp_path / "dump"
    dump.mkdir()
    dump_file(dump)
    guide = media_guide.pdf_path(project / cbb_games.GUIDE_CACHE, CONFIG["programs"][0]["guides"][0]["url"])
    guide.parent.mkdir(parents=True)
    guide.write_bytes(b"%PDF")
    monkeypatch.setattr(media_guide, "text", lambda pdf, first, last: GUIDE)
    cache = project / cbbd.CACHE
    path = cbbd.games_path(cache, "mississippi_state", 2011)
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(CBBD_2011))
    return {"root": project, "dump": dump, "cache": cache, "guide": guide}


def config(site, **changes) -> None:
    """Rewrite the import config with `changes`."""
    (site["root"] / cbb_games.CONFIG).write_text(yaml.safe_dump({**CONFIG, **changes}))


def build(site) -> dict:
    """cbb_games.build on the site."""
    return cbb_games.build(site["root"], site["dump"], site["cache"])


def problems(site) -> list:
    """The problems build raises."""
    with pytest.raises(Problems) as e:
        build(site)
    return e.value.lines


def by_opponent(result) -> dict:
    """The built games by their opponent of Mississippi State (None for the cancelled one)."""
    return {g["away"] if g["home"] == MS else g["home"]: g for g in result["games"]}


def test_build_settles_every_difference(site):
    """Guide and CBBD seasons, settled by decisions; events, rulings, a cancelled game, and notes for the rest."""
    result = build(site)
    games = by_opponent(result)
    assert sorted(games, key=str) == ["Alabama", "Georgia", "Kentucky", "LSU", None, "Troy", "Utah"]
    assert [(s["year"], s["label"], s["coach"]) for s in result["seasons"]] == [
        (2009, "2009-10", "Rick Stansbury"), (2010, "2010-11", "Rick Stansbury"),
    ]  # fmt: skip
    troy, lsu, georgia, utah = (games[k] for k in ("Troy", "LSU", "Georgia", "Utah"))
    assert (troy["home_score"], troy["away_score"], troy["source"]) == (80, 60, "msu-mens-basketball-record-book")
    assert (lsu["official"], lsu["ruling"], lsu["conference_game"]) == ({MS: "vacated"}, "NCAA: vacated.", True)
    assert (georgia["event"], georgia["round"], georgia["neutral"], georgia["legacy"]) == (
        "SEC Tournament", "Quarterfinals", True, [],
    )  # fmt: skip
    assert (utah["event"], utah["round"], utah["home"], utah["neutral"]) == (
        "NCAA Tournament",
        "Round of 64",
        "Utah",
        True,
    )
    kentucky, alabama = games["Kentucky"], games["Alabama"]
    assert (kentucky["home"], kentucky["neutral"], kentucky["source"], kentucky["venue"]) == (
        MS, False, "cbbd", "Humphrey Coliseum",
    )  # fmt: skip
    assert (alabama["event"], alabama["conference_game"], alabama["overtimes"]) == ("SEC Tournament", False, 1)
    assert result["venues"]["Bridgestone Arena"] == {"city": "Nashville", "state": "TN"}
    assert result["venues"]["Humphrey Coliseum"]["home_team"] == MS
    cancelled = games[None]
    assert (cancelled["status"], cancelled["note"], cancelled["home_score"], cancelled["seasons"]) == (
        "cancelled", "Cancelled.", None, [(MS, 2010)],
    )  # fmt: skip
    assert result["dropped"] == [("mbktabledata", 4, "Florida")]
    notes = result["notes"]
    assert f"{MS} 2011-01-31 vs. Alabama: postponed on CBBD; not loaded." in notes
    assert f"{MS} 2011-03-20 vs. Kentucky: scheduled on CBBD; not loaded." in notes
    assert f"{MS} 09-2010: the legacy database stored 3-1; the games give 2-1." in notes


def test_problems_are_listed_together(site, monkeypatch):
    """Unknown names and types, unsettled differences, missing events, rulings and entries all stop the import."""
    games = [*LEGACY_GAMES, (7, "10-2011", "2011-01-01", "Nobody", "Win", 1, 0, "SEC", "home", 1),
             (8, "10-2011", "2011-01-02", "Alabama", "Win", 1, 0, "Exhibition", "home", 1)]  # fmt: skip
    dump_file(site["dump"], games=games)
    response = [*CBBD_2011, game("2011-01-08T01:00:00.000Z", MS, "Somebody", 1, 0)]
    site["cache"].joinpath("games", "mississippi_state-2011.json").write_text(json.dumps(response))
    guide = GUIDE.replace("vs. Utah", "vs. Wherever")
    monkeypatch.setattr(media_guide, "text", lambda pdf, first, last: guide)
    config(site, decisions=CONFIG["decisions"][1:] + [
        {"team": MS, "date": date(2011, 1, 1), "opponent": "Troy", "field": "date", "keep": "legacy"}],
        games=[], vacated={}, cancelled=[{"team": MS, "date": date(2011, 1, 1), "note": "x"}],
        coaches={MS: {1999: "Nobody"}}, venues={"Arena": {"home_team": "Nowhere"}})  # fmt: skip
    lines = problems(site)
    assert lines == [
        "Media guide Mississippi State 2009-10: opponent 'Wherever' is not in configs/teams.yaml.",
        f"{MS} 2009-11-20 vs. Troy: score is (80, 61) in the legacy database, (80, 60) in the guide.",
        f"{MS} 2010-03-18 vs. Utah: in the legacy database, not in the guide.",
        f"CBBD {MS} 2011-01-07: opponent 'Somebody' is not in configs/teams.yaml.",
        f"{MS} 2011-03-10 vs. TBD: cancelled on CBBD; give it a `cancelled` entry.",
        "mbktabledata game 7: opponent 'Nobody' is not in configs/teams.yaml.",
        "mbktabledata game 8: type 'Exhibition' is not one of `types`.",
        "2010-03-11 Mississippi State at Georgia: a postseason game with no event (the guide's heading: "
        "SEC TOURNAMENT \u2022 QUARTERFINALS \u2022 NASHVILLE, TENNESSEE); give it an `event` and `round` in `games`.",
        f"The guide marks {MS}'s 2010-01-05 win vacated; give its season (2009-10) a `vacated` ruling.",
        f"Cancelled entry for {MS} 2011-01-01 matches no cancelled CBBD game.",
        "Venue Arena: home team is not in configs/teams.yaml.",
        f"Coach for {MS} 1999: no such season is imported.",
        f"Decision for {MS} 2011-01-01 vs. Troy (date) matched no difference.",
    ]


def test_missing_sources_and_bad_config(site):
    """No guide, no CBBD response or no such guide season stops the import; bad config keys stop it at once."""
    site["guide"].unlink()
    site["cache"].joinpath("games", "mississippi_state-2011.json").unlink()
    lines = problems(site)
    assert lines[:3] == [
        "No media guide Guide.pdf for Mississippi State: run `cbb_games.py fetch` first.",
        "Media guide Mississippi State: no season 2009-10.",
        "No CBBD games for Mississippi State 2010-11: run `cbb_games.py fetch` first.",
    ]
    for changes, start in (
        ({"decisions": [{"field": "score", "keep": "cfbd"}]}, "Decision"),
        ({"venues": {"Arena": {"capacity": 1}}}, "Venue Arena: keys must be among"),
        ({"types": {"SEC": {"league": True}}}, "Type 'SEC': keys must be among"),
        ({"programs": [{**CONFIG["programs"][0], "after": "espn"}]}, "Program Mississippi State: `after` must be"),
        (
            {"programs": [{**CONFIG["programs"][0], "after": "wikipedia"}]},
            "Program Mississippi State: `after: wikipedia`",
        ),
    ):
        config(site, **changes)
        assert problems(site)[0].startswith(start)


def test_a_guide_problem_and_a_vacated_game_not_imported(site, monkeypatch):
    """A guide season that doesn't add up stops the import, and so does a vacated mark on a day with no game."""
    guide = GUIDE.replace("2009-10 \u2022 3-1", "2009-10 \u2022 4-1") + (
        "2008-09 \u2022 1-0\n12/01 Troy                W [V]   80-60    +20           1-0\n"
    )
    monkeypatch.setattr(media_guide, "text", lambda pdf, first, last: guide)
    config(site, vacated={2009: "x", 2008: "y"})
    assert problems(site) == [
        "Media guide 2009-10: its games give 3-1, its header 4-1; a game line wasn't read.",
        f"The guide marks {MS}'s 2008-12-01 win vacated, but no game of that day is imported.",
    ]


def test_a_conference_flag_the_legacy_type_contradicts_is_a_difference(site):
    """A legacy game whose type contradicts the source's conference flag, outside any event, needs a decision."""
    games = [*LEGACY_GAMES[:1], (2, "09-2010", "2010-01-05", "LSU", "Win", 70, 60, "Non-Conference", "home", 1),
             *LEGACY_GAMES[2:]]  # fmt: skip
    dump_file(site["dump"], games=games)
    assert problems(site) == [
        f"{MS} 2010-01-05 vs. LSU: conference is False in the legacy database, True in the guide."
    ]
    decide = {"team": MS, "date": date(2010, 1, 5), "opponent": "LSU", "field": "conference"}
    config(site, decisions=[*CONFIG["decisions"], {**decide, "keep": "legacy"}])
    assert by_opponent(build(site))["LSU"]["conference_game"] is False
    config(site, decisions=[*CONFIG["decisions"], {**decide, "keep": "source"}])
    assert by_opponent(build(site))["LSU"]["conference_game"] is True


def test_seasons_and_labels():
    """A legacy season's start year and its label."""
    assert cbb_games.season_start("62-1963") == 1962 and cbb_games.season_start("19-2020") == 2019
    assert cbb_games.label(1962) == "1962-63" and cbb_games.label(1999) == "1999-00"


def run(site, *args, **kw) -> int:
    """cbb_games.main with --root and --dump."""
    return cbb_games.main([*args, "--dump", str(site["dump"]), "--root", str(site["root"])], **kw)


def test_main_fetch_check_and_problems(site, monkeypatch, capsys):
    """fetch asks for the guide and each CBBD season; check prints the summary; problems exit 1."""
    asked = []
    monkeypatch.setattr(media_guide, "fetch", lambda cache, url: asked.append(url) or True)
    monkeypatch.setattr(cbbd, "fetch", lambda cache, seasons, refresh: asked.extend(seasons) or 1)
    monkeypatch.setattr(wikipedia, "fetch", lambda cache, titles, refresh: asked.extend(titles) or 0)
    assert run(site, "fetch") == 0
    assert asked == ["https://example.com/pdf/Guide.pdf", (MS, "mississippi_state", 2011)]
    assert "Fetched 1 guide(s), 1 CBBD response(s) and 0 Wikipedia page(s)" in capsys.readouterr().out
    assert run(site, "check") == 0
    out = capsys.readouterr().out
    assert "2 seasons and 7 games." in out
    assert "4 game(s) at an event: NCAA Tournament, SEC Tournament." in out
    config(site, decisions=[])
    assert run(site, "check") == 1
    assert "problem(s) to settle" in capsys.readouterr().out


def test_main_load_without_a_database(site, monkeypatch, capsys):
    """load hands the result to hs_games.load: rolled back without --apply, committed with; its problems roll back."""
    conn = Connection()
    loaded = []
    monkeypatch.setattr(hs_games, "load", lambda c, root, result, sport: loaded.append(sport) or {"games inserted": 7})
    monkeypatch.setenv("DATABASE_URL", "postgresql://unused")
    assert run(site, "load", connector=lambda url: conn) == 0
    assert run(site, "load", "--apply", connector=lambda url: conn) == 0
    assert conn.done == ["rollback", "commit"] and loaded == ["mens_basketball"] * 2
    assert "games inserted: 7" in capsys.readouterr().out

    def refuse(c, root, result, sport):
        """Raise as hs_games.load does."""
        raise Problems(["refused"])

    monkeypatch.setattr(hs_games, "load", refuse)
    assert run(site, "load", "--apply", connector=lambda url: conn) == 1
    assert conn.done[-1] == "rollback" and "refused" in capsys.readouterr().out


def test_load_writes_and_reruns(site, database, capsys):
    """--apply writes every game, the cancelled one with one appearance; a rerun updates them; a venue keeps its details."""
    with helpers.psycopg_connect(database) as conn:
        conn.execute(
            "INSERT INTO venues (name, city, latitude, longitude) VALUES ('Bridgestone Arena', 'X', 36.1, -86.8)"
        )
    assert run(site, "load", "--apply") == 0
    assert "games inserted: 7" in capsys.readouterr().out
    assert run(site, "load", "--apply") == 0
    assert "games inserted: 0\n  games updated: 7" in capsys.readouterr().out
    assert helpers.rows(database, "SELECT label FROM seasons ORDER BY year_start") == [("2009-10",), ("2010-11",)]
    assert helpers.rows(
        database,
        "SELECT g.status::text, g.note, g.round, count(a.id) FROM games g JOIN appearances a ON a.game_id = g.id "
        "WHERE g.played_on = '2011-03-10' GROUP BY 1, 2, 3",
    ) == [("cancelled", "Cancelled.", "Quarterfinals", 1)]
    assert helpers.rows(database, "SELECT source, count(*) FROM games GROUP BY 1 ORDER BY 1") == [
        ("cbbd", 3), ("msu-mens-basketball-record-book", 4),
    ]  # fmt: skip
    assert helpers.rows(database, "SELECT city, state, latitude FROM venues WHERE name = 'Bridgestone Arena'") == [
        ("Nashville", "TN", 36.1)
    ]
    assert helpers.rows(
        database, "SELECT official_result::text FROM appearances WHERE official_result IS NOT NULL"
    ) == [("vacated",)]


W_TEAMS = {"teams": {MS: None, "Troy": None, "LSU": None, "Georgetown": None, "Old Dominion": None,
                     "Howard Bison": None, "Samford": {"former_names": [{"name": "Howard", "last": 1964}]},
                     "Illinois": None}}  # fmt: skip
W_CONFIG_PATH = "configs/imports/w.yaml"
W_CONFIG = {
    "sport": "womens_basketball",
    "programs": [
        {
            "team": MS,
            "schema": "wbktabledata",
            "through": 2023,
            "guides": [
                {"url": "https://example.com/wbk_2627mg.pdf", "pages": [1, 1], "layout": "columns", "source": "new"},
                {"url": "https://example.com/wbk_2526mg.pdf", "pages": [2, 2], "layout": "columns", "source": "old"},
            ],
            "after": "wikipedia",
            "wikipedia": "{label} Mississippi State Bulldogs women's basketball team",
        }
    ],
    "types": {"SEC": {"conference_game": True}, "Non-Conference": {"conference_game": False}},
    "decisions": [
        {"team": MS, "date": date(2022, 11, 25), "opponent": "Georgetown", "field": "opponent", "keep": "legacy"},
        {"team": MS, "date": date(2022, 12, 19), "opponent": "Old Dominion", "field": "opponent", "keep": "legacy"},
    ],
    "names": {"Howard": "Howard Bison", "Illinios": "Illinois"},
}  # fmt: skip
W_GUIDES = {
    "wbk_2627mg.pdf": """2022-23 (3-0, 1-0)
DATE OPPONENT MSU/OPP RESULTS
11/25 (1) vs. Old Dominion -/- W 67-32
12/19 vs. Georgetown -/- W 83-47
1/5 LSU * -/- W 70-60
""",
    "wbk_2526mg.pdf": """2022-23 (1-0, 0-0)
DATE OPPONENT MSU/OPP RESULTS
11/25 Troy -/- W 1-0
2023-24 (2-0, 0-0)
DATE OPPONENT MSU/OPP RESULTS
11/10 Howard -/- W 80-60
11/12 Illinios -/- L 70-50
""",
}
W_SEASONS = [("22-2023", "Sam Purcell", 0, 0, 0, 0), ("23-2024", "Sam Purcell", 0, 0, 0, 0),
             ("24-2025", "Sam Purcell", 0, 0, 0, 0)]  # fmt: skip
W_GAMES = [
    (1, "22-2023", "2022-11-25", "Georgetown", "Win", 67, 32, "Non-Conference", "neutral", 1),
    (2, "22-2023", "2022-12-19", "Old Dominion", "Win", 83, 47, "Non-Conference", "netural", 1),
    (3, "22-2023", "2023-01-05", "LSU", "Win", 70, 60, "SEC", "home", 1),
    (4, "23-2024", "2023-11-10", "Howard Bison", "Win", 80, 60, "Non-Conference", "home", 1),
    (5, "24-2025", "2024-11-07", "Troy", "Win", 100, 56, "Non-Conference", "home", 1),
]
W_PAGE = """
!colspan=9 | Exhibition
{{CBB schedule entry
| date = October 30, 2024
| opponent = Nowhere State
| score = 90–40
}}
!colspan=9 | Non-conference regular season
{{CBB schedule entry
| date = November 7, 2024
| nonconf = yes
| opponent = [[Troy Trojans women's basketball|Troy]]
| score = 100–56
| site_stadium = [[Humphrey Coliseum]]
| site_cityst = [[Starkville, Mississippi|Starkville, MS]]
}}
!colspan=9 | SEC tournament
{{CBB schedule entry
| date = March 5, 2025
| neutral = yes
| opponent = LSU
| score =
}}
{{CBB schedule entry
| date = TBA
}}
"""


@pytest.fixture
def wsite(project, tmp_path, monkeypatch) -> dict:
    """A women's project: two columned guides, a Wikipedia season after them, and a dump."""
    (project / "configs" / "teams.yaml").write_text(yaml.safe_dump(W_TEAMS))
    (project / "configs" / "imports").mkdir(exist_ok=True)
    (project / W_CONFIG_PATH).write_text(yaml.safe_dump(W_CONFIG))
    dump = tmp_path / "dump"
    dump.mkdir()
    dump_file(dump, W_SEASONS, W_GAMES)
    path = dump / "dump-mbktabledata-202612171821.sql"
    path.rename(dump / "dump-wbktabledata-202612171822.sql")
    for name in W_GUIDES:
        pdf = project / cbb_games.GUIDE_CACHE / name
        pdf.parent.mkdir(parents=True, exist_ok=True)
        pdf.write_bytes(b"%PDF")
    monkeypatch.setattr(media_guide, "column_text", lambda pdf, first, last: W_GUIDES[pdf.name])
    title = "2024\u201325 Mississippi State Bulldogs women's basketball team"
    page = wikipedia.page_path(project / wikipedia.CACHE, title)
    page.parent.mkdir(parents=True)
    page.write_text(W_PAGE)
    return {"root": project, "dump": dump, "cache": project / cbbd.CACHE, "page": page}


def wbuild(wsite, **changes) -> dict:
    """cbb_games.build on the women's site, its config changed by `changes`."""
    (wsite["root"] / W_CONFIG_PATH).write_text(yaml.safe_dump({**W_CONFIG, **changes}))
    return cbb_games.build(wsite["root"], wsite["dump"], wsite["cache"], cbb_games.Path(W_CONFIG_PATH))


def test_womens_guides_and_wikipedia(wsite):
    """The first guide with a season gives it; `names` and opponent decisions settle names; Wikipedia gives the rest."""
    result = wbuild(wsite)
    games = by_opponent(result)
    assert sorted(games) == ["Georgetown", "Howard Bison", "Illinois", "LSU", "Old Dominion", "Troy"]
    assert [games[k]["source"] for k in ("Georgetown", "LSU", "Howard Bison", "Troy")] == [
        "new", "new", "old", "wikipedia",
    ]  # fmt: skip
    assert len(games["Georgetown"]["legacy"]) == len(games["Old Dominion"]["legacy"]) == 1
    assert games["LSU"]["conference_game"] is True
    illinois = games["Illinois"]
    assert (illinois["home_score"], illinois["away_score"]) == (70, 50)
    troy = games["Troy"]
    assert (troy["venue"], troy["home"], troy["neutral"]) == ("Humphrey Coliseum", MS, False)
    assert result["venues"]["Humphrey Coliseum"] == {"city": "Starkville", "state": "MS"}
    assert f"{MS} 2025-03-05 vs. LSU: not yet played on Wikipedia; not loaded." in result["notes"]
    assert (
        f"{MS} (no date yet) vs. an opponent not yet known: not yet played on Wikipedia; not loaded." in result["notes"]
    )
    assert "Media guide 2023-24: 2023-11-12 Illinios reads L 70-50; the score decides." in result["notes"]
    assert result["source"] == "the media guide or Wikipedia"


def test_womens_problems(wsite):
    """A wrong opponent with no decision, an unknown Wikipedia opponent and a missing page stop the import."""
    wsite["page"].write_text(W_PAGE.replace("[[Troy Trojans women's basketball|Troy]]", "Somebody"))
    with pytest.raises(Problems) as e:
        wbuild(wsite, decisions=[])
    assert e.value.lines == [
        f"{MS} 2022-11-25 vs. Georgetown: in the legacy database, not in the guide.",
        f"{MS} 2022-12-19 vs. Old Dominion: in the legacy database, not in the guide.",
        f"Wikipedia {MS} 2024-11-07: opponent 'Somebody' is not in configs/teams.yaml.",
        f"{MS} 2024-11-07 vs. Troy: in the legacy database, not in Wikipedia.",
    ]
    wsite["page"].unlink()
    with pytest.raises(Problems) as e:
        wbuild(wsite)
    assert e.value.lines == [f"No Wikipedia page for {MS} 2024-25: run `cbb_games.py fetch` first."]


def test_womens_fetch_asks_for_wikipedia_pages(wsite, monkeypatch, capsys):
    """fetch asks for each guide and each season after them from Wikipedia, and nothing from CBBD."""
    asked = []
    monkeypatch.setattr(media_guide, "fetch", lambda cache, url: asked.append(url) or False)
    monkeypatch.setattr(cbbd, "fetch", lambda cache, seasons, refresh: asked.extend(seasons) or 0)
    monkeypatch.setattr(wikipedia, "fetch", lambda cache, titles, refresh: asked.extend(titles) or 1)
    args = ["fetch", "--config", W_CONFIG_PATH, "--dump", str(wsite["dump"]), "--root", str(wsite["root"])]
    assert cbb_games.main(args) == 0
    assert asked == [
        "https://example.com/wbk_2627mg.pdf", "https://example.com/wbk_2526mg.pdf",
        "2024\u201325 Mississippi State Bulldogs women's basketball team",
    ]  # fmt: skip
    assert "0 CBBD response(s) and 1 Wikipedia page(s)" in capsys.readouterr().out


def test_fetch_refreshes_the_season_under_way(wsite, monkeypatch):
    """Only the season under way is asked for again: by the year it ends of CBBD, by its page of Wikipedia."""
    assert cbb_games.under_way(date(2026, 12, 29)) == cbb_games.under_way(date(2027, 6, 30)) == 2026
    assert cbb_games.under_way(date(2027, 7, 1)) == 2027
    asked = []
    monkeypatch.setattr(cbb_games, "under_way", lambda today: 2024)
    monkeypatch.setattr(media_guide, "fetch", lambda cache, url: False)
    monkeypatch.setattr(cbbd, "fetch", lambda cache, seasons, refresh: asked.append(refresh) or 0)
    monkeypatch.setattr(wikipedia, "fetch", lambda cache, titles, refresh: asked.append((set(titles), refresh)) or 0)
    args = ["fetch", "--config", W_CONFIG_PATH, "--dump", str(wsite["dump"]), "--root", str(wsite["root"])]
    assert cbb_games.main(args) == 0
    (years, (titles, live)) = asked
    assert years == {2025} and len(live) == 1 and live <= titles and "2024–25" in next(iter(live))


def test_a_score_wikipedia_lacks(wsite):
    """A `scores` entry fills a score the page lacks and may agree with one it has; another score, or no such game, stops it."""
    lsu = {"team": MS, "date": date(2025, 3, 5), "opponent": "LSU", "score": [70, 60]}
    troy = {"team": MS, "date": date(2024, 11, 7), "opponent": "Troy", "score": [100, 56]}
    games = [
        {"team": MS, "date": date(2025, 3, 5), "opponent": "LSU", "event": "SEC Tournament", "round": "Second Round"}
    ]
    result = wbuild(wsite, scores=[lsu, troy], games=games)
    (filled,) = [g for g in result["games"] if g["date"] == date(2025, 3, 5)]
    assert {filled["home"]: filled["home_score"], filled["away"]: filled["away_score"]} == {MS: 70, "LSU": 60}
    with pytest.raises(Problems) as e:
        wbuild(wsite, scores=[{**troy, "score": [99, 56]}, {**lsu, "date": date(2025, 3, 6)}])
    assert e.value.lines == [
        f"{MS} 2024-11-07 vs. Troy: `scores` has 99-56, Wikipedia 100-56.",
        f"Score for {MS} 2025-03-06 vs. LSU matches no game on Wikipedia.",
    ]
