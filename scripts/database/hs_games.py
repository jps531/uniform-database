#!/usr/bin/env python3
"""
Import Raleigh's and Taylorsville's football games: AHSFHS's schedules, checked against the legacy database.

    uv run scripts/database/hs_games.py fetch --dump DIR            # AHSFHS pages into cache/ahsfhs/
    uv run scripts/database/hs_games.py check --dump DIR            # match, settle, report; writes nothing
    uv run scripts/database/hs_games.py load --dump DIR             # dry run against the database
    uv run scripts/database/hs_games.py load --dump DIR --apply     # write

WHAT. configs/imports/hs_football.yaml names the programs and the last
season AHSFHS is the source for (`through`). Every season the legacy
database has, up to then, is imported with its full schedule from AHSFHS
(so `schedule_complete` is true and the record is derived), its head coach
from the legacy database, and every game once: Raleigh against
Taylorsville is one game, from both pages.

MATCHING. Each legacy game is matched to an AHSFHS game of the same season
and opponent: the same date, else the nearest within MATCH_DAYS days, else
one with the same score. A difference in date, score or side, or a legacy
game AHSFHS doesn't have, must be settled by a decision in the config;
an unsettled difference, an unused decision or an opponent missing from
configs/teams.yaml stops the import and is listed. Season records the
legacy database stored are compared with the games, for information.

LOAD. One transaction: the sport, every team in configs/teams.yaml with its
aliases, the programs, coaches, seasons, venues, games and appearances, and
a `legacy_rows` row for every legacy game. A game already in the database
(same sport, date and teams) is updated, not duplicated, so the load can run
again. Without --apply the transaction is rolled back after the counts are
printed. The database is DATABASE_URL, or --database-url.

The dump folder (`--dump`) is the legacy database's mysqldump files, which
stay on the Mac; AHSFHS pages are cached in cache/ahsfhs/, gitignored.
"""

import argparse
import os
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "publish"))

import ahsfhs  # noqa: E402
import common  # noqa: E402
import legacy_dump  # noqa: E402
from publish import slug  # noqa: E402

CONFIG = Path("configs/imports/hs_football.yaml")
MATCH_DAYS = 7
LEGACY_SIDE = {"home": "home", "road": "away", "neutral": "neutral"}
ROUNDS = {
    "1st Round Playoffs": "First Round",
    "2nd Round Playoffs": "Second Round",
    "3rd Round Playoffs": "Third Round",
    "4th Round Playoffs": "Fourth Round",
    "Semi-finals Playoffs": "Semifinals",
    "Championship Game": "Championship Game",
}
SUB_EVENTS = {"playoffsSouthState": "South State", "playoffsNorthState": "North State"}
VENUE_KEYS = {"city", "state", "latitude", "longitude", "home_team", "engine_location"}
FIELDS = ("score", "date", "side", "missing")


class Problems(Exception):
    """Everything that stops an import, listed together rather than one at a time."""

    def __init__(self, lines: list):
        """Keep the list of problems."""
        super().__init__(f"{len(lines)} problem(s)")
        self.lines = lines


# ------------------------------------------------------------------ names


def name_index(teams: dict) -> dict:
    """{name or alias: teams.yaml name}; a team's own name wins over another's alias."""
    index = {}
    for name, entry in teams.items():
        for alias in entry["aliases"]:
            index.setdefault(alias, name)
    index.update({name: name for name in teams})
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
        if d.get("field") not in FIELDS or d.get("keep") not in ("legacy", "ahsfhs"):
            raise Problems([f"Decision {d}: `field` must be one of {', '.join(FIELDS)}, `keep` legacy or ahsfhs."])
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


# ------------------------------------------------------------------ matching


def pair(legacy: list, web: list) -> tuple:
    """Match legacy games to AHSFHS games of the same opponent: same date, else nearest within MATCH_DAYS, else same score.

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
    """{field: (legacy value, AHSFHS value)} for each of date, score and side where the two disagree."""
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
        """`legacy` or `ahsfhs` for this difference, or None when no decision covers it."""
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
                "sub_event": SUB_EVENTS.get(location),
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
        out.append({**w, "opponent": opponent})
    return out


def team_view(team: str, w: dict, g: dict | None, decisions: Decisions, problems: list) -> dict:
    """One game as `team` played it: AHSFHS's, with each legacy difference settled by its decision."""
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
        "round": ROUNDS.get(w["round"]) if w["round"] else None,
        "site": w["site"],
        "sub_event": None,
        "venue": None,
        "legacy": [],
        "source": "ahsfhs",
    }
    if g is None:
        return view
    view["legacy"] = [(g["schema"], g["id"], g["name"])]
    view["sub_event"] = g["sub_event"]
    for field, (old, new) in differences(g, w).items():
        keep = decisions.keep(team, g["date"], g["opponent"], field)
        if keep is None:
            problems.append(
                f"{team} {g['date']} vs. {g['opponent']}: {field} is {old} in the legacy database, {new} on AHSFHS."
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


def legacy_only(team: str, g: dict, decisions: Decisions, problems: list, dropped: list) -> dict | None:
    """A legacy game AHSFHS doesn't have: kept only by a `missing` decision of `legacy`; one of `ahsfhs` drops it."""
    keep = decisions.keep(team, g["date"], g["opponent"], "missing")
    if keep is None:
        problems.append(f"{team} {g['date']} vs. {g['opponent']}: in the legacy database, not on AHSFHS.")
        return None
    if keep == "ahsfhs":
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
        "playoffs": g["sub_event"] is not None,
        "round": None,
        "site": None,
        "sub_event": g["sub_event"],
        "venue": None,
        "legacy": [(g["schema"], g["id"], g["name"])],
        "source": "legacy",
    }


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
    return {
        **{k: v for k, v in view.items() if k not in ("team", "opponent", "side", "score")},
        "home": home,
        "away": away,
        "home_score": scores[home],
        "away_score": scores[away],
    }


def build(root: Path, dump: Path, cache: Path) -> dict:
    """Everything the load writes: {"seasons": […], "games": […], "notes": […]}; raises Problems if anything is unsettled."""
    cfg = load_config(root)
    teams = common.load_teams(root)
    index = name_index(teams)
    decisions = Decisions(cfg["decisions"], index)
    problems, notes, seasons, views, dropped = [], [], [], {}, []
    for program in cfg["programs"]:
        team, schema = program["team"], program["schema"]
        legacy = legacy_dump.read_schema(dump, schema)
        for s in legacy["season"]:
            year = s["yr"]
            if year > cfg["through"]:
                continue
            path = ahsfhs.page_path(cache, team, year)
            if not path.is_file():
                problems.append(f"No AHSFHS page for {team} {year}: run `hs_games.py fetch` first.")
                continue
            web = web_games(ahsfhs.read_page(path), year, index, problems, team)
            old = legacy_games(legacy["game"], year, index, problems, schema)
            pairs, unmatched = pair(old, web)
            matched = {id(w): g for g, w in pairs}
            season_views = [team_view(team, w, matched.get(id(w)), decisions, problems) for w in web]
            season_views += [v for g in unmatched if (v := legacy_only(team, g, decisions, problems, dropped))]
            for v in season_views:
                v["season"] = (team, year)
                views.setdefault((v["date"], frozenset((team, v["opponent"]))), []).append(v)
            seasons.append({"team": team, "year": year, "coach": s["head_coach"]})
            stored = (s["wins"], s["losses"])
            derived = tuple(sum(1 for v in season_views if won(v) is w) for w in (True, False))
            if stored != derived:
                notes.append(
                    f"{team} {year}: the legacy database stored {stored[0]}-{stored[1]}; the games give {derived[0]}-{derived[1]}."
                )
    games = merge(views, problems)
    apply_extras(games, cfg["games"], cfg["venues"], index, problems)
    venues = {}
    for name, details in cfg["venues"].items():
        details = dict(details or {})
        if "home_team" in details:
            details["home_team"] = resolve(index, details["home_team"])
            if details["home_team"] is None:
                problems.append(f"Venue {name}: home team is not in configs/teams.yaml.")
        venues[name] = details
    problems += decisions.unused()
    if problems:
        raise Problems(problems)
    ordered = sorted(games.values(), key=lambda g: (g["date"], g["home"]))
    notes += [
        f"{g['date']} {g['away']} at {g['home']}: AHSFHS gives the site as {g['site']}; no venue is loaded."
        for g in ordered
        if g["site"] and not g["venue"]
    ]
    return {"seasons": seasons, "games": ordered, "venues": venues, "dropped": sorted(dropped), "notes": notes}


def won(view: dict) -> bool | None:
    """True for a win, False for a loss, None for a tie."""
    us, them = view["score"]
    return None if us == them else us > them


def merge(views: dict, problems: list) -> dict:
    """One game per date and pair of teams; the two pages of a game between tracked teams must agree."""
    games = {}
    for key, group in views.items():
        first = group[0]
        for other in group[1:]:
            if mirrored(other) != (first["date"], first["side"], first["neutral"], first["score"], first["forfeit"]):
                problems.append(f"{first['team']} and {other['team']} disagree about their game of {first['date']}.")
        game = as_game(first)
        game["legacy"] = sorted({row for v in group for row in v["legacy"]})
        game["seasons"] = sorted({v["season"] for v in group})
        games[key] = game
    return games


def apply_extras(games: dict, extras: list, venues: dict, index: dict, problems: list) -> None:
    """The config's `games` entries: a venue or a score that neither source has.

    A venue is one of the config's `venues`, or a team's name for its home ground.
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
        if "score" in e:
            us, them = e["score"]
            game["home_score"], game["away_score"] = (us, them) if game["home"] == team else (them, us)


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


def database_url(args: argparse.Namespace) -> str:
    """--database-url, else DATABASE_URL; exits if neither is set."""
    url = args.database_url or os.environ.get("DATABASE_URL")
    if not url:
        sys.exit("Set DATABASE_URL, or pass --database-url.")
    return url


def one(cur, sql: str, params: tuple):
    """The first column of the first row a query returns, or None."""
    cur.execute(sql, params)
    row = cur.fetchone()
    return row[0] if row else None


def load(conn, root: Path, result: dict, sport: str) -> dict:
    """Write `result` in the caller's transaction; returns counts of what was inserted and updated."""
    counts = {"games inserted": 0, "games updated": 0}
    teams = common.load_teams(root)
    with conn.cursor() as cur:
        directory = sport.title()
        cur.execute(
            "INSERT INTO sports (slug, directory, label) VALUES (%s, %s, %s) ON CONFLICT (slug) DO NOTHING",
            (sport, directory, directory),
        )
        team_ids = {}
        for name, t in teams.items():
            team_ids[name] = one(
                cur,
                "INSERT INTO teams (name, slug, level, mshs, in_engine) VALUES (%s, %s, %s, %s, %s) "
                "ON CONFLICT (name) DO UPDATE SET slug = EXCLUDED.slug, level = COALESCE(teams.level, EXCLUDED.level), "
                "mshs = EXCLUDED.mshs, in_engine = EXCLUDED.in_engine RETURNING id",
                (name, slug(name), "high_school" if t["mshs"] else None, t["mshs"], t["engine"] or not t["mshs"]),
            )
            for alias in t["aliases"]:
                cur.execute(
                    "INSERT INTO team_aliases (team_id, alias) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                    (team_ids[name], alias),
                )
        programs = {}

        def program(team: str) -> int:
            """The program id of `team` in this sport, made if missing."""
            if team not in programs:
                cur.execute(
                    "INSERT INTO programs (team_id, sport) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                    (team_ids[team], sport),
                )
                programs[team] = one(
                    cur, "SELECT id FROM programs WHERE team_id = %s AND sport = %s", (team_ids[team], sport)
                )
            return programs[team]

        season_ids = {}
        for s in result["seasons"]:
            pid = program(s["team"])
            sid = one(
                cur,
                "INSERT INTO seasons (program_id, year_start, label, schedule_complete) VALUES (%s, %s, %s, true) "
                "ON CONFLICT (program_id, year_start) DO UPDATE SET schedule_complete = true, wins = NULL, losses = NULL, "
                "ties = NULL, conference_wins = NULL, conference_losses = NULL, conference_ties = NULL RETURNING id",
                (pid, s["year"], str(s["year"])),
            )
            season_ids[(s["team"], s["year"])] = sid
            if s["coach"]:
                cur.execute(
                    "INSERT INTO coaches (name, slug) VALUES (%s, %s) ON CONFLICT (slug) DO NOTHING",
                    (s["coach"], slug(s["coach"])),
                )
                coach = one(cur, "SELECT id FROM coaches WHERE slug = %s", (slug(s["coach"]),))
                cur.execute(
                    "INSERT INTO season_coaches (season_id, ordinal, coach_id) VALUES (%s, 1, %s) "
                    "ON CONFLICT (season_id, ordinal) DO UPDATE SET coach_id = EXCLUDED.coach_id",
                    (sid, coach),
                )
        venues = {}
        for g in result["games"]:
            for team in (g["home"], g["away"]):
                program(team)
            venue = None
            if g["venue"]:
                if g["venue"] not in venues:
                    venues[g["venue"]] = venue_id(cur, g["venue"], result["venues"].get(g["venue"], {}), team_ids)
                venue = venues[g["venue"]]
            fields = (
                sport, g["date"], g["neutral"], venue, g["forfeit"], g["conference_game"], g["overtimes"],
                "MHSAA Playoffs" if g["playoffs"] else None, g["sub_event"], g["round"], g["source"],
            )  # fmt: skip
            gid = one(
                cur,
                "SELECT g.id FROM games g JOIN appearances h ON h.game_id = g.id AND h.team_id = %s "
                "JOIN appearances a ON a.game_id = g.id AND a.team_id = %s WHERE g.sport = %s AND g.played_on = %s",
                (team_ids[g["home"]], team_ids[g["away"]], sport, g["date"]),
            )
            if gid is None:
                gid = one(
                    cur,
                    "INSERT INTO games (sport, played_on, neutral_site, venue_id, forfeit, conference_game, overtimes, "
                    "event, sub_event, round, source) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
                    fields,
                )
                counts["games inserted"] += 1
            else:
                cur.execute(
                    "UPDATE games SET sport = %s, played_on = %s, neutral_site = %s, venue_id = %s, forfeit = %s, "
                    "conference_game = %s, overtimes = %s, event = %s, sub_event = %s, round = %s, source = %s WHERE id = %s",
                    (*fields, gid),
                )
                cur.execute("DELETE FROM appearances WHERE game_id = %s", (gid,))
                counts["games updated"] += 1
            for side, team, score in (("home", g["home"], g["home_score"]), ("away", g["away"], g["away_score"])):
                season = next((season_ids[s] for s in g["seasons"] if s[0] == team), None)
                cur.execute(
                    "INSERT INTO appearances (game_id, team_id, side, score, season_id) VALUES (%s, %s, %s, %s, %s)",
                    (gid, team_ids[team], side, score, season),
                )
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
                (schema, "game", str(legacy_id), name, "Not imported: not on AHSFHS, and left out by decision."),
            )
    counts["seasons"] = len(season_ids)
    return counts


def venue_id(cur, name: str, details: dict, team_ids: dict) -> int:
    """The venue's id, inserted or updated with the config's details; a team's name alone is that team's home ground."""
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
        "UPDATE venues SET city = %s, state = %s, latitude = %s, longitude = %s, home_team_id = %s, "
        "engine_location_id = %s WHERE id = %s",
        (*values, found),
    )
    return found


def connect(url: str):
    """A psycopg connection to `url` (psycopg imported here, so `check` runs without it)."""
    import psycopg

    return psycopg.connect(url)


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
    cache = root / ahsfhs.CACHE
    try:
        cfg = load_config(root)
        if args.command == "fetch":
            n = ahsfhs.fetch(cache, pages(cfg, dump))
            print(f"Fetched {n} page(s); the rest were already cached in {ahsfhs.CACHE.as_posix()}/.")
            return 0
        result = build(root, dump, cache)
    except Problems as e:
        print(f"{len(e.lines)} problem(s) to settle in {CONFIG.as_posix()} or configs/teams.yaml:")
        for line in e.lines:
            print(f"  {line}")
        return 1
    report(result)
    if args.command == "check":
        return 0
    with connector(database_url(args)) as conn:
        counts = load(conn, root, result, cfg["sport"])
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
