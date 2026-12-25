"""Tests for baseball_games.py: matching legacy baseball games to the record book's and Wikipedia's, settling, and loading.

Synthetic throughout: a small teams.yaml and import config in a throwaway
project, a dump file, a record book whose text stands in for pdftotext's,
and a Wikipedia page in its cache. The load test needs a Postgres server
(TEST_DATABASE_URL) and skips without one.
"""

from datetime import date

import baseball_games
import common
import conferences
import helpers
import hs_games
import media_guide
import pg
import pytest
import sidearm
import wikipedia
import yaml
from pg import Problems
from test_cfb_games import Connection
from test_hs_games import sql_value
from test_sidearm import listed, schedule

MS = "Mississippi State"
TEAMS = {
    "teams": {
        MS: None,
        "Troy": None,
        "LSU": None,
        "Southern Miss": None,
        "Lipscomb": None,
        "Auburn": None,
        "UCLA": None,
        "Memphis": None,
        "Samford": None,
        "Florida": None,
    }
}
CONFIG = {
    "sport": "baseball",
    "programs": [
        {
            "team": MS,
            "schema": "baseballtabledata",
            "full_from": 2013,
            "through": 2013,
            "guides": [{"url": "https://example.com/pdf/Book.pdf", "pages": [1, 2], "source": "msu-baseball-record-book"}],
            "wikipedia": "{year} Mississippi State Bulldogs baseball team",
        }
    ],
    "types": {
        "SEC Game 1": {"conference_game": True},
        "Midweek": {"conference_game": False},
        "CWS Opening Game": {"event": "NCAA Tournament", "sub_event": "College World Series", "round": "Opening Game"},
        "Other": None,
    },
    "coaches": {MS: {2013: [{"name": "John Cohen"}, {"name": "Interim", "note": "interim", "from": date(2013, 5, 1)}]}},
    "names": {"LIPCOMB": "Lipscomb"},
    "decisions": [
        {"team": MS, "date": date(2013, 4, 18), "opponent": "Auburn", "field": "missing", "keep": "legacy"},
        {"team": MS, "date": date(2013, 4, 19), "opponent": "Auburn", "game": 2, "field": "date", "keep": "legacy"},
        {"team": MS, "date": date(2013, 4, 30), "opponent": "Memphis", "field": "missing", "keep": "legacy"},
        {"team": MS, "date": date(2013, 5, 2), "opponent": "Samford", "field": "missing", "keep": "source"},
        {"team": MS, "date": date(2013, 3, 5), "opponent": "Southern Miss", "field": "side", "keep": "legacy"},
        {"team": MS, "date": date(2013, 3, 5), "opponent": "Southern Miss", "field": "score", "keep": "source"},
        {"team": MS, "date": date(2013, 3, 6), "opponent": "LSU", "field": "conference", "keep": "legacy"},
    ],
    "games": [
        {"team": MS, "date": date(2013, 5, 22), "opponent": "Florida", "event": "SEC Tournament", "round": "First Round"},
        {"team": MS, "date": date(2013, 3, 2), "opponent": "Lipscomb", "game": 2, "innings": 9, "scheduled_innings": 7},
        {"team": MS, "date": date(2013, 4, 30), "opponent": "Memphis", "note": "Called off, tied 1-1.", "venue": "AutoZone Park"},
    ],
    "venues": {"AutoZone Park": {"city": "Memphis", "state": "TN"}, "Dudy Noble Field": {"home_team": MS}},
}  # fmt: skip

BOOK = """\
1998 1-1 (1-0 SEC)
Head Coach: Pat McMahon
2/19 NOBODY STATE 19-3 W (6 1/2)
College World Series (Omaha, Neb.)
5/30 vs. Troy 1-2 L 9
2013 7-1 (3-0 SEC)
Head Coach: John Cohen
3/2 LIPCOMB 5-4 W 9
3/2 LIPSCOMB 3-0 W 9
Played in Pearl, Miss.
3/5 vs. Southern Miss. 5-1 W (10)
3/6 at LSU 2-1 W 9
4/18 AUBURN * 6-3 W 9
4/19 AUBURN * 3-1 W 9
4/20 UCLA 10-0 W 7
SEC Tournament (Hoover, Ala.)
5/22 vs. Florida 1-4 L 9
"""
WIKI = """==Schedule and results==
{|
! colspan=2 | Regular season
|- bgcolor="ccffcc"
|February 13|| Troy || No. 4 || [[Dudy Noble Field]] • [[Starkville|Starkville, MS]] || '''W''' 6–5<sup>9</sup> || a || b || c || d || e || 1–0 || –
|- bgcolor="bbbbbb"
|February 14|| Troy || No. 4 || Dudy Noble Field • Starkville, MS || || colspan=8| '''rain'''
|}
==Rankings==
"""
SEASON = ["yr", "head_coach", "wins", "losses", "sec_wins", "sec_losses"]
GAME = ["gameID", "yr", "gameday", "opponentName", "result", "points_for", "points_against", "type", "location", "dh",
        "uniformID"]  # fmt: skip
SEASONS = [(1998, "Pat McMahon", 1, 1, 1, 0), (2013, "John Cohen", 6, 1, 3, 0), (2026, "Brian", 1, 0, 0, 0)]
GAMES = [
    (1, 1998, "1998-05-30", "Troy", "Loss", 1, 2, "CWS Opening Game", "ncaaCWS", 0, 1),
    (2, 2013, "2013-03-02", "Lipscomb", "Win", 3, 0, "Midweek", "home", 1, 1),
    (3, 2013, "2013-03-02", "Lipscomb", "Win", 5, 4, "Midweek", "home", 2, 1),
    (4, 2013, "2013-03-05", "Southern Miss", "Win", 5, 2, "Midweek", "road", 0, 1),
    (5, 2013, "2013-03-06", "LSU", "Win", 2, 1, "SEC Game 1", "road", 0, 1),
    (6, 2013, "2013-04-18", "Auburn", "SUSP", 6, 3, "SEC Game 1", "home", 0, 1),
    (7, 2013, "2013-04-19", "Auburn", "Win", 6, 3, "SEC Game 1", "home", 2, 1),
    (8, 2013, "2013-04-19", "Auburn", "Win", 3, 1, "SEC Game 1", "home", 1, 1),
    (9, 2013, "2013-04-30", "Memphis", "CNLD", 1, 1, "Midweek", "neutral", 0, 1),
    (10, 2013, "2013-05-02", "Samford", "Win", 1, 0, "Other", "road", 0, 1),
    (11, 2026, "2026-02-13", "Troy", "Win", 6, 5, "Midweek", "home", 0, 1),
]


def dump_file(folder, seasons=SEASONS, games=GAMES) -> None:
    """Write baseballtabledata's dump file with its season and game tables."""
    parts = []
    for table, cols, rows in (("season", SEASON, seasons), ("game", GAME, games)):
        body = ",\n".join(f"  `{c}` text" for c in cols)
        parts.append(f"CREATE TABLE `{table}` (\n{body}\n) ENGINE=InnoDB;")
        values = ",".join("(" + ",".join(sql_value(v) for v in r) + ")" for r in rows)
        parts.append(f"INSERT INTO `{table}` VALUES {values};")
    (folder / "dump-baseballtabledata-202612171821.sql").write_text("\n".join(parts) + "\n")


@pytest.fixture
def site(project, tmp_path, monkeypatch) -> dict:
    """A project with the small registry and config, a dump folder, a cached record book and a Wikipedia page."""
    (project / "configs" / "teams.yaml").write_text(yaml.safe_dump(TEAMS))
    (project / "configs" / "imports").mkdir(exist_ok=True)
    dump = tmp_path / "dump"
    dump.mkdir()
    dump_file(dump)
    book = media_guide.pdf_path(project / baseball_games.GUIDE_CACHE, CONFIG["programs"][0]["guides"][0]["url"])
    book.parent.mkdir(parents=True)
    book.write_bytes(b"%PDF")
    monkeypatch.setattr(media_guide, "record_book_text", lambda pdf, first, last: BOOK)
    page = wikipedia.page_path(project / wikipedia.CACHE, "2026 Mississippi State Bulldogs baseball team")
    page.parent.mkdir(parents=True)
    page.write_text(WIKI)
    s = {"root": project, "dump": dump, "book": book, "page": page}
    config(s)
    return s


def config(site, **changes) -> None:
    """Rewrite the import config with `changes`."""
    (site["root"] / baseball_games.CONFIG).write_text(yaml.safe_dump({**CONFIG, **changes}))


def build(site) -> dict:
    """baseball_games.build on the site."""
    return baseball_games.build(site["root"], site["dump"])


def problems(site) -> list:
    """The problems build raises."""
    with pytest.raises(Problems) as e:
        build(site)
    return e.value.lines


def run(site, *args, **kw) -> int:
    """baseball_games.main on the site."""
    command, *rest = args
    return baseball_games.main([command, "--root", str(site["root"]), "--dump", str(site["dump"]), *rest], **kw)


def test_build_settles_every_difference(site):
    """Three seasons from two sources: records stored or derived, doubleheaders, a suspended game and a cancelled one."""
    result = build(site)
    seasons = {s["year"]: s for s in result["seasons"]}
    assert seasons[1998]["record"] == {
        "wins": 1, "losses": 1, "ties": 0, "conference_wins": 1, "conference_losses": 0, "conference_ties": 0,
    }  # fmt: skip
    assert "record" not in seasons[2013] and len(seasons[2013]["coach"]) == 2 and seasons[2026]["coach"] == "Brian"
    games = {(str(g["date"]), g["game_of_day"]): g for g in result["games"]}
    assert sorted(k[0] for k in games if k[0] < "2013") == ["1998-05-30"]
    cws = games[("1998-05-30", None)]
    assert (cws["event"], cws["sub_event"], cws["round"], cws["neutral"]) == (
        "NCAA Tournament", "College World Series", "Opening Game", True,
    )  # fmt: skip
    # The legacy database's order for the doubleheader, matched by score; the second game's innings corrected.
    first, second = games[("2013-03-02", 1)], games[("2013-03-02", 2)]
    assert (first["home_score"], first["innings"], second["home_score"], second["innings"]) == (3, None, 5, 9)
    usm = games[("2013-03-05", None)]
    assert (usm["neutral"], usm["home"], usm["away_score"], usm["home_score"], usm["innings"]) == (
        False, "Southern Miss", 5, 1, 10,
    )  # fmt: skip
    assert games[("2013-03-06", None)]["conference_game"] is True
    stopped, finished, other = games[("2013-04-18", None)], games[("2013-04-19", 2)], games[("2013-04-19", 1)]
    assert (stopped["status"], stopped["home_score"], stopped["source"]) == ("suspended", 6, "legacy")
    assert (finished["status"], finished["home_score"], other["home_score"]) == ("final", 6, 3)
    called = games[("2013-04-30", None)]
    assert (called["status"], called["home_score"], called["note"], called["neutral"], called["venue"]) == (
        "cancelled", None, "Called off, tied 1-1.", True, "AutoZone Park",
    )  # fmt: skip
    assert games[("2013-05-22", None)]["event"] == "SEC Tournament"
    wiki = games[("2026-02-13", None)]
    assert (wiki["venue"], wiki["innings"], wiki["source"]) == ("Dudy Noble Field", None, "wikipedia")
    assert result["venues"]["Dudy Noble Field"]["home_team"] == MS
    assert result["dropped"] == [("baseballtabledata", 10, "Samford")]
    assert any("not played on Wikipedia (rain)" in n for n in result["notes"])
    assert any("stored 6-1; the games give 7-1" in n for n in result["notes"])


def test_other_decisions(site):
    """Keeping the legacy score, date or neutral site; a decision naming no game covers a doubleheader."""
    changes = {("score", "Southern Miss"): "legacy", ("side", "Southern Miss"): "legacy"}
    decisions = [{**d, "keep": changes.get((d["field"], d["opponent"]), d["keep"])} for d in CONFIG["decisions"]]
    config(site, decisions=[{k: v for k, v in d.items() if k != "game"} for d in decisions])
    games = [(*g[:8], "neutral", *g[9:]) if g[0] == 5 else g for g in GAMES]
    dump_file(site["dump"], games=games)
    assert any("side is neutral in the legacy database, away in the record book" in p for p in problems(site))
    lsu = {"team": MS, "date": date(2013, 3, 6), "opponent": "LSU", "field": "side", "keep": "legacy"}
    config(site, decisions=[*decisions, lsu])
    games = {g["away"] if g["home"] == MS else g["home"]: g for g in build(site)["games"]}
    assert games["LSU"]["neutral"] and games["Southern Miss"]["home_score"] == 2


def test_problems_are_listed_together(site, monkeypatch):
    """Unknown names and types, undated games, unsettled differences and unused entries, all at once."""
    book = BOOK.replace("3/6 at LSU 2-1 W 9", "3/6 at Unknown U 2-1 W 9\n-- LSU 2-1 W 9")
    monkeypatch.setattr(media_guide, "record_book_text", lambda pdf, first, last: book)
    site["page"].write_text(WIKI.replace("|| Troy ||", "|| Mystery ||", 1))
    dump_file(site["dump"], games=[*GAMES, (12, 2013, "2013-05-03", "Nowhere", "Win", 1, 0, "Midweek", "home", 0, 1),
                                   (13, 2013, "2013-05-04", "Troy", "Win", 1, 0, "Odd", "home", 0, 1),
                                   (14, 2013, "2013-03-02", "Memphis", "Win", 1, 0, "Midweek", "home", 0, 1)])  # fmt: skip
    keep = {"team": MS, "date": date(2013, 3, 2), "opponent": "Memphis", "field": "missing", "keep": "legacy"}
    config(site, coaches={MS: {1900: "X"}}, venues={**CONFIG["venues"], "V": {"home_team": "Nobody"}}, games=[],
           decisions=[keep, *CONFIG["decisions"][3:]])  # fmt: skip
    text = "\n".join(problems(site))
    for expected in (
        "Record book Mississippi State 2013: opponent 'Unknown U' is not",
        "Record book Mississippi State 2013: a game against LSU has no date.",
        "Record book 2013: its games give 8-1-0, its header 7-1-0",
        "baseballtabledata game 12: opponent 'Nowhere'",
        "baseballtabledata game 13: type 'Odd'",
        "Wikipedia Mississippi State 2026-02-13: opponent 'Mystery'",
        "2013-04-19 (game 2) vs. Auburn: date is",
        "2013-04-18 vs. Auburn: in the legacy database, not in the record book.",
        "Mississippi State has 3 games that day (day).",
        "a postseason game with no event",
        "Coach for Mississippi State 1900: no such season",
        "Venue V: home team is not",
        "(conference) matched no difference.",
    ):
        assert expected in text, expected
    assert "Nobody State" not in text and "NOBODY STATE" not in text


def test_missing_sources_and_bad_config(site, monkeypatch):
    """No record book, season or page is a problem, not a crash; a bad decision, type or program is refused."""
    monkeypatch.setattr(media_guide, "record_book_text", lambda pdf, first, last: "")
    site["page"].unlink()
    text = "\n".join(problems(site))
    assert "Record book Mississippi State: no season 2013." in text
    assert "no season 1998, whose record is stored." in text
    assert "No Wikipedia page for Mississippi State 2026" in text
    site["book"].unlink()
    assert any(p.startswith("No record book Book.pdf") for p in problems(site))
    config(site, decisions=[{"team": MS, "field": "colour", "keep": "legacy"}])
    assert "`field` must be one of" in problems(site)[0]
    config(site, types={"X": {"colour": 1}})
    assert "keys must be among" in problems(site)[0]
    config(site, programs=[{**CONFIG["programs"][0], "wikipedia": "no year"}])
    assert "needs a title with {year}" in problems(site)[0]


def test_names_resolve_by_case_and_without_a_period():
    """`names` first, then as written, by case, and without a final period; a spelling two teams share resolves to neither."""
    names = baseball_games.Names({"Troy": "Troy", "LSU": "LSU", "Same": "A", "SAME": "B"}, {"Tory": "Troy"})
    assert [names(n) for n in ("TORY", "TROY", "Troy.", "same", "Who")] == ["Troy", "Troy", "Troy", None, None]


def test_main_fetch_check_and_problems(site, monkeypatch, capsys):
    """fetch asks for the record book and each later season's page; check prints the summary; problems exit 1."""
    asked = []
    monkeypatch.setattr(media_guide, "fetch", lambda cache, url: asked.append(url) or True)
    monkeypatch.setattr(wikipedia, "fetch", lambda cache, titles: asked.extend(titles) or 1)
    assert run(site, "fetch") == 0
    assert asked == ["https://example.com/pdf/Book.pdf", "2026 Mississippi State Bulldogs baseball team"]
    assert "Fetched 1 record book(s) and 1 web page(s)" in capsys.readouterr().out
    assert run(site, "check") == 0
    assert "3 seasons and 12 games." in capsys.readouterr().out
    config(site, decisions=[])
    assert run(site, "check") == 1
    assert "problem(s) to settle" in capsys.readouterr().out


def test_main_load_without_a_database(site, monkeypatch, capsys):
    """load hands the result to hs_games.load: rolled back without --apply, committed with; its problems roll back."""
    conn = Connection()
    monkeypatch.setattr(hs_games, "load", lambda c, root, result, sport: {"games inserted": 7})
    monkeypatch.setenv("DATABASE_URL", "postgresql://unused")
    assert run(site, "load", connector=lambda url: conn) == 0
    assert run(site, "load", "--apply", connector=lambda url: conn) == 0
    assert conn.done == ["rollback", "commit"] and "games inserted: 7" in capsys.readouterr().out

    def refuse(c, root, result, sport):
        """Raise as hs_games.load does."""
        raise Problems(["refused"])

    monkeypatch.setattr(hs_games, "load", refuse)
    assert run(site, "load", "--apply", connector=lambda url: conn) == 1
    assert conn.done[-1] == "rollback" and "refused" in capsys.readouterr().out


def test_load_writes_and_reruns(site, database, capsys):
    """Both games of a doubleheader are written and found again; an incomplete season stores its record."""
    assert run(site, "load", "--apply") == 0
    assert "games inserted: 12" in capsys.readouterr().out
    assert run(site, "load", "--apply") == 0
    assert "games inserted: 0\n  games updated: 12" in capsys.readouterr().out
    assert helpers.rows(
        database, "SELECT label, schedule_complete, wins, conference_wins FROM seasons ORDER BY year_start"
    ) == [("1998", False, 1, 1), ("2013", True, None, None), ("2026", True, None, None)]
    assert helpers.rows(
        database, "SELECT game_of_day, innings, scheduled_innings FROM games WHERE played_on = '2013-03-02' ORDER BY 1"
    ) == [(1, None, None), (2, 9, 7)]


def test_two_games_of_a_day_with_one_score_match_by_game():
    """Alabama won both games of 2011's doubleheader 5-4: the game number, not the order given, tells them apart."""
    base = {"opponent": "Alabama", "date": date(2011, 4, 30)}
    old = [{**base, "id": n, "game_of_day": n, "score": (4, 5), "status": "final"} for n in (2, 1)]
    web = [{**base, "game_of_day": n, "points_for": 4, "points_against": 5} for n in (1, 2)]
    pairs, unmatched = baseball_games.pair(old, web)
    assert not unmatched and all(g["game_of_day"] == w["game_of_day"] for g, w in pairs)


USM = "Southern Miss"
YEARLY = """\
2013
Record: 3-1; Sun Belt Conference: 1-0
Coach Scott Berry; 4th year
Date Opponent
3-5 Mississippi State\tPearl, Miss. L1 1-5 (10)
3-7 *TROY\tUSM-PTP W1 4-3
NCAA Regional
6-1 LSU\tBaton Rouge, La. W2 2-1
6-2 Lipscomb\tBaton Rouge, La. W3 2-1
"""
NCAA = {"team": USM, "event": "NCAA Tournament", "sub_event": "Baton Rouge Regional"}
USM_GAMES = [
    {"team": USM, "date": date(2013, 3, 5), "opponent": MS, "side": "neutral"},
    {**NCAA, "date": date(2013, 6, 1), "opponent": "LSU", "round": "Opening Game"},
    {**NCAA, "date": date(2013, 6, 2), "opponent": "Lipscomb", "round": "Final", "side": "neutral", "score": [3, 1]},
]
ADDED = {"team": USM, "date": date(2013, 3, 28), "opponent": "UCLA", "side": "neutral", "score": [2, 1],
         "status": "suspended", "source": "wikipedia"}  # fmt: skip


def with_usm(site, monkeypatch, full_from=2013, seasons=(2013,), **changes) -> None:
    """Add Southern Miss, which has no legacy schema, to the config; its book is a yearly one."""
    book = {"url": "https://example.com/pdf/USM.pdf", "pages": [1, 1], "source": "usm", "layout": "yearly"}
    program = {"team": USM, "seasons": list(seasons), "full_from": full_from, "through": 2013, "guides": [book],
               "wikipedia": "{year} Southern Miss"}  # fmt: skip
    media_guide.pdf_path(site["root"] / baseball_games.GUIDE_CACHE, book["url"]).write_bytes(b"%PDF")
    monkeypatch.setattr(media_guide, "yearly_text", lambda pdf, first, last: YEARLY)
    keep = [d for d in CONFIG["decisions"] if not (d["opponent"] == USM and d["field"] == "side")]
    keep += [{**CONFIG["decisions"][4], "keep": "source"}]
    config(site, programs=[*CONFIG["programs"], program], decisions=keep, games=[*CONFIG["games"], *USM_GAMES],
           **{"added": [ADDED], **changes})  # fmt: skip


def test_a_program_the_legacy_database_lacks(site, monkeypatch):
    """Its seasons come from the config, its coach from its book; a game between the two teams is one game, at a neutral site."""
    with_usm(site, monkeypatch)
    result = build(site)
    (season,) = [s for s in result["seasons"] if s["team"] == USM]
    assert season["coach"] == "Scott Berry" and "record" not in season
    games = [g for g in result["games"] if (USM, 2013) in g["seasons"]]
    by_day = {str(g["date"]): g for g in games}
    assert len(games) == 5
    shared = by_day["2013-03-05"]
    assert (shared["neutral"], shared["seasons"], shared["innings"]) == (True, [(MS, 2013), (USM, 2013)], 10)
    added = by_day["2013-03-28"]
    assert (added["status"], added["source"], added["legacy"], added["neutral"]) == ("suspended", "wikipedia", [], True)
    assert (added["away_score"], added["home_score"]) == (2, 1)
    assert by_day["2013-06-01"]["round"] == "Opening Game" and by_day["2013-06-02"]["away_score"] == 3


def test_a_program_before_its_full_schedules(site, monkeypatch):
    """Before full_from only its postseason and added games are kept, and its record is stored."""
    with_usm(site, monkeypatch, full_from=2014)
    result = build(site)
    (season,) = [s for s in result["seasons"] if s["team"] == USM]
    assert season["record"]["wins"] == 3
    games = [str(g["date"]) for g in result["games"] if (USM, 2013) in g["seasons"]]
    assert games == ["2013-03-28", "2013-06-01", "2013-06-02"]


def test_a_program_listed_game_by_game(site):
    """A `listed` program has no page or book: its games are its `added` ones, conference games left to the memberships."""
    program = {"team": USM, "seasons": [2013], "full_from": 2013, "through": 2013, "guides": [],
               "listed": True}  # fmt: skip
    config(site, programs=[*CONFIG["programs"], program], added=[ADDED])
    problems = []
    book = baseball_games.record_book(site["root"], program, problems, [])
    assert problems == [] and book[2013]["games"] == [] and book[2013]["record"] is None
    names = baseball_games.Names({USM: USM, "UCLA": "UCLA"}, {})
    for conference in (None, False):
        (view,) = baseball_games.added_views([ADDED], USM, 2013, names, problems, conference)
        assert view["conference_game"] is conference and view["source"] == ADDED["source"]


def test_conference_games_from_the_members(tmp_path, monkeypatch):
    """A game no source marks is a conference game between two of one conference that season, a spring one's school year the year before."""
    members = {
        ("Troy", "baseball"): [(2012, 2012, "SBC", None, None), (2013, None, "Independent", None, None)],
        ("LSU", "baseball"): [(2012, 2012, "SBC", "West", None), (2013, None, "Independent", None, None)],
        ("UCLA", "baseball"): [(2012, None, "Pac-12", None, None)],
    }
    monkeypatch.setattr(conferences, "load_config", lambda root: {"programs": members})

    def said(away, year=2013, **extra):
        """The `conference_game` a Troy home game against `away` is given."""
        g = {"home": "Troy", "away": away, "date": date(year, 4, 1), "event": None, "conference_game": None, **extra}
        baseball_games.conference_games(tmp_path, "baseball", [g])
        return g["conference_game"]

    assert said("LSU") is True
    assert said("LSU", event="SEC Tournament") is False
    assert said("LSU", conference_game=False) is False
    assert said("UCLA") is False
    assert said("Memphis") is False
    assert said("LSU", year=2014) is False  # both independent


def test_conference_games_setting(site, monkeypatch):
    """`conference_games: members` is applied by the build, leaving the games a source marks; anything else is refused."""
    seen = []
    monkeypatch.setattr(baseball_games, "conference_games", lambda root, sport, games: seen.append((sport, len(games))))
    config(site, conference_games="members")
    assert seen == [("baseball", len(build(site)["games"]))]
    config(site, conference_games="all")
    assert problems(site) == ["`conference_games` is `members`, or left out."]


def test_a_program_without_legacy_problems(site, monkeypatch):
    """No coach, an unknown opponent, and a program with both a schema and seasons are refused."""
    with_usm(site, monkeypatch, seasons=(2013, 2026), added=[{**ADDED, "opponent": "Nobody"}])
    found = problems(site)
    assert "Added game Southern Miss 2013-03-28: opponent 'Nobody' is not in configs/teams.yaml." in found
    assert "Southern Miss 2026: no head coach; give one in `coaches`." in found
    config(site, programs=[{**CONFIG["programs"][0], "seasons": [2013]}])
    assert "give the legacy `schema`, or `seasons`" in problems(site)[0]


def test_a_renamed_venue_is_one_place(site, database, capsys):
    """Rows under an old name join the current one, whichever name a source uses, and each game shows its day's name."""
    names = (
        "venues:\n  Dudy Noble Field (MS): { city: Starkville, state: MS, home: [Mississippi State], aliases: [Dudy Noble Field] }\n"
        "  Grand Park: { city: Memphis, state: TN, former_names: [{ name: AutoZone Park, last: 2013-12-31 }] }\n"
    )
    registry = site["root"] / "configs" / "venues.yaml"
    assert run(site, "load", "--apply") == 0
    registry.write_text(names)
    assert run(site, "load", "--apply") == 0
    shown = "SELECT v.name, g.name FROM game_venues g JOIN venues v ON v.id = g.venue_id ORDER BY 1"
    assert helpers.rows(database, shown) == [
        ("Dudy Noble Field (MS)", "Dudy Noble Field"),
        ("Grand Park", "AutoZone Park"),
    ]
    assert helpers.rows(database, "SELECT count(*) FROM venues WHERE name = 'AutoZone Park'") == [(0,)]
    registry.write_text(names.replace("Grand", "Grander"))
    with helpers.psycopg_connect(database) as conn, conn.cursor() as cur:
        cur.execute("UPDATE venues SET name = 'AutoZone Park' WHERE name = 'Grand Park'")
        pg.write_venue_names(cur, common.load_venues(site["root"]))
        conn.commit()
    assert helpers.rows(database, shown)[1] == ("Grander Park", "AutoZone Park")


def test_an_events_one_site(site):
    """`event_venues` gives an event's part its site in its seasons, where the game has none of its own."""
    rule = {"sub_event": "College World Series", "seasons": [1950, None], "venue": "Rosenblatt Stadium"}
    config(site, event_venues=[rule, {**rule, "seasons": [2011, 2012], "venue": "AutoZone Park"}])
    venues = {str(g["date"]): g["venue"] for g in build(site)["games"]}
    assert venues["1998-05-30"] == "Rosenblatt Stadium" and venues["2013-03-02"] is None


SOFTBALL = """\
2012 1-2
Head Coach: Vann Stuedeman
Feb. 9 at Nowhere --/-- W, 7-2
May 17 ^ vs. Nobody --/-- L, 3-4 (9)
May 18 ^ vs. Troy --/-- L, 0-2
^ - NCAA Eugene Regional (Eugene, Ore.)
2013 5-1
Head Coach: Vann Stuedeman
Feb. 14 LSU --/-- W, 3-2 (7)
Feb. 14 TROY --/-- W, 9-1 (5)
Feb. 14 SAMFORD --/-- W, 3-1
Mar. 2 at UCLA --/-- W, 3-2 (8)
Mar. 2 at UCLA --/-- W, 4-2
Mar. 3 MEMPHIS --/-- L, 1-2
"""


def softball(site, monkeypatch, **changes) -> dict:
    """Make the config a softball one, of a program the legacy database lacks, and return its program."""
    program = {"team": MS, "seasons": [2012, 2013], "full_from": 2013, "through": 2013,
               "guides": [{**CONFIG["programs"][0]["guides"][0], "layout": "annual"}]}  # fmt: skip
    monkeypatch.setattr(media_guide, "annual_text", lambda pdf, first, last: SOFTBALL)
    keys = {k: None for k in ("types", "coaches", "names", "decisions", "venues")}
    config(site, **{**keys, "sport": "softball", "programs": [program], "games": [], **changes})
    return program


def test_softball_dates_innings_and_three_games_in_a_day(site, monkeypatch):
    """Seven innings are regulation; a redated game takes its real day; a third game that day needs `checked`."""
    ncaa = {"team": MS, "date": date(2012, 5, 18), "opponent": "Troy", "event": "NCAA Tournament", "round": "Final"}
    softball(site, monkeypatch, names={"Nobody": "Auburn"}, games=[ncaa])
    found = problems(site)
    assert sum("has 3 games that day (day)" in p for p in found) == 3
    assert any("2012-05-17" in p and "with no event" in p for p in found)
    moved = {"team": MS, "opponent": "UCLA", "date": date(2013, 3, 2), "to": date(2013, 3, 3)}
    other = {"team": "LSU", "opponent": MS, "date": date(2013, 3, 2), "to": date(2013, 3, 3)}
    day = [{"team": MS, "date": date(2013, 2, 14), "opponent": o, "game": n, "checked": ["day"]}
           for n, o in enumerate(("LSU", "Troy", "Samford"), 1)]  # fmt: skip
    games = [ncaa, {**ncaa, "date": date(2012, 5, 17), "opponent": "Auburn"}, *day]
    softball(site, monkeypatch, names={"Nobody": "Auburn"}, games=games, redated=[{**moved, "game": 1}, other])
    found = problems(site)
    assert found == ["Redated game LSU 2013-03-02 vs. Mississippi State: no source game matches."]
    softball(site, monkeypatch, names={"Nobody": "Auburn"}, games=games, redated=[{**moved, "game": 1}])
    played = [(str(g["date"]), g["home"], g["game_of_day"], g["innings"]) for g in build(site)["games"]]
    assert played[2:] == [
        ("2013-02-14", MS, 1, None), ("2013-02-14", MS, 2, 5), ("2013-02-14", MS, 3, None),
        ("2013-03-02", "UCLA", None, None), ("2013-03-03", MS, 2, None), ("2013-03-03", "UCLA", 1, 8),
    ]  # fmt: skip
    softball(site, monkeypatch, redated=[moved])
    assert any(p.startswith("Redated game Mississippi State 2013-03-02 vs. UCLA") for p in problems(site))


SOCCER = """\
2023 1-0-1 (0-0-0 SEC)
Home: 1-0-0 | Away: 0-0-0 | Neutral: 0-0-1
Head Coach: James Armstrong
Sept. 3 LSU -- W, 2-1
Oct. 31 @ vs. Auburn 18 T, 1-1 (2OT
MSU Adv., 2-0 PKs)
@ - SEC Tournament (Pensacola, Fla.)
"""


def test_soccer_keeps_a_shootout_with_each_side(site, monkeypatch, database):
    """A tied match keeps its shootout by team, whichever is home, and `conference_game` corrects a missing mark."""
    monkeypatch.setattr(media_guide, "annual_text", lambda pdf, first, last: SOCCER)
    guide = {**CONFIG["programs"][0]["guides"][0], "layout": "soccer"}
    program = {"team": MS, "seasons": [2023], "full_from": 2023, "through": 2023, "guides": [guide]}
    cup = {"team": MS, "date": date(2023, 10, 31), "opponent": "Auburn", "event": "SEC Tournament", "round": "Final"}
    star = {"team": MS, "date": date(2023, 9, 3), "opponent": "LSU", "conference_game": True}
    keys = {k: None for k in ("types", "coaches", "names", "decisions", "venues")}
    soccer = {**keys, "sport": "soccer", "programs": [program]}
    config(site, **soccer, games=[cup, star])
    lsu, auburn = build(site)["games"]
    assert (lsu["conference_game"], lsu["home_shootout"], auburn["conference_game"]) == (True, None, False)
    assert (auburn["home"], auburn["home_shootout"], auburn["away_shootout"]) == ("Auburn", 0, 2)
    config(site, **soccer, games=[{**cup, "side": "home"}, star])  # the sides swap, and the kicks with them
    game = build(site)["games"][1]
    assert (game["home"], game["home_shootout"], game["away_shootout"]) == (MS, 2, 0)
    registry = "venues:\n  Nusz Park: { city: Starkville, state: MS, home: [Mississippi State] }\n"
    (site["root"] / "configs" / "venues.yaml").write_text(registry)
    ground = {"home_venues": {"Mississippi State": "Nusz Park"}}
    config(site, **soccer, games=[cup, star], **ground)
    lsu, auburn = build(site)["games"]
    assert (lsu["venue"], auburn["venue"]) == ("Nusz Park", None)  # not at a neutral site
    config(site, **soccer, games=[cup, star], home_venues={"UCLA": "Nusz Park", "Nobody": "Nowhere"})
    assert problems(site) == [
        "Home venue Nowhere: 'Nobody' is not in configs/teams.yaml.",
        "Home venue Nusz Park: UCLA has no home game imported.",
    ]
    config(site, **soccer, games=[cup, star], **ground)
    for _ in range(2):
        assert run(site, "load", "--apply") == 0
    query = (
        "SELECT t.name, a.score, a.shootout_score, g.overtimes FROM appearances a JOIN teams t ON t.id = a.team_id "
        "JOIN games g ON g.id = a.game_id WHERE g.event IS NOT NULL ORDER BY 1"
    )
    assert helpers.rows(database, query) == [("Auburn", 1, 0, 2), (MS, 1, 2, 2)]


def test_a_schedule_page_gives_the_seasons_the_guides_do_not(site, monkeypatch, capsys):
    """A program's `schedule` is fetched and read a season at a time, with no record book; a page not cached is a problem."""
    url = "https://example.com/schedule/{year}"
    program = {"team": MS, "seasons": [2012, 2013], "full_from": 2012, "through": 2013,
               "schedule": {"url": url, "source": "own-site"}}  # fmt: skip
    keys = {k: None for k in ("types", "names", "decisions", "venues", "games")}
    coaches = {MS: {2012: "John Cohen", 2013: "John Cohen"}}
    football = {**keys, "sport": "football", "programs": [program], "coaches": coaches}
    config(site, **football)
    cache = site["root"] / sidearm.CACHE
    assert problems(site)[0] == (
        f"No schedule page {url.format(year=2012)} for {MS}: run `baseball_games.py fetch` first."
    )
    page = schedule(listed("Sep 1 (Sat)", "Troy", "W, 24-20"), overall="1-0", away="0-0", neutral="0-0")
    monkeypatch.setattr(sidearm, "download", lambda url: page)
    monkeypatch.setattr(sidearm.fetch, "__defaults__", (lambda url: page, lambda seconds: None, print))
    assert baseball_games.main(["fetch", "--root", str(site["root"])]) == 0
    assert "Fetched 0 record book(s) and 2 web page(s)" in capsys.readouterr().out
    first, second = build(site)["games"]
    assert (first["date"], first["home"], first["away"], first["home_score"]) == (date(2012, 9, 1), MS, "Troy", 24)
    assert (first["conference_game"], first["source"], second["date"]) == (None, "own-site", date(2013, 9, 1))
    # A season a record book gives is the record book's.
    book = {**CONFIG["programs"][0]["guides"][0]}
    monkeypatch.setattr(media_guide, "record_book_text", lambda pdf, first, last: "2013 0-0\nHead Coach: A B\n")
    config(site, **{**football, "programs": [{**program, "guides": [book]}]})
    assert [g["date"].year for g in build(site)["games"]] == [2012]
    sidearm.page_path(cache, url.format(year=2012)).write_text(page.replace("1-0", "9-0", 1))
    assert "Schedule 2012: its games give 1-0-0 (Overall), its record 9-0-0." in problems(site)
    config(site, **{**football, "programs": [{**program, "schedule": {"url": url}}]})
    assert "its `schedule` needs a `url` and a `source`" in problems(site)[0]


def test_an_unknown_postseason_opponent_is_a_problem_before_full_from(site, monkeypatch):
    """A program with no legacy games keeps every postseason game, so one it can't place stops the import."""
    softball(site, monkeypatch)
    assert "Record book Mississippi State 2012: opponent 'Nobody' is not in configs/teams.yaml." in problems(site)
    assert not any("Nowhere" in p for p in problems(site))


def test_the_dump_and_pages_are_needed_only_where_used(site, monkeypatch, capsys):
    """A config with no `schema` needs no --dump, and one with no season after its books no `wikipedia`."""
    with pytest.raises(SystemExit):
        baseball_games.main(["check", "--root", str(site["root"])])
    assert "--dump is needed" in capsys.readouterr().err
    program = softball(site, monkeypatch)
    assert baseball_games.main(["check", "--root", str(site["root"])]) == 1
    assert "2012-05-18" in capsys.readouterr().out
    config(site, programs=[{**program, "seasons": [2012, 2014]}])
    assert "needs a title with {year}" in problems(site)[0]
    config(site, programs=[{**program, "guides": [{**program["guides"][0], "layout": "odd"}]}])
    assert "a guide's `layout` 'odd' is not one read here." in problems(site)[0]


def test_a_spring_season_takes_the_name_of_its_school_year(site, database):
    """A former name through 2025 covers school year 2025-26, so baseball's 2026 season; one through 2024 doesn't."""
    shown = (
        "SELECT n.name FROM appearance_names n JOIN teams t ON t.id = n.team_id "
        "JOIN appearances a ON a.id = n.appearance_id JOIN games g ON g.id = a.game_id "
        "WHERE t.name = 'Troy' AND g.played_on >= '2026-01-01'"
    )
    for last, name in ((2025, "Troy State"), (2024, "Troy")):
        teams = {**TEAMS["teams"], "Troy": {"former_names": [{"name": "Troy State", "last": last}]}}
        (site["root"] / "configs" / "teams.yaml").write_text(yaml.safe_dump({"teams": teams}))
        assert run(site, "load", "--apply") == 0
        assert helpers.rows(database, shown) == [(name,)]
