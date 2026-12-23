#!/usr/bin/env python3
"""
Import a program's games from a config that lists every one: the owner's own records, with no other source to match.

    uv run scripts/database/listed_games.py check                      # read and check the config; writes nothing
    uv run scripts/database/listed_games.py load                       # dry run against the database
    uv run scripts/database/listed_games.py load --apply               # write
    uv run scripts/database/listed_games.py check --config configs/imports/hs_baseball.yaml

THE CONFIG (default configs/imports/hs_baseball.yaml): a `sport`, and
`programs`, each with its `team`, `source` (its configs/sources.yaml key),
`seasons`, and optionally `level: high_school` (a name both a high school
and a college have is the high school) and `event`, the event of every game
that doesn't give its own. A season, by the year it began, has:

    record   [wins, losses] or [wins, losses, ties], for a season that keeps only some of its games: it is stored,
             and the season isn't complete. Without it every game is listed, and the record is derived.
    coach    a name, or a list as hs_games.coach_list reads it
    games    each {date, opponent, side, score} and optionally the rest of GAME_KEYS

`score` is the team's own first. `side` is home or away; with `neutral:
true`, or a `venue` neither team calls home, it is the designated one. A
doubleheader's games are `game: 1` and `game: 2`. `innings` is left out for
a regulation game; `checked` names the game_checks.CHECKS a person confirmed.

CHECKS. A key misspelled, an opponent not in configs/teams.yaml, two entries
for one game, a doubleheader numbered wrong, more wins, losses or ties than
the season's record, and everything game_checks.py looks for. All of them
stop the import and are listed.

LOAD. hs_games.load, in one transaction; without --apply it is rolled back
after the counts are printed. The database is DATABASE_URL, or
--database-url.
"""

import argparse
import sys
from collections import Counter
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))

import common  # noqa: E402
import game_checks  # noqa: E402
import hs_games  # noqa: E402
from hs_games import name_index, resolve  # noqa: E402
from pg import Problems, connect, database_url  # noqa: E402

CONFIG = Path("configs/imports/hs_baseball.yaml")
PROGRAM_KEYS = {"team", "level", "source", "event", "seasons"}
SEASON_KEYS = {"record", "coach", "games"}
NEEDED = {"date", "opponent", "side", "score"}
GAME_KEYS = NEEDED | {
    "game", "neutral", "venue", "innings", "scheduled_innings", "overtimes", "status", "event", "sub_event", "round",
    "conference_game", "note", "checked",
}  # fmt: skip


def unknown_keys(where: str, entry: dict, allowed: set) -> list:
    """A problem naming the keys of `entry` that aren't `allowed`, or none."""
    extra = sorted(set(entry) - allowed)
    return [f"{where}: unknown {', '.join(extra)}."] if extra else []


def read_game(e: dict, team: str, year: int, program: dict, index: dict, registry: dict, problems: list) -> dict | None:
    """One listed game as hs_games.load takes it; None, with a problem, for one that can't be read."""
    where = f"{team} {e.get('date')} vs. {e.get('opponent')}"
    wrong = unknown_keys(where, e, GAME_KEYS)
    if missing := sorted(NEEDED - set(e)):
        wrong.append(f"{where}: no {', '.join(missing)}.")
    elif not (isinstance(e["date"], date) and isinstance(e["score"], list) and len(e["score"]) == 2):
        wrong.append(f"{where}: give a date, and a score as [ours, theirs].")
    elif e["side"] not in ("home", "away"):
        wrong.append(f"{where}: side {e['side']!r} is not home or away.")
    elif resolve(index, e["opponent"]) is None:
        wrong.append(f"{where}: the opponent is not in configs/teams.yaml.")
    wrong += [
        f"{where}: `checked` {c!r} is not one of {', '.join(game_checks.CHECKS)}."
        for c in e.get("checked") or []
        if c not in game_checks.CHECKS
    ]
    if wrong:
        problems += wrong
        return None
    opponent, (us, them) = resolve(index, e["opponent"]), e["score"]
    ours, theirs = {"name": team, "score": us}, {"name": opponent, "score": them}
    home, away = (ours, theirs) if e["side"] == "home" else (theirs, ours)
    known = registry.get(common.venue_index(registry).get(e.get("venue")), {})
    elsewhere = bool(known) and not {team, opponent} & set(known["home"])
    return {
        "date": e["date"],
        "game_of_day": e.get("game"),
        "home": home["name"],
        "away": away["name"],
        "home_score": home["score"],
        "away_score": away["score"],
        "neutral": e.get("neutral", elsewhere),
        "venue": e.get("venue"),
        "status": e.get("status", "final"),
        "event": e.get("event", program.get("event")),
        "seasons": [(team, year)],
        "source": program["source"],
        "forfeit": False,
        "played": True,
        "ruling": None,
        "official": {},
        "legacy": [],
        **{k: e.get(k) for k in ("innings", "scheduled_innings", "overtimes", "sub_event", "round", "note", "checked")},
        "conference_game": e.get("conference_game", False if e.get("event", program.get("event")) else None),
    }


def record_problems(team: str, year: int, record: list | None, games: list) -> list:
    """What is wrong with a season's `record`: malformed, or fewer wins, losses or ties than its listed final games."""
    if record is None:
        return []
    if not (isinstance(record, list) and len(record) in (2, 3) and all(type(n) is int for n in record)):
        return [f"{team} {year}: `record` is [wins, losses] or [wins, losses, ties], not {record!r}."]
    results = Counter(hs_games.result(g, team) for g in games if g["status"] == "final")
    return [
        f"{team} {year}: the record has {n} {kind}(s), but the games listed have {results[kind]}."
        for kind, n in zip(("win", "loss", "tie"), [*record, 0], strict=False)
        if results[kind] > n
    ]


def number_problems(team: str, games: list) -> list:
    """What is wrong with `team`'s days: two entries for one game, or a doubleheader not numbered 1 and 2."""
    days = {}
    for g in games:
        days.setdefault(g["date"], []).append(g["game_of_day"])
    return [
        f"{team} {day}: {len(numbers)} game(s) listed, numbered {', '.join(map(str, numbers))}."
        for day, numbers in sorted(days.items())
        if numbers != ([None] if len(numbers) == 1 else [1, 2])
    ]


def build(root: Path, config: Path = CONFIG) -> dict:
    """Everything the load writes, as hs_games.build returns it, with its "sport"; raises Problems if anything is wrong."""
    cfg = common.load_yaml(root / config)
    teams, registry = common.load_teams(root), common.load_venues(root)
    problems, seasons, games = [], [], []
    for program in cfg["programs"]:
        index = name_index(teams, college=program.get("level") != "high_school")
        team = resolve(index, program["team"])
        problems += unknown_keys(program["team"], program, PROGRAM_KEYS)
        if team is None or "source" not in program:
            problems.append(f"{program['team']}: give a team in configs/teams.yaml, and its `source`.")
            continue
        for year, season in program["seasons"].items():
            problems += unknown_keys(f"{team} {year}", season, SEASON_KEYS)
            read = [read_game(e, team, year, program, index, registry, problems) for e in season["games"]]
            mine = [g for g in read if g is not None]
            wrong = record_problems(team, year, season.get("record"), mine)
            problems += wrong + number_problems(team, mine)
            entry = {"team": team, "year": year, "label": str(year), "coach": season.get("coach")}
            if season.get("record") is not None and not wrong:
                wins, losses, *ties = season["record"]
                entry["record"] = {"wins": wins, "losses": losses, "ties": ties[0] if ties else 0}
            seasons.append(entry)
            games += mine
    problems += game_checks.problems(root, cfg["sport"], games, {})
    if problems:
        raise Problems(problems)
    ordered = sorted(games, key=lambda g: (g["date"], g["game_of_day"] or 0, g["home"]))
    return {"sport": cfg["sport"], "seasons": seasons, "games": ordered, "venues": {}, "dropped": [], "source": None}


def report(result: dict, log=print) -> None:
    """Print how many seasons and games, by team, and what came of them."""
    for team in sorted({s["team"] for s in result["seasons"]}):
        mine = [g for g in result["games"] if team in {t for t, _ in g["seasons"]}]
        won = Counter(hs_games.result(g, team) for g in mine if g["status"] == "final")
        seasons = sum(s["team"] == team for s in result["seasons"])
        log(
            f"{team} {result['sport']}: {seasons} season(s), {len(mine)} game(s): {won['win']}-{won['loss']}-{won['tie']},"
        )
        log(f"  and {sum(g['status'] != 'final' for g in mine)} not finished that day.")


def main(argv=None, connector=connect) -> int:
    """Parse arguments and run check or load; returns the exit status."""
    parser = argparse.ArgumentParser(
        description=__doc__.split("\n\n")[1], formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("command", choices=("check", "load"))
    parser.add_argument("--config", type=Path, default=CONFIG, help=f"the games (default: {CONFIG.as_posix()})")
    parser.add_argument("--database-url", help="for load: the database (default: DATABASE_URL)")
    parser.add_argument("--apply", action="store_true", help="for load: commit, rather than roll back")
    common.add_root_arg(parser)
    args = parser.parse_args(argv)
    root = common.root_from(args)
    try:
        result = build(root, args.config)
    except Problems as e:
        print(f"{len(e.lines)} problem(s) to settle in {args.config.as_posix()} or configs/teams.yaml:")
        for line in e.lines:
            print(f"  {line}")
        return 1
    report(result)
    if args.command == "check":
        return 0
    with connector(database_url(args)) as conn:
        for k, v in hs_games.load(conn, root, result, result["sport"]).items():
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
