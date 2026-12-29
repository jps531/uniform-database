"""
The playoff engine's games (mshsfootball.com): fetch a team's season from its public API into a local cache, and read it.

A team's season is

    https://mshsfootball.com/api/v1/games?season={year}&team={team}

a JSON list of games, each once: `game_id`, the date, `team_a` and `team_b`
under the engine's names, their scores, `location_a` (home, away or
neutral, for team_a), `is_region_game`, `status` and `final`, the playoff
`round`, `overtime`, and the `venue` of a game not at the home team's
ground. Nothing here writes to the site.

FETCHING. A season already in the cache is not fetched again, except those
the caller asks to `refresh`: the latest one, which is still being played.
The cache (cache/engine/ under the project root) is gitignored.
"""

import json
import time
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

URL = "https://mshsfootball.com/api/v1/games?season={year}&team={team}"
INTERVAL = 2  # seconds between requests
AGENT = "Mozilla/5.0 (uniform archive research)"
CACHE = Path("cache/engine")
FORFEIT = "final_forfeit"
SIDES = {"home": "away", "away": "home", "neutral": "neutral"}


def season_path(cache: Path, team: str, year: int) -> Path:
    """Where one team's season is cached: `{cache}/{team}-{year}.json`."""
    return cache / f"{team}-{year}.json"


def fetch(cache: Path, seasons: list, refresh=(), opener=urllib.request.urlopen, sleep=time.sleep, log=print) -> int:
    """Fetch each (team, year) not already cached, or in a year to `refresh`; returns how many were fetched.

    A failed request, or an answer that isn't a list of games, stops the run
    and leaves the copy already cached.
    """
    cache.mkdir(parents=True, exist_ok=True)
    fetched = 0
    for team, year in seasons:
        path = season_path(cache, team, year)
        if path.is_file() and year not in refresh:
            continue
        if fetched:
            sleep(INTERVAL)
        url = URL.format(team=urllib.parse.quote(team), year=year)
        with opener(urllib.request.Request(url, headers={"User-Agent": AGENT}), timeout=60) as response:
            body = response.read()
        if not isinstance(json.loads(body), list):
            raise ValueError(f"{url} did not answer with a list of games.")
        path.write_bytes(body)
        fetched += 1
        log(f"Fetched {team} {year} ({len(body):,} bytes).")
    return fetched


def parse(text: str, team: str) -> tuple:
    """(`team`'s final games, those with no final result) in one cached season, in ahsfhs.parse's shape.

    Each also has its `engine_game_id`, and the `site`'s `place` (city and
    state) where the engine gives a venue.
    """
    played, unplayed = [], []
    for g in json.loads(text):
        ours, theirs = ("a", "b") if g["team_a"] == team else ("b", "a")
        side = g["location_a"] if ours == "a" else SIDES[g["location_a"]]
        venue = g["venue"] or {}
        city, _, state = (venue.get("city") or "").partition(", ")
        row = {
            "date": date.fromisoformat(g["date"]),
            "side": side,
            "opponent": g[f"team_{theirs}"],
            "district": g["is_region_game"],
            "points_for": g[f"score_{ours}"],
            "points_against": g[f"score_{theirs}"],
            "overtimes": g["overtime"],
            "forfeit": g["status"] == FORFEIT,
            "site": venue.get("name"),
            "place": {"city": city, "state": state} if city and state else {},
            "playoffs": g["round"] is not None,
            "round": g["round"],
            "status": g["status"],
            "engine_game_id": str(g["game_id"]),
        }
        (played if g["final"] else unplayed).append(row)
    return played, unplayed
