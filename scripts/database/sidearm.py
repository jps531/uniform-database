"""A college athletics site's season schedule, on the Sidearm platform (Jones's jcbobcats.com): fetched once into `cache/`, and read.

A season's page (`…/sports/football/schedule/2018`) lists each game as an
`li` whose class says whose field it was on (`home`, `away` or `neutral`)
and whether it was a tournament's (`tourney`), with its date (`Aug 30
(Thu)`), its opponent, which may carry a ranking (`#13 Gulf Coast`, `5
East Mississippi`) or a note (`Pearl River (HC)`), and its result, our
score first (`L, 21-24 (OT)`). The page also gives the season's record,
overall and at home, away and at neutral sites, which its games must add up
to.

Some sites (Mississippi College's gochoctaws.com) list no games in the page's
HTML, but hold the whole schedule as JSON in a script (`schedule : {…}`),
which also says which were conference games, and the conference record they
must add up to.

`parse` returns the season as media_guide.py's readers do. A page of the first
kind doesn't say which games were conference games, so each one's
`conference_game` is None; a cancelled game is left out, with a note.

Pages are fetched INTERVAL seconds apart and never twice. The cache is
gitignored; nothing fetched is committed.
"""

import html
import json
import re
import time
import urllib.request
from datetime import date
from pathlib import Path

CACHE = Path("cache") / "schedules"
AGENT = "uniform-database"
INTERVAL = 2
MONTHS = {m: n for n, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
GAME = re.compile(r'<li class="(sidearm-schedule-game [^"]*)"')
SIDE = re.compile(r"sidearm-schedule-(home|away|neutral)-game")
DAY = re.compile(r"sidearm-schedule-game-opponent-date[^>]*>\s*<span>([A-Z][a-z]{2})[a-z.]* (\d{1,2})")
OPPONENT = re.compile(r'<(span|div) class="sidearm-schedule-game-opponent-name">(.*?)</\1>', re.S)
RESULT = re.compile(r'<div class="sidearm-schedule-game-result(?: [^"]*)?">(.*?)</div>', re.S)
SCORE = re.compile(r"^([WLT]), ?(\d+)-(\d+)(?: \(?(\d*)OT\)?)?$")
RECORD = re.compile(
    r"<(?:div|span[^>]*)>(Overall|Home|Away|Neutral)</(?:div|span)>\s*<span[^>]*>(\d+)-(\d+)(?:-(\d+))?</span>"
)
RANK = re.compile(r"^(?:#?\d+|\(?RV\)?) ")  # `#13 Hinds`, `(RV) Co-Lin`: receiving votes
MARKS = re.compile(r"(?: ?\*| \([^)]*\))+$")  # `Holmes* (Homecoming)`: a conference game, an occasion
SITES = ("Overall", "Home", "Away", "Neutral")
DATA = re.compile(r"\bschedule : (?=\{)")  # the schedule as JSON, in a script
OVERTIME = re.compile(r"(\d*)OT")
SIDES = {"H": "home", "A": "away", "N": "neutral"}


def page_path(cache: Path, url: str) -> Path:
    """Where the page at `url` is cached: its address after the scheme, with `/` as `_`."""
    return cache / f"{url.split('://', 1)[-1].strip('/').replace('/', '_')}.html"


def download(url: str) -> str:
    """The page at `url`."""
    request = urllib.request.Request(url, headers={"User-Agent": AGENT})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read().decode("utf-8", "replace")


def fetch(cache: Path, urls: list, get=download, sleep=time.sleep, log=print) -> int:
    """Fetch every page not cached, INTERVAL seconds apart; returns how many."""
    wanted = [u for u in urls if not page_path(cache, u).is_file()]
    for n, url in enumerate(wanted):
        if n:
            sleep(INTERVAL)
        page = get(url)
        if not (GAME.search(page) or DATA.search(page)):
            raise SystemExit(f"{url} lists no games: it isn't a Sidearm schedule page.")
        path = page_path(cache, url)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(page, encoding="utf-8")
        log(f"Fetched {url}.")
    return len(wanted)


def plain(markup: str) -> str:
    """The text of some HTML, single-spaced."""
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", markup)).split())


def game(classes: str, block: str, year: int) -> tuple:
    """(the game, None) of one listed game, or (None, why it was left out)."""
    day, name, result = DAY.search(block), OPPONENT.search(block), RESULT.search(block)
    side = SIDE.search(classes)[1]
    month = MONTHS[day[1].lower()]
    when = date(year + (month < 7), month, int(day[2]))
    opponent = RANK.sub("", MARKS.sub("", plain(name[2])))
    said = plain(result[1]) if result else ""
    m = SCORE.match(said)
    if m is None:
        return None, f"{when} {opponent}: its result is {said or 'missing'}; not loaded."
    return {
        "date": when,
        "side": "away" if side == "neutral" else side,
        "neutral": side == "neutral",
        "opponent": opponent,
        "points_for": int(m[2]),
        "points_against": int(m[3]),
        "result": m[1],
        "overtimes": None if m[4] is None else int(m[4] or 1),
        "innings": None,
        "game_of_day": None,
        "conference_game": None,
        "heading": None,
        "postseason": " tourney" in classes,
    }, None


def listed(schedule: dict) -> list:
    """What `game` returns, for each game of a schedule given as JSON."""
    out = []
    for g in schedule["games"]:
        when = date.fromisoformat(g["date"][:10])
        opponent = RANK.sub("", MARKS.sub("", plain(g["opponent"]["title"])))
        side, r = SIDES[g["location_indicator"]], g["result"] or {}
        if r.get("status") not in ("W", "L", "T"):
            out.append((None, f"{when} {opponent}: it has no result; not loaded."))
            continue
        extra = OVERTIME.search(r.get("postscore_info") or "")
        out.append(({
            "date": when,
            "side": "away" if side == "neutral" else side,
            "neutral": side == "neutral",
            "opponent": opponent,
            "points_for": int(r["team_score"]),
            "points_against": int(r["opponent_score"]),
            "result": r["status"],
            "overtimes": int(extra[1] or 1) if extra else None,
            "innings": None,
            "game_of_day": None,
            "conference_game": bool(g["conference"]),
            "heading": None,
            "postseason": False,
        }, None))  # fmt: skip
    return out


def record(said: str) -> tuple:
    """(won, lost, tied) of a record written `4-6` or `4-6-1`."""
    won, lost, *tied = map(int, said.split("-"))
    return won, lost, tied[0] if tied else 0


def read(page: str, year: int) -> tuple:
    """(what `game` returns for each game, {site: the record stated}), whichever way the page gives them."""
    data = DATA.search(page)
    if data:
        schedule, _ = json.JSONDecoder().raw_decode(page[data.end() :])
        stated = {s: record(schedule["record"][s.lower()]) for s in (*SITES, "Conference")}
        return listed(schedule), stated
    parts = GAME.split(page)
    games = [game(classes, block, year) for classes, block in zip(parts[1::2], parts[2::2], strict=True)]
    return games, {m[0]: tuple(int(n or 0) for n in m[1:]) for m in RECORD.findall(page)}


def parse(page: str, year: int) -> tuple:
    """(the season that began in `year`, [problems]): its games, and its record, which they must add up to."""
    read_games, stated = read(page, year)
    season = {
        "label": str(year), "record": None, "conference_record": None, "coach": None, "games": [], "notes": [],
    }  # fmt: skip
    problems = []
    for g, left_out in read_games:
        if left_out:
            season["notes"].append(f"Schedule {year}: {left_out}")
            continue
        us, them = g["points_for"], g["points_against"]
        if g.pop("result") != ("W" if us > them else "L" if us < them else "T"):
            problems.append(f"Schedule {year}: {g['date']} {g['opponent']} is {us}-{them}, which its result isn't.")
        season["games"].append(g)
    season["games"].sort(key=lambda g: g["date"])
    for site in (*SITES, *(("Conference",) if "Conference" in stated else ())):
        games = [
            g for g in season["games"] if site in ("Overall", place(g)) or site == "Conference" and g["conference_game"]
        ]
        won = sum(g["points_for"] > g["points_against"] for g in games)
        lost = sum(g["points_for"] < g["points_against"] for g in games)
        found = (won, lost, len(games) - won - lost)
        if site == "Overall":
            season["record"] = found
        if stated.get(site) != found:
            said = "-".join(map(str, stated[site])) if site in stated else "missing"
            problems.append(f"Schedule {year}: its games give {'-'.join(map(str, found))} ({site}), its record {said}.")
    return season, problems


def place(g: dict) -> str:
    """Where a game was for our team, as the page's record names it: Home, Away or Neutral."""
    return "Neutral" if g["neutral"] else g["side"].title()
