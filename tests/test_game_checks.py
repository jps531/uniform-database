"""Tests for game_checks.py: what each check lists, what it lets through, and how `checked` excuses a game."""

from datetime import date

import game_checks
import pytest
import yaml

TEAMS = {
    "teams": {
        "Raleigh": {"mshs": True},
        "Mize": {"mshs": True},
        "Wayne County": {"mshs": True},
        "Alabama": None,
        "Rice": None,
        "Troy": None,
    }
}
VENUES = (
    "venues:\n"
    "  Rice Stadium: { city: Houston, state: TX, home: [Rice] }\n"
    "  Neutral Field: { city: Mobile, state: AL }\n"
)


@pytest.fixture
def checks(project):
    """A function giving the problems with games in a sport, each a base game with the changes given."""
    (project / "configs" / "teams.yaml").write_text(yaml.safe_dump(TEAMS))
    (project / "configs" / "venues.yaml").write_text(VENUES)

    def run(sport: str, *games: dict) -> list:
        """The problems with `games`: Rice 20, Troy 10 in 2022, at no known stadium, with each game's changes."""
        base = {
            "date": date(2022, 9, 10), "home": "Rice", "away": "Troy", "home_score": 20, "away_score": 10,
            "neutral": False, "venue": None, "event": None, "played": True,
        }  # fmt: skip
        return game_checks.problems(project, sport, [{**base, **g} for g in games], {})

    return run


def test_a_plain_game_passes(checks):
    """A game with nothing odd has no problems in any sport with limits."""
    for sport in game_checks.SCORES:
        low = {"soccer": (2, 1), "volleyball": (3, 1)}
        home, away = low.get(sport, (25, 20))
        score = {"home_score": home, "away_score": away}
        assert checks(sport, score) == []


def test_a_sport_without_limits_is_refused(checks):
    """A sport nobody has given limits stops at its first game."""
    assert checks("rowing", {}) == ["rowing has no limits in game_checks.py: add them before its games are loaded."]


def test_checked_excuses_a_game_and_nothing_else(checks):
    """`checked` drops its own check's problems; one that excuses nothing is a problem, on a game that has one or not."""
    tie = {"home_score": 10}
    listed = "2022-09-10 Troy at Rice: a tie, and the sport had none then (score)."
    assert checks("football", tie) == [listed]
    assert checks("football", {**tie, "checked": ["score"]}) == []
    unused = "2022-09-10 Troy at Rice: `checked: day` excuses nothing; remove it."
    assert checks("football", {**tie, "checked": ["day"]}) == [listed, unused]
    unplayed = {"played": False, "checked": ["score"]}
    assert checks("football", unplayed) == [unused.replace("day", "score")]


def test_scores(checks):
    """A missing score, one out of range, a football 1, a bad line score, and a cancelled game with a score."""

    def one(sport: str = "football", **game) -> str:
        """The one problem with a game, without its name."""
        (found,) = checks(sport, game)
        return found.removeprefix("2022-09-10 Troy at Rice: ")

    assert one(home_score=None) == "it has no score (score)."
    assert one(status="cancelled") == "it was cancelled, but has a score (score)."
    assert checks("football", {"status": "cancelled", "home_score": None, "away_score": None}) == []
    assert one(home_score=120) == "a score of 120 is out of range (0 to 100) (score)."
    assert one("mens_basketball", home_score=70, away_score=7) == "a score of 7 is out of range (15 to 150) (score)."
    assert one(away_score=1) == "a team can't score 1 (score)."
    assert one(line_fault="its line score has only 3 of 4 periods") == "its line score has only 3 of 4 periods (score)."


def test_ties(checks):
    """Ties stand in college football before overtime, in a high school's, and in a suspended game; no others do."""
    tie = {"home_score": 10}
    old = {**tie, "date": date(1995, 11, 18)}
    assert checks("football", old) == checks("football", {**tie, "home": "Raleigh"}) == []
    assert checks("baseball", {**tie, "status": "suspended"}) == []
    assert "out of range" in checks("baseball", {"home_score": 40, "status": "suspended"})[0]
    assert len(checks("mens_basketball", {**old, "home_score": 60, "away_score": 60})) == 1
    assert len(checks("football", {**tie, "date": date(1995, 12, 30)})) == 1


def test_overtimes(checks):
    """Overtime before a sport had it, in a sport without it, or won by more than it allows."""

    def one(sport: str, margin: int, overtimes: int, **game) -> list:
        """The problems with a game won by `margin` after `overtimes`."""
        found = checks(sport, {"home_score": 20 + margin, "away_score": 20, "overtimes": overtimes, **game})
        return [f.split(": ", 1)[1] for f in found]

    assert one("football", 8, 1) == one("football", 40, 0) == one("football", 40, None) == []
    assert one("football", 9, 1) == ["won by 9 in overtime, more than one possession can give (overtimes)."]
    assert one("football", 7, 2, date=date(1990, 9, 1)) == ["college football had no overtime then (overtimes)."]
    assert one("football", 7, 2, date=date(1990, 9, 1), home="Raleigh") == []
    # Two-point tries alone: from the third overtime in 2021, the fifth in 2019 and 2020 (its January bowl too).
    tries = ["won by 7 in 3 overtimes, but from overtime 3 on it can only be by two (overtimes)."]
    assert one("football", 7, 3) == tries and one("football", 2, 4) == []
    assert one("football", 7, 3, date=date(2021, 1, 2)) == [] and len(one("football", 7, 5, date=date(2019, 9, 7))) == 1
    assert one("football", 7, 7, date=date(2018, 11, 24)) == one("football", 7, 3, home="Raleigh") == []
    assert one("mens_basketball", 15, 1) == []
    assert one("womens_basketball", 23, 2) == ["won by 23 in overtime (overtimes)."]
    assert "extra innings are `innings`" in one("baseball", 1, 1)[0]


def test_volleyball(checks):
    """A match ends when a team has three sets, never level or in overtime; a team can play two in a day, not three."""

    def match(ours: int, theirs: int, **game) -> dict:
        """A match with the sets each side won, the home side's first."""
        return {"home_score": ours, "away_score": theirs, **game}

    assert checks("volleyball", match(3, 2)) == [] == checks("volleyball", match(0, 3))
    for sets in ((2, 1), (2, 2)):
        assert checks("volleyball", match(*sets)) == ["2022-09-10 Troy at Rice: neither team won 3 sets (score)."]
    assert checks("volleyball", match(3, 3)) == ["2022-09-10 Troy at Rice: both teams won 3 sets (score)."]
    assert checks("volleyball", match(4, 1))[0].endswith("out of range (0 to 3) (score).")
    assert checks("volleyball", match(3, 2, overtimes=1)) == [
        "2022-09-10 Troy at Rice: it has overtimes, which volleyball doesn't (overtimes)."
    ]
    day = [match(3, 0), match(3, 1, home="Alabama"), match(3, 1, home="Raleigh")]  # Troy is at all three
    assert checks("volleyball", *day[:2]) == []
    assert "Troy has 3 games that day" in checks("volleyball", *day)[0]


def test_soccer(checks):
    """Ties, overtime before and after golden goals ended in 2022, and a shootout for a tournament tie alone."""

    def one(margin: int, overtimes: int | None = None, year: int = 2019, **game) -> list:
        """The problems with a match of `year` won by `margin`."""
        when = date(year, 9, 10)
        found = checks("soccer", {"date": when, "home_score": margin, "away_score": 0, "overtimes": overtimes, **game})
        return [f.split(": ", 1)[1].removesuffix(" (overtimes).") for f in found]

    cup, kicks = {"event": "SEC Tournament"}, {"home_shootout": 4, "away_shootout": 5}
    assert one(3) == one(1, 1) == one(1, 2) == one(0, 2) == one(0, year=2023) == one(1, 2, 2023, **cup) == []
    assert one(0, 2, 2023, **cup, **kicks) == one(0, 2, **cup, **kicks) == []
    assert one(1, 2, 2023, date=date(2022, 3, 1)) == []  # a spring match belongs to the season before
    assert one(1, 3) == ["3 overtimes, more than the two there are"]
    assert one(2, 1) == ["won by 2 in overtime, which one goal ended"]
    assert one(0, 1) == ["a tie after 1 overtime(s), where two are played"]
    assert one(1, 2, 2023) == ["overtime in a regular season match, which had none from 2022"]
    assert one(1, 1, 2023, **cup) == ["one overtime, but both are played out from 2022"]
    assert one(0, 2, **cup) == ["a tournament tie, with no shootout"]
    stray = "a shootout, but it isn't a tournament match that was tied"
    assert one(0, 2, **kicks) == one(1, **cup, **kicks) == [stray]
    assert one(0, 2, **cup, home_shootout=4, away_shootout=4) == ["a shootout of 4-4, which no one won"]
    assert one(0, 2, **cup, home_shootout=4) == ["a shootout of 4-None, which no one won"]
    assert checks("soccer", {"home_score": 13, "away_score": 0})[0].endswith("out of range (0 to 12) (score).")
    assert "a shootout, which football doesn't" in checks("football", kicks)[0]


def test_innings(checks):
    """Shortened games by the run rule only, walk-offs by four at most, and what `scheduled_innings` needs."""

    def one(margin: int, innings: int | None, sport: str = "baseball", **game) -> list:
        """The problems with a home win by `margin` in `innings`."""
        found = checks(sport, {"home_score": 2 + margin, "away_score": 2, "innings": innings, **game})
        return [f.split(": ", 1)[1] for f in found]

    assert one(10, 7) == one(12, 8) == one(4, 10) == one(9, None) == []
    assert one(9, 7) == ["ended after 7 of 9 innings, won by 9: not by the run rule (innings)."]
    assert len(one(12, 6)) == 1
    assert one(5, 11) == ["the home team won by 5 in extra innings, where it can't by more than 4 (innings)."]
    assert one(5, 11, neutral=True) == one(-9, 11, home_score=1, away_score=10) == []
    assert one(3, 9) == ["9 innings are the regulation length, and are left out (innings)."]
    seven = {"scheduled_innings": 7, "game_of_day": 1}
    assert one(1, 7, **seven) == one(1, 9, **seven) == one(10, 5, **seven) == []
    assert one(1, 7, scheduled_innings=7) == ["scheduled for 7 innings, but it isn't a doubleheader game (innings)."]
    assert one(1, None, **seven) == ["scheduled for 7 innings, with no innings played (innings)."]
    assert one(8, 5, "softball") == [] and len(one(7, 5, "softball")) == 1
    assert one(20, 9, "football") == ["it has innings, which the sport doesn't (innings)."]


def test_high_school_innings(checks):
    """A high school's game is seven innings, ended early by 10 runs after five or 15 after three."""

    def one(margin: int, innings: int | None) -> list:
        """The problems with a high school's home win by `margin` in `innings`."""
        return checks("baseball", {"home": "Raleigh", "home_score": margin, "away_score": 0, "innings": innings})

    assert one(1, None) == one(10, 5) == one(15, 3) == one(18, 4) == one(1, 8) == []
    assert "ended after 4 of 7 innings, won by 14" in one(14, 4)[0] and len(one(9, 6)) == len(one(20, 2)) == 1
    assert "7 innings are the regulation length" in one(1, 7)[0]


def test_home_stadiums(checks):
    """A home game elsewhere, a visitor at its own stadium, and what passes: a neutral site, an event, a home ground."""

    def one(**game) -> list:
        """The problems with where a game was played."""
        return [f.split(": ", 1)[1] for f in checks("football", game)]

    rice = {"venue": "Rice Stadium"}
    assert one(**rice) == one(venue="Neutral Field", neutral=True) == []
    assert one(venue="Neutral Field") == [
        "a home game at Neutral Field, which isn't one of Rice's stadiums in configs/venues.yaml (home)."
    ]
    visitor = {**rice, "home": "Troy", "away": "Rice"}
    assert one(**visitor) == ["Rice is the visitor at its own stadium, Rice Stadium (home)."]
    assert len(one(**visitor, neutral=True)) == 1 and one(**visitor, neutral=True, event="NIT") == []
    assert one(home="Wayne County", venue="Wayne County") == []
    assert len(one(home="Mize", venue="Wayne County")) == 1
    assert checks("football", {"venue": "Nowhere"}) == [
        "Venue 'Nowhere' (2022-09-10) is not in configs/venues.yaml, or two places have had the name."
    ]


def test_games_in_a_day(checks):
    """One game a day for a team, two in baseball; a game with no opponent yet counts for the team alone."""
    second = {"away": "Alabama"}
    found = checks("football", {}, second, {"date": date(2022, 9, 17)})
    assert found == [
        "2022-09-10 Troy at Rice: Rice has 2 games that day (day).",
        "2022-09-10 Alabama at Rice: Rice has 2 games that day (day).",
    ]
    assert checks("baseball", {"game_of_day": 1}, {"game_of_day": 2}) == []
    found = checks("baseball", {"game_of_day": 1}, {"game_of_day": 2}, {**second, "checked": ["day"]})
    assert len(found) == 2 and found[0].startswith("2022-09-10 Troy at Rice (game 1): ")
    assert (
        checks("mens_basketball", {"away": None, "status": "cancelled", "home_score": None, "away_score": None}) == []
    )


def test_a_forfeit_never_played_takes_no_day(checks):
    """Taylorsville's 2020 forfeit win over Heidelberg is dated the day it played West Jones."""
    assert checks("football", {}, {"away": "Alabama", "forfeit": True, "played": False}) == []


def test_line_score():
    """Overtimes from the periods, told from quarters by the score being tied; and each way a line score is wrong."""
    line = game_checks.line_score
    assert line([7, 7, 7, 7], [0, 0, 0, 3], (28, 3), (4,)) == (0, None)
    assert line([7, 0, 0, 0, 0, 7], [0, 0, 7, 0, 0, 0], (14, 7), (4,)) == (2, None)
    # State's 2018 NIT win over Louisville, in quarters, and a double overtime of two halves.
    assert line([20, 19, 20, 20], [12, 16, 13, 15], (79, 56), (2, 4)) == (0, None)
    assert line([30, 30, 10, 12], [40, 20, 10, 9], (82, 79), (2, 4)) == (2, None)
    assert line([10, 5, 8, 7, 5], [9, 10, 7, 4, 2], (35, 32), (2, 4)) == (1, None)
    assert line([7, 7], [7], (14, 7), (4,))[1] == "its line score has 2 periods for one team and 1 for the other"
    assert line([7, 0, 0, 0], [0] * 4, (14, 0), (4,))[1] == "its line score adds up to 7-0, not 14-0"
    assert line([7, 17, 7], [0] * 3, (31, 0), (4,)) == (0, "its line score has only 3 of 4 periods")
    wrong = "its line score has 5 periods, but the score wasn't tied after regulation"
    assert line([7, 0, 0, 0, 3], [0] * 5, (10, 0), (4,)) == (None, wrong)


def test_venue_problems(project):
    """An unknown or shared name, a wrong city, and a game outside a venue's years are listed; a team's home ground isn't."""
    (project / "configs" / "venues.yaml").write_text(
        "venues:\n"
        "  New Park: { city: Beaumont, state: TX, opened: 1964, closed: 2010,"
        " former_names: [{ name: Cardinal Stadium, last: 1999-12-31 }, { name: Old Park, first: 2000-01-01 }] }\n"
        "  Other Park: { city: Louisville, state: KY, former_names: [{ name: Cardinal Stadium, last: 2000-01-01 }] }\n"
        "  Plain Park: { city: Troy }\n"
    )
    (project / "configs" / "teams.yaml").write_text("teams:\n  Raleigh: { mshs: true }\n")

    def found(name: str | None, day: str, **details) -> list:
        """The problems with one game at `name` on `day`."""
        return game_checks.venue_problems(project, [{"venue": name, "date": date.fromisoformat(day)}], {name: details})

    assert found("Old Park", "2001-09-01", city="Beaumont", state="TX") == found(None, "2001-09-01") == []
    assert found("Raleigh", "2001-09-01") == found("Plain Park", "1900-01-01", city="Troy") == []
    assert "not in configs/venues.yaml" in found("Mystery Bowl", "2001-09-01")[0]
    assert "two places have had the name" in found("Cardinal Stadium", "1974-10-12")[0]
    assert found("New Park", "1974-10-12", city="Louisville", state="TX") == [
        "Venue 'New Park': its city is 'Louisville', but configs/venues.yaml has 'Beaumont'."
    ]
    assert found("New Park", "1938-10-14") == ["Venue 'New Park': a game on 1938-10-14, but it opened in 1964."]
    assert found("New Park", "2011-10-14") == ["Venue 'New Park': a game on 2011-10-14, but it closed in 2010."]
