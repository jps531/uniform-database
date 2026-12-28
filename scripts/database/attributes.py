#!/usr/bin/env python3
"""
Load what each piece can be filtered by into Postgres: the approved attributes, and the reviewed labels.

    uv run scripts/database/attributes.py check              # check both; writes nothing
    uv run scripts/database/attributes.py load               # dry run against the database
    uv run scripts/database/attributes.py load --apply       # write

ATTRIBUTES. configs/attributes.yaml lists them by slot, with the values each
can have; its comments explain the format.

LABELS. configs/labels/*.yaml says what each piece has, by sport, team, slot
and element, the folder's name:

    football:
      Mississippi State:
        helmet:
          2025 Black:
            facemask_color: black
            stripe: {style: bordered, color: [white, maroon, white]}
            pattern: none                       # looked for, and not there
        jersey:
          2023 Maroon:
            name_on_back: yes
            stripe:                             # two of them
              - {location: sleeve, color: [white, maroon, white]}
              - {location: side, style: single}
            with:
              NoName: {name_on_back: no}        # what a variation changes

A group (`stripe`, `logo`) takes one item or a list of them, `none`, or
`yes` when that is all that is known. Its own yes/no is filled in. Under
`with`, a patch or variation's labels replace the piece's when it was worn:
a whole group at a time. An attribute not mentioned isn't labeled yet, and
the site says so; it never means `none`. Only reviewed labels belong here.

CHECKS. Every piece must be in the inventory; every attribute and value
approved for its slot; one value given where only one makes sense; and a
helmet whose name says its finish must be labeled with it. Everything wrong
is listed together, and nothing loads until it is right.

LOAD. One transaction, after elements.py. The attributes, values and labels
in the database become exactly these. Without --apply it is rolled back.
The database is DATABASE_URL, or --database-url.
"""

import argparse
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))

import common  # noqa: E402
import elements  # noqa: E402
from pg import Problems, connect, database_url  # noqa: E402

CONFIG = Path("configs/attributes.yaml")
LABELS = Path("configs/labels")
NONE = "none"
YES_NO = {"yes": "Yes", "no": "No"}
EVERY = "all"  # the slot whose attributes every other has too


# ------------------------------------------------------------------ attributes


def values_of(given, colors: dict, patches: dict) -> dict:
    """An attribute's approved values, {value: label}, `none` last but for a yes/no."""
    if given == "yes_no":
        return dict(YES_NO)
    named = {"colors": colors, "patches": patches}
    listed = named[given] if isinstance(given, str) else {str(k): v for k, v in (given or {}).items()}
    return {**listed, NONE: "None"}


def load_attributes(root: Path) -> dict:
    """{slot: {key: {"label", "group", "part", "many", "order", "values"}}}, in the config's order; a group's own key has part None and its parts follow it."""
    ways = common.load_yaml(root / "configs" / "slots_global.yaml")["colorways"]
    colors = {k: (v or {}).get("label") or k.replace("_", " ").title() for k, v in ways.items()}
    patches = {}
    for path in sorted((root / "configs").glob("modifiers_*.yaml")):
        for v in (common.load_yaml(path).get("tokens") or {}).values():
            if v.get("scope") == "patch":
                patches[common.token_name(v)] = v.get("label") or common.token_name(v)
    slots = common.load_yaml(root / CONFIG)["slots"]
    out = {}
    for slot, own in slots.items():
        if slot == EVERY:
            continue
        found = out[slot] = {}
        for key, a in {**own, **slots[EVERY]}.items():
            parts = a.get("parts")
            entries = [(key, None, a | {"values": "yes_no"} if parts else a)]
            entries += [(f"{key}_{part}", part, p) for part, p in (parts or {}).items()]
            for full, part, e in entries:
                found[full] = {
                    "label": e["label"],
                    "group": key,
                    "part": part,
                    "many": bool(e.get("many")),
                    "order": e.get("order") if e.get("many") else None,
                    "values": values_of(e["values"], colors, patches),
                }
    return out


# ------------------------------------------------------------------ labels


def text(value) -> str:
    """A value as written: YAML reads yes and no as true and false."""
    return {True: "yes", False: "no"}[value] if isinstance(value, bool) else str(value)


class Reader:
    """Turns one piece's labels into rows, keeping what is wrong with them."""

    def __init__(self, known: dict, where: str):
        """`known` is the slot's attributes; `where` names the piece in a problem."""
        self.known, self.where, self.rows, self.problems = known, where, [], []

    def bad(self, line: str) -> None:
        """Keep a problem."""
        self.problems.append(f"{self.where}: {line}")

    def put(self, key: str, value, token, item: int = 1) -> None:
        """The rows of one attribute: a value, or several in order."""
        a = self.known[key]
        given = [text(v) for v in (value if isinstance(value, list) else [value])]
        if not given or (len(given) > 1 and (not a["many"] or NONE in given)):
            return self.bad(f"{key} takes {'colors or `none`, not both' if a['many'] else 'one value'}, not {given}.")
        for position, v in enumerate(given, 1):
            if v not in a["values"]:
                self.bad(f"{key}: {v!r} is not an approved value. If it is right, add it to {CONFIG}.")
            else:
                self.rows.append((key, v, token, item, position))

    def group(self, key: str, value, token) -> None:
        """The rows of a group: its yes/no, and each item's parts. `none` is none of every part."""
        parts = {a["part"]: k for k, a in self.known.items() if a["group"] == key and a["part"]}
        if not isinstance(value, (dict, list)) and text(value) in (NONE, "no"):
            self.put(key, "no", token)
            for full in parts.values():
                self.put(full, NONE, token)
            return
        items = [] if not isinstance(value, (dict, list)) and text(value) == "yes" else value
        items = [items] if isinstance(items, dict) else items
        if not isinstance(items, list) or not all(isinstance(i, dict) and i for i in items) or value == []:
            return self.bad(f"{key} is `yes`, `none`, or its {', '.join(parts)}.")
        self.put(key, "yes", token)
        for n, item in enumerate(items, 1):
            for part, v in item.items():
                if part in parts:
                    self.put(parts[part], v, token, n)
                else:
                    self.bad(f"{key} has no {part!r}: only {', '.join(parts)}.")

    def read(self, labels: dict, token=None) -> None:
        """Every attribute of a piece, or of one of its variations."""
        for key, value in labels.items():
            a = self.known.get(key)
            if a is None or a["part"]:
                self.bad(f"{key!r} is not an attribute of its slot in {CONFIG}.")
            elif any(b["part"] and b["group"] == key for b in self.known.values()):
                self.group(key, value, token)
            else:
                self.put(key, value, token)


def load_labels(root: Path, attributes: dict, built: dict) -> dict:
    """{(team, sport, slot, element): [(attribute, value, token or None, item, position), …]}, checked against the pieces of elements.build."""
    out, problems = {}, []
    scoped = {s: {r[1] for r in rows if r[4] in elements.FILE_SCOPES} for s, rows in built["tokens"].items()}
    for path in sorted((root / LABELS).glob("*.yaml")):
        for sport, teams in (common.load_yaml(path) or {}).items():
            for team, slots in teams.items():
                for slot, pieces in slots.items():
                    for name, labels in pieces.items():
                        key, where = (team, sport, slot, str(name)), f"{path.name}: {team} {sport} {slot} {name}"
                        if key not in built["elements"] or slot not in attributes:
                            problems.append(f"{where}: no such piece in the inventory.")
                            continue
                        if key in out:
                            problems.append(f"{where}: labeled twice.")
                            continue
                        r = Reader(attributes[slot], where)
                        r.read({k: v for k, v in labels.items() if k != "with"})
                        for token, changes in (labels.get("with") or {}).items():
                            if token not in scoped[sport]:
                                r.bad(f"{token!r} is not a patch or variation of {sport}.")
                            else:
                                r.read(changes, token)
                        finish = built["elements"][key]["finish"]
                        said = {v for k, v, token, *_ in r.rows if k == "helmet_finish" and token is None}
                        if finish and said and said != {finish.lower()}:
                            r.bad(f"its name says {finish}, but it is labeled {said.pop()}.")
                        problems += r.problems
                        out[key] = r.rows
    if problems:
        raise Problems(problems)
    return out


def report(attributes: dict, labels: dict, built: dict, log=print) -> None:
    """Print how many attributes there are, and how many pieces of each sport are labeled, of those with artwork in a sport's own tree (not an opponent's helmet)."""
    for slot, known in attributes.items():
        log(f"  {slot}: {len(known)} attributes")
    ours = {f["element"] for f in built["files"] if f["tree"] == "uniform"}
    pieces, done = Counter(k[1] for k in ours), Counter(k[1] for k in labels)
    log(f"{len(labels):,} of {len(ours):,} pieces labeled.")
    for sport in sorted(done):
        log(f"  {sport}: {done[sport]:,} of {pieces[sport]:,}")


# ------------------------------------------------------------------ load


def load(conn, attributes: dict, labels: dict) -> dict:
    """Make the database's attributes, values and labels exactly these, in the caller's transaction; returns counts."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT t.name, p.sport, e.slot::text, e.name, e.id FROM elements e "
            "JOIN programs p ON p.id = e.program_id JOIN teams t ON t.id = p.team_id"
        )
        ids = {(team, sport, slot, name): i for team, sport, slot, name, i in cur.fetchall()}
        cur.execute("SELECT sport, token, id FROM tokens")
        tokens = {(sport, token): i for sport, token, i in cur.fetchall()}
        if absent := [" ".join(k) for k in labels if k not in ids]:
            raise Problems([f"{k}: not in the database. Run elements.py load --apply first." for k in absent])
        cur.execute("DELETE FROM element_attributes")
        cur.execute("DELETE FROM attributes")
        names = [
            (slot, key, a["label"], a["group"], a["order"], n)
            for slot, known in attributes.items()
            for n, (key, a) in enumerate(known.items(), 1)
        ]
        cur.executemany(
            "INSERT INTO attributes (slot, key, label, group_key, value_order, position) VALUES (%s, %s, %s, %s, %s, %s)",
            names,
        )
        values = [
            (slot, key, value, label, n)
            for slot, known in attributes.items()
            for key, a in known.items()
            for n, (value, label) in enumerate(a["values"].items(), 1)
        ]
        cur.executemany(
            "INSERT INTO attribute_values (slot, attribute, value, label, position) VALUES (%s, %s, %s, %s, %s)", values
        )
        rows = [
            (ids[k], k[2], attribute, value, tokens[(k[1], token)] if token else None, item, position)
            for k, found in labels.items()
            for attribute, value, token, item, position in found
        ]
        cur.executemany(
            "INSERT INTO element_attributes (element_id, slot, attribute, value, token_id, item, position) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s)",
            rows,
        )
    return {"attributes": len(names), "approved values": len(values), "labels": len(rows)}


# ------------------------------------------------------------------ main


def main(argv=None, connector=connect) -> int:
    """Parse arguments and run check or load; returns the exit status."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("check", "load"))
    parser.add_argument(
        "--inventory", default=str(elements.INVENTORY), help="the inventory, relative to the project root"
    )
    parser.add_argument("--database-url", help="for load: the database (default: DATABASE_URL)")
    parser.add_argument("--apply", action="store_true", help="for load: commit, rather than roll back")
    common.add_root_arg(parser)
    args = parser.parse_args(argv)
    root = common.root_from(args)
    try:
        built = elements.build(root, root / args.inventory)
        attributes = load_attributes(root)
        labels = load_labels(root, attributes, built)
        report(attributes, labels, built)
        if args.command == "check":
            return 0
        with connector(database_url(args)) as conn:
            for k, v in load(conn, attributes, labels).items():
                print(f"  {k}: {v:,}")
            if args.apply:
                conn.commit()
                print("Written.")
            else:
                conn.rollback()
                print("Dry run: nothing written. Add --apply to write.")
    except Problems as e:
        print(f"{len(e.lines)} problem(s):\n  " + "\n  ".join(e.lines))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
