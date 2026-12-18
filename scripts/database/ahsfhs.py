"""
AHSFHS (ahsfhs.org) season pages: fetch them politely into a local cache, and read their games.

A team's season page is

    https://www.ahsfhs.org/MISSISSIPPI/teams/gamesbyyear.asp?Team={team}&Year={year}

and lists every game: the date, `vs.` (home), `@` (away) or nothing (a
neutral site), the opponent (a link whose `Team=` is AHSFHS's name for it,
and its shown name, with `*` for a district game), both scores, W/L/T (`W (OT)`, `L (2OT)` after
overtime; `#Won`/`#Lost` for a forfeit), a site where it names one, and
under a "Playoffs" heading, the round.

FETCHING. At least INTERVAL seconds between requests, and a page already in
the cache is never fetched again. The cache (cache/ahsfhs/ under the
project root) is gitignored: the pages are AHSFHS's, not ours to republish.
"""

import html
import re
import time
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

URL = "https://www.ahsfhs.org/MISSISSIPPI/teams/gamesbyyear.asp?Team={team}&Year={year}"
INTERVAL = 12  # seconds between requests; AHSFHS asks for no less than 10
AGENT = "Mozilla/5.0 (uniform archive research)"
CACHE = Path("cache/ahsfhs")
MONTHS = {m: i for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), 1)}
DATE = re.compile(r"smleft>(?:&nbsp;)?\s*\w+\.,\s+(\w{3})\w*\.?\s+(\d+)")
CELL = re.compile(r"<td[^>]*>(.*?)(?=<td|<tr|</tr|$)", re.S)
LINK = re.compile(r"Team=([^\"&]+)")
RESULT = re.compile(r"^#?(Won|Lost|W|L|T)(?: \((\d*)OT\))?$")


def page_path(cache: Path, team: str, year: int) -> Path:
    """Where one team-season page is cached: `{cache}/{team}-{year}.html`."""
    return cache / f"{team}-{year}.html"


def fetch(cache: Path, pages: list, opener=urllib.request.urlopen, sleep=time.sleep, log=print) -> int:
    """Fetch each (team, year) page not already cached, INTERVAL seconds apart; returns how many were fetched.

    A failed request stops the run (raising) rather than skipping ahead, so
    a site that is refusing us isn't asked again and again.
    """
    cache.mkdir(parents=True, exist_ok=True)
    fetched = 0
    for team, year in pages:
        path = page_path(cache, team, year)
        if path.is_file() and path.stat().st_size:
            continue
        if fetched:
            sleep(INTERVAL)
        url = URL.format(team=urllib.parse.quote(team), year=year)
        request = urllib.request.Request(url, headers={"User-Agent": AGENT})
        with opener(request, timeout=60) as response:
            body = response.read()
        path.write_bytes(body)
        fetched += 1
        log(f"Fetched {team} {year} ({len(body):,} bytes).")
    return fetched


def read_page(path: Path) -> str:
    """A cached page's text. The pages declare ISO-8859-1 but are mostly sent as UTF-8; try UTF-8 first."""
    data = path.read_bytes()
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("latin-1")


def result(cell: str) -> tuple:
    """A result cell as (result, overtimes, forfeit): `W (2OT)` is ("W", 2, False), `#Won` is ("W", 0, True)."""
    m = RESULT.match(cell)
    if not m:
        raise ValueError(f"Unreadable result {cell!r}.")
    outcome = {"Won": "W", "Lost": "L"}.get(m.group(1), m.group(1))
    overtimes = 0 if m.group(2) is None else int(m.group(2) or 1)
    return outcome, overtimes, cell.startswith("#")


def cells(row: str) -> list:
    """The text of each cell in one table row: tags stripped, entities decoded, whitespace collapsed."""
    out = []
    for td in CELL.findall(row):
        text = html.unescape(re.sub(r"<[^>]+>", " ", td)).replace("\xa0", " ")
        out.append(" ".join(text.split()))
    return out


def parse(text: str, year: int) -> list:
    """The games on one season page, in page order, as dicts (see the module docstring for what a row says).

    Each game: date, side (home, away or neutral), opponent (AHSFHS's
    `Team=` name, or the shown name where there is no link), shown,
    district, points_for, points_against, result (W, L or T), overtimes,
    forfeit, site (where AHSFHS names one, else None), playoffs and round
    (the label AHSFHS gives a playoff game, else None). OPEN weeks are
    skipped.
    """
    start = text.find(f"{year} Season</td>")
    if start < 0:
        raise ValueError(f"No {year} season table on the page.")
    body = text[start:]
    end = body.find('<td class="tablecell" colspan=3>')
    body = body[: end if end > 0 else None]
    games, playoffs = [], False
    for row in re.split(r"<tr[ >]", body)[1:]:
        if "Playoffs" in row and "colspan=9" in row:
            playoffs = True
            continue
        m = DATE.search(row)
        if not m:
            continue
        c = cells(row)
        where = c[1]
        if where.startswith("OPEN"):
            continue
        side = "away" if where.startswith("@") else "home" if where.startswith("vs") else "neutral"
        shown = re.sub(r"^(vs\.|@)\s*", "", where)
        link = LINK.search(row)
        outcome, overtimes, forfeit = result(c[4])
        month = MONTHS[m.group(1)]
        extra = c[5:] + ["", ""]
        games.append(
            {
                "date": date(year + 1 if month < 6 else year, month, int(m.group(2))),
                "side": side,
                "opponent": html.unescape(link.group(1)) if link else shown.rstrip(" *"),
                "shown": shown.rstrip(" *"),
                "district": shown.endswith("*"),
                "points_for": int(c[2]),
                "points_against": int(c[3]),
                "result": outcome,
                "overtimes": overtimes,
                "forfeit": forfeit,
                "site": extra[0] or None,
                "playoffs": playoffs,
                "round": (extra[1] or None) if playoffs else None,
            }
        )
    return games
