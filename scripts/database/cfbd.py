"""
CollegeFootballData (api.collegefootballdata.com): fetch a team's seasons once into a local cache, and read their games.

Two requests are used:

    /games?year={year}&team={team}&seasonType=both   one team's season, regular and postseason
    /venues                                          every venue, with its time zone

A game gives its kickoff (`startDate`) in UTC, the home and away teams (the
designated home team at a neutral site), both scores, `neutralSite`,
`conferenceGame`, `seasonType` and a venue id. `parse` turns a season into
games as one team played them, dated in the venue's time zone (a 9 pm kickoff
on Sept. 3 is `2011-09-04T02:00Z`); a game with no venue, or a venue with
no time zone, is dated in DEFAULT_ZONE, Central time, where every tracked
program plays. Before 2001 CFBD has no kickoff times: every game of such a
season starts at exactly midnight UTC, which is the date alone. So a season
whose every game starts at midnight UTC takes each game's UTC date as given;
in any other season a midnight start is a real 7 pm Central kickoff.

KEY. CFBD needs an API key, sent as `Authorization: Bearer {key}`. It comes
from the environment (KEY_VARIABLE), never a tracked file; on the Mac,
export it from the keychain. Where a proxy adds the key (a cloud session),
set the variable to any placeholder: the proxy replaces the header.

CACHE. Responses go in cache/cfbd/ under the project root, gitignored: CFBD's
terms forbid republishing their data. A response already cached is never
fetched again, and a failed request stops the run.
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

API = "https://api.collegefootballdata.com"
CACHE = Path("cache/cfbd")
KEY_VARIABLE = "CFBD_API_KEY"
INTERVAL = 1  # seconds between requests
DEFAULT_ZONE = "America/Chicago"


def games_path(cache: Path, team_slug: str, year: int) -> Path:
    """Where one team-season response is cached: `{cache}/games/{team slug}-{year}.json`."""
    return cache / "games" / f"{team_slug}-{year}.json"


def venues_path(cache: Path) -> Path:
    """Where the venues response is cached."""
    return cache / "venues.json"


def requests(cache: Path, seasons: list) -> list:
    """(cache path, URL) for the venues and each (team, team slug, year) in `seasons`."""
    out = [(venues_path(cache), f"{API}/venues")]
    for team, team_slug, year in seasons:
        query = urllib.parse.urlencode({"year": year, "team": team, "seasonType": "both"})
        out.append((games_path(cache, team_slug, year), f"{API}/games?{query}"))
    return out


def fetch(
    cache: Path, seasons: list, opener=urllib.request.urlopen, sleep=time.sleep, log=print, env=os.environ
) -> int:
    """Fetch the venues and each season not already cached, INTERVAL seconds apart; returns how many were fetched.

    Exits when there is something to fetch and no key in KEY_VARIABLE.
    """
    todo = [(path, url) for path, url in requests(cache, seasons) if not (path.is_file() and path.stat().st_size)]
    if todo and not env.get(KEY_VARIABLE):
        raise SystemExit(f"Set {KEY_VARIABLE} to a CollegeFootballData API key (from the keychain, never a file).")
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


def zones(venues: list) -> dict:
    """{venue id: time zone name} for every venue that gives one."""
    return {v["id"]: v["timezone"] for v in venues if v.get("timezone")}


def venue_table(venues: list) -> dict:
    """{venue id: (name, {city, state, latitude, longitude})}; a name two venues share gets its city: `Memorial Stadium (Lincoln)`."""
    count = {}
    for v in venues:
        count[v.get("name")] = count.get(v.get("name"), 0) + 1
    return {
        v["id"]: (
            v["name"] if count[v["name"]] == 1 else f"{v['name']} ({v.get('city')})",
            {k: v.get(k) for k in ("city", "state", "latitude", "longitude")},
        )
        for v in venues
        if v.get("name")
    }


def local_date(start: str, zone: str) -> date:
    """The date of a UTC kickoff (`2011-09-04T02:00:00.000Z`) in time zone `zone`."""
    return datetime.fromisoformat(start.replace("Z", "+00:00")).astimezone(ZoneInfo(zone)).date()


def parse(games: list, team: str, venue_zones: dict) -> list:
    """One team's games from a season response, in kickoff order, as dicts.

    Each game: id, date (local, or the date alone; see the module docstring), side (`home` or
    `away`; at a neutral site, the designated side), neutral, opponent (CFBD's
    name), points_for, points_against, overtimes, periods, conference_game,
    conference and opponent_conference (each team's conference that season,
    or None), postseason (CFBD's seasonType), notes (CFBD's, often a sponsor's bowl
    name), venue (CFBD's name for it, or None), venue_id and completed (False for a
    game not yet played, whose points are None).

    `periods` is how many the line score has, and `overtimes` those past
    the fourth: 6 periods is double overtime. With no line score, both are
    None. `line_fault` is what is wrong with the line score, for
    game_checks.py to report, or None.
    """
    out = []
    ours = [g for g in games if team in (g["homeTeam"], g["awayTeam"])]
    dates_only = bool(ours) and all(g["startDate"][11:19] == "00:00:00" for g in ours)
    for g in sorted(ours, key=lambda g: g["startDate"]):
        home = g["homeTeam"] == team
        us, them = (g["homePoints"], g["awayPoints"]) if home else (g["awayPoints"], g["homePoints"])
        lines = [g.get(k) or [] for k in ("homeLineScores", "awayLineScores")]
        lines, periods = lines if home else lines[::-1], len(lines[0]) or None
        overtimes, fault = line_score(*lines, (us, them), (4,)) if periods and g["completed"] else (None, None)
        out.append(
            {
                "id": g["id"],
                "date": local_date(
                    g["startDate"], "UTC" if dates_only else venue_zones.get(g["venueId"], DEFAULT_ZONE)
                ),
                "side": "home" if home else "away",
                "neutral": bool(g["neutralSite"]),
                "opponent": g["awayTeam"] if home else g["homeTeam"],
                "points_for": us,
                "points_against": them,
                "periods": periods,
                "overtimes": overtimes,
                "line_fault": fault,
                "conference_game": bool(g["conferenceGame"]),
                "conference": g.get("homeConference" if home else "awayConference"),
                "opponent_conference": g.get("awayConference" if home else "homeConference"),
                "postseason": g["seasonType"] == "postseason",
                "notes": g.get("notes"),
                "venue": g.get("venue"),
                "venue_id": g.get("venueId"),
                "completed": bool(g["completed"]),
            }
        )
    return out
