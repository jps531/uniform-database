#!/usr/bin/env python3
"""
Record what each legacy program wore in each game: the legacy database's uniform rows, mapped to elements.

    uv run scripts/database/hs_uniforms.py check --dump DIR            # map every game; writes nothing
    uv run scripts/database/hs_uniforms.py load --dump DIR             # dry run against the database
    uv run scripts/database/hs_uniforms.py load --dump DIR --apply     # write
    uv run scripts/database/hs_uniforms.py check --dump DIR --config configs/imports/cfb_uniforms.yaml

WHAT. The legacy database gives each game a combination (`comboID`) of a
helmet, a jersey and pants row. The mapping config (--config; by default
configs/imports/hs_uniforms.yaml, Raleigh and Taylorsville;
cfb_uniforms.yaml is Southern Miss) maps each of those rows to the
elements it stands for; a game takes, for each, the listed element with
the latest first year no later than its season. The three elements a game
ends up with are its combination, with the files of a `number` one of its
rows names, in every view of every slot drawn with it: one `combinations`
row per program, set of elements and files, however many legacy
combinations or games it came from.

A row may also be `held` (a throwback, or a piece kept on after a newer one
was drawn), name a `file` its games show (`appearance_files`), and a
program may list season `patches` and set `event_patches`, which put
patches on games (`appearance_tokens`): see cfb_uniforms.yaml.

CHECKS. Every helmet, jersey and pants row of the dump with a name must be
mapped, and every mapped row must exist; every element named must be in
the inventory, and must be taken by some game; a number or file named must
be drawn; every patch must be a patch in the vocabulary and land on some
game; every game must find an element for each slot; and no game may take
an element when a newer one of the same colorway, finish, design and
sequence was out by its season, unless its row is held. Anything off stops
the import and is listed, with every other problem.

LOAD. One transaction, after hs_games.py and elements.py have loaded the
games and elements. Combinations are matched by their elements, so the load
can run again. Each legacy game's tracked team gets its combination, found
through the game's `legacy_rows` row; a legacy game not in the database
(after hs_football.yaml's `through`, or left out by decision) is counted,
not written. Every helmet, jersey, pants and combination row gets a
`legacy_rows` row: its element or combination, the first by season where
it was split, with the split in its notes. A combination of these programs
that nothing points at any more is deleted. The patches and shown files of
every appearance it gives a combination are its own: a rerun replaces them.
Without --apply the
transaction is rolled back after the counts are printed. The database is
DATABASE_URL, or --database-url.

The dump folder (`--dump`) is the legacy database's mysqldump files, which
stay on the Mac.
"""

import argparse
import json
import sys
from collections import Counter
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


def entry(value) -> dict | None:
    """One row's mapping as {"elements", "held", "number", "file"}: from a list of names, or a dict with those keys; None if malformed.

    `held` lets a game wear the row's element after a newer one of its kind
    was out (a throwback, or a piece kept on); `number` is the number its
    games' combination shows (opaque text, never a number), in every view of
    every slot drawn with it (`combination_files`); `file` is the file (its
    name, without .png) each of the row's games shows in every view drawn
    with it (`appearance_files`): one bowl's drawing where an element has two.
    """
    if isinstance(value, list):
        value = {"elements": value}
    if not isinstance(value, dict) or not set(value) <= {"elements", "held", "number", "file"}:
        return None
    names, held = value.get("elements"), value.get("held", False)
    number, file = value.get("number"), value.get("file")
    if not isinstance(names, list) or not names or not all(isinstance(n, str) for n in names):
        return None
    if not isinstance(held, bool) or not all(v is None or isinstance(v, str) and v for v in (number, file)):
        return None
    return {"elements": names, "held": held, "number": number, "file": file}


def load_config(root: Path, path: Path = CONFIG) -> dict:
    """The mapping config at `path`, each slot's map normalized by `entry` and each program's patches checked."""
    cfg = common.load_yaml(root / path)
    for program in cfg["programs"]:
        for slot in LEGACY:
            mapping = {}
            for legacy_id, value in (program.get(slot) or {}).items():
                mapping[legacy_id] = entry(value)
                if not isinstance(legacy_id, int) or mapping[legacy_id] is None:
                    raise Problems(
                        [f"{program['schema']} {slot} {legacy_id!r}: map a legacy id to a list of element names, "
                         "or to {elements, held, number, file}."]
                    )  # fmt: skip
            program[slot] = mapping
        program["patches"] = program.get("patches") or []
        for rule in program["patches"]:
            seasons = rule.get("seasons")
            if (
                not isinstance(rule.get("token"), str)
                or not (isinstance(seasons, list) and len(seasons) == 2 and all(isinstance(y, int) for y in seasons))
                or rule.get("slot", "jersey") not in LEGACY
                or not set(rule) <= {"token", "seasons", "slot", "drawn"}
            ):
                raise Problems([f"{program['schema']} patch {rule}: give a token, seasons [first, last], "
                                "and optionally a slot and drawn."])  # fmt: skip
        if program.get("event_patches") not in (None, *LEGACY):
            raise Problems([f"{program['schema']} event_patches: name a slot ({', '.join(LEGACY)})."])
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


def build(root: Path, dump: Path, inventory: Path, config: Path = CONFIG) -> dict:
    """Everything the load writes: {"programs": […]}; raises Problems if any row, element, file, patch or game doesn't map."""
    cfg = load_config(root, config)
    sport = cfg["sport"]
    inv = elements.build(root, inventory)
    found = inv["elements"]
    patches = {row[1] for row in inv["tokens"].get(sport, []) if row[4] == "patch"}
    drawn = {}
    for f in inv["files"]:
        drawn.setdefault(f["element"], set()).update(f["patches"])
    by_element = {}
    for f in inv["files"]:
        if f["tree"] == "uniform":
            by_element.setdefault(f["element"], []).append(f)
    problems, programs = [], []
    for program in cfg["programs"]:
        team, schema = program["team"], program["schema"]
        legacy = legacy_dump.read_schema(dump, schema)
        known = {
            slot: {name: e for (t, s, sl, name), e in found.items() if (t, s, sl) == (team, sport, slot)}
            for slot in LEGACY
        }
        rows = {slot: {r[LEGACY[slot][0]]: r for r in legacy[slot]} for slot in LEGACY}
        empty = {slot: {i for i, r in rows[slot].items() if r[LEGACY[slot][1]] is None} for slot in LEGACY}
        before = len(problems)
        for slot, mapping in ((s, program[s]) for s in LEGACY):
            problems += [f"{schema} {slot} {i} ({rows[slot][i][LEGACY[slot][1]]!r}) is not mapped." for i in sorted(set(rows[slot]) - set(mapping) - empty[slot])]  # fmt: skip
            problems += [f"{schema} {slot} {i} is mapped, but the legacy database has no such row." for i in sorted(set(mapping) - set(rows[slot]))]  # fmt: skip
            problems += [
                f"{schema} {slot} {i}: {name!r} is not a {team} {slot} element in the inventory."
                for i, m in sorted(mapping.items())
                for name in m["elements"]
                if name not in known[slot]
            ]
            problems += [
                f"{schema} {slot} {i}: {name!r} has no file numbered {m['number']!r}."
                for i, m in sorted(mapping.items())
                if m["number"]
                for name in m["elements"]
                if name in known[slot] and not numbered(by_element, (team, sport, slot, name), m["number"])
            ]
            problems += [
                f"{schema} {slot} {i}: no element it lists has a file {m['file']!r}."
                for i, m in sorted(mapping.items())
                if m["file"] and not any(named(by_element, (team, sport, slot, n), m["file"]) for n in m["elements"])
            ]
        problems += [
            f"{schema} patch {rule['token']!r} is not a {sport} patch in the vocabulary."
            for rule in program["patches"]
            if rule["token"] not in patches
        ]
        if len(problems) > before:
            continue
        combos = {c["comboID"]: c for c in legacy["combination"]}
        games, worn, used, applied, combination_files = [], {}, set(), set(), {}
        for g in sorted(legacy["game"], key=lambda g: (g["gameday"], g["gameID"])):
            combo = combos.get(g["comboID"])
            if combo is None:
                problems.append(f"{schema} game {g['gameID']}: combination {g['comboID']} is not in the dump.")
                continue
            chosen, numbers, shown = {}, set(), []
            for slot, (column, name_column, _) in LEGACY.items():
                legacy_id = combo[column]
                if legacy_id not in program[slot]:
                    problems.append(f"{schema} combination {combo['comboID']}: {slot} {legacy_id} is not mapped.")
                    continue
                m = program[slot][legacy_id]
                name = pick(m["elements"], known[slot], g["yr"])
                if name is None:
                    problems.append(
                        f"{schema} game {g['gameID']} ({g['yr']}): no element of {slot} {legacy_id} "
                        f"({rows[slot][legacy_id][name_column]!r}) was out by then."
                    )
                    continue
                if not m["held"] and (later := newer(name, known[slot], g["yr"])):
                    problems.append(
                        f"{schema} game {g['gameID']} ({g['yr']}): {slot} {legacy_id} takes {name!r}, "
                        f"but {', '.join(map(repr, later))} was out by then."
                    )
                chosen[slot] = name
                if m["number"]:
                    numbers.add(m["number"])
                files = named(by_element, (team, sport, slot, name), m["file"]) if m["file"] else []
                if m["file"] and not files:
                    problems.append(f"{schema} game {g['gameID']} ({g['yr']}): {name!r} has no file {m['file']!r}.")
                shown += [(slot, f["viewpoint"], f["path"]) for f in files]
                used.add((slot, legacy_id, name))
                worn.setdefault((slot, legacy_id), []).append((g["yr"], name))
            if len(numbers) > 1:
                problems.append(
                    f"{schema} game {g['gameID']} ({g['yr']}): its rows name numbers {', '.join(sorted(numbers))}."
                )
            if len(chosen) == len(LEGACY):
                number = next(iter(numbers), None)
                key = (tuple(chosen[s] for s in LEGACY), number)
                for s in LEGACY if number else ():
                    files = numbered(by_element, (team, sport, s, chosen[s]), number)
                    combination_files[key] = combination_files.get(key, []) + [
                        (s, f["viewpoint"], f["path"]) for f in files
                    ]
                worn.setdefault(("combination", combo["comboID"]), []).append((g["yr"], key))
                worn_patches = []
                for n, rule in enumerate(program["patches"]):
                    slot = rule.get("slot", "jersey")
                    first, last = rule["seasons"]
                    on = (team, sport, slot, chosen[slot])
                    if first <= g["yr"] <= last and (not rule.get("drawn") or rule["token"] in drawn.get(on, ())):
                        worn_patches.append((slot, rule["token"]))
                        applied.add(n)
                games.append(
                    {"id": g["gameID"], "year": g["yr"], "elements": key[0], "number": key[1],
                     "patches": sorted(worn_patches), "files": sorted(shown)}
                )  # fmt: skip
        problems += [
            f"{schema} {slot} {i}: {name!r} is listed, but no game takes it."
            for slot in LEGACY
            for i, m in sorted(program[slot].items())
            for name in m["elements"]
            if (slot, i, name) not in used
        ]
        problems += [
            f"{schema} patch {rule['token']!r} ({rule['seasons'][0]}–{rule['seasons'][1]}) is on no game."
            for n, rule in enumerate(program["patches"])
            if n not in applied
        ]
        legacy_rows = []
        for slot, (column, name_column, image_column) in LEGACY.items():
            for i, r in sorted(rows[slot].items()):
                legacy_rows.append(
                    {"table": slot, "id": i, "name": r[name_column], "image": r[image_column],
                     "spans": spans(worn.get((slot, i), [])), "held": i in program[slot] and program[slot][i]["held"]}
                )  # fmt: skip
        for i, c in sorted(combos.items()):
            legacy_rows.append(
                {"table": "combination", "id": i, "name": c["cName"], "image": c["cImage"],
                 "spans": spans(worn.get(("combination", i), [])), "held": False}
            )  # fmt: skip
        programs.append(
            {
                "team": team,
                "schema": schema,
                "event_patches": program.get("event_patches"),
                "games": games,
                "combinations": sorted({(g["elements"], g["number"]) for g in games}, key=lambda k: (k[0], k[1] or "")),
                "combination_files": {k: sorted(set(v)) for k, v in combination_files.items()},
                "legacy_rows": legacy_rows,
            }
        )
    if problems:
        raise Problems(problems)
    return {"sport": cfg["sport"], "reviewed_by": cfg.get("reviewed_by"), "programs": programs}


def numbered(by_element: dict, element: tuple, number: str) -> list:
    """The element's plain files numbered `number` (no patch), one per view; a view with two takes neither."""
    return one_per_view([f for f in by_element.get(element, []) if f["number"] == number and not f["patches"]])


def named(by_element: dict, element: tuple, stem: str) -> list:
    """The element's files named `stem` (without .png), one per view."""
    return one_per_view([f for f in by_element.get(element, []) if Path(f["path"]).stem == stem])


def one_per_view(files: list) -> list:
    """`files` kept only where each is the one of its view, in view order."""
    views = Counter(f["viewpoint"] for f in files)
    return sorted((f for f in files if views[f["viewpoint"]] == 1), key=lambda f: f["viewpoint"])


def label(key) -> str:
    """A span's key as text: an element name, or a combination's elements joined by ' / ', with its number."""
    if isinstance(key, tuple):
        names, number = key
        return " / ".join(names) + (f", no. {number}" if number else "")
    return key


def split_note(row: dict) -> str | None:
    """A legacy row worn as more than one element or combination: which, and in which seasons."""
    if len(row["spans"]) < 2:
        return None
    parts = [f"{label(k)} {a}–{b}" if a != b else f"{label(k)} {a}" for k, a, b, _ in row["spans"]]
    return "Split by season: " + "; ".join(parts) + "."


def row_note(row: dict) -> str | None:
    """The notes a legacy row's `legacy_rows` record carries: its split, that it was held, or that nothing wears it."""
    if not row["spans"]:
        return "No game wears it."
    notes = [
        n
        for n in (split_note(row), "Held: worn after a newer element of its kind was out." if row["held"] else None)
        if n
    ]
    return " ".join(notes) or None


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
        if held := [r for r in rows if r["held"]]:
            log(
                "  held (worn after a newer element of its kind): " + ", ".join(f"{r['table']} {r['id']}" for r in held)
            )
        patches = Counter(t for g in p["games"] for _, t in g["patches"])
        if patches:
            log("  season patches: " + ", ".join(f"{t} on {n} game(s)" for t, n in sorted(patches.items())))
        if shown := [g for g in p["games"] if g["files"]]:
            stems = sorted({Path(f[2]).stem for g in shown for f in g["files"]})
            log(f"  {len(shown)} game(s) show a chosen file: " + ", ".join(stems))
        for key, files in sorted(p["combination_files"].items()):
            log(f"  {label(key)} shows its number in " + ", ".join(f"{s} {v}" for s, v, _ in files) + ".")
        if p["event_patches"]:
            log(f"  a game at an event wears that event's patch on its {p['event_patches']}, as the load finds it.")


# ------------------------------------------------------------------ load


def element_ids(cur, team: str, sport: str) -> dict:
    """{(slot, element name): id} for one team's program in `sport`."""
    cur.execute(
        "SELECT e.slot::text, e.name, e.id FROM elements e JOIN programs p ON p.id = e.program_id "
        "JOIN teams t ON t.id = p.team_id WHERE t.name = %s AND p.sport = %s",
        (team, sport),
    )
    return {(slot, name): i for slot, name, i in cur.fetchall()}


def combination_id(cur, program: int, chosen: dict, files: dict, counts: dict) -> int:
    """The id of `program`'s combination of exactly these {slot: element id} and {(slot, view): file id}, inserted if none."""
    found = one(
        cur,
        "SELECT c.id FROM combinations c WHERE c.program_id = %s AND "
        "(SELECT jsonb_object_agg(ce.slot, ce.element_id) FROM combination_elements ce WHERE ce.combination_id = c.id) "
        "= %s::jsonb AND COALESCE((SELECT jsonb_object_agg(cf.slot || ' ' || cf.viewpoint, cf.file_id) "
        "FROM combination_files cf WHERE cf.combination_id = c.id), '{}'::jsonb) = %s::jsonb ORDER BY c.id LIMIT 1",
        (program, json.dumps(chosen), json.dumps({f"{s} {v}": f for (s, v), f in files.items()})),
    )
    if found is not None:
        return found
    cid = one(cur, "INSERT INTO combinations (program_id) VALUES (%s) RETURNING id", (program,))
    for slot, element in chosen.items():
        cur.execute(
            "INSERT INTO combination_elements (combination_id, slot, element_id) VALUES (%s, %s, %s)",
            (cid, slot, element),
        )
    for (slot, view), file in files.items():
        cur.execute(
            "INSERT INTO combination_files (combination_id, slot, viewpoint, file_id) VALUES (%s, %s, %s, %s)",
            (cid, slot, view, file),
        )
    counts["combinations inserted"] += 1
    return cid


def file_ids(cur, paths: set) -> dict:
    """{artwork path: element_files id} for those of `paths` in the database."""
    cur.execute("SELECT path, id FROM element_files WHERE path = ANY(%s)", (sorted(paths),))
    return dict(cur.fetchall())


def load(conn, result: dict) -> dict:
    """Write `result` in the caller's transaction; returns counts. Raises Problems if an element, file, token or program is missing.

    Patches: a program's season patches, and with `event_patches` the patch
    whose label is the game's event (`Hawaii Bowl`), go in
    `appearance_tokens`, and a row's chosen file in `appearance_files`. The
    import owns both for every appearance it gives a combination: a rerun
    replaces them with what the config says, so a correction to one of
    these games goes in the config.
    """
    sport = result["sport"]
    counts = {
        "combinations inserted": 0,
        "appearances given a combination": 0,
        "legacy games not in the database": 0,
        "patches recorded": 0,
        "files shown": 0,
        "event patches not drawn on the element": 0,
    }
    with conn.cursor() as cur:
        for p in result["programs"]:
            program = one(
                cur,
                "SELECT p.id FROM programs p JOIN teams t ON t.id = p.team_id WHERE t.name = %s AND p.sport = %s",
                (p["team"], sport),
            )
            ids = element_ids(cur, p["team"], sport)
            missing = sorted({(s, n) for names, _ in p["combinations"] for s, n in zip(LEGACY, names, strict=True)} - set(ids))  # fmt: skip
            if program is None or missing:
                raise Problems(
                    [f"{p['team']} {sport} has no program: run hs_games.py load first."]
                    if program is None
                    else [
                        f"{p['team']} {s} {n!r} is not in the database: run elements.py load first." for s, n in missing
                    ]
                )
            paths = {f[2] for fs in p["combination_files"].values() for f in fs}
            paths |= {f[2] for g in p["games"] for f in g["files"]}
            files = file_ids(cur, paths)
            problems = [
                f"{path}: not in the database: run elements.py load first." for path in sorted(paths - set(files))
            ]
            if problems:
                raise Problems(problems)
            combos = {}
            for key in p["combinations"]:
                chosen = {s: ids[(s, n)] for s, n in zip(LEGACY, key[0], strict=True)}
                shown = {(s, v): files[path] for s, v, path in p["combination_files"].get(key, [])}
                combos[key] = combination_id(cur, program, chosen, shown, counts)
            tokens = {}
            for token in sorted({t for g in p["games"] for _, t in g["patches"]}):
                tokens[token] = one(cur, "SELECT id FROM tokens WHERE sport = %s AND token = %s", (sport, token))
                if tokens[token] is None:
                    problems.append(f"Token {token!r} ({sport}) is not in the database: run elements.py load first.")
            if problems:
                raise Problems(problems)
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
                    "UPDATE appearances SET combination_id = %s WHERE game_id = %s AND team_id = %s RETURNING id",
                    (combos[(g["elements"], g["number"])], game, team),
                )
                appearance = cur.fetchone()
                if appearance is None:
                    continue
                counts["appearances given a combination"] += 1
                worn = [(s, tokens[t]) for s, t in g["patches"]]
                if p["event_patches"]:
                    slot = p["event_patches"]
                    cur.execute(
                        "SELECT t.id FROM games g JOIN tokens t ON t.label = g.event AND t.sport = g.sport "
                        "AND t.scope = 'patch' WHERE g.id = %s",
                        (game,),
                    )
                    for (token,) in cur.fetchall():
                        worn.append((slot, token))
                        element = ids[(slot, g["elements"][list(LEGACY).index(slot)])]
                        drawn = one(
                            cur,
                            "SELECT count(*) FROM element_files f JOIN element_file_tokens ft ON ft.file_id = f.id "
                            "WHERE f.element_id = %s AND ft.token_id = %s",
                            (element, token),
                        )
                        counts["event patches not drawn on the element"] += not drawn
                cur.execute("DELETE FROM appearance_tokens WHERE appearance_id = %s", (appearance[0],))
                cur.execute("DELETE FROM appearance_files WHERE appearance_id = %s", (appearance[0],))
                for slot, view, path in g["files"]:
                    cur.execute(
                        "INSERT INTO appearance_files (appearance_id, slot, viewpoint, file_id) VALUES (%s, %s, %s, %s)",
                        (appearance[0], slot, view, files[path]),
                    )
                    counts["files shown"] += 1
                for slot, token in sorted(set(worn)):
                    cur.execute(
                        "INSERT INTO appearance_tokens (appearance_id, slot, token_id) VALUES (%s, %s, %s)",
                        (appearance[0], slot, token),
                    )
                    counts["patches recorded"] += 1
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
                     result["reviewed_by"], row_note(r)),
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
    parser.add_argument("--config", help=f"the mapping config, from the project root (default: {CONFIG})")
    parser.add_argument("--inventory", help=f"the inventory to read elements from (default: {elements.INVENTORY})")
    parser.add_argument("--database-url", help="for load: the database (default: DATABASE_URL)")
    parser.add_argument("--apply", action="store_true", help="for load: commit, rather than roll back")
    common.add_root_arg(parser)
    args = parser.parse_args(argv)
    root = common.root_from(args)
    inventory = Path(args.inventory) if args.inventory else root / elements.INVENTORY
    config = Path(args.config) if args.config else CONFIG
    try:
        result = build(root, Path(args.dump).expanduser(), inventory, config)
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
