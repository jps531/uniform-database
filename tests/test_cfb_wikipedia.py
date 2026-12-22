"""Tests for cfb_wikipedia.py: the cross-check of imported college games against Wikipedia's season pages.

Built on test_cfb_games's site: its small registry, config, dump and CFBD
responses, with synthetic Wikipedia pages in the cache.
"""

import json
from datetime import date

import cfb_games
import cfb_wikipedia
import cfbd
import pytest
import test_cfb_games
import wikipedia
from pg import Problems
from test_cfb_games import CFBD_2011, CONFIG, config


@pytest.fixture
def site(project, tmp_path) -> dict:
    """test_cfb_games's site: registry, config, dump and CFBD responses."""
    return test_cfb_games.site.__wrapped__(project, tmp_path)


TITLE = "{year} Southern Miss Golden Eagles football team"
OLD = "{year} Southern Miss Southerners football team"


def entry(when, opponent, score, wl="w", side="", stadium=""):
    """One CFB schedule entry."""
    return (
        f"|{{{{CFB schedule entry\n| date = {when}\n| w/l = {wl}\n{side}| opponent = {opponent}\n"
        f"| site_stadium = {stadium}\n| score = {score}\n}}}}\n"
    )


PAGE = (
    "{{Infobox college sports team season\n| head_coach = [[June Jones]]\n}}\n"
    + entry(
        "September 10", "Rice", "30–0", side="| away = y\n", stadium="[[Rice Stadium (Rice University)|Rice Stadium]]"
    )
    + entry("October 1", "Memphis", "44–7", side="| away = y\n", stadium="Liberty Bowl")
    + entry("October 15", "UAB", "31–3", stadium="Roberts Stadium")
    + entry("November 18", "FIU", "7–6")
    + entry("November 26", "Troy", "10–0")
    + entry("December 3", "Houston", "49–28", wl="l", side="| away = y\n")
    + entry("December 24", "Nevada", "24–17 (OT)", side="| overtime = OT\n", stadium="Aloha Stadium")
    + entry("December 31", "Unknown U", "1–0")
)


VENUES = {
    **CONFIG["venues"],
    "Liberty Bowl Memorial Stadium": {"city": "Memphis", "state": "TN"},
    "Roberts Stadium": None,
    "Aloha Stadium": None,
}


def cross(site, page=PAGE, **changes):
    """Point the config at Wikipedia titles, cache `page` for 2011 under the second title, and compare."""
    settings = {
        "programs": [{**CONFIG["programs"][0], "wikipedia": [TITLE, OLD]}],
        "venues": VENUES,
        "wikipedia_venues": {"Liberty Bowl": "Liberty Bowl Memorial Stadium"},
    }
    config(site, **{**settings, **changes})
    cache = site["root"] / wikipedia.CACHE
    cache.mkdir(parents=True, exist_ok=True)
    if page is not None:
        wikipedia.page_path(cache, OLD.format(year=2011)).write_text(page)
    return cfb_wikipedia.compare(site["root"], site["dump"], cache)


def test_compare_lists_every_kind_of_difference(site):
    """Dates, scores, results, sides, venues, notes, games on one side only, names and the coach."""
    diff = cross(site)
    assert diff["seasons"] == 1 and diff["missing_pages"] == []
    kinds = {(d["opponent"], tuple(d["kinds"])) for d in diff["games"]}
    assert kinds == {
        ("UAB", ("score",)),
        ("FIU", ("date",)),
        ("Houston Cougars", ("result",)),
        ("Nevada", ("designated", "note")),
        ("Troy", ("only on Wikipedia",)),
        ("Unknown U", ("only on Wikipedia",)),
        ("Tulane", ("not on Wikipedia",)),
    }
    assert diff["unknown"] == [
        "2011 Southern Miss Southerners football team: opponent 'Unknown U' is not in configs/teams.yaml."
    ]
    assert diff["coaches"] == [
        {"team": "Southern Miss", "year": 2011, "ours": "Larry Fedora", "wikipedia": "June Jones"}
    ]
    lines = []
    cfb_wikipedia.report(diff, lines.append)
    assert lines[0] == "1 season page(s) compared; 0 season(s) with no page cached."
    assert "  Southern Miss 2011-11-19 vs. FIU: date" in lines
    assert "  Southern Miss 2011-12-31 vs. Unknown U: only on Wikipedia" in lines
    assert not any("Rice" in line or "Memphis" in line for line in lines)


def test_a_season_with_no_page_and_a_program_without_titles(site):
    """A season with no cached page is listed; a program with no `wikipedia` titles is skipped."""
    assert cross(site, page=None)["missing_pages"] == ["Southern Miss 2011"]
    config(site)
    assert cfb_wikipedia.compare(site["root"], site["dump"], site["root"] / wikipedia.CACHE)["seasons"] == 0


VACATED = """==Vacated games==
{| class="wikitable"
|-
|[[Rice Owls football|Rice]]||[[A]]||[[2011 Rice Owls football team|2011]]||4–8||0–8||Vacated 4 regular season wins
|-
|[[Houston]]||[[B]]||[[2011 Houston Cougars football team|2011]]||12–2||10–2||Vacated 2 wins
|-
|[[Southern Miss]]||[[C]]||[[2011 Southern Miss football team|2011]]||12–2||0–2||Vacated
|}
"""


def test_vacated_points_at_games_an_opponent_won(site, tmp_path):
    """A listed opponent's on-field win in that season, not yet ruled, is listed; a tracked team's isn't."""
    wikipedia.page_path(tmp_path, wikipedia.VACATED).write_text(VACATED)
    games = [
        {"date": date(2011, 9, 10), "home": "Rice", "away": "Southern Miss", "home_score": 7, "away_score": 3, "official": {}},
        {"date": date(2011, 12, 3), "home": "Houston Cougars", "away": "Southern Miss", "home_score": 28,
         "away_score": 21, "official": {}},
        {"date": date(2011, 10, 1), "home": "Rice", "away": "Southern Miss", "home_score": 0, "away_score": 3, "official": {}},
        {"date": date(2012, 10, 1), "home": "Rice", "away": "Southern Miss", "home_score": 9, "away_score": 3, "official": {}},
        {"date": date(2011, 11, 1), "home": "Rice", "away": "Southern Miss", "home_score": 9, "away_score": 3,
         "official": {"Rice": "vacated"}},
    ]  # fmt: skip
    index = {"Rice": "Rice", "Houston": "Houston Cougars", "Southern Miss": "Southern Miss"}
    found = cfb_wikipedia.vacated(tmp_path, games, index, CONFIG)
    assert [(v["date"], v["school"], v["all_wins"]) for v in found] == [
        ("2011-09-10", "Rice", True),
        ("2011-12-03", "Houston Cougars", False),
    ]
    assert found[0]["list"] == "4–8 to 0–8: Vacated 4 regular season wins"
    assert found[0]["score"] == "Rice 7, Southern Miss 3"
    assert cfb_wikipedia.vacated(tmp_path / "none", games, index, CONFIG) == []


def test_fetch_tries_titles_in_order(site, tmp_path, monkeypatch):
    """The vacated list, then each season's first title, and the next only when it is missing."""
    asked = []

    def get(title):
        """Only the older title exists."""
        asked.append(title)
        return "page" if "Southerners" in title or "vacated" in title else None

    monkeypatch.setitem(wikipedia.PACE, "asked", False)
    cfg = {"programs": [{"team": "Southern Miss", "wikipedia": [TITLE, OLD]}, {"team": "Other"}]}
    slept = []
    n = cfb_wikipedia.fetch(
        cfg, tmp_path, {"Southern Miss": [2011], "Other": [2011]}, get=get, sleep=slept.append, log=lambda m: None
    )
    assert n == 3 and slept == [wikipedia.INTERVAL] * 2
    assert asked == [wikipedia.VACATED, TITLE.format(year=2011), OLD.format(year=2011)]
    assert cfb_wikipedia.season_page(tmp_path, cfg["programs"][0], 2012) == (None, None)


def run(site, *args):
    """main with the site's root and dump."""
    return cfb_wikipedia.main([*args, "--dump", str(site["dump"]), "--root", str(site["root"])])


def test_main(site, monkeypatch, capsys, tmp_path):
    """check prints and writes JSON; fetch fetches the imported seasons; an import problem stops it."""
    cross(site)
    out = tmp_path / "diff.json"
    assert run(site, "check", "--json", str(out)) == 0
    assert "1 season page(s) compared" in capsys.readouterr().out
    assert '"Unknown U"' in out.read_text()
    seen = []
    monkeypatch.setattr(cfb_wikipedia, "fetch", lambda cfg, cache, years: seen.append(years) or 2)
    assert run(site, "fetch") == 0
    assert seen == [{"Southern Miss": [2011]}] and "Fetched 2 page(s)" in capsys.readouterr().out
    config(site, decisions=[])
    assert run(site, "check") == 1
    assert "problem(s) in the import" in capsys.readouterr().out


def test_the_import_takes_venues_from_wikipedia(site):
    """A game with no venue takes Wikipedia's stadium, by the config's name for it or by its own; one it can't place stops the import."""
    cross(site)
    games = {g["date"]: g for g in cfb_games.build(site["root"], site["dump"], site["root"] / cfbd.CACHE)["games"]}
    assert games[date(2011, 10, 1)]["venue"] == "Liberty Bowl Memorial Stadium"
    assert games[date(2011, 10, 15)]["venue"] == "Roberts Stadium"
    assert games[date(2011, 9, 10)]["venue"] == "Rice Stadium"
    with pytest.raises(Problems) as e:
        cross(site, venues=CONFIG["venues"])
    assert (
        "2011-10-15 UAB at Southern Miss: Wikipedia's stadium 'Roberts Stadium' (None) is no venue; "
        "add it to `wikipedia_venues` or `venues`." in e.value.lines
    )


def test_venue_and_side_kinds():
    """A game with no venue, one at another venue, and a neutral game Wikipedia gives a home team at the same place."""
    w = {"date": date(2011, 9, 1), "points_for": None, "points_against": None, "result": None, "side": "home",
         "stadium": "Aloha Stadium", "stadium_link": None, "score_note": None}  # fmt: skip
    game = {"date": date(2011, 9, 1), "home": "A", "away": "B", "home_score": 1, "away_score": 0, "neutral": True}
    assert cfb_wikipedia.differences({**game, "us": {**cfb_wikipedia.ours({**game, "venue": None}, "A")}}, w) == [
        "side",
        "no venue",
    ]
    there = {**game, "venue": "Aloha Stadium"}
    assert cfb_wikipedia.differences({**there, "us": cfb_wikipedia.ours(there, "A")}, w) == ["designated"]
    elsewhere = {**game, "venue": "Rice Stadium"}
    assert cfb_wikipedia.differences({**elsewhere, "us": cfb_wikipedia.ours(elsewhere, "A")}, w) == ["side", "venue"]


def test_the_import_takes_overtimes_from_wikipedia(site):
    """A game with no line score takes Wikipedia's overtimes; two different numbers stop the import until an entry settles them."""
    marked = PAGE.replace("| opponent = UAB\n", "| opponent = UAB\n| overtime = 3OT\n")
    no_lines = [
        {**g, "homeLineScores": None, "awayLineScores": None} if g["awayTeam"] == "UAB" else g for g in CFBD_2011
    ]
    path = cfbd.games_path(site["cache"], "southern_miss", 2011)

    def uab() -> dict:
        """The UAB game, as the import has it."""
        return next(
            g for g in cfb_games.build(site["root"], site["dump"], site["cache"])["games"] if g["away"] == "UAB"
        )

    def overtimes(value: int) -> dict:
        """A `games` entry giving the UAB game's overtimes."""
        return {"team": "Southern Miss", "date": date(2011, 10, 15), "opponent": "UAB", "overtimes": value}

    with pytest.raises(Problems) as e:
        cross(site, page=marked)
    settle = "overtimes are 0 on CFBD, 3 on Wikipedia; settle it with `overtimes` in `games`."
    assert e.value.lines == [f"2011-10-15 UAB at Southern Miss: {settle}"]
    cross(site, page=marked, games=[*CONFIG["games"], overtimes(0)])
    assert uab()["overtimes"] == 0
    path.write_text(json.dumps(no_lines))
    # Won 30-3, which three overtimes can't allow: the check sees the number taken.
    with pytest.raises(Problems) as e:
        cross(site, page=marked)
    assert "2011-10-15 UAB at Southern Miss: won by 27 in overtime" in e.value.lines[0]
