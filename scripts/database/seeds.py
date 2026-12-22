#!/usr/bin/env python3
"""
Record each team's seeds in its tournament games: a reviewed list of seeds, put on the games in Postgres.

    uv run scripts/database/seeds.py check                                     # the config alone; writes nothing
    uv run scripts/database/seeds.py load --config configs/imports/baseball_seeds.yaml          # dry run
    uv run scripts/database/seeds.py load --config configs/imports/baseball_seeds.yaml --apply  # write

WHAT. A config lists one sport's tournaments, each an `event` (as
`games.event` has it) and a `season` (the year it began), with its seeds
by kind (`appearance_seeds` in docs/schema.md):

    tournament: {team: seed}             the whole field, the event's one kind of seed
    national:   {team: seed}             the whole field's seeds beside a regional's
    regional:   {group: {team: seed}}    one regional or region of an NCAA tournament
    region:     {group: {team: seed}}    a high school's finish in its region
    division:   {group: {team: seed}}    its division of a conference, each seeded apart
    world_series: {team: seed}           the teams at the College World Series, seeded anew there

A seed is given to that team in every game of the tournament the database
has, so both sides of a game get theirs; a `world_series` seed only in the
College World Series' own games (its `games.sub_event`). A tournament that seeded no one
is `unseeded: true`, and `unseeded: [team, …]` names the teams with no seed
in one that seeded others. `unknown: [team, …]` names teams whose seed was
not found: they load no seed, and are listed each time.

CHECKS. Every team must be in configs/teams.yaml (an alias is accepted; a
name a high school shares is the college's, except in a tournament with
`region` seeds), a tournament listed once, a team once in each kind, and a
seed a whole number above 0. The load stops on a tournament with no game,
and on a team with a game in a listed tournament that is given no seed of
any kind and isn't in `unseeded` or `unknown`: a missing seed is never
passed over. Tournaments the database has games of and the config doesn't
list are reported.

LOAD. One transaction, after the games are loaded. The seeds of every game
in a listed tournament are the config's: a rerun replaces them. Without
--apply the transaction is rolled back after the counts are printed. The
database is DATABASE_URL, or --database-url.
"""

import argparse
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))

import common  # noqa: E402
from hs_games import name_index, resolve  # noqa: E402
from pg import Problems, connect, database_url  # noqa: E402

CONFIG = Path("configs/imports/baseball_seeds.yaml")
FIELD = ("tournament", "national", "world_series")  # {team: seed}
GROUPED = ("regional", "region", "division")  # {group: {team: seed}}
WORLD_SERIES = "College World Series"  # the sub_event whose games carry a world_series seed
KEYS = {"event", "season", "unseeded", "unknown", *FIELD, *GROUPED}


# ------------------------------------------------------------------ config


def seed_lists(entry: dict) -> list:
    """A tournament's seeds as [(kind, group or None, {team: seed}), …]."""
    out = [(kind, None, entry[kind] or {}) for kind in FIELD if kind in entry]
    return out + [(kind, group, seeds or {}) for kind in GROUPED for group, seeds in (entry.get(kind) or {}).items()]


def load_config(root: Path, path: Path = CONFIG) -> dict:
    """The config as {"sport", "tournaments": {(event, season): {"seeds": {team: [(kind, seed, group), …]}, "none", "unknown", "unseeded"}}}.

    Team names are resolved to their teams.yaml names. Raises Problems,
    listing everything wrong together.
    """
    cfg = common.load_yaml(root / path)
    teams = common.load_teams(root)
    indexes = {college: name_index(teams, college=college) for college in (True, False)}
    problems, out = [], {}
    for entry in cfg["tournaments"]:
        event, season = entry.get("event"), entry.get("season")
        name = f"{season} {event}"
        if not isinstance(event, str) or type(season) is not int or not set(entry) <= KEYS:
            problems.append(f"{name}: give an event, a season and seeds by kind ({', '.join((*FIELD, *GROUPED))}).")
            continue
        if (event, season) in out:
            problems.append(f"{name} is listed twice.")
            continue

        index = indexes["region" not in entry]  # a high school's name loses to a college's in a college event

        def team(said: str, name: str = name, index: dict = index) -> str:
            """The teams.yaml name `said` stands for; a problem if there is none."""
            found = resolve(index, said)
            if found is None:
                problems.append(f"{name}: {said!r} is not in configs/teams.yaml.")
            return found or said

        seeds, given = {}, Counter()
        for kind, group, listed in seed_lists(entry):
            for said, seed in listed.items():
                t = team(said)
                given[(kind, t)] += 1
                if type(seed) is not int or seed < 1:
                    problems.append(f"{name}: {said}'s {kind} seed {seed!r} is not a whole number above 0.")
                seeds.setdefault(t, []).append((kind, seed, group))
        problems += [f"{name}: {t} has two {kind} seeds." for (kind, t), n in given.items() if n > 1]
        unseeded = entry.get("unseeded") or []
        everyone = unseeded is True
        none = set() if everyone else {team(t) for t in unseeded}
        unknown = {team(t) for t in entry.get("unknown") or []}
        problems += [
            f"{name}: {t} has a seed, and is listed without one." for t in sorted((none | unknown) & set(seeds))
        ]
        if everyone and seeds:
            problems.append(f"{name}: is unseeded, but gives seeds.")
        if not (everyone or seeds or unknown):
            problems.append(f"{name}: gives no seeds; say `unseeded: true` if it had none.")
        out[(event, season)] = {"seeds": seeds, "none": none, "unknown": unknown, "unseeded": everyone}
    if problems:
        raise Problems(problems)
    return {"sport": cfg["sport"], "tournaments": out}


def report(cfg: dict, log=print) -> None:
    """Print each tournament's seeds, by kind, and the teams whose seed is unknown."""
    for (event, season), t in sorted(cfg["tournaments"].items(), key=lambda kv: (kv[0][1], kv[0][0])):
        kinds = Counter(kind for rows in t["seeds"].values() for kind, _, _ in rows)
        said = ", ".join(f"{n} {kind}" for kind, n in kinds.items()) or ("unseeded" if t["unseeded"] else "no seeds")
        log(f"  {season} {event}: {said}" + (f"; unknown: {', '.join(sorted(t['unknown']))}" if t["unknown"] else ""))


# ------------------------------------------------------------------ load


def load(conn, cfg: dict) -> dict:
    """Write the config's seeds in the caller's transaction; returns counts, with "unlisted" the tournaments it doesn't give.

    A game's season is its tracked team's. Raises Problems for a tournament
    with no game, or a team in one with neither a seed nor a word on why.
    """
    counts = {"tournament games": 0, "seeds recorded": 0, "teams with an unknown seed": 0}
    problems, met, unlisted = [], set(), set()
    with conn.cursor() as cur:
        cur.execute(
            "SELECT a.id, a.game_id, g.event, g.sub_event, t.name, "
            "(SELECT min(s.year_start) FROM appearances x JOIN seasons s ON s.id = x.season_id WHERE x.game_id = g.id) "
            "FROM appearances a JOIN games g ON g.id = a.game_id JOIN teams t ON t.id = a.team_id "
            "WHERE g.sport = %s AND g.event IS NOT NULL ORDER BY g.played_on, a.id",
            (cfg["sport"],),
        )
        rows, games, unknown, missing = [], set(), set(), set()
        for appearance, game, event, sub_event, team, season in cur.fetchall():
            t = cfg["tournaments"].get((event, season))
            if t is None:
                unlisted.add(f"{season} {event}")
                continue
            met.add((event, season))
            games.add(game)
            cur.execute("DELETE FROM appearance_seeds WHERE appearance_id = %s", (appearance,))
            seeds = t["seeds"].get(team, [])
            rows += [(appearance, *seed) for seed in seeds if seed[0] != "world_series" or sub_event == WORLD_SERIES]
            if team in t["unknown"]:
                unknown.add((event, season, team))
            elif not seeds and not t["unseeded"] and team not in t["none"]:
                missing.add(f"{season} {event}: {team} has a game, but no seed is given.")
        problems += sorted(missing)
        problems += [f"{s} {e}: the database has no game of it." for e, s in sorted(set(cfg["tournaments"]) - met)]
        if problems:
            raise Problems(problems)
        for row in rows:
            cur.execute(
                "INSERT INTO appearance_seeds (appearance_id, kind, seed, group_name) VALUES (%s, %s, %s, %s)", row
            )
    counts.update(
        {"tournament games": len(games), "seeds recorded": len(rows), "teams with an unknown seed": len(unknown)}
    )
    return {**counts, "unlisted": sorted(unlisted)}


# ------------------------------------------------------------------ main


def main(argv=None, connector=connect) -> int:
    """Parse arguments and run check or load; returns the exit status."""
    parser = argparse.ArgumentParser(
        description=__doc__.split("\n\n")[1], formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("command", choices=("check", "load"))
    parser.add_argument("--config", default=str(CONFIG), help=f"the seeds, from the project root (default: {CONFIG})")
    parser.add_argument("--database-url", help="for load: the database (default: DATABASE_URL)")
    parser.add_argument("--apply", action="store_true", help="for load: commit, rather than roll back")
    common.add_root_arg(parser)
    args = parser.parse_args(argv)
    try:
        cfg = load_config(common.root_from(args), Path(args.config))
    except Problems as e:
        print(f"{len(e.lines)} problem(s) to settle in {args.config}:")
        for line in e.lines:
            print(f"  {line}")
        return 1
    report(cfg)
    if args.command == "check":
        return 0
    with connector(database_url(args)) as conn:
        try:
            counts = load(conn, cfg)
        except Problems as e:
            conn.rollback()
            print(f"{len(e.lines)} problem(s); nothing written:")
            for line in e.lines:
                print(f"  {line}")
            return 1
        unlisted = counts.pop("unlisted")
        for k, v in counts.items():
            print(f"  {k}: {v}")
        if unlisted:
            print("  tournaments with no seeds listed: " + ", ".join(unlisted))
        if args.apply:
            conn.commit()
            print("Written.")
        else:
            conn.rollback()
            print("Dry run: nothing written. Add --apply to write.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
