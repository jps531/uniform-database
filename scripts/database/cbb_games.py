#!/usr/bin/env python3
"""
Import college basketball games: the media guide's and CollegeBasketballData's schedules, checked against the legacy database.

    uv run scripts/database/cbb_games.py fetch --dump DIR            # the guide and CBBD responses into cache/
    uv run scripts/database/cbb_games.py check --dump DIR            # match, settle, report; writes nothing
    uv run scripts/database/cbb_games.py load --dump DIR             # dry run against the database
    uv run scripts/database/cbb_games.py load --dump DIR --apply     # write

WHAT. configs/imports/cbb_basketball.yaml names the programs. Every season
the legacy database has is imported with its full schedule (so
`schedule_complete` is true and the record is derived), its head coach,
and every game once. A season is keyed by the year it began (1962 for
1962-63) and labelled `1962-63`.

SOURCES. A program's `guide` is its media guide: a PDF whose year-by-year
pages list every game of every season (media_guide.py). Seasons that began
in or before `guide.through` come from the guide; later ones from
CollegeBasketballData (cbbd.py), CBBD's season being the year a season
ends. Both are cached under cache/, gitignored.

MATCHING. As cfb_games.py does: each legacy game is matched to a source game
of the same season and opponent, by date, else the nearest within a week,
else the same score. A difference in date, score or side, or a legacy game
the source doesn't have, needs a decision in the config (`keep: legacy` or
`keep: source`); an unsettled difference, an unused decision or a name
missing from configs/teams.yaml stops the import and is listed.

FROM THE SOURCE: the date, the side (at a neutral site, CBBD's designated
home team, or the opponent for the guide), the neutral-site flag, both
scores, overtimes, whether it was a conference game (the guide's `[SEC]`,
CBBD's flag) and, from CBBD, the venue. FROM THE LEGACY DATABASE: the event
and round, from its `type` as the config's `types` names them
(`SECT Quarterfinals` is the SEC Tournament's Quarterfinals); a type it
doesn't name stops the import. A postseason game the legacy database
doesn't have needs a `games` entry giving its `event` and `round`. A game
at an event never counts in the conference record. A conference flag the
legacy type contradicts is a note.

RULINGS. The guide marks each win since vacated (`[V]`), in every season it
covers, CBBD's included: each becomes the team's official result
`vacated`, with the ruling the config's `vacated` gives for that season;
a season with a mark and no ruling stops the import. `games` entries can
also add rulings, as for football.

NOT PLAYED. A CBBD game postponed and never made up, or still scheduled, is
left out with a note. A cancelled one is loaded only with a `cancelled`
entry (`team`, `date`, `note`, and `event` and `round` if it had them): a
game with status `cancelled`, no scores and, where its opponent was never
known, no opponent.

COACHES. A season's head coach is the legacy database's, or the config's
`coaches` where it has one (a list, as cfb_games.py takes, for a season
with a change).

LOAD. hs_games.load writes it all, in one transaction, dry-run until
--apply; a rerun updates the same games and keeps what was worn in them.
The database is DATABASE_URL, or --database-url. The dump folder (`--dump`)
is the legacy database's mysqldump files, which stay on the Mac; CBBD's key
is CBBD_API_KEY.
"""

import argparse
import re
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "publish"))

import cbbd  # noqa: E402
import cfb_games  # noqa: E402
import common  # noqa: E402
import hs_games  # noqa: E402
import legacy_dump  # noqa: E402
import media_guide  # noqa: E402
from hs_games import Decisions, apply_extras, merge, name_index, pair, resolve  # noqa: E402
from pg import Problems, connect, database_url  # noqa: E402
from publish import slug  # noqa: E402

CONFIG = Path("configs/imports/cbb_basketball.yaml")
GUIDE_CACHE = Path("cache/guides")
SIDES = {"home": "home", "road": "away", "neutral": "neutral"}
FIELDS = ("score", "date", "side", "missing")
TOURNAMENT_NOTE = re.compile(r"\bSEC\b.*\bTOURNAMENT\b", re.I)


# ------------------------------------------------------------------ config


def load_config(root: Path) -> dict:
    """The import config, with its optional sections defaulted and decisions checked."""
    cfg = common.load_yaml(root / CONFIG)
    for d in cfg.get("decisions") or []:
        if d.get("field") not in FIELDS or d.get("keep") not in ("legacy", "source"):
            raise Problems([f"Decision {d}: `field` must be one of {', '.join(FIELDS)}, `keep` legacy or source."])
    for key in ("decisions", "games", "cancelled"):
        cfg[key] = cfg.get(key) or []
    for key in ("types", "venues", "coaches", "vacated"):
        cfg[key] = cfg.get(key) or {}
    for name, details in cfg["venues"].items():
        if not set(details or {}) <= hs_games.VENUE_KEYS:
            raise Problems([f"Venue {name}: keys must be among {', '.join(sorted(hs_games.VENUE_KEYS))}."])
    for kind, entry in cfg["types"].items():
        if entry is not None and set(entry) - {"event", "round", "conference_game"}:
            raise Problems([f"Type {kind!r}: keys must be among conference_game, event and round."])
    return cfg


def season_start(yr: str) -> int:
    """The year a legacy season (`62-1963`, `19-2020`) began."""
    return int(yr.split("-")[1]) - 1


def label(start: int) -> str:
    """A season's label: `1962-63`, `1999-00`."""
    return f"{start}-{(start + 1) % 100:02d}"


def wanted(cfg: dict, dump: Path) -> list:
    """(CBBD team name, team slug, CBBD season) for every season the import takes from CBBD."""
    out = []
    for program in cfg["programs"]:
        legacy = legacy_dump.read_schema(dump, program["schema"])
        through = program["guide"]["through"]
        for s in legacy["season"]:
            start = season_start(s["yr"])
            if start > through:
                out.append((program.get("cbbd", program["team"]), slug(program["team"]), start + 1))
    return sorted(out)


def guide(root: Path, program: dict, problems: list) -> dict:
    """{start year: season} from the program's cached media guide; a problem, and nothing, if it isn't cached."""
    spec = program["guide"]
    pdf = media_guide.pdf_path(root / GUIDE_CACHE, spec["url"])
    if not pdf.is_file():
        problems.append(f"No media guide for {program['team']}: run `cbb_games.py fetch` first.")
        return {}
    seasons, found = media_guide.parse(media_guide.text(pdf, *spec["pages"]))
    problems += found
    return seasons


# ------------------------------------------------------------------ building


def legacy_games(rows: list, start: int, index: dict, types: dict, problems: list, schema: str) -> list:
    """One season's legacy games: the opponent resolved, the location read as a side, the type as an event and round."""
    out = []
    for r in rows:
        if season_start(r["yr"]) != start:
            continue
        opponent = resolve(index, r["opponentName"].replace("&amp;", "&"))
        if opponent is None:
            problems.append(
                f"{schema} game {r['gameID']}: opponent {r['opponentName']!r} is not in configs/teams.yaml."
            )
            continue
        if r["type"] not in types:
            problems.append(f"{schema} game {r['gameID']}: type {r['type']!r} is not one of `types`.")
            continue
        kind = types[r["type"]] or {}
        out.append(
            {
                "id": r["gameID"],
                "schema": schema,
                "name": r["opponentName"],
                "date": date.fromisoformat(r["gameday"]),
                "opponent": opponent,
                "score": (r["points_for"], r["points_against"]),
                "side": SIDES.get(r["location"] or ""),
                "event": kind.get("event"),
                "round": kind.get("round"),
                "conference_game": kind.get("conference_game"),
            }
        )
    return out


def guide_games(season: dict, team: str, source: str, index: dict, problems: list) -> list:
    """One guide season's games, the opponent resolved; each game's `source` is the guide's sources.yaml key."""
    out = []
    for g in season["games"]:
        opponent = resolve(index, g["opponent"])
        if opponent is None:
            problems.append(
                f"Media guide {team} {season['label']}: opponent {g['opponent']!r} is not in configs/teams.yaml."
            )
            continue
        out.append({**g, "opponent": opponent, "venue": None, "notes": g["heading"], "source": source})
    return out


def cbbd_games(response: list, name: str, team: str, index: dict, problems: list, notes: list, cancelled: list) -> list:
    """One CBBD season's games as `name` played them, the opponent resolved.

    A final game is kept; a postponed or scheduled one is left out with a
    note; a cancelled one is set aside in `cancelled`.
    """
    out = []
    for w in cbbd.parse(response, name):
        if w["status"] == "cancelled":
            cancelled.append(w)
            continue
        if w["status"] != "final":
            notes.append(f"{team} {w['date']} vs. {w['opponent']}: {w['status']} on CBBD; not loaded.")
            continue
        opponent = resolve(index, w["opponent"])
        if opponent is None:
            problems.append(f"CBBD {team} {w['date']}: opponent {w['opponent']!r} is not in configs/teams.yaml.")
            continue
        postseason = w["postseason"] or bool(TOURNAMENT_NOTE.search(w["notes"] or ""))
        out.append({**w, "opponent": opponent, "postseason": postseason, "vacated": False, "source": "cbbd"})
    return out


def team_view(team: str, w: dict, g: dict | None, decisions: Decisions, problems: list, notes: list) -> dict:
    """One game as `team` played it: the source's, with the legacy event and round, and each difference settled."""
    view = {
        "team": team,
        "opponent": w["opponent"],
        "date": w["date"],
        "side": w["side"],
        "neutral": w["neutral"],
        "score": (w["points_for"], w["points_against"]),
        "forfeit": False,
        "overtimes": w["overtimes"],
        "conference_game": w["conference_game"],
        "postseason": w["postseason"],
        "heading": w["notes"],
        "event": None,
        "sub_event": None,
        "round": None,
        "site": None,
        "venue": w["venue"],
        "city": w.get("city"),
        "state": w.get("state"),
        "legacy": [],
        "source": w["source"],
    }
    if g is None:
        return view
    view["legacy"] = [(g["schema"], g["id"], g["name"])]
    view["event"], view["round"] = g["event"], g["round"]
    if g["conference_game"] is not None and g["event"] is None and g["conference_game"] != w["conference_game"]:
        notes.append(
            f"{team} {w['date']} vs. {w['opponent']}: the legacy database "
            f"{'calls' if g['conference_game'] else 'does not call'} it a conference game; the source "
            f"{'does' if w['conference_game'] else 'does not'}."
        )
    for field, (old, new) in cfb_games.differences(g, w).items():
        keep = decisions.keep(team, g["date"], g["opponent"], field)
        if keep is None:
            where = "CBBD" if w["source"] == "cbbd" else "the guide"
            problems.append(
                f"{team} {g['date']} vs. {g['opponent']}: {field} is {old} in the legacy database, {new} in {where}."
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


def legacy_only(team: str, g: dict, decisions: Decisions, problems: list, dropped: list, source: str) -> None:
    """A legacy game the source doesn't have: a problem unless a `missing` decision of `source` drops it.

    Every source here has every game of its seasons, so a legacy game it
    lacks is a mistake in the legacy database, never one to keep.
    """
    keep = decisions.keep(team, g["date"], g["opponent"], "missing")
    if keep != "source":
        problems.append(f"{team} {g['date']} vs. {g['opponent']}: in the legacy database, not in {source}.")
        return
    dropped.append((g["schema"], g["id"], g["name"]))


def cancelled_game(team: str, w: dict, entries: list, index: dict, season: tuple, problems: list) -> dict | None:
    """A CBBD game cancelled before it was played, as its `cancelled` entry describes it; a problem without one."""
    entry = next((e for e in entries if e["date"] == w["date"] and resolve(index, e["team"]) == team), None)
    if entry is None:
        problems.append(f"{team} {w['date']} vs. {w['opponent']}: cancelled on CBBD; give it a `cancelled` entry.")
        return None
    entry["used"] = True
    opponent = resolve(index, w["opponent"])
    home, away = (team, opponent) if w["side"] == "home" or opponent is None else (opponent, team)
    return {
        "date": w["date"], "home": home, "away": away, "home_score": None, "away_score": None,
        "neutral": w["neutral"], "status": "cancelled", "note": entry["note"], "played": True, "forfeit": False,
        "ruling": None, "official": {}, "conference_game": False, "overtimes": None, "event": entry.get("event"),
        "sub_event": None, "round": entry.get("round"), "site": None, "venue": None, "postseason": True,
        "legacy": [], "seasons": [season], "source": "cbbd",
    }  # fmt: skip


def season_views(root, cfg, program, start, legacy, guide_seasons, cache, index, decisions, out) -> list:
    """Every view of one season's games, from its source and the legacy database; collects problems and notes in `out`."""
    team, schema = program["team"], program["schema"]
    problems, notes = out["problems"], out["notes"]
    if start <= program["guide"]["through"]:
        if start not in guide_seasons:
            problems.append(f"Media guide {team}: no season {label(start)}.")
            return []
        source = program["guide"]["source"]
        web, where = guide_games(guide_seasons[start], team, source, index, problems), "the guide"
    else:
        path = cbbd.games_path(cache, slug(team), start + 1)
        if not path.is_file():
            problems.append(f"No CBBD games for {team} {label(start)}: run `cbb_games.py fetch` first.")
            return []
        found = []
        name = program.get("cbbd", team)
        web, where = cbbd_games(cbbd.read(path), name, team, index, problems, notes, found), "CBBD"
        out["cancelled"] += [cancelled_game(team, w, cfg["cancelled"], index, (team, start), problems) for w in found]
    old = legacy_games(legacy["game"], start, index, cfg["types"], problems, schema)
    pairs, unmatched = pair(old, web)
    matched = {id(w): g for g, w in pairs}
    views = [team_view(team, w, matched.get(id(w)), decisions, problems, notes) for w in web]
    for g in unmatched:
        legacy_only(team, g, decisions, problems, out["dropped"], where)
    return views


def build(root: Path, dump: Path, cache: Path) -> dict:
    """Everything the load writes, as hs_games.build returns it; raises Problems if anything is unsettled."""
    cfg = load_config(root)
    index = name_index(common.load_teams(root), college=True)
    decisions = Decisions(cfg["decisions"], index)
    out = {"problems": [], "notes": [], "dropped": [], "cancelled": []}
    problems, notes, seasons, views, vacated = out["problems"], out["notes"], [], {}, {}
    coaches = {(t, y): c for t, years in cfg["coaches"].items() for y, c in (years or {}).items()}
    for program in cfg["programs"]:
        team = program["team"]
        legacy = legacy_dump.read_schema(dump, program["schema"])
        guide_seasons = guide(root, program, problems)
        for start, s in guide_seasons.items():
            for g in s["games"]:
                if g["vacated"]:
                    vacated[(team, g["date"])] = start
        for s in sorted(legacy["season"], key=lambda s: season_start(s["yr"])):
            start = season_start(s["yr"])
            for v in season_views(root, cfg, program, start, legacy, guide_seasons, cache, index, decisions, out):
                v["season"] = (team, start)
                views.setdefault((v["date"], frozenset((team, v["opponent"]))), []).append(v)
            coach = coaches.pop((team, start), None) or s["head_coach"]
            seasons.append({"team": team, "year": start, "label": label(start), "coach": coach, "legacy": s})
    games = merge(views, problems)
    venues = {}
    for g in games.values():
        if g["venue"]:
            venues.setdefault(g["venue"], {"city": g["city"], "state": g["state"]})
    apply_extras(games, cfg["games"], {**venues, **cfg["venues"]}, index, problems)
    events(games, cfg["games"], index, problems)
    rule_vacated(games, vacated, cfg["vacated"], problems)
    problems += [
        f"Cancelled entry for {e['team']} {e['date']} matches no cancelled CBBD game."
        for e in cfg["cancelled"]
        if not e.pop("used", False)
    ]
    for s in seasons:
        mine = [g for g in games.values() if (s["team"], s["year"]) in g["seasons"]]
        notes += cfb_games.record_notes(s["team"], s.pop("legacy"), mine)
    for name, details in cfg["venues"].items():
        details = dict(details or {})
        if "home_team" in details:
            details["home_team"] = resolve(index, details["home_team"])
            if details["home_team"] is None:
                problems.append(f"Venue {name}: home team is not in configs/teams.yaml.")
        venues[name] = details
    problems += [f"Coach for {t} {y}: no such season is imported." for t, y in coaches]
    problems += decisions.unused()
    if problems:
        raise Problems(problems)
    every = list(games.values()) + [c for c in out["cancelled"] if c]
    return {
        "seasons": seasons,
        "games": sorted(every, key=lambda g: (g["date"], g["home"])),
        "venues": venues,
        "dropped": sorted(out["dropped"]),
        "notes": notes,
        "source": "the media guide or CBBD",
    }


def events(games: dict, entries: list, index: dict, problems: list) -> None:
    """Give each game its `games` entry's event and round; then a postseason game with no event is a problem.

    A game at an event is never a conference game.
    """
    for e in entries:
        game = games.get((e["date"], frozenset((resolve(index, e["team"]), resolve(index, e["opponent"])))))
        if game is not None:
            game["event"] = e.get("event", game["event"])
            game["round"] = e.get("round", game["round"])
    for g in games.values():
        if g["postseason"] and not g["event"]:
            heading = f" (the guide's heading: {g['heading']})" if g["heading"] else ""
            problems.append(
                f"{g['date']} {g['away']} at {g['home']}: a postseason game with no event{heading}; "
                "give it an `event` and `round` in `games`."
            )
        if g["event"]:
            g["conference_game"] = False


def rule_vacated(games: dict, vacated: dict, rulings: dict, problems: list) -> None:
    """Make each win the guide marks `[V]` the team's official `vacated`, with its season's ruling."""
    by_day = {(t, g["date"]): g for g in games.values() for t in (g["home"], g["away"])}
    for (team, day), start in sorted(vacated.items()):
        game = by_day.get((team, day))
        if start not in rulings:
            problems.append(
                f"The guide marks {team}'s {day} win vacated; give its season ({label(start)}) a `vacated` ruling."
            )
        elif game is None:
            problems.append(f"The guide marks {team}'s {day} win vacated, but no game of that day is imported.")
        else:
            game["official"][team] = "vacated"
            game["ruling"] = rulings[start]


def report(result: dict, log=print) -> None:
    """Print what an import would write, and the notes."""
    hs_games.report(result, log)
    events = sorted({g["event"] for g in result["games"] if g["event"]})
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
    cache = root / cbbd.CACHE
    try:
        cfg = load_config(root)
        if args.command == "fetch":
            guides = sum(media_guide.fetch(root / GUIDE_CACHE, p["guide"]["url"]) for p in cfg["programs"])
            n = cbbd.fetch(cache, wanted(cfg, dump))
            print(f"Fetched {guides} guide(s) and {n} CBBD response(s); the rest were already cached.")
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
            counts = hs_games.load(conn, root, result, cfg["sport"])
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
