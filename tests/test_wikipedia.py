"""Tests for wikipedia.py: fetching season pages once each, and reading schedules, coaches and the vacated list.

Synthetic wikitext throughout; nothing is fetched.
"""

import urllib.error
from datetime import date

import pytest
import wikipedia


@pytest.fixture(autouse=True)
def fresh_pace(monkeypatch):
    """Each test starts as if nothing had been fetched in this process."""
    monkeypatch.setitem(wikipedia.PACE, "asked", False)


PAGE = """{{Infobox college sports team season
| year = 2011
| team = Southern Miss Golden Eagles
| head_coach = [[Larry Fedora]]<ref>x</ref>
}}
{{CFB schedule start}}
|{{CFB schedule entry
| date = September 10
| w/l = w
| away = y
| opponent = {{cfb link|year=2011|team=Rice Owls|title=Rice}}
| site_stadium = [[Rice Stadium (Rice University)|Rice Stadium]]
| site_cityst = [[Houston|Houston, TX]]
| score = 30–0
| source = <ref>{{cite news|title=a|url=b}}</ref>
}}
|{{CFB schedule entry
| date = December 24
| w/l = w
| neutral = y
| nonconf = y
| opponent = [[2011 Nevada Wolf Pack football team|Nevada]]
| site_stadium = Aloha Stadium<!-- note -->
| site_cityst = Honolulu, HI
| gamename = [[2011 Hawaii Bowl|Hawaii Bowl]]
| score = 24–17
}}
|{{CFB schedule entry
| date = January 2
| w/l = l
| opponent = {{cfb link|year=2011|team=Tulane Green Wave}}
| score = TBD
}}
{{CFB schedule end}}
"""

VACATED = """==Vacated games==
{| class="wikitable sortable"
|-
! School || Coach || Year || Actual || Adjusted || Games
|-
|rowspan=2|[[Ole Miss Rebels football|Ole Miss]]||[[Houston Nutt]]||[[2010 Ole Miss Rebels football team|2010]]||4–8||0–8||Vacated 4 regular season wins
|-
|[[Hugh Freeze]]||[[2013 Ole Miss Rebels football team|2013]] ||8–5||1–5||Vacated 7 regular season wins
|-
|[[2014 Ole Miss Rebels football team|2014]] ||9–4||1–4||Vacated 8 regular season wins
|}
==See also==
"""


def test_schedule_and_coach():
    """Each schedule entry's date, side, opponent, site, score and note; a January date is in the next year."""
    games = wikipedia.schedule(PAGE, 2011)
    rice, nevada, tulane = games
    assert (rice["date"], rice["side"], rice["opponent"], rice["result"]) == (date(2011, 9, 10), "away", "Rice", "w")
    assert (rice["stadium"], rice["stadium_link"], rice["city"]) == (
        "Rice Stadium",
        "Rice Stadium (Rice University)",
        "Houston, TX",
    )
    assert (rice["points_for"], rice["points_against"], rice["score_note"]) == (30, 0, None)
    assert (nevada["side"], nevada["stadium"], nevada["stadium_link"], nevada["game"]) == (
        "neutral",
        "Aloha Stadium",
        None,
        "Hawaii Bowl",
    )
    assert nevada["nonconference"] is True
    assert (tulane["date"], tulane["opponent"], tulane["points_for"], tulane["score_note"], tulane["side"]) == (
        date(2012, 1, 2), "Tulane Green Wave", None, "TBD", "home",
    )  # fmt: skip
    assert wikipedia.head_coach(PAGE) == "Larry Fedora"
    assert wikipedia.head_coach("no infobox") is None
    assert wikipedia.game_date("TBA", 2011) is None


def test_score_notes():
    """A forfeit note is kept beside the score."""
    assert wikipedia.score("25–36 (Alabama forfeit)") == (25, 36, "(Alabama forfeit)")


def test_vacated_list():
    """Rows carry the school and coach down rowspans; the season links to its page."""
    rows = wikipedia.vacated(VACATED)
    assert [(r["school"], r["coach"], r["year"], r["adjusted"]) for r in rows] == [
        ("Ole Miss", "Houston Nutt", 2010, "0–8"),
        ("Ole Miss", "Hugh Freeze", 2013, "1–5"),
        ("Ole Miss", "Hugh Freeze", 2014, "1–4"),
    ]
    assert rows[1]["season_page"] == "2013 Ole Miss Rebels football team"
    assert rows[2]["games"] == "Vacated 8 regular season wins"


def test_fetch_once_following_redirects(tmp_path):
    """A page is fetched once; a redirect is followed and both are cached; a missing page is remembered."""
    pages = {"A": "#REDIRECT [[B]]", "B": PAGE, "C": None}
    asked, slept = [], []

    def get(title):
        """A fake download."""
        asked.append(title)
        return pages[title]

    assert wikipedia.fetch(tmp_path, ["A", "C"], get=get, sleep=slept.append, log=lambda m: None) == 3
    assert asked == ["A", "B", "C"] and slept == [wikipedia.INTERVAL] * 2
    assert wikipedia.read(tmp_path, "A") == PAGE
    assert wikipedia.read(tmp_path, "C") is None
    assert wikipedia.fetch(tmp_path, ["A", "C"], get=get, sleep=slept.append) == 0
    assert wikipedia.page_path(tmp_path, "a/b c").name == "ab_c.wiki"


def test_read_stops_on_a_redirect_loop(tmp_path):
    """Redirects are followed at most three deep."""
    for a, b in (("A", "B"), ("B", "C"), ("C", "D"), ("D", "A")):
        wikipedia.page_path(tmp_path, a).write_text(f"#REDIRECT [[{b}]]")
    assert wikipedia.read(tmp_path, "A") is None


class Response:
    """A fake urlopen response."""

    def __init__(self, body):
        """Hold the body."""
        self.body = body

    def __enter__(self):
        """Enter."""
        return self

    def __exit__(self, *a):
        """Exit."""

    def read(self):
        """The body."""
        return self.body


def test_download(monkeypatch):
    """The raw page with an agent header; a 404 is None; another error is raised."""
    seen = []

    def urlopen(request, timeout):
        """Answer by title."""
        seen.append(request)
        if "Missing" in request.full_url:
            raise urllib.error.HTTPError(request.full_url, 404, "no", {}, None)
        if "Broken" in request.full_url:
            raise urllib.error.HTTPError(request.full_url, 500, "no", {}, None)
        return Response(b"text")

    monkeypatch.setattr(wikipedia.urllib.request, "urlopen", urlopen)
    assert wikipedia.download("2011 Southern Miss") == "text"
    assert "title=2011_Southern_Miss&action=raw" in seen[0].full_url
    assert seen[0].get_header("User-agent") == wikipedia.AGENT
    assert wikipedia.download("Missing") is None
    with pytest.raises(urllib.error.HTTPError):
        wikipedia.download("Broken")


def test_rate_limits_are_waited_out(tmp_path, monkeypatch):
    """A 429 waits its Retry-After (or BACKOFF) and asks again; TRIES of them in a row are raised."""
    answers = [wikipedia.RateLimited(7), wikipedia.RateLimited(9), PAGE]
    slept = []

    def get(title):
        """Rate-limited twice, then the page."""
        a = answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return a

    assert wikipedia.fetch(tmp_path, ["A"], get=get, sleep=slept.append, log=lambda m: None) == 1
    assert slept == [7, 9]

    def always(title):
        """Always rate-limited."""
        raise wikipedia.RateLimited(1)

    with pytest.raises(wikipedia.RateLimited):
        wikipedia.fetch(tmp_path, ["B"], get=always, sleep=lambda s: None, log=lambda m: None)

    def urlopen(request, timeout):
        """A 429, with and without Retry-After."""
        headers = {"Retry-After": "30"} if "With" in request.full_url else {}
        raise urllib.error.HTTPError(request.full_url, 429, "slow", headers, None)

    monkeypatch.setattr(wikipedia.urllib.request, "urlopen", urlopen)
    with pytest.raises(wikipedia.RateLimited) as e:
        wikipedia.download("With")
    assert e.value.wait == 30
    with pytest.raises(wikipedia.RateLimited) as e:
        wikipedia.download("Plain")
    assert e.value.wait == wikipedia.BACKOFF


CBB_PAGE = """
{{CBB schedule start}}
!colspan=9 style="{{CollegePrimaryStyle|Mississippi State Bulldogs|color=white}}"| Exhibition
{{CBB schedule entry
| date = October 18, 2026
| nonconf = yes
| neutral = yes
| opponent = [[2026–27 Louisiana Tech Lady Techsters basketball team|Louisiana Tech]]
| score = 80–65
}}
!colspan=9 | Non-conference regular season
{{CBB schedule entry
| date = 12/03/2016
| nonconf = yes
| away = yes
| opponent = {{cbb link|2016|team=Iowa State Cyclones|sex=w|title=Iowa State}}
| score = 85–81
| overtime = OT
| site_stadium = [[Hilton Coliseum]]
| site_cityst = [[Ames, Iowa|Ames, IA]]
| gamename = [[Big 12/SEC Women's Challenge]]
}}
!colspan=12 style="{{CollegePrimaryStyle|Mississippi State Bulldogs}}"|[[2027 SEC women's basketball tournament|{{white|SEC tournament}}]]
{{CBB schedule entry
| date = March 4, 2027
| opponent = Florida
| score =
| overtime = 2OT
}}
{{CBB schedule entry
| date = TBA
}}
"""


def test_cbb_schedule_reads_sections_dates_and_overtimes():
    """Each entry with its section, its date in either form, our score first, overtimes and its site."""
    games = wikipedia.cbb_schedule(CBB_PAGE)
    rows = [(g["date"], g["side"], g["opponent"], g["points_for"], g["points_against"], g["overtimes"],
             g["conference_game"], g["section"]) for g in games]  # fmt: skip
    assert rows == [
        (date(2026, 10, 18), "neutral", "Louisiana Tech", 80, 65, 0, False, "Exhibition"),
        (date(2016, 12, 3), "away", "Iowa State", 85, 81, 1, False, "Non-conference regular season"),
        (date(2027, 3, 4), "home", "Florida", None, None, 2, True, "SEC tournament"),
        (None, "home", "", None, None, 0, True, "SEC tournament"),
    ]
    iowa_state = games[1]
    assert (iowa_state["stadium"], iowa_state["city"], iowa_state["game"]) == (
        "Hilton Coliseum", "Ames, IA", "Big 12/SEC Women's Challenge",
    )  # fmt: skip
    assert wikipedia.cbb_schedule("no entries") == []


BASEBALL = """Intro
==Schedule and results==
{| class="toccolours"
! colspan=2 style="x" | Regular season (3–1)
{| class="wikitable"
! colspan=12 style="x" | February (2–0)
|- align="center" bgcolor="ccffcc"
|February 14|| {{CBSB link|year=2026|team=Hofstra Pride|title=Hofstra}} <small>(DH-1)</small> || No. 4 || [[Dudy Noble Field]] • [[Starkville, Mississippi|Starkville, MS]] || '''W''' 6–1<sup>7</sup> || a || b || c || d || e || 1–0 || –
|-
! colspan=12 style="x" | Hancock Whitney Classic
|- bgcolor="ccffcc"
|March 10 {{ref label|a|1}}|| vs. #3 [[2026 Tulane|Tulane]] <small>Cup</small> || No. 3 || Park || '''W''' 11–7 || a || b || c || d || e || 2–0 || –
|-
! colspan=12 style="x" |
|- bgcolor="ccffcc"
|March 13|| at No. 5 Arkansas || No. 3 || Baum • Fayetteville, AR || '''L''' 4–5 || a || b || c || d || e || 2–1 || 0–1
|- bgcolor="bbbbbb"
|March 15|| at No. 5 Arkansas || No. 3 || Baum • Fayetteville, AR || || colspan=8| '''moved, weather'''
|-
| Notes || short
|- bgcolor="ccffcc"
! colspan=2 style="x" | Postseason (1–0)
! colspan=13 style="x" | {{CollegePrimaryColorLink|MSU|page|SEC Tournament}} (1–0)
|- bgcolor="ccffcc"
| May 20 || vs. (16) [[2026 Missouri|Missouri]] || (8) || Hoover Met • Hoover, AL || '''W''' 12–2 || a || b || c || d || e || 3–1 || 1–0
|}
"""


def test_bsb_schedule_reads_every_row():
    """Game log rows: sides, doubleheaders, innings, SEC games, sections, and a game moved rather than played."""
    games = wikipedia.bsb_schedule(BASEBALL + "== Rankings ==\n|-\n|May 21|| X || || || 1–0\n", 2026)
    hofstra, tulane, arkansas, moved, missouri = games
    assert (str(hofstra["date"]), hofstra["opponent"], hofstra["game_of_day"], hofstra["innings"]) == (
        "2026-02-14", "Hofstra", 1, 7,
    )  # fmt: skip
    assert (hofstra["stadium"], hofstra["city"], hofstra["section"]) == (
        "Dudy Noble Field",
        "Starkville, MS",
        "February",
    )
    assert (tulane["side"], tulane["opponent"], tulane["section"], tulane["city"]) == (
        "neutral", "Tulane", "Hancock Whitney Classic", None,
    )  # fmt: skip
    assert (arkansas["side"], arkansas["conference_game"], arkansas["section"]) == ("away", True, None)
    assert (moved["points_for"], moved["status"]) == (None, "moved, weather")
    assert (missouri["postseason"], missouri["conference_game"], missouri["section"]) == (True, False, "SEC Tournament")
    assert len(wikipedia.bsb_schedule(BASEBALL, 2026)) == 5
    assert wikipedia.bsb_schedule("nothing", 2026) == []


GAME_LOG = """Intro
{| class="toccolours"
! colspan=2 | 2026 Example baseball game log (3–1)
|-
! colspan=2 | Regular season: 2–0
|-
|
{| class="wikitable"
! colspan=13 style="x" | February: 2–0 (Home: 1–0; Away: 1–0)
|-
! bgcolor="#DDDDFF" | Date
|-bgcolor="bbffbb"
| February 13 || [[ESPN+]] || No. 21 [[2026 UCSB|UCSB]]* || No. 20|| [[Pete Taylor Park]]<br><small>[[Hattiesburg, Mississippi|Hattiesburg, MS]]</small>|| '''W''' 5–1 || a || b || —
|5,459|| 1–0 || —
|-bgcolor="bbffbb"
| February 14{{efn|x}} || ESPN+ || at ULM || No. 12|| Park || '''W''' 2–1<sup>11</sup>|| a || b || — || 2–0 || 1–0
|-
| February 15 || ESPN+ || Troy || || Park || colspan="7" | Canceled
|-
! colspan=14 style="x" |
|-
| Notes || short
|}
|-
! colspan=2 | Postseason: 1–1
|-
|
{| class="wikitable"
! colspan=14 style="x" | {{Coloredlink|black|2026 tournament|SBC tournament}}: (1–1)
|-bgcolor="bbffbb"
| May 20 || ESPN+ || vs. (9) Troy || (1)<br>No. 8 || Park || '''L''' 6–7 || a || b || c || 320 || 41–14 || 1–0
|}
== Rankings ==
| May 21 || a || b || c || d || e || f
"""


def test_bsb_log_reads_every_row():
    """The game-log layout: cells on their own lines, a spanned cell missing, sections, and a game not played."""
    ucsb, ulm, canceled, troy = wikipedia.bsb_log(GAME_LOG, 2026)
    assert (str(ucsb["date"]), ucsb["side"], ucsb["opponent"], ucsb["points_for"], ucsb["conference_game"]) == (
        "2026-02-13", "home", "UCSB", 5, False,
    )  # fmt: skip
    assert (ucsb["stadium"], ucsb["city"], ucsb["section"]) == ("Pete Taylor Park", "Hattiesburg, MS", "February")
    assert (ulm["side"], ulm["innings"], ulm["conference_game"], ulm["city"]) == ("away", 11, True, None)
    assert (canceled["points_for"], canceled["status"]) == (None, "Canceled")
    assert (troy["side"], troy["opponent"], troy["postseason"], troy["conference_game"], troy["section"]) == (
        "neutral", "Troy", True, False, "SBC tournament",
    )  # fmt: skip
    assert len(wikipedia.bsb_log(GAME_LOG.split("== Rankings")[0], 2026)) == 4
    assert wikipedia.bsb_log("nothing", 2026) == []


def test_fetch_again_to_refresh(tmp_path):
    """A page to refresh is fetched again, with the page it redirects to; one gone since keeps its cached copy."""
    pages = {"A": "#REDIRECT [[B]]", "B": "old", "C": "kept", "D": None}
    kw = {"get": lambda title: pages[title], "sleep": lambda s: None, "log": lambda m: None}
    wikipedia.fetch(tmp_path, ["A", "C", "D"], **kw)
    pages |= {"B": "new", "C": None, "D": "written"}
    assert wikipedia.fetch(tmp_path, ["A", "C", "D"], refresh={"A", "C", "D"}, **kw) == 4
    assert [wikipedia.page_path(tmp_path, t).read_text() for t in "BCD"] == ["new", "kept", "written"]
    assert not wikipedia.missing_path(tmp_path, "D").exists() and not wikipedia.missing_path(tmp_path, "C").exists()
