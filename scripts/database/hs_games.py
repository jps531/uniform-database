#!/usr/bin/env python3
"""
Import Raleigh's and Taylorsville's football games: AHSFHS's and mshsfootball.com's schedules, checked against the legacy database.

    uv run scripts/database/hs_games.py fetch --dump DIR            # schedules into cache/
    uv run scripts/database/hs_games.py check --dump DIR            # match, settle, report; writes nothing
    uv run scripts/database/hs_games.py load --dump DIR             # dry run against the database
    uv run scripts/database/hs_games.py load --dump DIR --apply     # write

WHAT. configs/imports/hs_football.yaml names the programs and the last
season AHSFHS is the source for (`through`). Every season the legacy
database has, up to then, is imported with its full schedule from AHSFHS
(so `schedule_complete` is true and the record is derived), its head coach
from the legacy database, and every game once: Raleigh against
Taylorsville is one game, from both pages. The seasons after `through`, up
to `engine_through`, come the same way from the playoff engine
(mshsfootball.com, engine.py), whether or not the legacy database has them;
raise `engine_through` to bring in the next season. A coach the legacy
database doesn't have is in the program's `coaches`, by season. A game with
no final result yet is left out, with a note.

MATCHING. Each legacy game is matched to its source's game of the same season
and opponent: the same date, else the nearest within MATCH_DAYS days, else
one with the same score. A difference in date, score or side, or a legacy
game the source doesn't have, must be settled by a decision in the config;
an unsettled difference, an unused decision or an opponent missing from
configs/teams.yaml stops the import and is listed. Season records the
legacy database stored are compared with the games, for information.

LOAD. One transaction: the sport, every team in configs/teams.yaml with its
aliases, the programs, coaches, seasons, venues, games and appearances, and
a `legacy_rows` row for every legacy game. A game already in the database
(same sport, date and teams) is updated, not duplicated, so the load can run
again; its two appearances are updated in place, keeping what hs_uniforms.py
recorded they wore. A game whose home and away teams have swapped since it
was written (a side corrected in the config) has its two appearances' sides
swapped in place, with the one-home-one-away check deferred to the end of
the transaction (migration 0000). Without --apply the transaction is rolled back after the counts are
printed. The database is DATABASE_URL, or --database-url.

The dump folder (`--dump`) is the legacy database's mysqldump files, which
stay on the Mac; AHSFHS pages are cached in cache/ahsfhs/ and the engine's
seasons in cache/engine/, both gitignored.
"""

import argparse
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "publish"))

import ahsfhs  # noqa: E402
import common  # noqa: E402
import engine  # noqa: E402
import game_checks  # noqa: E402
import legacy_dump  # noqa: E402
import pg  # noqa: E402
from pg import Problems, connect, database_url, one  # noqa: E402
from publish import slug  # noqa: E402

CONFIG = Path("configs/imports/hs_football.yaml")
MATCH_DAYS = 7
LEGACY_SIDE = {"home": "home", "road": "away", "neutral": "neutral"}
ROUNDS = {
    "1st Round Playoffs": "First Round",
    "2nd Round Playoffs": "Second Round",
    "3rd Round Playoffs": "Third Round",
    "Semi-finals Playoffs": "Semifinals",
    "Championship Game": "Championship Game",
}
PLAYOFF_LOCATIONS = ("playoffsSouthState", "playoffsNorthState")
VENUE_KEYS = {"city", "state", "latitude", "longitude", "home_team", "engine_location"}
FIELDS = ("score", "date", "side", "missing")
ENGINE_ROUNDS = ("First Round", "Second Round", "Quarterfinals", "Semifinals", "Championship Game")
SOURCES = {"ahsfhs": "AHSFHS", "engine": "mshsfootball.com"}
EVENT = "MHSAA Playoffs"
RECORD = ("wins", "losses", "ties", "conference_wins", "conference_losses", "conference_ties")


# ------------------------------------------------------------------ names


def name_index(teams: dict, college: bool = False) -> dict:
    """{name or alias: teams.yaml name}; a team's own name wins over another's alias.

    With `college`, for college schedules, a Mississippi high school's name
    loses to a college team's alias of it: "Louisville" is the Louisville
    Cardinals, not the high school.
    """
    index = {}
    for name, entry in teams.items():
        for alias in [*entry["aliases"], *(f["name"] for f in entry.get("former_names", []))]:
            index.setdefault(alias, name)
    for name, entry in teams.items():
        if not (college and entry.get("mshs") and name in index and not teams[index[name]].get("mshs")):
            index[name] = name
    return index


def resolve(index: dict, *names) -> str | None:
    """The teams.yaml name for the first of `names` that is a name or alias, else None."""
    for name in names:
        if name in index:
            return index[name]
    return None


# ------------------------------------------------------------------ config


def load_config(root: Path) -> dict:
    """The import config, with decision and game dates as `date` objects and keys checked."""
    cfg = common.load_yaml(root / CONFIG)
    for d in cfg.get("decisions") or []:
        if d.get("field") not in FIELDS or d.get("keep") not in ("legacy", *SOURCES):
            raise Problems(
                [f"Decision {d}: `field` must be one of {', '.join(FIELDS)}, `keep` legacy, ahsfhs or engine."]
            )
        source = "engine" if d["date"].year > cfg["through"] else "ahsfhs"
        if d["keep"] not in ("legacy", source):
            raise Problems([f"Decision {d}: that season's source is {source}, so `keep` is legacy or {source}."])
    cfg.setdefault("decisions", [])
    cfg.setdefault("games", [])
    cfg["venues"] = cfg.get("venues") or {}
    for name, details in cfg["venues"].items():
        if not set(details or {}) <= VENUE_KEYS:
            raise Problems([f"Venue {name}: keys must be among {', '.join(sorted(VENUE_KEYS))}."])
    return cfg


def pages(cfg: dict, dump: Path) -> list:
    """Every (team, season) the import needs an AHSFHS page for: each program's legacy seasons through `through`."""
    out = []
    for program in cfg["programs"]:
        legacy = legacy_dump.read_schema(dump, program["schema"])
        out += [(program["team"], s["yr"]) for s in legacy["season"] if s["yr"] <= cfg["through"]]
    return sorted(out)


def engine_seasons(cfg: dict) -> list:
    """Every (team, season) that comes from the playoff engine: each program's after `through`, up to `engine_through`."""
    years = range(cfg["through"] + 1, cfg.get("engine_through", cfg["through"]) + 1)
    return [(program["team"], year) for program in cfg["programs"] for year in years]


# ------------------------------------------------------------------ matching


def pair(legacy: list, web: list) -> tuple:
    """Match legacy games to the source's games of the same opponent: same date, else nearest within MATCH_DAYS, else same score.

    Returns ([(legacy game, web game), …], [unmatched legacy games]).
    """
    taken, pairs, unmatched = set(), [], []
    for g in sorted(legacy, key=lambda g: g["date"]):
        free = [i for i, w in enumerate(web) if i not in taken and w["opponent"] == g["opponent"]]
        near = [i for i in free if abs((web[i]["date"] - g["date"]).days) <= MATCH_DAYS]
        same = [i for i in free if (web[i]["points_for"], web[i]["points_against"]) == g["score"]]
        pick = near or same
        if not pick:
            unmatched.append(g)
            continue
        i = min(pick, key=lambda i: abs((web[i]["date"] - g["date"]).days))
        taken.add(i)
        pairs.append((g, web[i]))
    return pairs, unmatched


def differences(g: dict, w: dict) -> dict:
    """{field: (legacy value, source's value)} for each of date, score and side where the two disagree."""
    out = {}
    if g["date"] != w["date"]:
        out["date"] = (g["date"], w["date"])
    if g["score"] != (w["points_for"], w["points_against"]):
        out["score"] = (g["score"], (w["points_for"], w["points_against"]))
    if g["side"] and g["side"] != w["side"]:
        out["side"] = (g["side"], w["side"])
    return out


class Decisions:
    """The config's decisions, looked up by game and field, remembering which were used."""

    def __init__(self, entries: list, index: dict):
        """Index the decisions by (date, the two teams' teams.yaml names, field)."""
        self.entries = {}
        for d in entries:
            teams = (resolve(index, d["team"]) or d["team"], resolve(index, d["opponent"]) or d["opponent"])
            key = (d["date"], frozenset(teams), d["field"])
            self.entries[key] = d
        self.used = set()

    def keep(self, team: str, when: date, opponent: str, field: str) -> str | None:
        """`legacy`, `ahsfhs` or `engine` for this difference, or None when no decision covers it."""
        key = (when, frozenset((team, opponent)), field)
        if key not in self.entries:
            return None
        self.used.add(key)
        return self.entries[key]["keep"]

    def unused(self) -> list:
        """The decisions that matched no difference, described for the problem list."""
        return [
            f"Decision for {d['team']} {d['date']} vs. {d['opponent']} ({d['field']}) matched no difference."
            for k, d in self.entries.items()
            if k not in self.used
        ]


# ------------------------------------------------------------------ building


def legacy_games(rows: list, year: int, index: dict, problems: list, schema: str) -> list:
    """One season's legacy games, with the opponent resolved to its teams.yaml name."""
    out = []
    for r in rows:
        if r["yr"] != year:
            continue
        opponent = resolve(index, r["opponentName"])
        if opponent is None:
            problems.append(
                f"{schema} game {r['gameID']}: opponent {r['opponentName']!r} is not in configs/teams.yaml."
            )
            continue
        location = r["location"] or ""
        out.append(
            {
                "id": r["gameID"],
                "schema": schema,
                "name": r["opponentName"],
                "date": date.fromisoformat(r["gameday"]),
                "opponent": opponent,
                "score": (r["points_for"], r["points_against"]),
                "side": LEGACY_SIDE.get(location),
                "playoffs": location in PLAYOFF_LOCATIONS,
            }
        )
    return out


def web_games(text: str, year: int, index: dict, problems: list, team: str) -> list:
    """One season's AHSFHS games, with the opponent resolved to its teams.yaml name."""
    out = []
    for w in ahsfhs.parse(text, year):
        opponent = resolve(index, w["opponent"], w["shown"])
        if opponent is None:
            problems.append(f"AHSFHS {team} {year}: opponent {w['opponent']!r} is not in configs/teams.yaml.")
            continue
        if w["round"] is not None and w["round"] not in ROUNDS:
            problems.append(f"AHSFHS {team} {year}: unknown round {w['round']!r}.")
            continue
        out.append({**w, "opponent": opponent, "round": ROUNDS.get(w["round"]), "source": "ahsfhs"})
    return out


def engine_games(text: str, year: int, index: dict, problems: list, team: str, notes: list) -> list:
    """One season's games from the playoff engine, with the opponent resolved; one with no final result is a note."""
    out = []
    played, unplayed = engine.parse(text, team)
    notes += [
        f"{team} {w['date']} vs. {w['opponent']}: no final result on mshsfootball.com ({w['status']}); left out."
        for w in unplayed
    ]
    for w in played:
        opponent = resolve(index, w["opponent"])
        if opponent is None:
            problems.append(f"mshsfootball.com {team} {year}: opponent {w['opponent']!r} is not in configs/teams.yaml.")
            continue
        if w["round"] is not None and w["round"] not in ENGINE_ROUNDS:
            problems.append(f"mshsfootball.com {team} {year}: unknown round {w['round']!r}.")
            continue
        out.append({**w, "opponent": opponent, "source": "engine"})
    return out


def team_view(team: str, w: dict, g: dict | None, decisions: Decisions, problems: list) -> dict:
    """One game as `team` played it: the source's, with each legacy difference settled by its decision."""
    view = {
        "team": team,
        "opponent": w["opponent"],
        "date": w["date"],
        "side": w["side"],
        "neutral": w["side"] == "neutral",
        "score": (w["points_for"], w["points_against"]),
        "forfeit": w["forfeit"],
        "overtimes": w["overtimes"],
        "conference_game": w["district"],
        "playoffs": w["playoffs"],
        "event": EVENT if w["playoffs"] else None,
        "round": w["round"],
        "site": w["site"],
        "sub_event": None,
        "venue": w["site"] if w["source"] == "engine" else None,
        "legacy": [],
        "source": w["source"],
        "engine_game_id": w.get("engine_game_id"),
    }
    if g is None:
        return view
    view["legacy"] = [(g["schema"], g["id"], g["name"])]
    for field, (old, new) in differences(g, w).items():
        keep = decisions.keep(team, g["date"], g["opponent"], field)
        if keep is None:
            problems.append(
                f"{team} {g['date']} vs. {g['opponent']}: {field} is {old} in the legacy database, {new} on {SOURCES[w['source']]}."
            )
        elif keep == "legacy" and field == "date":
            view["date"] = old
        elif keep == "legacy" and field == "score":
            view["score"] = old
        elif keep == "legacy" and old == "neutral":
            view["neutral"] = True
        elif keep == "legacy":
            view["side"] = old
    return view


def legacy_only(team: str, g: dict, decisions: Decisions, problems: list, dropped: list, source: str) -> dict | None:
    """A legacy game its `source` doesn't have: kept only by a `missing` decision of `legacy`; one of the source drops it."""
    keep = decisions.keep(team, g["date"], g["opponent"], "missing")
    if keep is None:
        problems.append(f"{team} {g['date']} vs. {g['opponent']}: in the legacy database, not on {SOURCES[source]}.")
        return None
    if keep == source:
        dropped.append((g["schema"], g["id"], g["name"]))
        return None
    side = g["side"] or "neutral"
    return {
        "team": team,
        "opponent": g["opponent"],
        "date": g["date"],
        "side": side,
        "neutral": side == "neutral",
        "score": g["score"],
        "forfeit": False,
        "overtimes": None,
        "conference_game": None,
        "playoffs": g["playoffs"],
        "event": EVENT if g["playoffs"] else None,
        "round": None,
        "site": None,
        "sub_event": None,
        "venue": None,
        "legacy": [(g["schema"], g["id"], g["name"])],
        "source": "legacy",
    }


def name_rounds(views: list, team: str, year: int, four: bool, problems: list) -> None:
    """Call the round before the Semifinals the Quarterfinals, as the playoff engine does, in one season's views.

    AHSFHS numbers it: the third round of a bracket of five, the second of a
    bracket of `four`. A season in the Semifinals or the Championship Game
    with no Quarterfinals, or with a third round in a bracket of four, has
    its bracket's size wrong in the config.
    """
    numbered = "Second Round" if four else "Third Round"
    if four and any(v["round"] == "Third Round" for v in views):
        problems.append(f"{team} {year}: a third round, but `four_rounds` lists the season.")
    for v in views:
        if v["round"] == numbered:
            v["round"] = "Quarterfinals"
    rounds = {v["round"] for v in views}
    if rounds & {"Semifinals", "Championship Game"} and "Quarterfinals" not in rounds:
        problems.append(f"{team} {year}: in the last rounds with no Quarterfinals; is it one of `four_rounds`?")


def mirrored(view: dict) -> tuple:
    """A team view's facts as the other team would state them, to compare the two pages of one game."""
    opposite = {"home": "away", "away": "home", "neutral": "neutral"}
    return (view["date"], opposite[view["side"]], view["neutral"], view["score"][::-1], view["forfeit"])


def as_game(view: dict) -> dict:
    """A team view as a game: the home team and the away team, each with a score.

    A neutral-site game keeps a designated home team: the side AHSFHS or the
    legacy database gives, else the opponent.
    """
    side = view["side"]
    if side == "neutral":
        side = "away"
    home, away = (view["team"], view["opponent"]) if side == "home" else (view["opponent"], view["team"])
    us, them = view["score"]
    scores = {view["team"]: us, view["opponent"]: them}
    kicks = dict(zip((view["team"], view["opponent"]), view.get("shootout") or (None, None), strict=True))
    return {
        **{k: v for k, v in view.items() if k not in ("team", "opponent", "side", "score", "shootout")},
        "home": home,
        "away": away,
        "home_score": scores[home],
        "away_score": scores[away],
        "home_shootout": kicks[home],
        "away_shootout": kicks[away],
        "played": True,
        "ruling": None,
        "official": {},
    }


def source_games(
    root: Path, team: str, year: int, source: str, index: dict, problems: list, notes: list
) -> list | None:
    """One season's games from the cached page of its source; None, with a problem, where none is cached."""
    path = ahsfhs.page_path(root / ahsfhs.CACHE, team, year)
    if source == "engine":
        path = engine.season_path(root / engine.CACHE, team, year)
    if not path.is_file():
        problems.append(f"No {SOURCES[source]} page for {team} {year}: run `hs_games.py fetch` first.")
        return None
    if source == "engine":
        return engine_games(path.read_text(), year, index, problems, team, notes)
    return web_games(ahsfhs.read_page(path), year, index, problems, team)


def build(root: Path, dump: Path) -> dict:
    """Everything the load writes: {"seasons": […], "games": […], "notes": […]}; raises Problems if anything is unsettled."""
    cfg = load_config(root)
    teams = common.load_teams(root)
    index = name_index(teams)
    decisions = Decisions(cfg["decisions"], index)
    problems, notes, seasons, views, dropped, places = [], [], [], {}, [], {}
    for program in cfg["programs"]:
        team, schema = program["team"], program["schema"]
        legacy = legacy_dump.read_schema(dump, schema)
        stored_seasons = {s["yr"]: s for s in legacy["season"]}
        years = [y for y in stored_seasons if y <= cfg["through"]] + [y for t, y in engine_seasons(cfg) if t == team]
        for year in years:
            source = "engine" if year > cfg["through"] else "ahsfhs"
            web = source_games(root, team, year, source, index, problems, notes)
            if web is None:
                continue
            s = stored_seasons.get(year, {})
            for w in web:
                if w["site"] and source == "engine":
                    places[w["site"]] = w["place"]
            old = legacy_games(legacy["game"], year, index, problems, schema)
            pairs, unmatched = pair(old, web)
            matched = {id(w): g for g, w in pairs}
            season_views = [team_view(team, w, matched.get(id(w)), decisions, problems) for w in web]
            season_views += [v for g in unmatched if (v := legacy_only(team, g, decisions, problems, dropped, source))]
            if source == "ahsfhs":
                name_rounds(season_views, team, year, year in (program.get("four_rounds") or []), problems)
            for v in season_views:
                v["season"] = (team, year)
                views.setdefault((v["date"], frozenset((team, v["opponent"]))), []).append(v)
            coach = (program.get("coaches") or {}).get(year) or s.get("head_coach")
            if coach is None:
                notes.append(f"{team} {year}: no head coach known.")
            seasons.append({"team": team, "year": year, "coach": coach})
            stored = (s.get("wins"), s.get("losses"))
            derived = tuple(sum(1 for v in season_views if won(v) is w) for w in (True, False))
            if None not in stored and stored != derived:
                notes.append(
                    f"{team} {year}: the legacy database stored {stored[0]}-{stored[1]}; the games give {derived[0]}-{derived[1]}."
                )
    games = merge(views, problems)
    apply_extras(games, cfg["games"], cfg["venues"], index, problems)
    venues = dict(places)
    for name, details in cfg["venues"].items():
        details = dict(details or {})
        if "home_team" in details:
            details["home_team"] = resolve(index, details["home_team"])
            if details["home_team"] is None:
                problems.append(f"Venue {name}: home team is not in configs/teams.yaml.")
        venues[name] = details
    problems += decisions.unused()
    problems += game_checks.problems(root, cfg["sport"], games.values(), venues)
    if problems:
        raise Problems(problems)
    ordered = sorted(games.values(), key=lambda g: (g["date"], g["home"]))
    notes += [
        f"{g['date']} {g['away']} at {g['home']}: AHSFHS gives the site as {g['site']}; no venue is loaded."
        for g in ordered
        if g["site"] and not g["venue"]
    ]
    return {
        "seasons": seasons,
        "games": ordered,
        "venues": venues,
        "dropped": sorted(dropped),
        "notes": notes,
        "source": "AHSFHS or mshsfootball.com",
    }


def coach_list(value) -> list:
    """A season's coaches, in order, as [{name, note, from}]: a name alone, or a list of names or {name, note, from} entries.

    `from` is the date of the first game a later coach coached; the first
    coach has none. None (no coach known) is an empty list.
    """
    if value is None:
        return []
    out = []
    for c in value if isinstance(value, list) else [value]:
        c = c if isinstance(c, dict) else {"name": c}
        out.append({"name": c["name"], "note": c.get("note"), "from": str(c["from"]) if c.get("from") else None})
    return out


def coach_for(staff: list | None, day) -> int | None:
    """The ordinal of the coach in charge on `day`: the last whose `from` is on or before it; None for a season's only coach."""
    if not staff:
        return None
    return max(i for i, c in enumerate(staff, 1) if c["from"] is None or c["from"] <= str(day))


def won(view: dict) -> bool | None:
    """True for a win, False for a loss, None for a tie."""
    us, them = view["score"]
    return None if us == them else us > them


def merge(views: dict, problems: list) -> dict:
    """One game per date and pair of teams; the two pages of a game between tracked teams must agree.

    That includes its overtimes and innings, where both give them; one that
    only one page gives is taken.
    """
    games = {}
    for key, group in views.items():
        first = group[0]
        for other in group[1:]:
            if mirrored(other) != (first["date"], first["side"], first["neutral"], first["score"], first["forfeit"]):
                problems.append(f"{first['team']} and {other['team']} disagree about their game of {first['date']}.")
            for field in ("overtimes", "innings"):
                mine, theirs = first.get(field), other.get(field)
                if None not in (mine, theirs) and mine != theirs:
                    problems.append(
                        f"{first['team']} and {other['team']} disagree about their game of {first['date']}: "
                        f"{mine} and {theirs} {field}."
                    )
                elif mine is None:
                    first[field] = theirs
        game = as_game(first)
        game["legacy"] = sorted({row for v in group for row in v["legacy"]})
        game["seasons"] = sorted({v["season"] for v in group})
        games[key] = game
    return games


RESULTS = ("win", "loss", "tie", "vacated")


def apply_extras(games: dict, extras: list, venues: dict, index: dict, problems: list) -> None:
    """The config's `games` entries: a venue, a score or a ruling that neither source has.

    A venue is one of the config's `venues`, or a team's name for its home
    ground. `side` is `team`'s side (home, away or neutral) where both
    sources have it wrong, or `unknown` where none says where it was; `moved_to` the date it was really played;
    `overtimes` how many it went to, where the source is wrong or silent;
    `checked` the game_checks.CHECKS a person has confirmed, for a game
    that really was that odd. A ruling is `forfeit`, `played: false` for a forfeit never
    played, `official` (each team's result as ruled, where it differs from
    the field's) and `ruling` (who ruled, and why).
    """
    for e in extras:
        if "venue" in e and e["venue"] not in venues and resolve(index, e["venue"]) is None:
            problems.append(
                f"Game entry for {e['team']} {e['date']}: venue {e['venue']!r} is not in `venues` or configs/teams.yaml."
            )
        team, opponent = resolve(index, e["team"]), resolve(index, e["opponent"])
        game = games.get((e["date"], frozenset((team, opponent))))
        if game is None:
            problems.append(f"Game entry for {e['team']} {e['date']} vs. {e['opponent']} matches no game.")
            continue
        if "venue" in e:
            game["venue"] = e["venue"]
        if "moved_to" in e:
            game["moved_from"], game["date"] = game["date"], e["moved_to"]
        if "side" in e:
            set_side(game, team, e["side"], problems, f"Game entry for {e['team']} {e['date']}")
        if "score" in e:
            us, them = e["score"]
            game["home_score"], game["away_score"] = (us, them) if game["home"] == team else (them, us)
        if "overtimes" in e:
            game["overtimes"], game["overtimes_settled"] = e["overtimes"], True
        if "checked" in e:
            game["checked"] = e["checked"]
            problems += [
                f"Game entry for {e['team']} {e['date']}: `checked` {c!r} is not one of {', '.join(game_checks.CHECKS)}."
                for c in e["checked"]
                if c not in game_checks.CHECKS
            ]
        ruled(game, e, index, problems)


def set_side(game: dict, team: str, side: str, problems: list, where: str) -> None:
    """Make `team` the home or away side, not at a neutral site; or keep its side and make the site neutral, or not known (None)."""
    if side in ("neutral", "unknown"):
        game["neutral"] = True if side == "neutral" else None
        return
    if side not in ("home", "away"):
        problems.append(f"{where}: side {side!r} is not home, away, neutral or unknown.")
        return
    game["neutral"] = False
    if (game["home"] == team) != (side == "home"):
        game["home"], game["away"] = game["away"], game["home"]
        game["home_score"], game["away_score"] = game["away_score"], game["home_score"]
        game["home_shootout"], game["away_shootout"] = game.get("away_shootout"), game.get("home_shootout")


def ruled(game: dict, e: dict, index: dict, problems: list) -> None:
    """A games entry's forfeit, `played`, `official` results and `ruling`, checked and set on `game`."""
    where = f"Game entry for {e['team']} {e['date']} vs. {e['opponent']}"
    game["forfeit"] = e.get("forfeit", game["forfeit"])
    game["played"] = e.get("played", game["played"])
    game["ruling"] = e.get("ruling", game["ruling"])
    for name, value in (e.get("official") or {}).items():
        team = resolve(index, name)
        if team not in (game["home"], game["away"]):
            problems.append(f"{where}: official result for {name!r}, who didn't play in it.")
        elif value not in RESULTS:
            problems.append(f"{where}: official result {value!r} for {name}; it is one of {', '.join(RESULTS)}.")
        else:
            game["official"][team] = value
    if not game["played"] and not game["forfeit"]:
        problems.append(f"{where}: a game not played must be a forfeit.")
    if game["official"] and not game["ruling"]:
        problems.append(f"{where}: an official result needs a `ruling` saying who ruled and why.")
    if game["forfeit"] and game["official"] and len(game["official"]) != 2:
        problems.append(f"{where}: a forfeit's official result names both teams.")


def result(game: dict, team: str, official: bool = True) -> str | None:
    """`team`'s result in `game`: win, loss or tie, or `vacated` (official only); None on the field for a game not played."""
    if official and team in game.get("official", {}):
        return game["official"][team]
    if not official and not game.get("played", True):
        return None
    us, them = (game["home_score"], game["away_score"])[:: 1 if game["home"] == team else -1]
    return "tie" if us == them else "win" if us > them else "loss"


def report(result: dict, log=print) -> None:
    """Print what an import would write, and the notes."""
    games = result["games"]
    log(f"{len(result['seasons'])} seasons and {len(games)} games.")
    log(
        f"  {sum(1 for g in games if g['legacy'])} matched to the legacy database, {sum(1 for g in games if g['source'] == 'legacy')} from it alone."
    )
    log(f"  {len(result['dropped'])} legacy game(s) left out by decision.")
    for note in result["notes"]:
        log(f"  note: {note}")


# ------------------------------------------------------------------ load


def load(conn, root: Path, result: dict, sport: str) -> dict:
    """Write `result` in the caller's transaction; returns counts of what was inserted and updated.

    cfb_games.py writes its games through this too: each game carries its
    own event, and `result["source"]` names the schedule source in the note
    on a legacy game left out. A season with a `record` (baseball_games.py's
    before its full schedules begin) stores it and is not complete; every
    other season is, and its record is derived. A game may carry
    `innings`, `scheduled_innings` and `game_of_day`, baseball's, or a
    `home_shootout` and `away_shootout`, soccer's. A venue is
    stored under its current name whatever name its source uses, and its
    former names with it (configs/venues.yaml).
    """
    counts = {"games inserted": 0, "games updated": 0, "sides swapped": 0}
    with conn.cursor() as cur:
        pg.write_sport(cur, sport, sport.title())
        team_ids = pg.write_teams(cur, root)
        programs = pg.Programs(cur, team_ids)

        def program(team: str) -> int:
            """The program id of `team` in this sport."""
            return programs.id(team, sport)

        season_ids, season_staff = {}, {}
        for s in result["seasons"]:
            pid = program(s["team"])
            sid = one(
                cur,
                "INSERT INTO seasons (program_id, year_start, label, schedule_complete, wins, losses, ties, "
                "conference_wins, conference_losses, conference_ties) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
                "ON CONFLICT (program_id, year_start) DO UPDATE SET schedule_complete = EXCLUDED.schedule_complete, "
                "wins = EXCLUDED.wins, losses = EXCLUDED.losses, ties = EXCLUDED.ties, "
                "conference_wins = EXCLUDED.conference_wins, conference_losses = EXCLUDED.conference_losses, "
                "conference_ties = EXCLUDED.conference_ties RETURNING id",
                (
                    pid,
                    s["year"],
                    s.get("label", str(s["year"])),
                    not s.get("record"),
                    *((s.get("record") or {}).get(k) for k in RECORD),
                ),
            )
            season_ids[(s["team"], s["year"])] = sid
            staff = coach_list(s["coach"])
            cur.execute("UPDATE appearances SET coach_ordinal = NULL WHERE season_id = %s", (sid,))
            cur.execute("DELETE FROM season_coaches WHERE season_id = %s AND ordinal > %s", (sid, len(staff)))
            for ordinal, c in enumerate(staff, 1):
                cur.execute(
                    "INSERT INTO coaches (name, slug) VALUES (%s, %s) ON CONFLICT (slug) DO NOTHING",
                    (c["name"], slug(c["name"])),
                )
                coach = one(cur, "SELECT id FROM coaches WHERE slug = %s", (slug(c["name"]),))
                cur.execute(
                    "INSERT INTO season_coaches (season_id, ordinal, coach_id, note) VALUES (%s, %s, %s, %s) "
                    "ON CONFLICT (season_id, ordinal) DO UPDATE SET coach_id = EXCLUDED.coach_id, note = EXCLUDED.note",
                    (sid, ordinal, coach, c["note"]),
                )
            if len(staff) > 1:
                season_staff[sid] = staff
        venues, registry = {}, common.load_venues(root)
        current = common.venue_index(registry)
        for g in result["games"]:
            for team in (g["home"], g["away"]):
                if team is not None:
                    program(team)
            venue = None
            if g["venue"]:
                if g["venue"] not in venues:
                    details, name = result["venues"].get(g["venue"], {}), current.get(g["venue"], g["venue"])
                    place = {k: registry.get(name, {}).get(k) for k in ("city", "state", "latitude", "longitude")}
                    details = {**details, **{k: v for k, v in place.items() if v}}
                    venues[g["venue"]] = venue_id(cur, name, details, team_ids)
                venue = venues[g["venue"]]
            fields = (
                sport, g["date"], g["neutral"], venue, g["forfeit"], g["played"], g["ruling"], g["conference_game"],
                g["overtimes"], g["event"], g["sub_event"], g["round"], g["source"], g.get("status", "final"),
                g.get("note"), g.get("innings"), g.get("scheduled_innings"), g.get("game_of_day"),
                g.get("engine_game_id"),
            )  # fmt: skip
            gid = existing(cur, g, team_ids, sport)
            if gid is None:
                gid = one(
                    cur,
                    "INSERT INTO games (sport, played_on, neutral_site, venue_id, forfeit, played, ruling, conference_game, "
                    "overtimes, event, sub_event, round, source, status, note, innings, scheduled_innings, game_of_day, engine_game_id) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
                    fields,
                )
                counts["games inserted"] += 1
            else:
                cur.execute(
                    "UPDATE games SET sport = %s, played_on = %s, neutral_site = %s, venue_id = %s, forfeit = %s, "
                    "played = %s, ruling = %s, conference_game = %s, overtimes = %s, event = %s, sub_event = %s, round = %s, "
                    "source = %s, status = %s, note = %s, innings = %s, scheduled_innings = %s, game_of_day = %s, "
                    "engine_game_id = %s WHERE id = %s",
                    (*fields, gid),
                )
                swapped = g["away"] is not None and one(
                    cur,
                    "SELECT count(*) FROM appearances WHERE game_id = %s AND side::text <> CASE team_id WHEN %s THEN 'home' ELSE 'away' END",
                    (gid, team_ids[g["home"]]),
                )
                if swapped:
                    cur.execute('SET CONSTRAINTS "appearances_gameId_side_unique" DEFERRED')
                    cur.execute(
                        "UPDATE appearances SET side = CASE side WHEN 'home' THEN 'away'::side ELSE 'home'::side END "
                        "WHERE game_id = %s",
                        (gid,),
                    )
                    cur.execute('SET CONSTRAINTS "appearances_gameId_side_unique" IMMEDIATE')
                    counts["sides swapped"] += 1
                counts["games updated"] += 1
            for side, team, score in (("home", g["home"], g["home_score"]), ("away", g["away"], g["away_score"])):
                if team is None:
                    continue
                season = next((season_ids[s] for s in g["seasons"] if s[0] == team), None)
                cur.execute(
                    "INSERT INTO appearances (game_id, team_id, side, score, season_id, official_result, coach_ordinal, shootout_score) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (game_id, team_id) DO UPDATE SET score = EXCLUDED.score, "
                    "shootout_score = EXCLUDED.shootout_score, season_id = EXCLUDED.season_id, official_result = EXCLUDED.official_result, "
                    "coach_ordinal = EXCLUDED.coach_ordinal",
                    (gid, team_ids[team], side, score, season, g["official"].get(team),
                     coach_for(season_staff.get(season), g["date"]), g.get(f"{side}_shootout")),
                )  # fmt: skip
            for schema, legacy_id, name in g["legacy"]:
                cur.execute(
                    'INSERT INTO legacy_rows (schema, "table", legacy_id, name, game_id) VALUES (%s, %s, %s, %s, %s) '
                    'ON CONFLICT (schema, "table", legacy_id) DO UPDATE SET game_id = EXCLUDED.game_id, name = EXCLUDED.name',
                    (schema, "game", str(legacy_id), name, gid),
                )
        for schema, legacy_id, name in result["dropped"]:
            cur.execute(
                'INSERT INTO legacy_rows (schema, "table", legacy_id, name, game_id, notes) VALUES (%s, %s, %s, %s, NULL, %s) '
                'ON CONFLICT (schema, "table", legacy_id) DO UPDATE SET game_id = NULL, notes = EXCLUDED.notes',
                (
                    schema,
                    "game",
                    str(legacy_id),
                    name,
                    f"Not imported: not on {result['source']}, and left out by decision.",
                ),
            )
        pg.write_venue_names(cur, registry)
    counts["seasons"] = len(season_ids)
    return counts


def existing(cur, g: dict, team_ids: dict, sport: str) -> int | None:
    """The id of the game already written for `g`: the playoff engine's id for it, where it has one, else the same sport, date (or the date it moved from), two teams and, in a doubleheader, game.

    A game with no opponent (cancelled before one was known) is the one on
    that date with the home team's appearance alone.
    """
    if g.get("engine_game_id"):
        found = one(cur, "SELECT id FROM games WHERE engine_game_id = %s", (g["engine_game_id"],))
        if found:
            return found
    if g["away"] is None:
        return one(
            cur,
            "SELECT g.id FROM games g JOIN appearances h ON h.game_id = g.id AND h.team_id = %s "
            "WHERE g.sport = %s AND g.played_on = %s AND (SELECT count(*) FROM appearances x WHERE x.game_id = g.id) = 1",
            (team_ids[g["home"]], sport, g["date"]),
        )
    for day in (g["date"], g.get("moved_from")):
        found = day and one(
            cur,
            "SELECT g.id FROM games g JOIN appearances h ON h.game_id = g.id AND h.team_id = %s "
            "JOIN appearances a ON a.game_id = g.id AND a.team_id = %s WHERE g.sport = %s AND g.played_on = %s "
            "AND g.game_of_day IS NOT DISTINCT FROM %s",
            (team_ids[g["home"]], team_ids[g["away"]], sport, day, g.get("game_of_day")),
        )
        if found:
            return found
    return None


def venue_id(cur, name: str, details: dict, team_ids: dict) -> int:
    """The venue's id, inserted or updated with the config's details; a team's name alone is that team's home ground.

    An update sets only the details given, keeping the rest: a venue two
    imports share (the Georgia Dome, for football and basketball) keeps the
    coordinates one gave when the other gives only a city.
    """
    values = (
        details.get("city"),
        details.get("state"),
        details.get("latitude"),
        details.get("longitude"),
        team_ids.get(details.get("home_team", name)),
        details.get("engine_location"),
    )
    found = one(cur, "SELECT id FROM venues WHERE name = %s", (name,))
    if found is None:
        return one(
            cur,
            "INSERT INTO venues (name, city, state, latitude, longitude, home_team_id, engine_location_id) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (name, *values),
        )
    cur.execute(
        "UPDATE venues SET city = COALESCE(%s, city), state = COALESCE(%s, state), latitude = COALESCE(%s, latitude), "
        "longitude = COALESCE(%s, longitude), home_team_id = COALESCE(%s, home_team_id), "
        "engine_location_id = COALESCE(%s, engine_location_id) WHERE id = %s",
        (*values, found),
    )
    return found


# ------------------------------------------------------------------ main


def main(argv=None, connector=connect) -> int:
    """Parse arguments and run fetch, check or load; returns the exit status."""
    parser = argparse.ArgumentParser(
        description=__doc__.split("\n\n")[1], formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("command", choices=("fetch", "check", "load"))
    parser.add_argument("--dump", required=True, help="the folder of legacy mysqldump files")
    parser.add_argument("--database-url", help="for load: the database (default: DATABASE_URL)")
    parser.add_argument("--apply", action="store_true", help="for load: commit, rather than roll back")
    common.add_root_arg(parser)
    args = parser.parse_args(argv)
    root = common.root_from(args)
    dump = Path(args.dump).expanduser()
    try:
        cfg = load_config(root)
        if args.command == "fetch":
            n = ahsfhs.fetch(root / ahsfhs.CACHE, pages(cfg, dump))
            print(f"Fetched {n} page(s); the rest were already cached in {ahsfhs.CACHE.as_posix()}/.")
            n = engine.fetch(root / engine.CACHE, engine_seasons(cfg), refresh=(cfg.get("engine_through"),))
            print(
                f"Fetched {n} season(s) from mshsfootball.com into {engine.CACHE.as_posix()}/, the latest one afresh."
            )
            return 0
        result = build(root, dump)
    except Problems as e:
        print(f"{len(e.lines)} problem(s) to settle in {CONFIG.as_posix()} or configs/teams.yaml:")
        for line in e.lines:
            print(f"  {line}")
        return 1
    report(result)
    if args.command == "check":
        return 0
    with connector(database_url(args)) as conn:
        try:
            counts = load(conn, root, result, cfg["sport"])
        except Problems as e:
            conn.rollback()
            print(f"{len(e.lines)} problem(s) in the database; nothing written:")
            for line in e.lines:
                print(f"  {line}")
            return 1
        for k, v in counts.items():
            print(f"  {k}: {v}")
        if args.apply:
            conn.commit()
            print("Written.")
        else:
            conn.rollback()
            print("Dry run: nothing written. Add --apply to write.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
