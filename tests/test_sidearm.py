"""Tests for sidearm.py: a college athletics site's schedule page, fetched once and read."""

import json
import urllib.request
from datetime import date
from io import BytesIO

import pytest
import sidearm

URL = "https://example.com/sports/football/schedule/2018"


def listed(day: str, opponent: str, result: str, side: str = "home", tourney: str = "") -> str:
    """One game as the page lists it."""
    return (
        f'<li class="sidearm-schedule-game sidearm-schedule-{side}-game {tourney}upcoming-game">'
        f'<span class="sidearm-schedule-game-opponent-date flex-item-1">\n <span>{day}</span></span>'
        f'<span class="sidearm-schedule-game-opponent-name">\n<a href="#">{opponent}</a></span>'
        f'<div class="sidearm-schedule-game-result "><span></span> <span>{result}</span></div></li>'
    )


def schedule(*games: str, overall: str = "2-1", home: str = "1-0", away: str = "0-1", neutral: str = "1-0") -> str:
    """A page of games under its record."""
    said = {"Overall": overall, "Home": home, "Away": away, "Neutral": neutral}
    return "".join(f"<div>{k}</div>\n<span>{v}</span>" for k, v in said.items()) + "".join(games)


GAMES = (
    listed("Aug 30 (Thu)", "#13 Gulf Coast", "W,</span> <span>16-13"),
    listed("Sept 6 (Thu)", "Pearl River (HC)", "L, 21-24 (2OT)", "away"),
    listed("Jan 2 (Wed)", "Texas A&amp;M", "W, 27-20 (OT)", "neutral", "tourney "),
)


def test_parse_reads_a_season():
    """Rankings and notes come off a name; a neutral site, a postseason game, overtimes and a January date are read."""
    season, problems = sidearm.parse(schedule(*GAMES), 2018)
    assert problems == [] == season["notes"] and season["record"] == (2, 1, 0)
    gulf, pearl, bowl = season["games"]
    assert (gulf["opponent"], gulf["side"], gulf["points_for"], gulf["overtimes"]) == ("Gulf Coast", "home", 16, None)
    assert (pearl["opponent"], pearl["side"], pearl["date"]) == ("Pearl River", "away", date(2018, 9, 6))
    assert (pearl["points_against"], pearl["overtimes"], pearl["postseason"]) == (24, 2, False)
    assert (bowl["opponent"], bowl["neutral"], bowl["side"], bowl["overtimes"]) == ("Texas A&M", True, "away", 1)
    assert (bowl["date"], bowl["postseason"], bowl["conference_game"]) == (date(2019, 1, 2), True, None)


def test_parse_reads_the_other_layout():
    """Names in a div, the record all in spans, a wider rank and an overtime with no parentheses, as Northwest's pages have."""
    games = [
        g.replace('<span class="sidearm-schedule-game-opponent-name">', '<div class="sidearm-schedule-game-opponent-name">')
        .replace("</a></span>", "</a></div>")
        .replace('game-result "', 'game-result text-right"')
        for g in (
            listed("Aug 30 (Thu)", "RV Holmes* (Homecoming)", "W, 16-13"),
            listed("Sept 6 (Thu)", "(RV) Co-Lin *", "L, 21-24 2OT", "away"),
        )
    ]  # fmt: skip
    record = {"Overall": "1-1", "Home": "1-0", "Away": "0-1", "Neutral": "0-0"}
    head = "".join(f'<span class="k">{k}</span> <span class="v">{v}</span>' for k, v in record.items())
    season, problems = sidearm.parse(head + "".join(games), 2018)
    assert problems == [] and season["record"] == (1, 1, 0)
    assert [(g["opponent"], g["overtimes"]) for g in season["games"]] == [("Holmes", None), ("Co-Lin", 2)]


def scheduled(day: str, title: str, side: str, result: dict | None, conference: bool = False) -> dict:
    """One game as a page holding its schedule as JSON gives it."""
    opponent = {"title": title, "conference": conference}
    return {"date": f"{day}T00:00:00", "opponent": opponent, "location_indicator": side, "result": result,
            "conference": conference}  # fmt: skip


def scored(us: int, them: int, extra: str | None = None) -> dict:
    """A final score, ours first."""
    status = "W" if us > them else "L" if us < them else "T"
    return {"status": status, "team_score": str(us), "opponent_score": str(them), "postscore_info": extra}


def test_parse_reads_a_schedule_held_as_json():
    """A script's JSON gives the games, which were in conference, and a conference record they must add up to."""
    games = [
        scheduled("2020-09-05", "Belhaven (HC)", "H", scored(31, 30, "(OT)")),
        scheduled("2020-09-12", "Texas A&amp;M", "N", scored(7, 7)),
        scheduled("2020-10-03", "Delta State", "A", scored(3, 41, "(2OT)"), True),
        scheduled("2021-03-13", "Lyon (Scrimmage)", "A", {"status": "N"}),
        scheduled("2021-03-20", "Point", "H", None),
    ]
    stated = {"overall": "1-1-1", "home": "1-0", "away": "0-1", "neutral": "0-0-1", "conference": "0-1"}

    def page(**changes) -> str:
        """The page, with some of its record changed."""
        return f"<script>x = {{ schedule : {json.dumps({'games': games, 'record': stated | changes})}, y: 1 }}</script>"

    season, problems = sidearm.parse(page(), 2020)
    assert problems == [] and season["record"] == (1, 1, 1)
    assert [
        (g["opponent"], g["side"], g["neutral"], g["overtimes"], g["conference_game"]) for g in season["games"]
    ] == [
        ("Belhaven", "home", False, 1, False),
        ("Texas A&M", "away", True, None, False),
        ("Delta State", "away", False, 2, True),
    ]
    assert season["notes"] == [
        "Schedule 2020: 2021-03-13 Lyon: it has no result; not loaded.",
        "Schedule 2020: 2021-03-20 Point: it has no result; not loaded.",
    ]
    assert sidearm.parse(page(conference="1-0"), 2020)[1] == [
        "Schedule 2020: its games give 0-1-0 (Conference), its record 1-0-0."
    ]


def test_parse_lists_what_is_off():
    """A cancelled game is noted, and a score its result isn't, or a record the games don't give, is a problem."""
    called_off = listed("Nov 12 (Thu)", "Co-Lin", "Canceled")
    season, problems = sidearm.parse(schedule(*GAMES, called_off), 2018)
    assert problems == [] and season["notes"] == [
        "Schedule 2018: 2018-11-12 Co-Lin: its result is Canceled; not loaded."
    ]
    wrong = listed("Aug 30 (Thu)", "Gulf Coast", "L, 16-13")
    assert sidearm.parse(schedule(wrong, *GAMES[1:]), 2018)[1] == [
        "Schedule 2018: 2018-08-30 Gulf Coast is 16-13, which its result isn't."
    ]
    assert sidearm.parse(schedule(*GAMES, home="2-0"), 2018)[1] == [
        "Schedule 2018: its games give 1-0-0 (Home), its record 2-0-0."
    ]
    level = listed("Aug 30 (Thu)", "Gulf Coast", "T, 13-13")
    assert sidearm.parse(level, 2018)[0]["record"] == (0, 0, 1)
    assert "its record missing" in sidearm.parse(level, 2018)[1][0]
    unplayed = listed("Aug 30 (Thu)", "Gulf Coast", "").split('<div class="sidearm')[0]
    assert "its result is missing" in sidearm.parse(unplayed, 2018)[0]["notes"][0]


def test_fetch_asks_once_and_slowly(tmp_path):
    """Pages are fetched apart, kept, and never fetched again; a page with no games stops it."""
    asked, slept, page = [], [], schedule(*GAMES)
    urls = [URL, URL.replace("2018", "2019")]
    get = lambda url: asked.append(url) or page  # noqa: E731
    assert sidearm.fetch(tmp_path, urls, get, slept.append, lambda line: None) == 2
    assert asked == urls and slept == [sidearm.INTERVAL]
    assert sidearm.fetch(tmp_path, urls, get, slept.append) == 0 and len(asked) == 2
    assert sidearm.page_path(tmp_path, URL).read_text() == page
    with pytest.raises(SystemExit, match="lists no games"):
        sidearm.fetch(tmp_path, [URL + "x"], lambda url: "<html>", slept.append)


def test_download_names_the_client(monkeypatch):
    """The page is asked for under this project's name, and read as text."""
    seen = []
    monkeypatch.setattr(urllib.request, "urlopen", lambda r, timeout: seen.append(r) or BytesIO("é".encode()))
    assert sidearm.download(URL) == "é"
    assert seen[0].get_header("User-agent") == sidearm.AGENT
