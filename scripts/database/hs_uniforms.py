#!/usr/bin/env python3
"""
Record what Raleigh and Taylorsville wore in each game: the legacy database's uniform rows, mapped to elements.

    uv run scripts/database/hs_uniforms.py check --dump DIR            # map every game; writes nothing
    uv run scripts/database/hs_uniforms.py load --dump DIR             # dry run against the database
    uv run scripts/database/hs_uniforms.py load --dump DIR --apply     # write

WHAT. The legacy database gives each game a combination (`comboID`) of a
helmet, a jersey and pants row. configs/imports/hs_uniforms.yaml maps each
of those rows to the elements it stands for; a game takes, for each, the
listed element with the latest first year no later than its season. The
three elements a game ends up with are its combination: one `combinations`
row per program and set of elements, however many legacy combinations or
games it came from.

CHECKS. Every helmet, jersey and pants row of the dump must be mapped, and
every mapped row must exist; every element named must be in the inventory,
and must be taken by some game; every game must find an element for each
slot; and no game may take an element when a newer one of the same
colorway, finish, design and sequence was out by its season. Anything off
stops the import and is listed, with every other problem.

LOAD. One transaction, after hs_games.py and elements.py have loaded the
games and elements. Combinations are matched by their elements, so the load
can run again. Each legacy game's tracked team gets its combination, found
through the game's `legacy_rows` row; a legacy game not in the database
(after hs_football.yaml's `through`, or left out by decision) is counted,
not written. Every helmet, jersey, pants and combination row gets a
`legacy_rows` row: its element or combination, the first by season where
it was split, with the split in its notes. A combination of these programs
that nothing points at any more is deleted. Without --apply the
transaction is rolled back after the counts are printed. The database is
DATABASE_URL, or --database-url.

The dump folder (`--dump`) is the legacy database's mysqldump files, which
stay on the Mac.
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))

import common  # noqa: E402
import elements  # noqa: E402
import legacy_dump  # noqa: E402
from pg import Problems, connect, database_url, one  # noqa: E402

CONFIG = Path("configs/imports/hs_uniforms.yaml")
# slot: (legacy table and id column, name column, image column)
LEGACY = {
    "helmet": ("helmetID", "hName", "hImage"),
    "jersey": ("jerseyID", "jName", "jImage"),
    "pants": ("pantsID", "pName", "pImage"),
}
KIND = ("colorway", "finish", "design", "sequence")


# ------------------------------------------------------------------ config


def load_config(root: Path) -> dict:
    """The mapping config, with each slot's map checked to be {legacy id: [element name, …]}."""
    cfg = common.load_yaml(root / CONFIG)
    for program in cfg["programs"]:
        for slot in LEGACY:
            for legacy_id, names in (program.get(slot) or {}).items():
                if (
                    not isinstance(legacy_id, int)
                    or not isinstance(names, list)
                    or not names
                    or not all(isinstance(n, str) for n in names)
                ):
                    raise Problems(
                        [f"{program['schema']} {slot} {legacy_id!r}: map a legacy id to a list of element names."]
                    )
            program[slot] = program.get(slot) or {}
    return cfg


# ------------------------------------------------------------------ building


def pick(names: list, known: dict, year: int):
    """The listed element with the latest first year no later than `year`, or None."""
    fits = [n for n in names if known[n]["first_year"] is not None and known[n]["first_year"] <= year]
    return max(fits, key=lambda n: known[n]["first_year"]) if fits else None


def newer(name: str, known: dict, year: int) -> list:
    """Elements of the same colorway, finish, design and sequence as `name`, first worn after it and by `year`."""
    e = known[name]
    return sorted(
        n
        for n, o in known.items()
        if tuple(o[k] for k in KIND) == tuple(e[k] for k in KIND)
        and o["first_year"] is not None
        and e["first_year"] < o["first_year"] <= year
    )


def spans(worn: list) -> list:
    """[(key, first season, last season, games), …] from [(season, key), …], ordered by first season."""
    out = {}
    for year, key in worn:
        first, last, n = out.get(key, (year, year, 0))
        out[key] = (min(first, year), max(last, year), n + 1)
    return sorted(((k, *v) for k, v in out.items()), key=lambda s: (s[1], str(s[0])))


def build(root: Path, dump: Path, inventory: Path) -> dict:
    """Everything the load writes: {"programs": […]}; raises Problems if any row, element or game doesn't map."""
    cfg = load_config(root)
    sport = cfg["sport"]
    found = elements.build(root, inventory)["elements"]
    problems, programs = [], []
    for program in cfg["programs"]:
        team, schema = program["team"], program["schema"]
        legacy = legacy_dump.read_schema(dump, schema)
        known = {
            slot: {name: e for (t, s, sl, name), e in found.items() if (t, s, sl) == (team, sport, slot)}
            for slot in LEGACY
        }
        rows = {slot: {r[LEGACY[slot][0]]: r for r in legacy[slot]} for slot in LEGACY}
        before = len(problems)
        for slot, mapping in ((s, program[s]) for s in LEGACY):
            problems += [f"{schema} {slot} {i} ({rows[slot][i][LEGACY[slot][1]]!r}) is not mapped." for i in sorted(set(rows[slot]) - set(mapping))]  # fmt: skip
            problems += [f"{schema} {slot} {i} is mapped, but the legacy database has no such row." for i in sorted(set(mapping) - set(rows[slot]))]  # fmt: skip
            problems += [
                f"{schema} {slot} {i}: {name!r} is not a {team} {slot} element in the inventory."
                for i, names in sorted(mapping.items())
                for name in names
                if name not in known[slot]
            ]
        if len(problems) > before:
            continue
        combos = {c["comboID"]: c for c in legacy["combination"]}
        games, worn, used = [], {}, set()
        for g in sorted(legacy["game"], key=lambda g: (g["gameday"], g["gameID"])):
            combo = combos.get(g["comboID"])
            if combo is None:
                problems.append(f"{schema} game {g['gameID']}: combination {g['comboID']} is not in the dump.")
                continue
            chosen = {}
            for slot, (column, name_column, _) in LEGACY.items():
                legacy_id = combo[column]
                if legacy_id not in program[slot]:
                    problems.append(f"{schema} combination {combo['comboID']}: {slot} {legacy_id} is not mapped.")
                    continue
                name = pick(program[slot][legacy_id], known[slot], g["yr"])
                if name is None:
                    problems.append(
                        f"{schema} game {g['gameID']} ({g['yr']}): no element of {slot} {legacy_id} "
                        f"({rows[slot][legacy_id][name_column]!r}) was out by then."
                    )
                    continue
                if later := newer(name, known[slot], g["yr"]):
                    problems.append(
                        f"{schema} game {g['gameID']} ({g['yr']}): {slot} {legacy_id} takes {name!r}, "
                        f"but {', '.join(map(repr, later))} was out by then."
                    )
                chosen[slot] = name
                used.add((slot, legacy_id, name))
                worn.setdefault((slot, legacy_id), []).append((g["yr"], name))
            if len(chosen) == len(LEGACY):
                triple = tuple(chosen[s] for s in LEGACY)
                worn.setdefault(("combination", combo["comboID"]), []).append((g["yr"], triple))
                games.append({"id": g["gameID"], "year": g["yr"], "elements": triple})
        problems += [
            f"{schema} {slot} {i}: {name!r} is listed, but no game takes it."
            for slot in LEGACY
            for i, names in sorted(program[slot].items())
            for name in names
            if (slot, i, name) not in used
        ]
        legacy_rows = []
        for slot, (column, name_column, image_column) in LEGACY.items():
            for i, r in sorted(rows[slot].items()):
                legacy_rows.append(
                    {"table": slot, "id": i, "name": r[name_column], "image": r[image_column],
                     "spans": spans(worn.get((slot, i), []))}
                )  # fmt: skip
        for i, c in sorted(combos.items()):
            legacy_rows.append(
                {"table": "combination", "id": i, "name": c["cName"], "image": c["cImage"],
                 "spans": spans(worn.get(("combination", i), []))}
            )  # fmt: skip
        programs.append(
            {
                "team": team,
                "schema": schema,
                "games": games,
                "combinations": sorted({g["elements"] for g in games}),
                "legacy_rows": legacy_rows,
            }
        )
    if problems:
        raise Problems(problems)
    return {"sport": cfg["sport"], "reviewed_by": cfg.get("reviewed_by"), "programs": programs}


def split_note(row: dict) -> str | None:
    """A legacy row worn as more than one element or combination: which, and in which seasons."""
    if len(row["spans"]) < 2:
        return None
    parts = [f"{' / '.join(k) if isinstance(k, tuple) else k} {a}–{b}" if a != b else f"{' / '.join(k) if isinstance(k, tuple) else k} {a}" for k, a, b, _ in row["spans"]]  # fmt: skip
    return "Split by season: " + "; ".join(parts) + "."


def report(result: dict, log=print) -> None:
    """Print what an import would write, program by program, with each split row."""
    for p in result["programs"]:
        rows = p["legacy_rows"]
        unworn = [r for r in rows if not r["spans"]]
        log(
            f"{p['team']}: {len(p['games'])} games, {len(p['combinations'])} combinations, "
            f"from {sum(1 for r in rows if r['table'] == 'combination')} legacy combinations."
        )
        for r in rows:
            if note := split_note(r):
                log(f"  {r['table']} {r['id']} ({r['name']!r}): {note}")
        if unworn:
            log(f"  {len(unworn)} legacy row(s) no game wears: " + ", ".join(f"{r['table']} {r['id']}" for r in unworn))


# ------------------------------------------------------------------ load


def element_ids(cur, team: str, sport: str) -> dict:
    """{(slot, element name): id} for one team's program in `sport`."""
    cur.execute(
        "SELECT e.slot::text, e.name, e.id FROM elements e JOIN programs p ON p.id = e.program_id "
        "JOIN teams t ON t.id = p.team_id WHERE t.name = %s AND p.sport = %s",
        (team, sport),
    )
    return {(slot, name): i for slot, name, i in cur.fetchall()}


def combination_id(cur, program: int, chosen: dict, counts: dict) -> int:
    """The id of `program`'s combination of exactly these {slot: element id}, inserted if there is none."""
    found = one(
        cur,
        "SELECT c.id FROM combinations c WHERE c.program_id = %s AND "
        "(SELECT jsonb_object_agg(ce.slot, ce.element_id) FROM combination_elements ce "
        " WHERE ce.combination_id = c.id AND ce.file_id IS NULL) = %s::jsonb "
        "AND NOT EXISTS (SELECT 1 FROM combination_elements ce WHERE ce.combination_id = c.id AND ce.file_id IS NOT NULL) "
        "ORDER BY c.id LIMIT 1",
        (program, json.dumps(chosen)),
    )
    if found is not None:
        return found
    cid = one(cur, "INSERT INTO combinations (program_id) VALUES (%s) RETURNING id", (program,))
    for slot, element in chosen.items():
        cur.execute(
            "INSERT INTO combination_elements (combination_id, slot, element_id) VALUES (%s, %s, %s)",
            (cid, slot, element),
        )
    counts["combinations inserted"] += 1
    return cid


def load(conn, result: dict) -> dict:
    """Write `result` in the caller's transaction; returns counts. Raises Problems if an element or program is missing."""
    sport = result["sport"]
    counts = {"combinations inserted": 0, "appearances given a combination": 0, "legacy games not in the database": 0}
    with conn.cursor() as cur:
        for p in result["programs"]:
            program = one(
                cur,
                "SELECT p.id FROM programs p JOIN teams t ON t.id = p.team_id WHERE t.name = %s AND p.sport = %s",
                (p["team"], sport),
            )
            ids = element_ids(cur, p["team"], sport)
            missing = sorted({(s, n) for triple in p["combinations"] for s, n in zip(LEGACY, triple, strict=True)} - set(ids))  # fmt: skip
            if program is None or missing:
                raise Problems(
                    [f"{p['team']} {sport} has no program: run hs_games.py load first."]
                    if program is None
                    else [
                        f"{p['team']} {s} {n!r} is not in the database: run elements.py load first." for s, n in missing
                    ]
                )
            combos = {
                triple: combination_id(cur, program, {s: ids[(s, n)] for s, n in zip(LEGACY, triple, strict=True)}, counts)
                for triple in p["combinations"]
            }  # fmt: skip
            team = one(cur, "SELECT id FROM teams WHERE name = %s", (p["team"],))
            for g in p["games"]:
                game = one(
                    cur,
                    "SELECT game_id FROM legacy_rows WHERE schema = %s AND \"table\" = 'game' AND legacy_id = %s",
                    (p["schema"], str(g["id"])),
                )
                if game is None:
                    counts["legacy games not in the database"] += 1
                    continue
                cur.execute(
                    "UPDATE appearances SET combination_id = %s WHERE game_id = %s AND team_id = %s",
                    (combos[g["elements"]], game, team),
                )
                counts["appearances given a combination"] += cur.rowcount
            for r in p["legacy_rows"]:
                first = r["spans"][0][0] if r["spans"] else None
                element = ids[(r["table"], first)] if first and r["table"] != "combination" else None
                combination = combos[first] if first and r["table"] == "combination" else None
                cur.execute(
                    'INSERT INTO legacy_rows (schema, "table", legacy_id, name, image_url, element_id, combination_id, '
                    "reviewed_by, notes) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) "
                    'ON CONFLICT (schema, "table", legacy_id) DO UPDATE SET name = EXCLUDED.name, '
                    "image_url = EXCLUDED.image_url, element_id = EXCLUDED.element_id, "
                    "combination_id = EXCLUDED.combination_id, reviewed_by = EXCLUDED.reviewed_by, notes = EXCLUDED.notes",
                    (p["schema"], r["table"], str(r["id"]), r["name"], r["image"], element, combination,
                     result["reviewed_by"], split_note(r) or (None if r["spans"] else "No game wears it.")),
                )  # fmt: skip
        cur.execute(
            "DELETE FROM combinations c WHERE c.program_id IN (SELECT p.id FROM programs p JOIN teams t ON t.id = p.team_id "
            "WHERE t.name = ANY(%s) AND p.sport = %s) "
            "AND NOT EXISTS (SELECT 1 FROM appearances a WHERE a.combination_id = c.id) "
            "AND NOT EXISTS (SELECT 1 FROM legacy_rows l WHERE l.combination_id = c.id)",
            ([p["team"] for p in result["programs"]], sport),
        )
        counts["combinations deleted"] = cur.rowcount
    return counts


# ------------------------------------------------------------------ main


def main(argv=None, connector=connect) -> int:
    """Parse arguments and run check or load; returns the exit status."""
    parser = argparse.ArgumentParser(
        description=__doc__.split("\n\n")[1], formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("command", choices=("check", "load"))
    parser.add_argument("--dump", required=True, help="the folder of legacy mysqldump files")
    parser.add_argument("--inventory", help=f"the inventory to read elements from (default: {elements.INVENTORY})")
    parser.add_argument("--database-url", help="for load: the database (default: DATABASE_URL)")
    parser.add_argument("--apply", action="store_true", help="for load: commit, rather than roll back")
    common.add_root_arg(parser)
    args = parser.parse_args(argv)
    root = common.root_from(args)
    inventory = Path(args.inventory) if args.inventory else root / elements.INVENTORY
    try:
        result = build(root, Path(args.dump).expanduser(), inventory)
    except Problems as e:
        print(f"{len(e.lines)} problem(s) to settle in {CONFIG.as_posix()}:")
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
