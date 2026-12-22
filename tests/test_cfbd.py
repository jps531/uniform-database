"""Tests for cfbd.py: fetching CollegeFootballData responses once into the cache, and reading a season's games."""

import json
from datetime import date

import cfbd
import pytest
from test_ahsfhs import Response


def scored_last(points: int | None, periods: int) -> list:
    """A line score with every point in the last period, so the score was tied going into it."""
    return [0] * (periods - 1) + [points or 0] if periods else []


def game(start: str, home: str, away: str, hp: int | None, ap: int | None, venue=1, **kw) -> dict:
    """One game as CFBD's /games returns it, with the fields cfbd.parse reads."""
    lines = kw.pop("lines", 4)
    return {
        "id": kw.pop("id", 1),
        "startDate": start,
        "homeTeam": home,
        "awayTeam": away,
        "homePoints": hp,
        "awayPoints": ap,
        "homeLineScores": scored_last(hp, lines),
        "awayLineScores": scored_last(ap, lines),
        "neutralSite": kw.pop("neutral", False),
        "conferenceGame": kw.pop("conference", False),
        "homeConference": kw.pop("home_conference", "Conference USA"),
        "awayConference": kw.pop("away_conference", "Conference USA"),
        "seasonType": kw.pop("season_type", "regular"),
        "notes": kw.pop("notes", None),
        "venue": kw.pop("venue_name", "Stadium"),
        "venueId": venue,
        "completed": kw.pop("completed", True),
    }


ZONES = {1: "America/Chicago", 2: "Pacific/Honolulu", 3: "America/New_York"}


def test_parse_dates_sides_and_overtime():
    """Kickoffs are dated in the venue's zone (Central without one); sides, scores and overtimes are the team's."""
    games = cfbd.parse(
        [
            game("2011-12-25T01:00:00.000Z", "Southern Miss", "Nevada", 24, 17, venue=2, neutral=True,
                 season_type="postseason", notes="SHERATON HAWAII BOWL"),
            game("2011-09-04T02:00:00.000Z", "Southern Miss", "Louisiana Tech", 19, 17, conference=True),
            game("2011-12-03T17:00:00.000Z", "Houston", "Southern Miss", 28, 49, venue=None, lines=6,
                 home_conference="American"),
            game("2011-09-10T19:30:00.000Z", "Marshall", "Rice", 1, 0),
            game("2026-12-20T02:00:00.000Z", "Southern Miss", "Tulane", None, None, venue=3, completed=False,
                 lines=0),
        ],
        "Southern Miss",
        ZONES,
    )  # fmt: skip
    assert [(g["date"], g["side"], g["opponent"], g["points_for"], g["points_against"]) for g in games] == [
        (date(2011, 9, 3), "home", "Louisiana Tech", 19, 17),
        (date(2011, 12, 3), "away", "Houston", 49, 28),
        (date(2011, 12, 24), "home", "Nevada", 24, 17),
        (date(2026, 12, 19), "home", "Tulane", None, None),
    ]
    first, title, bowl, later = games
    assert (first["conference_game"], first["overtimes"], first["periods"], first["postseason"]) == (True, 0, 4, False)
    assert (first["conference"], first["opponent_conference"]) == ("Conference USA", "Conference USA")
    assert (title["overtimes"], title["periods"], title["venue"]) == (2, 6, "Stadium")
    assert (title["conference"], title["opponent_conference"]) == ("Conference USA", "American")
    assert (bowl["neutral"], bowl["postseason"], bowl["notes"]) == (True, True, "SHERATON HAWAII BOWL")
    assert (later["completed"], later["overtimes"], later["periods"]) == (False, None, None)


def test_zones_and_paths(tmp_path):
    """Venues without a time zone are left out; cache paths are by team slug and year."""
    assert cfbd.zones([{"id": 1, "timezone": "America/Chicago"}, {"id": 2, "timezone": None}, {"id": 3}]) == {
        1: "America/Chicago"
    }
    assert cfbd.games_path(tmp_path, "southern_miss", 2011) == tmp_path / "games" / "southern_miss-2011.json"
    assert cfbd.venues_path(tmp_path) == tmp_path / "venues.json"


def test_fetch_once_with_the_key(tmp_path):
    """Venues and each uncached season are fetched once, spaced, with the key as a Bearer token."""
    cache = tmp_path / "cache"
    cfbd.games_path(cache, "southern_miss", 2011).parent.mkdir(parents=True)
    cfbd.games_path(cache, "southern_miss", 2011).write_text("[]")
    asked, sleeps, logs = [], [], []

    def opener(request, timeout):
        """Record the request; answer with JSON naming its URL."""
        asked.append((request.full_url, request.get_header("Authorization")))
        return Response(json.dumps([request.full_url]).encode())

    seasons = [("Southern Miss", "southern_miss", 2011), ("Southern Miss", "southern_miss", 2012)]
    env = {cfbd.KEY_VARIABLE: "k"}
    n = cfbd.fetch(cache, seasons, opener=opener, sleep=sleeps.append, log=logs.append, env=env)
    assert n == 2 and sleeps == [cfbd.INTERVAL] and len(logs) == 2
    assert asked == [
        ("https://api.collegefootballdata.com/venues", "Bearer k"),
        ("https://api.collegefootballdata.com/games?year=2012&team=Southern+Miss&seasonType=both", "Bearer k"),
    ]
    assert cfbd.read(cfbd.games_path(cache, "southern_miss", 2012)) == [asked[1][0]]
    assert cfbd.read(cfbd.games_path(cache, "southern_miss", 2011)) == []
    assert cfbd.fetch(cache, seasons, opener=opener, sleep=sleeps.append, log=logs.append, env={}) == 0


def test_fetch_needs_a_key_and_stops_on_a_bad_response(tmp_path):
    """No key, nothing fetched; a response that isn't JSON stops the run before it is cached."""
    with pytest.raises(SystemExit, match=cfbd.KEY_VARIABLE):
        cfbd.fetch(tmp_path, [], env={})

    def opener(request, timeout):
        """Answer with something that isn't JSON."""
        return Response(b"<html>")

    with pytest.raises(ValueError):
        cfbd.fetch(tmp_path, [], opener=opener, env={cfbd.KEY_VARIABLE: "k"})
    assert not cfbd.venues_path(tmp_path).exists()


def test_a_season_without_kickoff_times_keeps_its_dates():
    """Every game at midnight UTC is a season of dates alone; a midnight start in any other season is a real kickoff."""
    dates_only = [game("1980-09-06T00:00:00.000Z", "Mississippi State", "Memphis", 34, 7),
                  game("1980-09-13T00:00:00.000Z", "Louisiana Tech", "Mississippi State", 7, 20)]  # fmt: skip
    assert [g["date"] for g in cfbd.parse(dates_only, "Mississippi State", ZONES)] == [
        date(1980, 9, 6),
        date(1980, 9, 13),
    ]
    mixed = [*dates_only, game("1980-09-20T18:00:00.000Z", "Mississippi State", "Vanderbilt", 1, 0)]
    assert [g["date"] for g in cfbd.parse(mixed, "Mississippi State", ZONES)][:2] == [
        date(1980, 9, 5),
        date(1980, 9, 12),
    ]
    assert cfbd.parse([], "Mississippi State", ZONES) == []


def test_venue_table_names_each_venue_once():
    """A name two venues share gets its city; a venue with no name is left out; the parsed game carries its venue id."""
    table = cfbd.venue_table(
        [
            {
                "id": 1,
                "name": "War Memorial Stadium",
                "city": "Little Rock",
                "state": "AR",
                "latitude": 34.7,
                "longitude": -92.3,
            },
            {"id": 2, "name": "War Memorial Stadium", "city": "Laramie", "state": "WY"},
            {"id": 3, "name": "Gillette Stadium", "city": "Foxborough", "state": "MA"},
            {"id": 4, "name": None},
        ]
    )
    assert table[1] == (
        "War Memorial Stadium (Little Rock)",
        {"city": "Little Rock", "state": "AR", "latitude": 34.7, "longitude": -92.3},
    )
    assert table[2][0] == "War Memorial Stadium (Laramie)" and table[3][0] == "Gillette Stadium" and 4 not in table
    (g,) = cfbd.parse(
        [game("2016-09-24T17:00:00.000Z", "UMass", "Mississippi State", 35, 47, venue=3)], "Mississippi State", ZONES
    )
    assert g["venue_id"] == 3
