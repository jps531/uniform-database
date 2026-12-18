"""Tests for ahsfhs.py: polite fetching into the cache, and reading a season page."""

from datetime import date

import ahsfhs
import pytest


def row(day: str, where: str, opponent: str | None, us: int, them: int, result: str, site="", note="", star=False):
    """One game row as AHSFHS writes it: date, side and opponent link, scores, result, site and round cells."""
    link = f'<a href="gamesbyyear.asp?year=2019&amp;Team={opponent}">{opponent}</a>' if opponent else ""
    return (
        f"<tr bgcolor=#FFFFFF><td class=smleft>&nbsp;{day}&nbsp;</td><td class=smleft>&nbsp;{where}\n{link}"
        f'\n&nbsp;{"*" if star else ""}\n   </td>\n<td class="smcenter">&nbsp;{us}&nbsp;</td>'
        f'<td class="smcenter">&nbsp;{them}&nbsp;</td><td class="smcenter">&nbsp;{result}&nbsp;&nbsp;</td>'
        f'<td class="smcenter">&nbsp;{site}&nbsp;</td><td class=smcenter>&nbsp;{note}&nbsp;</td>'
    )


PLAYOFFS = "<tr bgcolor=#FFFFFF><td class=style51 colspan=9><strong>&nbsp;Playoffs&nbsp;</strong></td></tr>"


def page(year: int, *rows: str) -> str:
    """A season page holding `rows`, with the surrounding text the parser skips."""
    return (
        f'<html><a href="playoffs.asp">Playoffs</a><tr><td class="colorbar">{year} Season</td></tr>'
        + "".join(rows)
        + '</table><td class="tablecell" colspan=3><strong>&nbsp;Playoffs&nbsp;</strong></td>'
        + row("Fri., Sep. 1", "vs.", "Ignored", 1, 0, "W")
    )


def test_reads_a_season():
    """Sides, district stars, overtime, forfeits, open weeks, playoff rounds, sites and January dates."""
    text = page(
        2019,
        "<tr><td class=smleft>Date</td><td>Opponent</td></tr>",
        row("Thu., Aug. 29", "vs.", "Taylorsville", 8, 36, "L"),
        row("Fri., Sep. 6", "", None, 0, 0, "-").replace("&nbsp;\n", "&nbsp;OPEN\n", 1),
        row("Fri., Sep. 13", "@", "Bay Springs", 6, 30, "L (2OT)", star=True),
        row("Fri., Oct. 2", "vs.", "Heidelberg", 1, 0, "#Won", star=True),
        PLAYOFFS,
        row("Fri., Nov. 8", "@", "Saint Andrews Episcopal", 21, 14, "W (OT)", note="1st Round Playoffs"),
        row("Sat., Dec. 5", "", "Amory", 42, 0, "W", site="Jackson", note="Championship Game"),
        row("Fri., Jan. 3", "", None, 7, 7, "T").replace("&nbsp;\n", "&nbsp;Madison LA\n", 1),
    )
    games = ahsfhs.parse(text, 2019)
    assert [(g["date"], g["side"], g["opponent"]) for g in games] == [
        (date(2019, 8, 29), "home", "Taylorsville"),
        (date(2019, 9, 13), "away", "Bay Springs"),
        (date(2019, 10, 2), "home", "Heidelberg"),
        (date(2019, 11, 8), "away", "Saint Andrews Episcopal"),
        (date(2019, 12, 5), "neutral", "Amory"),
        (date(2020, 1, 3), "neutral", "Madison LA"),
    ]
    bay, heidelberg, first, title, tie = games[1:]
    assert (bay["district"], bay["result"], bay["overtimes"], bay["forfeit"]) == (True, "L", 2, False)
    assert (heidelberg["result"], heidelberg["forfeit"], heidelberg["points_for"]) == ("W", True, 1)
    assert (first["playoffs"], first["round"], first["overtimes"], first["site"]) == (
        True,
        "1st Round Playoffs",
        1,
        None,
    )
    assert (title["site"], title["round"]) == ("Jackson", "Championship Game")
    assert (tie["result"], tie["shown"], games[0]["playoffs"], games[0]["round"]) == ("T", "Madison LA", False, None)


def test_page_without_the_season():
    """A page for another season is refused."""
    with pytest.raises(ValueError, match="No 2019 season"):
        ahsfhs.parse(page(2018), 2019)


def test_unreadable_result():
    """A result cell that isn't W, L, T or a forfeit is refused."""
    with pytest.raises(ValueError, match="Unreadable result"):
        ahsfhs.parse(page(2019, row("Fri., Sep. 6", "vs.", "Mize", 1, 0, "Won?")), 2019)


def test_read_page_falls_back_to_latin1(tmp_path):
    """UTF-8 is tried first; bytes that aren't UTF-8 are read as ISO-8859-1."""
    good, bad = tmp_path / "good.html", tmp_path / "bad.html"
    good.write_bytes("Agricultural ’".encode())
    bad.write_bytes(b"caf\xe9")
    assert ahsfhs.read_page(good) == "Agricultural ’"
    assert ahsfhs.read_page(bad) == "café"


class Response:
    """A stand-in for urlopen's response: a context manager with read()."""

    def __init__(self, body: bytes):
        """Hold the body."""
        self.body = body

    def __enter__(self):
        """Enter: return self."""
        return self

    def __exit__(self, *exc):
        """Exit: nothing to close."""
        return False

    def read(self) -> bytes:
        """The body."""
        return self.body


def test_fetch_spaces_requests_and_skips_cached(tmp_path):
    """Cached pages aren't fetched again, and requests after the first wait INTERVAL seconds."""
    cache = tmp_path / "cache"
    cache.mkdir()
    ahsfhs.page_path(cache, "Raleigh", 2019).write_text("cached")
    requests, sleeps, logs = [], [], []

    def opener(request, timeout):
        """Record the request and answer with its URL."""
        requests.append((request.full_url, request.get_header("User-agent"), timeout))
        return Response(request.full_url.encode())

    pages = [("Raleigh", 2019), ("Raleigh", 2020), ("St. Andrew's", 2021)]
    n = ahsfhs.fetch(cache, pages, opener=opener, sleep=sleeps.append, log=logs.append)
    assert n == 2 and sleeps == [ahsfhs.INTERVAL]
    assert [r[0] for r in requests] == [
        "https://www.ahsfhs.org/MISSISSIPPI/teams/gamesbyyear.asp?Team=Raleigh&Year=2020",
        "https://www.ahsfhs.org/MISSISSIPPI/teams/gamesbyyear.asp?Team=St.%20Andrew%27s&Year=2021",
    ]
    assert requests[0][1] == ahsfhs.AGENT
    assert ahsfhs.page_path(cache, "Raleigh", 2019).read_text() == "cached"
    assert ahsfhs.page_path(cache, "Raleigh", 2020).read_text().endswith("Year=2020")
    assert len(logs) == 2
    assert ahsfhs.fetch(cache, pages, opener=opener, sleep=sleeps.append, log=logs.append) == 0
