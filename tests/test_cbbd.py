"""Tests for cbbd.py: fetching CollegeBasketballData responses once into the cache, and reading a season's games."""

import json
from datetime import date

import cbbd
import pytest
from test_ahsfhs import Response


def scored_last(points: int | None, periods: int) -> list:
    """A line score with every point in the last period, so the score was tied going into it."""
    return [0] * (periods - 1) + [points or 0] if periods else []


def game(start: str, home: str, away: str, hp: int | None, ap: int | None, **kw) -> dict:
    """One game as CBBD's /games returns it, with the fields cbbd.parse reads."""
    periods = kw.pop("periods", 2)
    return {
        "id": kw.pop("id", 1),
        "startDate": start,
        "startTimeTbd": kw.pop("tbd", False),
        "homeTeam": home,
        "awayTeam": away,
        "homePoints": hp,
        "awayPoints": ap,
        "homePeriodPoints": scored_last(hp, periods),
        "awayPeriodPoints": scored_last(ap, periods),
        "neutralSite": kw.pop("neutral", False),
        "conferenceGame": kw.pop("conference", False),
        "seasonType": kw.pop("season_type", "regular"),
        "tournament": kw.pop("tournament", None),
        "gameNotes": kw.pop("notes", None),
        "venue": kw.pop("venue", "Humphrey Coliseum"),
        "city": kw.pop("city", "Starkville"),
        "state": kw.pop("state", "MS"),
        "status": kw.pop("status", "final"),
    }


def test_parse_dates_sides_and_overtime():
    """Tips are dated in Central time, or as given with no time set; sides, scores and overtimes are the team's."""
    games = cbbd.parse(
        [
            game("2024-12-04T01:30:00.000Z", "Mississippi State", "Pitt", 90, 57, conference=False),
            game("2025-03-15T00:00:00.000Z", "Auburn", "Mississippi State", 80, 75, neutral=True, periods=4,
                 notes="SEC Tournament - Quarterfinal", venue="Bridgestone Arena"),
            game("1999-01-10T00:00:00.000Z", "Mississippi State", "LSU", 70, 60, tbd=True, conference=True),
            game("2025-03-21T18:00:00.000Z", "Baylor", "Mississippi State", 75, 72, season_type="postseason",
                 tournament="NCAA", periods=0),
            game("2025-01-01T00:00:00.000Z", "Ole Miss", "Alabama", 1, 0),
        ],
        "Mississippi State",
    )  # fmt: skip
    assert [(g["date"], g["side"], g["opponent"], g["points_for"], g["points_against"]) for g in games] == [
        (date(1999, 1, 10), "home", "LSU", 70, 60),
        (date(2024, 12, 3), "home", "Pitt", 90, 57),
        (date(2025, 3, 14), "away", "Auburn", 75, 80),
        (date(2025, 3, 21), "away", "Baylor", 72, 75),
    ]
    old, pitt, sect, ncaa = games
    assert (old["conference_game"], old["overtimes"]) == (True, 0)
    assert (sect["neutral"], sect["overtimes"], sect["notes"], sect["venue"]) == (
        True, 2, "SEC Tournament - Quarterfinal", "Bridgestone Arena",
    )  # fmt: skip
    assert (ncaa["postseason"], ncaa["tournament"], ncaa["overtimes"]) == (True, "NCAA", None)
    assert (pitt["status"], pitt["city"], pitt["state"]) == ("final", "Starkville", "MS")


def test_fetch_once_with_the_key(tmp_path):
    """Each uncached season is fetched once, spaced, with the key as a Bearer token; cached ones are skipped."""
    cache = tmp_path / "cache"
    assert cbbd.games_path(cache, "mississippi_state", 2025) == cache / "games" / "mississippi_state-2025.json"
    cbbd.games_path(cache, "mississippi_state", 2025).parent.mkdir(parents=True)
    cbbd.games_path(cache, "mississippi_state", 2025).write_text("[]")
    asked, sleeps, logs = [], [], []

    def opener(request, timeout):
        """Record the request; answer with JSON naming its URL."""
        asked.append((request.full_url, request.get_header("Authorization")))
        return Response(json.dumps([request.full_url]).encode())

    seasons = [("Mississippi State", "mississippi_state", y) for y in (2025, 2026, 2027)]
    env = {cbbd.KEY_VARIABLE: "k"}
    assert cbbd.fetch(cache, seasons, opener=opener, sleep=sleeps.append, log=logs.append, env=env) == 2
    assert sleeps == [cbbd.INTERVAL] and len(logs) == 2
    assert asked == [
        ("https://api.collegebasketballdata.com/games?team=Mississippi+State&season=2026", "Bearer k"),
        ("https://api.collegebasketballdata.com/games?team=Mississippi+State&season=2027", "Bearer k"),
    ]
    assert cbbd.read(cbbd.games_path(cache, "mississippi_state", 2026)) == [asked[0][0]]
    assert cbbd.fetch(cache, seasons, opener=opener, sleep=sleeps.append, log=logs.append, env={}) == 0
    again = {seasons[-1][2]}
    assert cbbd.fetch(cache, seasons, again, opener=opener, sleep=sleeps.append, log=logs.append, env=env) == 1


def test_fetch_needs_a_key_and_stops_on_a_bad_response(tmp_path):
    """No key, nothing fetched; a response that isn't JSON stops the run before it is cached."""
    seasons = [("Mississippi State", "mississippi_state", 2025)]
    with pytest.raises(SystemExit, match=cbbd.KEY_VARIABLE):
        cbbd.fetch(tmp_path, seasons, env={})

    def opener(request, timeout):
        """Answer with something that isn't JSON."""
        return Response(b"<html>")

    with pytest.raises(ValueError):
        cbbd.fetch(tmp_path, seasons, opener=opener, env={cbbd.KEY_VARIABLE: "k"})
    assert not cbbd.games_path(tmp_path, "mississippi_state", 2025).exists()
