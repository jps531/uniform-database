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
            stripe:                             # two of them
              - {location: sleeve, color: [white, maroon, white]}
              - {location: side, style: single}
            with:
              NoName: {name_on_back: none}      # what a variation changes

A group (`stripe`, `logo`) takes one item or a list of them, `none`, or
`yes` when that is all that is known. Its own yes/no is filled in. Under
`with`, a patch or variation's labels replace the piece's when it was worn:
a whole group at a time. A part that can't apply (an M color, on a logo that
isn't the M-State) is left out, and recorded as `none`. A part with a
`default` can be left out where the default is right: a sticker is on the
back unless its label gives another `location`, and a helmet's or jersey's
logo has no `pattern` inside it unless one is given. An attribute not mentioned
isn't labeled yet, and the site says so; it never means `none`. Only
reviewed labels belong here.

VERSIONS. Where the drawings of one piece differ (its back came lettered A,
B, C as the stickers changed), what isn't true of all of them says which:

    2004 White:
      back_bumper_style:
        - {value: Blank, versions: [A]}
        - {value: Bulldogs, versions: [B]}
      sticker:
        - {name: American flag}                 # on both
        - {name: "SEC, pennant", versions: [B]} # so A has none of it

A version is words of a drawing's name after the piece's own: `B`, `State`,
or `Speedflex State` where the State of another helmet type differs. A
player's number is one too: `"4"`, or `2 A` where the number is drawn twice,
for a jersey whose players wore different fonts. Such a
label is loaded with its drawings, and is true of a game that shows one of
them (`appearance_drawings`, from drawings.py: run it after the games).

SEASONS. What was true in some seasons only says which: `1994`, `1991 to
1992` or `1993 on`, by the season's own year (`seasons.year_start`):

    1991 White:
      manufacturer:
        - {value: none, seasons: 1991 to 1992}
        - {value: apex, seasons: 1993 on}
      maker_logo: {color: maroon, seasons: 1993 on}   # none in any other season

Under `with`, the piece's own labels stand in the other seasons. One entry
can't have both versions and seasons.

PATCHES. A jersey's labels describe every patch it ever had. One it didn't
always have is recorded on the games that wore it (`appearance_tokens`), and
says so here:

    2012 Maroon:
      patch:
        - {name: "SEC, round", location: left_chest, color: [white, maroon]}   # on it every day
        - {name: Nick Bell, location: left_chest, worn: by game}               # and beside it, some days
        - {name: Liberty Bowl, location: right_chest, worn: by game}
    2004 White:
      patch: {name: "SEC, pennant", location: left_chest, color: [white, maroon]}
      with:
        SEC75: {patch: {name: SEC75, location: left_chest}}                    # in the pennant's place

`name` is then the patch's token, as in configs/modifiers_{sport}.yaml. A
patch any of a jersey's drawings names must be described, once its `patch`
is labeled. Its `location`, like a manufacturer logo's, is the player's own
right or left, not the viewer's.

CHECKS. Every piece must be in the inventory; every attribute and value
approved for its slot; one value given where only one makes sense; and a
helmet whose name says its finish must be labeled with it. Everything wrong
is listed together, and nothing loads until it is right.

LOAD. One transaction, after elements.py. The attributes, values and labels
in the database become exactly these. Without --apply it is rolled back.
The database is DATABASE_URL, or --database-url.
"""

import argparse
import re
import sys
from collections import Counter
from pathlib import Path
from typing import NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))

import common  # noqa: E402
import elements  # noqa: E402
from pg import Problems, connect, database_url  # noqa: E402

CONFIG = Path("configs/attributes.yaml")
LABELS = Path("configs/labels")
NONE = "none"
YES_NO = {"yes": "Yes", "no": "No"}
EVERY = "all"  # the slot whose attributes every other has too
SPAN = re.compile(r"(\d{4})(?: to (\d{4})| (on))?")


class Span(NamedTuple):
    """The first and last seasons something is true in; None is no limit."""

    first: int | None
    last: int | None

    def __str__(self) -> str:
        """As a label writes it."""
        if self.last is None:
            return f"{self.first} on"
        return str(self.first) if self.first == self.last else f"{self.first} to {self.last}"


def outside(spans: list) -> list:
    """The spans of seasons that none of these cover, in order."""
    out, start = [], 0
    for first, last in sorted((s.first or 0, 9999 if s.last is None else s.last) for s in spans):
        if first > start:
            out.append(Span(start or None, first - 1))
        start = max(start, last + 1)
    return out if start > 9999 else [*out, Span(start or None, None)]


# ------------------------------------------------------------------ attributes


def values_of(given, colors: dict, patches: dict, also=()) -> dict:
    """An attribute's approved values, {value: label}, with the names in `also` after them, and `none` last but for a yes/no."""
    if given == "yes_no":
        return dict(YES_NO)
    named = {"colors": colors, "patches": patches}
    if isinstance(given, list):  # names, each its own label
        given = {v: v for v in given}
    listed = named[given] if isinstance(given, str) else {str(k): v for k, v in (given or {}).items()}
    return {**listed, **{v: v for v in also}, NONE: "None"}


def load_attributes(root: Path) -> dict:
    """{slot: {key: {"label", "group", "part", "many", "order", "only", "default", "values"}}}, in the config's order; a group's own key has part None and its parts follow it."""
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
                    "only": e.get("only") or {},
                    "default": e.get("default"),
                    "values": values_of(e["values"], colors, patches, e.get("also") or ()),
                }
    return out


# ------------------------------------------------------------------ labels


def text(value) -> str:
    """A value as written: YAML reads yes and no as true and false."""
    return {True: "yes", False: "no"}[value] if isinstance(value, bool) else str(value)


class Reader:
    """Turns one piece's labels into rows, keeping what is wrong with them."""

    def __init__(self, known: dict, where: str, drawn=(), patches=()):
        """`known` is the slot's attributes; `where` names the piece in a problem; `drawn` is its drawings, (view, words of the name after the piece's own, path); `patches` is the sport's patch tokens."""
        self.known, self.where, self.rows, self.problems = known, where, [], []
        self.drawn, self.patches, self.adds = list(drawn), patches, False

    def bad(self, line: str) -> None:
        """Keep a problem."""
        self.problems.append(f"{self.where}: {line}")

    def put(self, key: str, value, token, item: int = 1, only=None) -> None:
        """The rows of one attribute: a value, or several in order; of `only` some of its drawings (a set), or in some seasons (a Span), if given."""
        a = self.known[key]
        given = [text(v) for v in (value if isinstance(value, list) else [value])]
        if not given or (len(given) > 1 and (not a["many"] or NONE in given)):
            return self.bad(f"{key} takes {'colors or `none`, not both' if a['many'] else 'one value'}, not {given}.")
        for position, v in enumerate(given, 1):
            if v not in a["values"]:
                self.bad(f"{key}: {v!r} is not an approved value. If it is right, add it to {CONFIG}.")
            else:
                span = only if isinstance(only, Span) else Span(None, None)
                paths = tuple(sorted(self.drawn[i][2] for i in only)) if isinstance(only, set) else None
                self.rows.append((key, v, token, item, position, paths, span, self.adds))

    def versions(self, key: str, given) -> set:
        """The drawings some versions are, by their place in `drawn`; a problem for each version nothing is drawn as."""
        found = set()
        for v in given if isinstance(given, list) and given else [given]:
            match = {i for i, (_, words, _) in enumerate(self.drawn) if v and set(str(v).split()) <= words}
            if not match:
                self.bad(f"{key}: nothing is drawn as version {v!r}.")
            found |= match
        return found

    def span(self, key: str, given) -> Span | None:
        """The seasons an entry says, `1991 to 1992`; None, and a problem, if they can't be read."""
        m = SPAN.fullmatch(str(given))
        if m and (not m[2] or m[1] < m[2]):
            return Span(int(m[1]), None if m[3] else int(m[2] or m[1]))
        return self.bad(f"{key}: seasons {given!r} should be written `1994`, `1991 to 1992` or `1993 on`.")

    def by_season(self, key: str, value: list, token) -> None:
        """The rows of one attribute whose value differs by season, an `item` each: one value a season, with no season left out between them."""
        spans = [self.span(key, given["seasons"]) for given in value]
        if None in spans:
            return
        for before, after in zip(spans, spans[1:]):
            if before.last is None or after.first != before.last + 1:
                self.bad(f"{key}: {after} doesn't follow {before}.")
        for n, (given, span) in enumerate(zip(value, spans), 1):
            self.put(key, given["value"], token, n, span)

    def varied(self, key: str, value: list, token) -> None:
        """The rows of one attribute whose value differs by version, an `item` each: every drawing of those views has one value."""
        if all(set(given) == {"value", "seasons"} for given in value):
            return self.by_season(key, value, token)
        taken = set()
        for n, given in enumerate(value, 1):
            if set(given) != {"value", "versions"}:
                return self.bad(
                    f"{key}, where versions differ, is a list of {{value, versions}}, or by season of {{value, seasons}}."
                )
            these = self.versions(key, given["versions"])
            if taken & these:
                self.bad(f"{key}: {given['versions']} already has a value.")
            taken |= these
            self.put(key, given["value"], token, n, these)
        words = [sorted(self.drawn[i][1]) for i in self.others(taken)]
        if left := {" ".join([w for w in ws if not w.isdigit()] or ws) for ws in words}:
            self.bad(f"{key}: no value for {', '.join(sorted(left))}.")

    def others(self, taken: set) -> set:
        """The drawings of the same views that aren't among these."""
        views = {self.drawn[i][0] for i in taken}
        return {i for i, d in enumerate(self.drawn) if d[0] in views} - taken

    def inapplicable(self, key: str, parts: dict, item: dict, token, n: int, only=None) -> None:
        """`none` for each part an item can't have (`only`), and a problem if it is given one. Unknown until the part it depends on is labeled."""
        have = {part: [text(x) for x in (v if isinstance(v, list) else [v])] for part, v in item.items()}
        for part, full in parts.items():
            for other, allowed in self.known[full]["only"].items():
                if other in have and not set(have[other]) & set(allowed):
                    if part in item:
                        self.bad(f"{key} has a {part} only where its {other} is {' or '.join(allowed)}.")
                    else:
                        self.put(full, NONE, token, n, only)
                        have[part] = [NONE]

    def group(self, key: str, value, token) -> None:
        """The rows of a group: its yes/no, and each item's parts, with the default of any it leaves out. `none` is none of every part."""
        parts = {a["part"]: k for k, a in self.known.items() if a["group"] == key and a["part"]}
        usual = {part: self.known[full]["default"] for part, full in parts.items() if self.known[full]["default"]}
        if not isinstance(value, (dict, list)) and text(value) in (NONE, "no"):
            return self.without(key, parts, token)
        items = [] if not isinstance(value, (dict, list)) and text(value) == "yes" else value
        items = [items] if isinstance(items, dict) else items
        if not isinstance(items, list) or not all(isinstance(i, dict) and i for i in items) or value == []:
            return self.bad(f"{key} is `yes`, `none`, or its {', '.join(parts)}.")
        if by_game := [i for i in items if "worn" in i]:
            if always := [i for i in items if "worn" not in i]:
                self.group(key, always, token)
            else:
                self.without(key, parts, token)
            return self.by_game(key, by_game, token)
        if any("seasons" in i for i in items) and any("versions" in i for i in items):
            return self.bad(f"{key} differs by version or by season, not both.")
        seasonal = any("seasons" in i for i in items)
        if seasonal:
            drawn = [self.span(key, i["seasons"]) if "seasons" in i else None for i in items]
            if any(d is None and "seasons" in i for i, d in zip(items, drawn)):
                return
        else:
            drawn = [self.versions(key, i["versions"]) if "versions" in i else None for i in items]
        some = drawn and None not in drawn
        having = set().union(*drawn) if some and not seasonal else None
        without = outside(drawn) if some and seasonal else []
        for n, only in enumerate(outside(without) if without else [having], 1):
            self.put(key, "yes", token, n, only)
        for n, (item, only) in enumerate(zip(items, drawn), 1):
            item = usual | {part: v for part, v in item.items() if part not in ("versions", "seasons")}
            self.inapplicable(key, parts, item, token, n, only)
            for part, v in item.items():
                if part in parts:
                    self.put(parts[part], v, token, n, only)
                else:
                    self.bad(f"{key} has no {part!r}: only {', '.join(parts)}.")
        if having and (rest := self.others(having)):
            self.without(key, parts, token, len(items) + 1, rest)
        for n, span in enumerate(without if token is None else [], len(items) + 1):
            self.without(key, parts, token, n, span)

    def by_game(self, key: str, items: list, token) -> None:
        """The rows of patches that games record: each true with its token, as well as what the piece always has."""
        for n, item in enumerate(items, 1 + max((r[3] for r in self.rows if r[0] == key), default=0)):
            name = item.get("name")
            if key != "patch" or token or item["worn"] != "by game" or {"versions", "seasons"} & set(item):
                self.bad(f"{key}: only a piece's own patch is `worn: by game`, and then not by version or season.")
            elif name not in self.patches:
                self.bad(f"{key}: {name!r} is worn by game, so it must be a patch in the sport's vocabulary.")
            else:
                self.adds = True
                self.group(key, {k: v for k, v in item.items() if k != "worn"}, name)
                self.rows = [(*r[:3], n, *r[4:]) if r[7] and r[2] == name else r for r in self.rows]
                self.adds = False

    def without(self, key: str, parts: dict, token, item: int = 1, only=None) -> None:
        """The rows of a piece, or of some of its drawings, with none of a group."""
        self.put(key, "no", token, item, only)
        for full in parts.values():
            self.put(full, NONE, token, item, only)

    def read(self, labels: dict, token=None) -> None:
        """Every attribute of a piece, or of one of its variations."""
        for key, value in labels.items():
            a = self.known.get(key)
            if a is None or a["part"]:
                self.bad(f"{key!r} is not an attribute of its slot in {CONFIG}.")
            elif any(b["part"] and b["group"] == key for b in self.known.values()):
                self.group(key, value, token)
            elif isinstance(value, list) and value and all(isinstance(v, dict) for v in value):
                self.varied(key, value, token)
            else:
                self.put(key, value, token)


def drawings(built: dict) -> dict:
    """{piece: [(view, the words of a drawing's name after the piece's own, less any surname, path)]}, of elements.build's files."""
    out = {}
    for f in built["files"]:
        words = " ".join(filter(None, (f["form"], f["number"], f["sequence"], *f["patches"]))).split()
        out.setdefault(f["element"], []).append((f["viewpoint"], frozenset(words), f["path"]))
    return out


def load_labels(root: Path, attributes: dict, built: dict) -> dict:
    """{(team, sport, slot, element): [(attribute, value, token or None, item, position, the drawings it is true of or None for all, its Span of seasons, whether it adds to the piece's own), …]}, checked against the pieces of elements.build."""
    out, problems, drawn, patches = {}, [], drawings(built), {}
    for f in built["files"]:
        patches.setdefault(f["element"], set()).update(f["patches"])
    scoped = {s: {r[1] for r in rows if r[4] in elements.FILE_SCOPES} for s, rows in built["tokens"].items()}
    worn = {s: {r[1] for r in rows if r[4] == "patch"} for s, rows in built["tokens"].items()}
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
                        r = Reader(attributes[slot], where, drawn.get(key, ()), worn[sport])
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
                        described = {token for k, _, token, *_ in r.rows if k == "patch"}
                        for token in sorted(
                            patches.get(key, set()) & worn[sport] - described if "patch" in labels else ()
                        ):
                            r.bad(f"{token} is drawn on it, but its labels don't describe it.")
                        problems += r.problems
                        out[key] = r.rows
    if problems:
        raise Problems(problems)
    return out


def report(attributes: dict, labels: dict, built: dict, log=print) -> None:
    """Print how many attributes there are, and how many pieces of each sport are labeled, of those with artwork in a sport's own tree (not an opponent's helmet), and how many differ by version."""
    for slot, known in attributes.items():
        log(f"  {slot}: {len(known)} attributes")
    ours = {f["element"] for f in built["files"] if f["tree"] == "uniform"}
    pieces, done = Counter(k[1] for k in ours), Counter(k[1] for k in labels)
    log(f"{len(labels):,} of {len(ours):,} pieces labeled.")
    for sport in sorted(done):
        log(f"  {sport}: {done[sport]:,} of {pieces[sport]:,}")
    if n := sum(any(r[5] for r in rows) for rows in labels.values()):
        log(f"  {n:,} with something that differs between versions")
    if n := sum(any(any(r[6]) for r in rows) for rows in labels.values()):
        log(f"  {n:,} with something that differs between seasons")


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
            (
                ids[k],
                k[2],
                attribute,
                value,
                tokens[(k[1], token)] if token else None,
                item,
                position,
                bool(paths),
                *span,
                adds,
            )
            for k, found in labels.items()
            for attribute, value, token, item, position, paths, span, adds in found
        ]
        cur.executemany(
            "INSERT INTO element_attributes (element_id, slot, attribute, value, token_id, item, position, by_drawing, "
            "first_season, last_season, adds) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            rows,
        )
        cur.executemany(
            "INSERT INTO element_attribute_files (label_id, file_id) "
            "SELECT ea.id, f.id FROM element_attributes ea JOIN element_files f ON f.element_id = ea.element_id "
            "WHERE ea.element_id = %s AND ea.attribute = %s AND ea.token_id IS NOT DISTINCT FROM %s "
            "AND ea.item = %s AND ea.position = %s AND f.path = ANY(%s)",
            [
                (ids[k], attribute, tokens[(k[1], token)] if token else None, item, position, list(paths))
                for k, found in labels.items()
                for attribute, _, token, item, position, paths, *_ in found
                if paths
            ],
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
