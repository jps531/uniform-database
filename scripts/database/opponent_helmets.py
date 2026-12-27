#!/usr/bin/env python3
"""
Give each tracked program's opponents the helmet they wore: the legacy database's opponent helmet images, matched to Marks.

    uv run scripts/database/opponent_helmets.py check --dump DIR           # match every game; writes nothing
    uv run scripts/database/opponent_helmets.py load --dump DIR            # dry run against the database
    uv run scripts/database/opponent_helmets.py load --dump DIR --apply    # write

WHAT. The legacy database's `game` table names two helmet images for every
game, `away_helmet` and `home_helmet`; one is the tracked program's, the
other its opponent's. The config (configs/imports/opponent_helmets.yaml)
matches each opponent image to one of the opponent's drawn helmets in
Marks/Football, with its number where the drawings are numbered, and may
give a single game its own helmet (`games`). An image matched to nothing
(`~`) gives its games no helmet.

WHICH IMAGE. A program's own images are those in the home column of its
home games and the away column of its road games; the opponent's is the
other column. A game anywhere else (neutral, a bowl, a playoff) takes the
column whose image is not one of the program's own. A game where that
leaves no single answer must be settled in `games`.

NO DUMP. A program the legacy database doesn't have (the junior colleges:
`--config configs/imports/juco_opponent_helmets.yaml`) gives no `schema`,
and its `games` list every game by date, with the `opponent` and its
`helmet`, so no `--dump` is needed. `left_out` names the opponents left to
their own import, each with the first season it covers. The load stops if
the database has any other game of the program's that isn't listed, or a
listed one isn't there.

CHECKS. Every opponent image of every game must be matched (to a helmet or
to `~`) under the team the game's opponent resolves to, and every matched
image must be used; a helmet must be that team's drawn helmet in Marks; its
number must be drawn in the shell the game shows (the tracked program's
shell rule for the season, else the nearest shell drawn), and an element
drawn only with numbers must be given one; and every `games` entry must
be a game of its program. Anything off stops the import and is listed.

LOAD. One transaction, after hs_games.py or cfb_games.py and elements.py.
Each legacy game is found through its `legacy_rows` row (a listed one
through its date and the two teams), and its opponent's
appearance gets a combination of the opponent's program holding only the
helmet, and a game number rule for the number shown; an opponent with no
helmet gets none. An opponent that is itself a tracked program (Southern
Miss against Mississippi State) is left to its own uniform import (in a
program listed by game, only one in its `left_out`, from that season), as is
any appearance already holding a combination of more than a helmet. A
helmet-only combination of these opponents that nothing points at any
more is deleted. Without --apply the transaction is rolled back after the
counts are printed. The database is DATABASE_URL, or --database-url.

The dump folder (`--dump`) is the legacy database's mysqldump files, which
stay on the Mac.
"""

import argparse
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))

import common  # noqa: E402
import compose  # noqa: E402
import elements  # noqa: E402
import hs_uniforms  # noqa: E402
import legacy_dump  # noqa: E402
from hs_games import name_index, resolve  # noqa: E402
from pg import Problems, connect, database_url, one  # noqa: E402

CONFIG = Path("configs/imports/opponent_helmets.yaml")
SPORT = "football"
VIEWS = ("left", "right")


# ------------------------------------------------------------------ config


def helmet(value) -> tuple | None:
    """`"1961 Crimson #12"` as ("1961 Crimson", "12"), `"2013 White"` as ("2013 White", None); `~` is None."""
    if value is None:
        return None
    name, _, number = str(value).partition(" #")
    return name.strip(), (number.strip() or None)


def load_config(root: Path, path: Path = CONFIG) -> dict:
    """The config, with helmets parsed; exits on a malformed one."""
    cfg = common.load_yaml(root / path)
    programs = cfg.get("programs") or []
    if not programs or any("team" not in p or not set(p) <= {"team", "schema", "left_out"} for p in programs):
        raise SystemExit(f"{path}: `programs` must list each program's `team` and `schema`, or any `left_out`.")
    listed = {p["team"] for p in programs if "schema" not in p}
    images = {
        team: {str(i): helmet(v) for i, v in (found or {}).items()} for team, found in (cfg.get("images") or {}).items()
    }
    games = {}
    for team, found in (cfg.get("games") or {}).items():
        if team in listed and any(not isinstance(v, dict) or set(v) != {"opponent", "helmet"} for v in found.values()):
            raise SystemExit(f"{path}: each of {team}'s `games` has an `opponent` and a `helmet`.")
        games[team] = {
            str(day): {**v, "helmet": helmet(v["helmet"])} if team in listed else helmet(v)
            for day, v in (found or {}).items()
        }
    return {"programs": programs, "images": images, "games": games}


# ------------------------------------------------------------------ build


def image_id(url) -> str | None:
    """`https://i.imgur.com/qn0oqS2.png` as `qn0oqS2`; None for no URL."""
    return url.rsplit("/", 1)[1].split(".")[0] if url else None


def season(day: str) -> int:
    """The season of a game on `day`: a January or February bowl belongs to the year before."""
    d = date.fromisoformat(day)
    return d.year - (d.month <= 2)


def opponent_image(game: dict, own: set):
    """The opponent's image id of a legacy game row, given the program's own images; None if undecided."""
    away, home = image_id(game["away_helmet"]), image_id(game["home_helmet"])
    if game["location"] == "home":
        return away
    if game["location"] == "road":
        return home
    others = {i for i in (away, home) if i and i not in own}
    return others.pop() if len(others) == 1 else None


def marks_helmets(root: Path, inventory: Path) -> dict:
    """{(team, element): [(viewpoint, shell, number), …]} for every football helmet drawn in Marks."""
    built = elements.build(root, inventory)
    found = defaultdict(list)
    for f in built["files"]:
        team, sport, slot, name = f["element"]
        if f["tree"] == "mark" and sport == SPORT and slot == "helmet":
            found[(team, name)].append((f["viewpoint"], f["form"], f["number"]))
    return found


def number_problem(files: list, shell, order: list, number) -> str | None:
    """Why `number` can't be shown from these drawings in `shell`'s nearest drawn shell; None if it can, in every view."""
    for view in VIEWS:
        drawn = [(s, n) for v, s, n in files if v == view]
        shown = compose.nearest_shell(shell, {s for s, _ in drawn}, order) if shell else None
        numbers = {n for s, n in drawn if shown is None or s == shown}
        if number not in numbers:
            have = ", ".join("#" + n for n in sorted(n for n in numbers if n))
            where = f" {shown}" if shown else ""
            return (
                f"has no #{number} drawn{where} (has {have or 'no numbers'})"
                if number
                else f"is drawn{where} only with numbers ({have}): name one"
            )
    return None


def helmet_problem(root: Path, drawn: dict, order: list, tracked: str, day: str, team: str, chosen) -> str | None:
    """Why `team` can't show the helmet `chosen` in `tracked`'s game on `day`; None if it can, or has none."""
    if chosen is None:
        return None
    files = drawn.get((team, chosen[0]))
    if not files:
        return f"{tracked} {day}: {team} has no helmet {chosen[0]!r} in Marks."
    why = number_problem(files, compose.rule_shell(root, SPORT, tracked, season(day)), order, chosen[1])
    return why and f"{tracked} {day}: {team} {chosen[0]} {why}."


def listed_games(program: dict, listed: dict, index: dict, check, problems: list) -> dict:
    """A program with no legacy schema: its games as the config lists them, and the opponents left to their own import."""
    tracked, games = program["team"], []
    for day, g in sorted(listed.items()):
        team = resolve(index, g["opponent"])
        why = (
            check(tracked, day, team, g["helmet"])
            if team
            else (f"{tracked} {day}: opponent {g['opponent']!r} is not in configs/teams.yaml.")
        )
        if why:
            problems.append(why)
        else:
            games.append({"id": None, "date": day, "team": team, "image": None, "helmet": g["helmet"], "how": "game"})
    left_out = {}
    for name, first in (program.get("left_out") or {}).items():
        if (team := resolve(index, name)) is None:
            problems.append(f"{tracked}: `left_out` {name!r} is not in configs/teams.yaml.")
        left_out[team] = first
    return {"team": tracked, "schema": None, "games": games, "left_out": left_out}


def build(root: Path, dump: Path | None, inventory: Path, config: Path = CONFIG) -> dict:
    """Match every legacy game's opponent helmet; raises Problems listing everything to settle."""
    cfg = load_config(root, config)
    teams = common.load_teams(root)
    drawn = marks_helmets(root, inventory)
    order = compose.shell_order(root, SPORT)
    problems, used, programs = [], set(), []

    def check(*game) -> str | None:
        """helmet_problem for one game, against what is drawn."""
        return helmet_problem(root, drawn, order, *game)

    for p in cfg["programs"]:
        tracked = p["team"]
        index = name_index(teams, college=not teams.get(tracked, {}).get("mshs"))
        if "schema" not in p:
            programs.append(listed_games(p, cfg["games"].get(tracked, {}), index, check, problems))
            continue
        if dump is None:
            problems.append(f"{tracked}: its games are in the legacy database: give --dump.")
            continue
        rows = legacy_dump.read_schema(dump, p["schema"])["game"]
        own = {image_id(g["home_helmet"]) for g in rows if g["location"] == "home"}
        own |= {image_id(g["away_helmet"]) for g in rows if g["location"] == "road"}
        own.discard(None)
        settled = cfg["games"].get(tracked, {})
        days = set()
        games = []
        for g in sorted(rows, key=lambda r: r["gameday"]):
            day, name = g["gameday"], g["opponentName"].replace("\\'", "'")
            days.add(day)
            team = resolve(index, name)
            if team is None:
                problems.append(f"{tracked} {day}: opponent {name!r} is not in configs/teams.yaml.")
                continue
            image = opponent_image(g, own)
            if day in settled:
                chosen, how = settled[day], "game"
            elif image is None:
                problems.append(
                    f"{tracked} {day} {team}: neither image is clearly the opponent's: settle it in `games`."
                )
                continue
            elif image not in cfg["images"].get(team, {}):
                where = [t for t, found in cfg["images"].items() if image in found]
                problems.append(
                    f"{tracked} {day} {team}: image {image} is not matched"
                    + (f" under {team} (it is under {', '.join(where)})." if where else ".")
                )
                continue
            else:
                chosen, how = cfg["images"][team][image], "image"
                used.add((team, image))
            if why := check(tracked, day, team, chosen):
                problems.append(why)
                continue
            games.append({"id": g["gameID"], "date": day, "team": team, "image": image, "helmet": chosen, "how": how})
        problems += [f"games: {tracked} {day} is no game of the program." for day in sorted(set(settled) - days)]
        programs.append({"team": tracked, "schema": p["schema"], "games": games})
    for team, found in cfg["images"].items():
        problems += [f"images: {team} {i} is used by no game." for i in sorted(found) if (team, i) not in used]
    if problems:
        raise Problems(problems)
    return {"programs": programs}


def report(result: dict, log=print) -> None:
    """Print, per program, how many opponents get a helmet, and how."""
    for p in result["programs"]:
        n = Counter(("helmet" if g["helmet"] else "no helmet", g["how"]) for g in p["games"])
        numbered = sum(1 for g in p["games"] if g["helmet"] and g["helmet"][1])
        log(
            f"{p['team']}: {len(p['games'])} games; {n['helmet', 'image']} helmets from their image, "
            f"{n['helmet', 'game']} set by game, {numbered} with a number; "
            f"{n['no helmet', 'image'] + n['no helmet', 'game']} with none"
        )


# ------------------------------------------------------------------ load


def listed_game(cur, tracked: str, game: dict) -> int | None:
    """The database's game of `tracked` against the listed game's opponent on its day, or None."""
    return one(
        cur,
        "SELECT g.id FROM games g JOIN appearances a ON a.game_id = g.id JOIN teams t ON t.id = a.team_id "
        "JOIN appearances b ON b.game_id = g.id JOIN teams o ON o.id = b.team_id "
        "WHERE g.sport = %s AND g.played_on = %s AND t.name = %s AND o.name = %s",
        (SPORT, game["date"], tracked, game["team"]),
    )


def own_import(program: dict, game: dict, tracked: list) -> bool:
    """Whether the opponent's helmet is left to its own uniform import: a tracked program, or one `left_out` by that season."""
    if program["schema"] is not None:
        return game["team"] in tracked
    first = program["left_out"].get(game["team"])
    return first is not None and season(game["date"]) >= first


def unlisted(cur, program: dict) -> list:
    """A problem for each game of a listed program in the database that is neither listed nor left out."""
    cur.execute(
        "SELECT g.played_on::text, o.name FROM games g JOIN appearances a ON a.game_id = g.id "
        "JOIN teams t ON t.id = a.team_id JOIN appearances b ON b.game_id = g.id AND b.id <> a.id "
        "JOIN teams o ON o.id = b.team_id WHERE g.sport = %s AND t.name = %s ORDER BY 1",
        (SPORT, program["team"]),
    )
    days, left_out = {g["date"] for g in program["games"]}, program["left_out"]
    return [
        f"{program['team']} {day} {team}: is in the database, but not listed in `games`."
        for day, team in cur.fetchall()
        if day not in days and not (team in left_out and season(day) >= left_out[team])
    ]


def load(conn, result: dict) -> dict:
    """Write `result` in the caller's transaction; returns counts. Raises Problems if a game's opponent or a helmet is missing."""
    counts = Counter(dict.fromkeys([
        "opponents given a helmet", "opponents with no helmet", "combinations inserted", "numbers shown",
        "opponents left to their own import", "appearances kept: they hold more than a helmet",
        "legacy games not in the database",
    ], 0))  # fmt: skip
    tracked = [p["team"] for p in result["programs"]]
    touched = set()
    problems = []
    with conn.cursor() as cur:
        for p in result["programs"]:
            if p["schema"] is None:
                problems += unlisted(cur, p)
            for g in p["games"]:
                if p["schema"] is None:
                    game = listed_game(cur, p["team"], g)
                else:
                    game = one(
                        cur,
                        "SELECT game_id FROM legacy_rows WHERE schema = %s AND \"table\" = 'game' AND legacy_id = %s",
                        (p["schema"], str(g["id"])),
                    )
                if game is None and p["schema"] is None:
                    problems.append(f"{p['team']} {g['date']}: no game against {g['team']} in the database.")
                    continue
                if game is None:
                    counts["legacy games not in the database"] += 1
                    continue
                if own_import(p, g, tracked):
                    counts["opponents left to their own import"] += 1
                    continue
                cur.execute(
                    "SELECT a.id, p.id, (SELECT count(*) FROM combination_elements ce "
                    "WHERE ce.combination_id = a.combination_id AND ce.slot <> 'helmet') "
                    "FROM appearances a JOIN teams t ON t.id = a.team_id "
                    "LEFT JOIN programs p ON p.team_id = t.id AND p.sport = %s WHERE a.game_id = %s AND t.name = %s",
                    (SPORT, game, g["team"]),
                )
                found = cur.fetchone()
                if found is None:
                    problems.append(f"{p['team']} {g['date']}: {g['team']} is not in the game in the database.")
                    continue
                appearance, program, fuller = found
                if fuller:
                    counts["appearances kept: they hold more than a helmet"] += 1
                    continue
                cur.execute("DELETE FROM number_rules WHERE appearance_id = %s", (appearance,))
                if g["helmet"] is None:
                    cur.execute("UPDATE appearances SET combination_id = NULL WHERE id = %s", (appearance,))
                    counts["opponents with no helmet"] += 1
                    continue
                element = one(
                    cur,
                    "SELECT id FROM elements WHERE program_id = %s AND slot = 'helmet' AND name = %s",
                    (program, g["helmet"][0]),
                )
                if element is None:
                    problems.append(
                        f"{g['team']} helmet {g['helmet'][0]!r} is not in the database: run elements.py load."
                    )
                    continue
                combination = hs_uniforms.combination_id(cur, program, {"helmet": element}, counts)
                cur.execute("UPDATE appearances SET combination_id = %s WHERE id = %s", (combination, appearance))
                counts["opponents given a helmet"] += 1
                touched.add(program)
                if g["helmet"][1]:
                    cur.execute(
                        "INSERT INTO number_rules (program_id, appearance_id, number) VALUES (%s, %s, %s)",
                        (program, appearance, g["helmet"][1]),
                    )
                    counts["numbers shown"] += 1
        if problems:
            raise Problems(sorted(set(problems)))
        cur.execute(
            "DELETE FROM combinations c WHERE c.program_id = ANY(%s) "
            "AND NOT EXISTS (SELECT 1 FROM combination_elements ce WHERE ce.combination_id = c.id AND ce.slot <> 'helmet') "
            "AND NOT EXISTS (SELECT 1 FROM appearances a WHERE a.combination_id = c.id) "
            "AND NOT EXISTS (SELECT 1 FROM legacy_rows l WHERE l.combination_id = c.id) "
            "AND NOT EXISTS (SELECT 1 FROM number_rules r WHERE r.combination_id = c.id)",
            (sorted(touched),),
        )
        counts["combinations deleted"] = cur.rowcount
    return dict(counts)


# ------------------------------------------------------------------ main


def main(argv=None, connector=connect) -> int:
    """Parse arguments and run check or load; returns the exit status."""
    parser = argparse.ArgumentParser(
        description=__doc__.split("\n\n")[1], formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("command", choices=("check", "load"))
    parser.add_argument("--dump", help="the folder of legacy mysqldump files; not needed if no program has a `schema`")
    parser.add_argument("--config", help=f"the matching config, from the project root (default: {CONFIG})")
    parser.add_argument("--inventory", help=f"the inventory to read helmets from (default: {elements.INVENTORY})")
    parser.add_argument("--database-url", help="for load: the database (default: DATABASE_URL)")
    parser.add_argument("--apply", action="store_true", help="for load: commit, rather than roll back")
    common.add_root_arg(parser)
    args = parser.parse_args(argv)
    root = common.root_from(args)
    inventory = Path(args.inventory) if args.inventory else root / elements.INVENTORY
    config = Path(args.config) if args.config else CONFIG
    try:
        result = build(root, Path(args.dump).expanduser() if args.dump else None, inventory, config)
    except Problems as e:
        print(f"{len(e.lines)} problem(s) to settle in {config.as_posix()}:")
        for line in e.lines:
            print(f"  {line}")
        return 1
    report(result)
    if args.command == "check":
        return 0
    with connector(database_url(args)) as conn:
        try:
            counts = load(conn, result)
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
