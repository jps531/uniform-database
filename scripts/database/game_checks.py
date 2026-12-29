"""
The checks every game must pass before it gets in, or changes, whatever brings it: `problems(root, sport, games, venues)`.

An importer calls it last, with every game it would write, and stops on what
it returns; a pull from an API, a moderation screen and a submitted
correction must do the same (docs/schema.md, "Safeguards for new games").
Nothing here changes a game. Each problem names the game and what looks
wrong, for a person to settle: the source is wrong, and a config entry
corrects it, or the game really was that odd, and its entry in the config's
`games` says so with `checked`, a list of the CHECKS a person has confirmed:

    - { team: Southern Miss, date: 2024-08-31, opponent: Kentucky, checked: [score] }

A `checked` that excuses nothing is itself a problem, so one left behind
after a source is corrected shows up.

WHAT IS CHECKED.
  venue      The stadium is in configs/venues.yaml, in the right city, open
             that year (never excused: the registry is what's corrected).
  home       A home game is at a stadium the home team has played home games
             at (`home` in the registry), and a visitor isn't at its own.
  day        A team plays once a day; in baseball, softball and
             volleyball, twice (a third, finished from the day before, is
             one a person confirms).
  score      A final game has both scores, a game cancelled has none; each
             is one the sport can give (in volleyball, sets: the winner has
             three); no tie where the sport had none; and a line score, where
             the source has one, is whole and adds up.
  overtimes  Only in a sport with overtime, once it had it, and with a
             margin the overtimes allow. In college soccer, a tie went two
             and a golden goal won by one, until 2022; since then only a
             tournament match has any, always two. A tournament tie, and
             nothing else, has a shootout, which someone won.
  innings    A shortened game ended by its level's run rule; a home team can win an
             extra-inning game by four at most; seven scheduled innings are
             a doubleheader's.
"""

import sys
from collections import defaultdict
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))

import common  # noqa: E402

CHECKS = ("home", "day", "score", "overtimes", "innings")

# The lowest and highest score a team is likely to have; past either is a misprint until someone confirms it.
SCORES = {
    "football": (0, 100),
    "mens_basketball": (15, 150),
    "womens_basketball": (15, 150),
    "baseball": (0, 35),
    "softball": (0, 35),
    "soccer": (0, 12),
    "volleyball": (0, 3),
}
# Regulation innings, and the run rules: {margin: how many innings before the last scheduled it can end a game}.
INNINGS = {"baseball": (9, {10: 2}), "softball": (7, {8: 2})}
# A Mississippi high school's: seven innings, ended by 10 runs after five or 15 after three.
HIGH_SCHOOL_INNINGS = {"baseball": (7, {10: 2, 15: 4})}
# The first college football games with overtime were the 1995 season's bowls; every season since has had no ties.
COLLEGE_OVERTIME = date(1995, 12, 1)
# From these seasons, college football's overtimes from this one on are two-point tries alone, so won by two.
TWO_POINT_OVERTIMES = ((2021, 3), (2019, 5))
FOOTBALL_MARGIN = 8  # the most one overtime possession can win by: a touchdown and two points
BASKETBALL_MARGIN = 15
SOCCER_OVERTIMES = 2
SETS = 3  # the sets that win a volleyball match, whose score is sets
TWICE_A_DAY = ("baseball", "softball", "volleyball")  # sports a team can play two games a day in
SOCCER_RULES = 2022  # from this season, no overtime but in a tournament, and none ended by a golden goal
WALK_OFF = 4  # the most a home team can win by in extra innings: a grand slam from a tie


def named(g: dict) -> str:
    """The game as a problem names it: `2024-08-31 Southern Miss at Kentucky`, with a doubleheader's game."""
    which = f" (game {g['game_of_day']})" if g.get("game_of_day") else ""
    return f"{g['date']} {g['away']} at {g['home']}{which}"


def line_score(ours: list, theirs: list, final: tuple, regulation: tuple) -> tuple:
    """(overtimes, what is wrong or None) of a line score: each side's points a period, ours first, as `final` is.

    `regulation` lists how many periods a game may have had, the likeliest
    first: (4,) for football, (2, 4) for men's basketball, whose 2018 NIT
    was played in quarters. A period past regulation is overtime only if the
    score was tied going into it, which tells four quarters from two halves
    and two overtimes.
    """
    periods = len(ours)
    if periods != len(theirs):
        return None, f"its line score has {periods} periods for one team and {len(theirs)} for the other"
    if (sum(ours), sum(theirs)) != tuple(final):
        return None, f"its line score adds up to {sum(ours)}-{sum(theirs)}, not {final[0]}-{final[1]}"
    for played in regulation:
        if periods >= played and all(sum(ours[:n]) == sum(theirs[:n]) for n in range(played, periods)):
            return periods - played, None
    if periods < min(regulation):
        return 0, f"its line score has only {periods} of {min(regulation)} periods"
    return None, f"its line score has {periods} periods, but the score wasn't tied after regulation"


def score_faults(sport: str, g: dict, college: bool) -> list:
    """What is wrong with a game's scores: one missing or out of range, a tie, or a line score that doesn't add up."""
    scores = (g["home_score"], g["away_score"])
    if g.get("status") == "cancelled":
        return [] if scores == (None, None) else ["it was cancelled, but has a score"]
    if None in scores:
        return ["it has no score"]
    out = [g["line_fault"]] if g.get("line_fault") else []
    low, high = SCORES[sport]
    if g.get("status") == "suspended":  # stopped partway: a low score, or a tie, is where it stood
        return out + [f"a score of {s} is out of range" for s in scores if not 0 <= s <= high]
    out += [f"a score of {s} is out of range ({low} to {high})" for s in scores if not low <= s <= high]
    if sport == "football" and 1 in scores:
        out.append("a team can't score 1")
    if sport == "volleyball" and SETS not in scores:
        out.append(f"neither team won {SETS} sets")
    if sport == "volleyball" and scores == (SETS, SETS):
        out.append(f"both teams won {SETS} sets")
    if (
        scores[0] == scores[1]
        and sport not in ("soccer", "volleyball")  # volleyball's is said above
        and not (sport == "football" and (not college or g["date"] < COLLEGE_OVERTIME))
    ):
        out.append("a tie, and the sport had none then")
    return out


def overtime_faults(sport: str, g: dict, college: bool) -> list:
    """What is wrong with a game's overtimes: none in that sport, or that year, or a margin they don't allow."""
    n, margin = g.get("overtimes"), abs(g["home_score"] - g["away_score"])
    if sport == "soccer":
        return soccer_faults(g, n or 0, margin)
    if g.get("home_shootout") is not None:
        return [f"it has a shootout, which {sport} doesn't"]
    if not n:
        return []
    if sport in INNINGS:
        return [f"it has overtimes, which {sport} doesn't; extra innings are `innings`"]
    if sport == "volleyball":
        return ["it has overtimes, which volleyball doesn't"]
    if sport != "football":
        return [f"won by {margin} in overtime"] if margin > BASKETBALL_MARGIN else []
    if college and g["date"] < COLLEGE_OVERTIME:
        return ["college football had no overtime then"]
    season = g["date"].year - (g["date"].month < 3)
    tries = next((first for since, first in TWO_POINT_OVERTIMES if season >= since), None)
    if college and tries and n >= tries and margin != 2:
        return [f"won by {margin} in {n} overtimes, but from overtime {tries} on it can only be by two"]
    if margin > FOOTBALL_MARGIN:
        return [f"won by {margin} in overtime, more than one possession can give"]
    return []


def soccer_faults(g: dict, n: int, margin: int) -> list:
    """What is wrong with a college soccer match's `n` overtimes and shootout, won by `margin`."""
    kicks, out = (g.get("home_shootout"), g.get("away_shootout")), []
    golden = g["date"].year - (g["date"].month < 7) < SOCCER_RULES
    if n > SOCCER_OVERTIMES:
        out.append(f"{n} overtimes, more than the two there are")
    if golden and n and margin > 1:
        out.append(f"won by {margin} in overtime, which one goal ended")
    if not margin and n < SOCCER_OVERTIMES and (golden or g["event"]):
        out.append(f"a tie after {n} overtime(s), where two are played")
    if not golden and n and not g["event"]:
        out.append(f"overtime in a regular season match, which had none from {SOCCER_RULES}")
    if not golden and n == 1:
        out.append(f"one overtime, but both are played out from {SOCCER_RULES}")
    if kicks == (None, None):
        return out + (["a tournament tie, with no shootout"] if not margin and g["event"] else [])
    if margin or not g["event"]:
        out.append("a shootout, but it isn't a tournament match that was tied")
    if None in kicks or kicks[0] == kicks[1]:
        out.append(f"a shootout of {kicks[0]}-{kicks[1]}, which no one won")
    return out


def innings_faults(sport: str, g: dict, college: bool = True) -> list:
    """What is wrong with a game's innings: shortened with no run rule, too wide an extra-inning win, or misrecorded."""
    innings, scheduled = g.get("innings"), g.get("scheduled_innings")
    if sport not in INNINGS:
        return ["it has innings, which the sport doesn't"] if innings or scheduled else []
    regular, run_rules = INNINGS[sport] if college else HIGH_SCHOOL_INNINGS.get(sport, INNINGS[sport])
    out = []
    if scheduled and not innings:
        out.append(f"scheduled for {scheduled} innings, with no innings played")
    if scheduled and scheduled < regular and not g.get("game_of_day"):
        out.append(f"scheduled for {scheduled} innings, but it isn't a doubleheader game")
    if regular in (innings, scheduled) and not (scheduled and scheduled != regular):
        out.append(f"{regular} innings are the regulation length, and are left out")
    if not innings:
        return out
    full, margin = scheduled or regular, g["home_score"] - g["away_score"]
    if innings < full and not any(abs(margin) >= runs and innings >= full - early for runs, early in run_rules.items()):
        out.append(f"ended after {innings} of {full} innings, won by {abs(margin)}: not by the run rule")
    if innings > full and g["neutral"] is False and margin > WALK_OFF:
        out.append(f"the home team won by {margin} in extra innings, where it can't by more than {WALK_OFF}")
    return out


def home_faults(g: dict, registry: dict, current: dict, teams: dict) -> list:
    """What is wrong with where a game was played: a home game at another team's stadium, or a visitor at its own.

    A venue that is a team's name is that team's home ground. A postseason
    host can be the visitor, so a game at an event may have one.
    """
    if not g["venue"]:
        return []
    known = registry.get(current.get(g["venue"]))
    if known is None and g["venue"] not in teams:
        return []  # venue_problems has it
    homes = [g["venue"]] if known is None else known["home"]
    if g["home"] in homes:
        return []
    if g["away"] in homes and not g["event"]:
        return [f"{g['away']} is the visitor at its own stadium, {g['venue']}"]
    if g["neutral"] is False:
        return [f"a home game at {g['venue']}, which isn't one of {g['home']}'s stadiums in configs/venues.yaml"]
    return []


def day_faults(sport: str, games: list) -> dict:
    """{a game's place in `games`: what is wrong}, for each game past what a team can play in a day; a forfeit never played takes no day."""
    most, days, out = 2 if sport in TWICE_A_DAY else 1, defaultdict(list), {}
    for i, g in enumerate(games):
        for team in (g["home"], g["away"]):
            if team is not None and g["played"]:
                days[(g["date"], team)].append(i)
    for (_, team), same in days.items():
        if len(same) > most:
            for i in same:
                out.setdefault(i, []).append(f"{team} has {len(same)} games that day")
    return out


def problems(root: Path, sport: str, games, venues: dict) -> list:
    """Every problem with `games`, as an importer builds them (hs_games.as_game), in `sport`; an empty list if none.

    `venues` is the source's details of each venue, as venue_problems takes
    them. A sport without its limits in SCORES is a problem: add them, and
    any rule of its own, before its first game gets in.
    """
    games = list(games)
    out = venue_problems(root, games, venues)
    if sport not in SCORES:
        return [*out, f"{sport} has no limits in game_checks.py: add them before its games are loaded."]
    registry, teams = common.load_venues(root), common.load_teams(root)
    current, crowded = common.venue_index(registry), day_faults(sport, games)
    for i, g in enumerate(games):
        college = not any(teams.get(t, {}).get("mshs") for t in (g["home"], g["away"]))
        found = {"home": home_faults(g, registry, current, teams), "day": crowded.get(i, [])}
        if g["played"]:
            found["score"] = score_faults(sport, g, college)
            if g.get("status", "final") == "final" and None not in (g["home_score"], g["away_score"]):
                found["overtimes"] = overtime_faults(sport, g, college)
                found["innings"] = innings_faults(sport, g, college)
        checked = g.get("checked") or []
        for check, faults in found.items():
            if check not in checked:
                out += [f"{named(g)}: {fault} ({check})." for fault in faults]
        out += [f"{named(g)}: `checked: {c}` excuses nothing; remove it." for c in checked if not found.get(c)]
    return out


def venue_problems(root: Path, games, venues: dict) -> list:
    """What is wrong with the games' venues, checked against configs/venues.yaml.

    A venue the registry doesn't have, by any of its names (a team's own
    name, for its home ground, is accepted); one whose city or state, as
    `venues` (the import's details) gives them, isn't the registry's; and a
    game from before the venue opened or after it closed. Each is a source
    naming the wrong place, or a new one to add to the registry.
    """
    registry, teams, out, played = common.load_venues(root), common.load_teams(root), [], {}
    current = common.venue_index(registry)
    for g in games:
        if g["venue"]:
            played.setdefault(g["venue"], []).append(g["date"])
    for name, days in sorted(played.items()):
        known = registry.get(current.get(name))
        if known is None:
            if name not in teams:
                out.append(
                    f"Venue {name!r} ({min(days)}) is not in configs/venues.yaml, or two places have had the name."
                )
            continue
        details = venues.get(name) or {}
        for key in ("city", "state"):
            if details.get(key) and details[key] != known[key]:
                out.append(
                    f"Venue {name!r}: its {key} is {details[key]!r}, but configs/venues.yaml has {known[key]!r}."
                )
        early = [d for d in days if known["opened"] and d.year < known["opened"]]
        late = [d for d in days if known["closed"] and d.year > known["closed"]]
        out += [f"Venue {name!r}: a game on {d}, but it opened in {known['opened']}." for d in sorted(early)]
        out += [f"Venue {name!r}: a game on {d}, but it closed in {known['closed']}." for d in sorted(late)]
    return out
