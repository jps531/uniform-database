"""Tests for engine.py: fetching a team's season from the playoff engine's API, and reading it."""

import json
from datetime import date

import engine
import pytest
from test_ahsfhs import Response


def game(game_id: int, day: str, ours: str, theirs: str, score: tuple, where: str, **over) -> dict:
    """One game as the API gives it, from `ours`' side: final, in the regular season, with no venue."""
    return {
        "game_id": game_id,
        "date": day,
        "team_a": ours,
        "team_b": theirs,
        "score_a": score[0],
        "score_b": score[1],
        "location_a": where,
        "is_region_game": False,
        "status": "final",
        "final": True,
        "round": None,
        "overtime": 0,
        "venue": None,
        **over,
    }


def test_parse():
    """Either team can be asked for; a venue, a round, a forfeit and a game not yet played are read."""
    stadium = {"name": "Davis Wade Stadium", "city": "Starkville, MS", "latitude": 33.4, "longitude": -88.7}
    text = json.dumps(
        [
            game(1, "2025-09-12", "Mize", "Raleigh", (0, 46), "home", is_region_game=True, overtime=1),
            game(2, "2025-12-06", "Raleigh", "Amory", (12, 6), "neutral", round="Championship Game", venue=stadium),
            game(3, "2025-10-01", "Raleigh", "Amory", (12, 0), "home", status="final_forfeit", venue={"name": "X"}),
            game(4, "2025-10-08", "Raleigh", "Amory", (None, None), "away", status="scheduled", final=False),
        ]
    )
    (mize, final, forfeit), (later,) = engine.parse(text, "Raleigh")
    assert mize == {
        "date": date(2025, 9, 12),
        "side": "away",
        "opponent": "Mize",
        "district": True,
        "points_for": 46,
        "points_against": 0,
        "overtimes": 1,
        "forfeit": False,
        "site": None,
        "place": {},
        "playoffs": False,
        "round": None,
        "status": "final",
        "engine_game_id": "1",
    }
    assert (final["side"], final["playoffs"], final["round"]) == ("neutral", True, "Championship Game")
    assert (final["site"], final["place"]) == ("Davis Wade Stadium", {"city": "Starkville", "state": "MS"})
    assert forfeit["forfeit"] and (forfeit["site"], forfeit["place"]) == ("X", {})
    assert (later["opponent"], later["status"], later["points_for"]) == ("Amory", "scheduled", None)


def test_fetch_keeps_past_seasons_and_refreshes_the_latest(tmp_path):
    """A cached season is kept unless its year is to refresh; requests are spaced; a wrong answer leaves the copy."""
    cache = tmp_path / "cache"
    asked, sleeps, answer = [], [], [b"[]"]

    def opener(request, timeout):
        """Record the request's URL and give the current answer."""
        asked.append(request.full_url)
        return Response(answer[0])

    seasons = [("Bay Springs", 2025), ("Bay Springs", 2026)]
    kw = {"opener": opener, "sleep": sleeps.append, "log": lambda line: None}
    assert engine.fetch(cache, seasons, **kw) == 2
    assert asked[0] == "https://mshsfootball.com/api/v1/games?season=2025&team=Bay%20Springs"
    assert sleeps == [engine.INTERVAL]
    assert engine.fetch(cache, seasons, **kw) == 0
    assert engine.fetch(cache, seasons, refresh=(2026,), **kw) == 1
    answer[0] = b'{"detail": "no"}'
    with pytest.raises(ValueError, match="list of games"):
        engine.fetch(cache, seasons, refresh=(2026,), **kw)
    assert engine.season_path(cache, "Bay Springs", 2026).read_bytes() == b"[]"
