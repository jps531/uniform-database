"""
CollegeBasketballData (api.collegebasketballdata.com): fetch a team's seasons once into a local cache, and read their games.

One request per season:

    /games?team={team}&season={season}     one team's season, regular and postseason

`season` is the year a season ends (2025 for 2024-25). A game gives its tip
(`startDate`) in UTC, the home and away teams (the designated home team at
a neutral site), both scores, `neutralSite`, `conferenceGame`,
`seasonType`, `tournament` (NCAA, NIT), `gameNotes` (an in-season or
conference tournament's name and round), each half's points and the venue.
`parse` turns a season into games as one team played them, dated in
Central time, where every tracked program plays (a 7:30 pm tip on Dec. 3 is
`2024-12-04T01:30Z`); a game whose time was never set (`startTimeTbd`, all
of them before about 2003) is the date alone, as given.

KEY. CBBD needs an API key, sent as `Authorization: Bearer {key}`. It comes
from the environment (KEY_VARIABLE), never a tracked file; on the Mac,
export it from the keychain. Where a proxy adds the key (a cloud session),
set the variable to any placeholder: the proxy replaces the header.

CACHE. Responses go in cache/cbbd/ under the project root, gitignored: like
CollegeFootballData's, CBBD's terms forbid republishing their data. A
response already cached is never fetched again, except the season under way
(`refresh`), and a failed request stops the run, leaving what was cached.
"""

import json
import os
import time
import urllib.parse
import urllib.request
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from game_checks import line_score

API = "https://api.collegebasketballdata.com"
CACHE = Path("cache/cbbd")
KEY_VARIABLE = "CBBD_API_KEY"
INTERVAL = 1  # seconds between requests
ZONE = "America/Chicago"


def games_path(cache: Path, team_slug: str, season: int) -> Path:
    """Where one team-season response is cached: `{cache}/games/{team slug}-{season}.json`, by the year it ends."""
    return cache / "games" / f"{team_slug}-{season}.json"


def fetch(
    cache: Path, seasons: list, refresh=(), opener=urllib.request.urlopen, sleep=time.sleep, log=print, env=os.environ
) -> int:
    """Fetch each (team, team slug, season) not already cached, or of a season to `refresh`, INTERVAL seconds apart; returns how many were fetched.

    Exits when there is something to fetch and no key in KEY_VARIABLE.
    """
    todo = [
        (games_path(cache, s, y), y, f"{API}/games?{urllib.parse.urlencode({'team': t, 'season': y})}")
        for t, s, y in seasons
    ]
    todo = [(path, url) for path, y, url in todo if y in refresh or not (path.is_file() and path.stat().st_size)]
    if todo and not env.get(KEY_VARIABLE):
        raise SystemExit(f"Set {KEY_VARIABLE} to a CollegeBasketballData API key (from the keychain, never a file).")
    fetched = 0
    for path, url in todo:
        if fetched:
            sleep(INTERVAL)
        request = urllib.request.Request(url, headers={"Authorization": f"Bearer {env[KEY_VARIABLE]}"})
        with opener(request, timeout=60) as response:
            body = response.read()
        json.loads(body)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
        fetched += 1
        log(f"Fetched {url.removeprefix(API)} ({len(body):,} bytes).")
    return fetched


def read(path: Path):
    """A cached response, parsed."""
    return json.loads(path.read_text(encoding="utf-8"))


def local_date(game: dict) -> date:
    """The game's date: in Central time, or the UTC date alone where no time was ever set (`startTimeTbd`)."""
    start = datetime.fromisoformat(game["startDate"].replace("Z", "+00:00"))
    return start.date() if game.get("startTimeTbd") else start.astimezone(ZoneInfo(ZONE)).date()


def parse(games: list, team: str) -> list:
    """One team's games from a season response, in tip order, as dicts.

    Each game: id, date, side (`home` or `away`; at a neutral site, the
    designated side), neutral, opponent (CBBD's name; `TBD` for a game
    cancelled before its opponent was known), points_for, points_against,
    overtimes (periods past the two halves, or past four quarters, as in
    the 2018 NIT; None with no line score), line_fault (what is wrong with
    the line score, for game_checks.py to report, or None),
    conference_game, postseason (CBBD's seasonType), tournament, notes,
    venue, city, state and status (`final`, `postponed`, `canceled`, …;
    points are None for a game not played).
    """
    out = []
    for g in sorted((g for g in games if team in (g["homeTeam"], g["awayTeam"])), key=lambda g: g["startDate"]):
        home = g["homeTeam"] == team
        us, them = (g["homePoints"], g["awayPoints"]) if home else (g["awayPoints"], g["homePoints"])
        lines = [g.get(k) or [] for k in ("homePeriodPoints", "awayPeriodPoints")]
        lines = lines if home else lines[::-1]
        overtimes, fault = line_score(*lines, (us, them), (2, 4)) if lines[0] else (None, None)
        out.append(
            {
                "id": g["id"],
                "date": local_date(g),
                "side": "home" if home else "away",
                "neutral": bool(g["neutralSite"]),
                "opponent": g["awayTeam"] if home else g["homeTeam"],
                "points_for": us,
                "points_against": them,
                "overtimes": overtimes,
                "line_fault": fault,
                "conference_game": bool(g["conferenceGame"]),
                "postseason": g["seasonType"] == "postseason",
                "tournament": g.get("tournament"),
                "notes": g.get("gameNotes"),
                "venue": g.get("venue"),
                "city": g.get("city"),
                "state": g.get("state"),
                "status": g["status"],
            }
        )
    return out
