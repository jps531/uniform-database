#!/usr/bin/env python3
"""
Import college football games: CollegeFootballData's schedules, checked against the legacy database.

    uv run scripts/database/cfb_games.py fetch --dump DIR            # CFBD responses into cache/cfbd/
    uv run scripts/database/cfb_games.py check --dump DIR            # match, settle, report; writes nothing
    uv run scripts/database/cfb_games.py load --dump DIR             # dry run against the database
    uv run scripts/database/cfb_games.py load --dump DIR --apply     # write

WHAT. configs/imports/cfb_football.yaml names the programs. Every season
of a program the legacy database has a uniform for (a game with a
combination), and with `from` every season from that year on, is imported
with its full schedule from CollegeFootballData
(so `schedule_complete` is true and the record is derived), its head coach
from the legacy database, and every game once.

MATCHING. As hs_games.py does for AHSFHS: each legacy game is matched to a
CFBD game of the same season and opponent, by date, else the nearest within
a week, else the same score. A difference in date, score or side, or a
legacy game CFBD doesn't have, needs a decision in the config (`keep:
legacy` or `keep: cfbd`); an unsettled difference, an unused decision or a
name missing from configs/teams.yaml stops the import and is listed.

FROM CFBD: the date (in the venue's time zone, or as given in a season
with no kickoff times), the side (at a neutral site, CFBD's designated home
team), the neutral-site flag, both scores, whether it was a conference
game, overtimes (from the line score) and the venue where it has one. The
legacy `home`, `road` or `neutral` is compared with CFBD's side and
neutral flag, as a `side` difference. FROM THE LEGACY
DATABASE: the event. Its `location` is `home`, `road`, `neutral`, or a key the config's
`events` names (`hawaiiBowl` is the Hawaii Bowl). A CFBD postseason game with
no event, or a legacy key the config doesn't name, stops the import. The
config's `games` entries add what neither source has (a venue, a score, an
event), and can set `conference_game` outright, correct a side (`side`), a
date (`moved_to`) or a score, and record a ruling (`forfeit`, `played`,
`official`, `ruling`); its `venues` give details that win over CFBD's. A
game CFBD lists but hasn't completed is left out, with a note.

WIKIPEDIA. A program with `wikipedia` season-page titles takes, for each
game with no venue after all of that, the stadium its cached season page
names: the venue of that name (dashes aside), or the one
`wikipedia_venues` maps it to; one it can't place stops the import.
cfb_wikipedia.py fetches the pages and compares the rest. COACHES. A
season's head coach is the legacy database's, spelled as `coach_names`
corrects it, or the config's `coaches` where it has one. A season with a
coaching change lists its coaches in order, each later one with `from`, the
date of the first game they coached (a game of the season), and a `note`
(Interim); each game then names its coach.

CONFERENCE GAMES. A game counts in the conference record only if CFBD
calls it a conference game, both teams were in the same conference that
season (by CFBD's conference for each, whose "FBS Independents" is not
one), and it is a regular-season game at no event: never a bowl or a
conference championship. Where CFBD's flag fails that, the game is not a conference game, with a note; a game
between conference members that CFBD doesn't flag gets a note only.

LOAD. hs_games.load writes it all, in one transaction, dry-run until
--apply; a rerun updates the same games and keeps what was worn in them.
The database is DATABASE_URL, or --database-url.

The dump folder (`--dump`) is the legacy database's mysqldump files, which
stay on the Mac. CFBD responses are cached in cache/cfbd/, gitignored, and
fetched with the key in CFBD_API_KEY.
"""

import argparse
import re
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "publish"))

import cfbd  # noqa: E402
import common  # noqa: E402
import game_checks  # noqa: E402
import hs_games  # noqa: E402
import legacy_dump  # noqa: E402
import wikipedia  # noqa: E402
from hs_games import Decisions, apply_extras, merge, name_index, pair, resolve, result  # noqa: E402
from pg import Problems, connect, database_url  # noqa: E402
from publish import slug  # noqa: E402

CONFIG = Path("configs/imports/cfb_football.yaml")
SIDES = {"home": "home", "road": "away", "neutral": "neutral"}
FIELDS = ("score", "date", "side", "missing")


# ------------------------------------------------------------------ config


def load_config(root: Path) -> dict:
    """The import config, with its optional sections defaulted and decisions checked."""
    cfg = common.load_yaml(root / CONFIG)
    for d in cfg.get("decisions") or []:
        if d.get("field") not in FIELDS or d.get("keep") not in ("legacy", "cfbd"):
            raise Problems([f"Decision {d}: `field` must be one of {', '.join(FIELDS)}, `keep` legacy or cfbd."])
    for key in ("decisions", "games"):
        cfg[key] = cfg.get(key) or []
    for key in ("events", "venues", "coaches", "coach_names", "wikipedia_venues", "cfbd_venues"):
        cfg[key] = cfg.get(key) or {}
    for name, details in cfg["venues"].items():
        if not set(details or {}) <= hs_games.VENUE_KEYS:
            raise Problems([f"Venue {name}: keys must be among {', '.join(sorted(hs_games.VENUE_KEYS))}."])
    for program in cfg["programs"]:
        if not isinstance(program.get("from", 0), int) or isinstance(program.get("from"), bool):
            raise Problems([f"Program {program['team']}: `from` must be a season (a year)."])
    return cfg


def seasons(legacy: dict, first: int | None = None) -> list:
    """The seasons to import, in order: each legacy season with a game that has a combination (a uniform).

    With `first` (a program's `from`), also every season from it to the last
    legacy season; one the legacy database doesn't have comes with no coach
    and no stored record.
    """
    worn = {g["yr"] for g in legacy["game"] if g["comboID"]}
    rows = {s["yr"]: s for s in legacy["season"]}
    years = set(worn) & set(rows)
    if first is not None and rows:
        years |= set(range(first, max(rows) + 1))
    return [rows.get(y, {"yr": y, "head_coach": None, "wins": None, "losses": None}) for y in sorted(years)]


def wanted(cfg: dict, dump: Path) -> list:
    """(CFBD team name, team slug, year) for every season the import needs a response for."""
    out = []
    for program in cfg["programs"]:
        legacy = legacy_dump.read_schema(dump, program["schema"])
        name = program.get("cfbd", program["team"])
        out += [(name, slug(program["team"]), s["yr"]) for s in seasons(legacy, program.get("from"))]
    return out


# ------------------------------------------------------------------ building


def legacy_games(rows: list, year: int, index: dict, events: dict, problems: list, schema: str) -> list:
    """One season's legacy games, with the opponent resolved and the location read as a side or an event."""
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
        if location not in SIDES and location not in events:
            problems.append(f"{schema} game {r['gameID']}: location {location!r} is not a side or one of `events`.")
            continue
        out.append(
            {
                "id": r["gameID"],
                "schema": schema,
                "name": r["opponentName"],
                "date": date.fromisoformat(r["gameday"]),
                "opponent": opponent,
                "score": (r["points_for"], r["points_against"]),
                "side": SIDES.get(location),
                "event": events.get(location),
            }
        )
    return out


def web_games(
    response: list, name: str, year: int, zones: dict, index: dict, problems: list, notes: list, places=None
) -> list:
    """One season's CFBD games as `name` played them, the opponent resolved; games not completed are left out."""
    out = []
    for w in cfbd.parse(response, name, zones):
        if not w["completed"]:
            notes.append(f"{name} {w['date']} vs. {w['opponent']}: not completed on CFBD; not loaded.")
            continue
        opponent = resolve(index, w["opponent"])
        if opponent is None:
            problems.append(f"CFBD {name} {year}: opponent {w['opponent']!r} is not in configs/teams.yaml.")
            continue
        place = (places or {}).get(w["venue_id"])
        out.append({**w, "opponent": opponent, "venue": place[0] if place else None})
    return out


def team_view(team: str, w: dict, g: dict | None, decisions: Decisions, problems: list) -> dict:
    """One game as `team` played it: CFBD's, with the legacy event, and each legacy difference settled by its decision."""
    view = {
        "team": team,
        "opponent": w["opponent"],
        "date": w["date"],
        "side": w["side"],
        "neutral": w["neutral"],
        "score": (w["points_for"], w["points_against"]),
        "forfeit": False,
        "overtimes": w["overtimes"],
        "line_fault": w["line_fault"],
        "conference_game": w["conference_game"],
        "conferences": (w["conference"], w["opponent_conference"]),
        "postseason": w["postseason"],
        "event": None,
        "sub_event": None,
        "round": None,
        "site": None,
        "venue": w["venue"],
        "legacy": [],
        "source": "cfbd",
    }
    if g is None:
        return view
    view["legacy"] = [(g["schema"], g["id"], g["name"])]
    view["event"] = g["event"]
    for field, (old, new) in differences(g, w).items():
        keep = decisions.keep(team, g["date"], g["opponent"], field)
        if keep is None:
            problems.append(
                f"{team} {g['date']} vs. {g['opponent']}: {field} is {old} in the legacy database, {new} on CFBD."
            )
        elif keep == "legacy" and field == "date":
            view["date"] = old
        elif keep == "legacy" and field == "score":
            view["score"] = old
        elif keep == "legacy" and old == "neutral":
            view["neutral"] = True
        elif keep == "legacy":
            view["side"], view["neutral"] = old, False
    return view


def differences(g: dict, w: dict) -> dict:
    """{field: (legacy value, CFBD value)} for each of date, score and side where the two disagree.

    The side compares where the game was played: the legacy `home`, `away`
    or `neutral` against CFBD's side, or `neutral` where CFBD marks a
    neutral site. A legacy game at an event has no side and isn't compared.
    """
    out = {k: v for k, v in hs_games.differences({**g, "side": None}, w).items() if k != "side"}
    where = "neutral" if w["neutral"] else w["side"]
    if g["side"] and g["side"] != where:
        out["side"] = (g["side"], where)
    return out


def legacy_only(team: str, g: dict, decisions: Decisions, problems: list, dropped: list) -> dict | None:
    """A legacy game CFBD doesn't have: kept only by a `missing` decision of `legacy`; one of `cfbd` drops it.

    A kept game at an event is at a neutral site, with `team` as the home side.
    """
    keep = decisions.keep(team, g["date"], g["opponent"], "missing")
    if keep is None:
        problems.append(f"{team} {g['date']} vs. {g['opponent']}: in the legacy database, not on CFBD.")
        return None
    if keep == "cfbd":
        dropped.append((g["schema"], g["id"], g["name"]))
        return None
    return {
        "team": team,
        "opponent": g["opponent"],
        "date": g["date"],
        "side": g["side"] if g["side"] in ("home", "away") else "home",
        "neutral": g["side"] not in ("home", "away"),
        "score": g["score"],
        "forfeit": False,
        "overtimes": None,
        "conference_game": None,
        "conferences": (None, None),
        "postseason": False,
        "event": g["event"],
        "sub_event": None,
        "round": None,
        "site": None,
        "venue": None,
        "legacy": [(g["schema"], g["id"], g["name"])],
        "source": "legacy",
    }


def defer(views: dict) -> None:
    """Where two tracked programs' views share a game, one that only CFBD gives takes the facts of one the legacy database settled.

    Southern Miss has no legacy rows before 2003, so its view of a game
    with Mississippi State then is CFBD's alone; Mississippi State's has
    its legacy decisions (a neutral site at Jackson). The settled view goes
    first and the other mirrors it, so the two agree.
    """
    opposite = {"home": "away", "away": "home", "neutral": "neutral"}
    for group in views.values():
        group.sort(key=lambda v: not v["legacy"])
        first = group[0]
        for v in group[1:]:
            if first["legacy"] and not v["legacy"]:
                v.update(date=first["date"], side=opposite[first["side"]], neutral=first["neutral"],
                         score=first["score"][::-1], forfeit=first["forfeit"])  # fmt: skip


def build(root: Path, dump: Path, cache: Path) -> dict:
    """Everything the load writes, as hs_games.build returns it; raises Problems if anything is unsettled."""
    cfg = load_config(root)
    index = name_index(common.load_teams(root), college=True)
    decisions = Decisions(cfg["decisions"], index)
    problems, notes, out_seasons, views, dropped = [], [], [], {}, []
    zones, places = {}, {}
    if cfbd.venues_path(cache).is_file():
        zones = cfbd.zones(cfbd.read(cfbd.venues_path(cache)))
        places = cfbd.venue_table(cfbd.read(cfbd.venues_path(cache)))
        places = {k: (cfg["cfbd_venues"].get(n, n), d) for k, (n, d) in places.items()}
    else:
        problems.append("No CFBD venues: run `cfb_games.py fetch` first.")
    coaches = {(t, y): c for t, years in cfg["coaches"].items() for y, c in (years or {}).items()}
    for program in cfg["programs"]:
        team, schema = program["team"], program["schema"]
        name = program.get("cfbd", team)
        legacy = legacy_dump.read_schema(dump, schema)
        for s in seasons(legacy, program.get("from")):
            year = s["yr"]
            path = cfbd.games_path(cache, slug(team), year)
            if not path.is_file():
                problems.append(f"No CFBD games for {team} {year}: run `cfb_games.py fetch` first.")
                continue
            web = web_games(cfbd.read(path), name, year, zones, index, problems, notes, places)
            old = legacy_games(legacy["game"], year, index, cfg["events"], problems, schema)
            pairs, unmatched = pair(old, web)
            matched = {id(w): g for g, w in pairs}
            season_views = [team_view(team, w, matched.get(id(w)), decisions, problems) for w in web]
            season_views += [v for g in unmatched if (v := legacy_only(team, g, decisions, problems, dropped))]
            if not season_views:
                notes.append(f"{team} {year}: no games on CFBD or in the legacy database; no season loaded.")
                continue
            for v in season_views:
                v["season"] = (team, year)
                views.setdefault((v["date"], frozenset((team, v["opponent"]))), []).append(v)
            coach = coaches.pop((team, year), None) or cfg["coach_names"].get(s["head_coach"], s["head_coach"])
            out_seasons.append({"team": team, "year": year, "coach": coach, "legacy": s})
    defer(views)
    games = merge(views, problems)
    known = {name: details for name, details in places.values()}
    apply_extras(games, cfg["games"], {**known, **cfg["venues"]}, index, problems)
    wikipedia_details(root, cfg, games, out_seasons, set(known) | set(cfg["venues"]), index, problems)
    entries = []
    for e in cfg["games"]:
        game = games.get((e["date"], frozenset((resolve(index, e["team"]), resolve(index, e["opponent"])))))
        if game is not None:
            game["event"] = e.get("event", game["event"])
            entries.append((game, e))
    notes += conference_games(games.values())
    for game, e in entries:
        game["conference_game"] = e.get("conference_game", game["conference_game"])
    for s in out_seasons:
        notes += record_notes(
            s["team"], s.pop("legacy"), [g for g in games.values() if (s["team"], s["year"]) in g["seasons"]]
        )
    problems += [
        f"{g['date']} {g['away']} at {g['home']}: a CFBD postseason game with no event; give it one in `games`."
        for g in games.values()
        if g["postseason"] and not g["event"]
    ]
    used = {g["venue"] for g in games.values() if g["venue"]}
    venues = {name: dict(details) for name, details in known.items() if name in used}
    for name, details in cfg["venues"].items():
        details = dict(details or {})
        if "home_team" in details:
            details["home_team"] = resolve(index, details["home_team"])
            if details["home_team"] is None:
                problems.append(f"Venue {name}: home team is not in configs/teams.yaml.")
        venues[name] = details
    problems += [f"Coach for {t} {y}: no such season is imported." for t, y in coaches]
    for s in out_seasons:
        played = {str(g["date"]) for g in games.values() if (s["team"], s["year"]) in g["seasons"]}
        for c in hs_games.coach_list(s["coach"]):
            if c["from"] and c["from"] not in played:
                problems.append(
                    f"Coach {c['name']} for {s['team']} {s['year']}: `from` {c['from']} is no game of the season."
                )
    problems += decisions.unused()
    problems += game_checks.problems(root, cfg["sport"], games.values(), venues)
    if problems:
        raise Problems(problems)
    return {
        "seasons": out_seasons,
        "games": sorted(games.values(), key=lambda g: (g["date"], g["home"])),
        "venues": venues,
        "dropped": sorted(dropped),
        "notes": notes,
        "source": "CFBD",
    }


def conference_games(games) -> list:
    """Clear `conference_game` where CFBD's flag breaks the rule (same conference, regular season, no event); returns notes.

    A game between members of one conference that CFBD doesn't flag is noted
    and left alone: two members can play outside the conference schedule.
    """
    notes = []
    for g in games:
        ours, theirs = g["conferences"]
        same = ours is not None and ours == theirs and not ours.endswith("Independents")
        league = g["event"] is None and not g["postseason"]
        where = f"{g['date']} {g['away']} at {g['home']}"
        if g["conference_game"] and not (same and league):
            why = f"is between {ours} and {theirs}"
            if same:
                why = f"is the {g['event']}" if g["event"] else "is a postseason game"
            notes.append(f"{where}: CFBD calls it a conference game, but it {why}; not counted as one.")
            g["conference_game"] = False
        elif g["conference_game"] is False and same and league:
            notes.append(f"{where}: both teams are in {ours}, but CFBD doesn't call it a conference game.")
    return notes


def record(team: str, games: list) -> tuple:
    """`team`'s official wins and losses in `games`: forfeits as ruled, vacated results not counted."""
    results = [result(g, team) for g in games]
    return results.count("win"), results.count("loss")


def record_notes(team: str, season: dict, games: list) -> list:
    """Notes where a legacy season's stored record, overall or in conference (`cusa_wins`, say), differs from its games."""
    pairs = [("", "wins", "losses", games)]
    conference = [g for g in games if g["conference_game"]]
    pairs += [(f"{k[:-5]} ", k, f"{k[:-5]}_losses", conference) for k in season if k.endswith("_wins") and k != "wins"]
    out = []
    for label, w, lo, subset in pairs:
        stored, derived = (season[w], season.get(lo)), record(team, subset)
        if None not in stored and stored != derived:
            what = "conference games" if label else "games"
            out.append(
                f"{team} {season['yr']}: the legacy database stored {label}{stored[0]}-{stored[1]}; "
                f"the {what} give {derived[0]}-{derived[1]}."
            )
    return out


# ------------------------------------------------------------------ Wikipedia


def titles(program: dict, year: int) -> list:
    """The page titles to try for a program's season, in order."""
    return [t.format(year=year) for t in program.get("wikipedia") or []]


def season_page(cache: Path, program: dict, year: int) -> tuple:
    """(title, wikitext) of the first cached page for the season; (None, None) if none is."""
    for title in titles(program, year):
        text = wikipedia.read(cache, title)
        if text is not None:
            return title, text
    return None, None


def ours(game: dict, team: str) -> dict:
    """An imported game as `team` saw it: opponent, side, scores and results."""
    home = game["home"] == team
    return {
        "opponent": game["away"] if home else game["home"],
        "side": "neutral" if game["neutral"] else ("home" if home else "away"),
        "points_for": game["home_score"] if home else game["away_score"],
        "points_against": game["away_score"] if home else game["home_score"],
        "result": result(game, team),
        "venue": game["venue"],
    }


def name(index: dict, opponent: str) -> str | None:
    """A Wikipedia opponent as a teams.yaml name: a ranking (`No. 7 Alabama`) dropped, en dashes as hyphens."""
    opponent = re.sub(r"^No\.\s*\d+\s+", "", opponent).replace("–", "-")
    return resolve(index, opponent)


def pair_wikipedia(games: list, wiki: list, index: dict, team: str) -> tuple:
    """Match Wikipedia's entries to `team`'s games by opponent, the same date first, else within a week.

    Returns (pairs of game and entry, entries with no game, games with no entry).
    """
    left, pairs, unmatched = list(games), [], []
    for w in wiki:
        opponent = name(index, w["opponent"])
        same = [g for g in left if ours(g, team)["opponent"] == opponent]
        exact = [g for g in same if g["date"] == w["date"]]
        near = sorted(
            (g for g in same if w["date"] and abs((g["date"] - w["date"]).days) <= 7),
            key=lambda g: abs((g["date"] - w["date"]).days),
        )
        found = (exact or near or [None])[0]
        if found is None:
            unmatched.append(w)
        else:
            left.remove(found)
            pairs.append((found, w))
    return pairs, unmatched, left


def same_name(a: str | None, b: str | None) -> bool:
    """Two names alike once dashes are hyphens and case is ignored."""
    return a is not None and b is not None and a.replace("–", "-").lower() == b.replace("–", "-").lower()


def wikipedia_details(
    root: Path, cfg: dict, games: dict, seasons: list, known: set, index: dict, problems: list
) -> None:
    """Give a game what CFBD lacks and its Wikipedia season page has, where a program has `wikipedia` titles: a stadium, overtimes.

    Where both give a number of overtimes they must agree, or a `games`
    entry's `overtimes` settle it. CFBD has no line scores before 2001, so
    a game then has its overtimes from Wikipedia, or none recorded.

    The stadium is found by `wikipedia_venues` (Wikipedia's name, or its
    link, to a venue name), else by a venue of the same name, dashes aside.
    One it can't place is a problem.
    """
    cache = root / wikipedia.CACHE
    mapping = cfg.get("wikipedia_venues") or {}
    for program in cfg["programs"]:
        if not program.get("wikipedia"):
            continue
        team = program["team"]
        names = {**index, **{k: resolve(index, v) for k, v in (program.get("wikipedia_names") or {}).items()}}
        for season in [s for s in seasons if s["team"] == team]:
            _, text = season_page(cache, program, season["year"])
            if text is None:
                continue
            mine = [g for g in games.values() if (team, season["year"]) in g["seasons"]]
            pairs, _, _ = pair_wikipedia(mine, wikipedia.schedule(text, season["year"]), names, team)
            for g, w in pairs:
                if g["overtimes"] is None and w["overtimes"]:
                    g["overtimes"] = w["overtimes"]
                elif None not in (g["overtimes"], w["overtimes"]) and g["overtimes"] != w["overtimes"]:
                    if not g.get("overtimes_settled"):
                        problems.append(
                            f"{game_checks.named(g)}: overtimes are {g['overtimes']} on CFBD, {w['overtimes']} on "
                            "Wikipedia; settle it with `overtimes` in `games`."
                        )
                if g["venue"] or not w["stadium"]:
                    continue
                keys = [k for k in (w["stadium_link"], w["stadium"]) if k]
                found = next((mapping[k] for k in keys if k in mapping), None)
                found = found or next((v for k in keys for v in sorted(known) if same_name(k, v)), None)
                if found is None:
                    problems.append(
                        f"{g['date']} {g['away']} at {g['home']}: Wikipedia's stadium {keys[0]!r} ({w['city']}) "
                        "is no venue; add it to `wikipedia_venues` or `venues`."
                    )
                else:
                    g["venue"] = found


def rehome(conn, root: Path, cfg: dict) -> int:
    """Move a college game's opponent appearance from a Mississippi high school to the college team of that name.

    Before college schedules preferred a college team's alias, "Louisville"
    in a Mississippi State game was recorded as the high school Louisville;
    each such appearance moves to the Louisville Cardinals, so the load
    finds the game. Returns how many moved.
    """
    teams = common.load_teams(root)
    index = name_index(teams, college=True)
    pairs = [(name, index[name]) for name, entry in teams.items() if entry["mshs"] and index[name] != name]
    tracked = [p["team"] for p in cfg["programs"]]
    moved = 0
    with conn.cursor() as cur:
        for school, college in pairs:
            cur.execute(
                "UPDATE appearances a SET team_id = (SELECT id FROM teams WHERE name = %s) "
                "FROM teams t WHERE t.id = a.team_id AND t.name = %s AND (SELECT id FROM teams WHERE name = %s) IS NOT NULL "
                "AND EXISTS (SELECT 1 FROM appearances x JOIN teams xt ON xt.id = x.team_id "
                "WHERE x.game_id = a.game_id AND xt.name = ANY(%s))",
                (college, school, college, tracked),
            )
            moved += cur.rowcount
    return moved


def report(result: dict, log=print) -> None:
    """Print what an import would write, and the notes."""
    hs_games.report(result, log)
    events = sorted({(g["event"]) for g in result["games"] if g["event"]})
    log(f"  {sum(1 for g in result['games'] if g['event'])} game(s) at an event: {', '.join(events) or 'none'}.")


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
    cache = root / cfbd.CACHE
    try:
        cfg = load_config(root)
        if args.command == "fetch":
            n = cfbd.fetch(cache, wanted(cfg, dump))
            print(f"Fetched {n} response(s); the rest were already cached in {cfbd.CACHE.as_posix()}/.")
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
        try:
            counts = {"appearances moved off a high school": rehome(conn, root, cfg)}
            counts |= hs_games.load(conn, root, result, cfg["sport"])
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
