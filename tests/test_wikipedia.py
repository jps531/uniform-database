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
