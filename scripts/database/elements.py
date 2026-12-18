#!/usr/bin/env python3
"""
Load every uniform element and its artwork files into Postgres, from the committed inventory.

    uv run scripts/database/elements.py check              # parse every name; writes nothing
    uv run scripts/database/elements.py load               # dry run against the database
    uv run scripts/database/elements.py load --apply       # write

WHAT. Every PNG of assets/inventory.tsv in a sport tree ({Sport}/…) or a
helmet or hat tree of Marks/ (Marks/Football/…, Marks/Baseball/…). Its
element folder becomes an `elements` row of the team's program, the file an
`element_files` row, and the patches and variations it names
`element_file_tokens` rows. Each sport's vocabulary, `extends` followed,
becomes its `tokens`. Logos, graphics and venues are not elements.

NAMES. An element folder is `{first year} {colorway} [{finish}] [{design}]
[{sequence}]`: the colorway is matched longest first against
configs/slots_global.yaml (its key, token or label) and stored as its key;
a finish token and a final sequence letter (any single capital, as
audit.py has it) are taken out; what is left is the design, as written. A
file is `{element} [{form}] [{sequence}] [{number}] [{patch…}]
[{surname}]`: forms, patches and variations are the sport's tokens, the
number is one or two digits kept as text, single capitals are sequence
letters (`C D` where a name has two), and words left over are a jersey's
surname. Anything else stops the load and is
listed, with every other problem.

LOAD. One transaction, keyed by element (program, slot, folder name) and by
file path, so the load can run again. A file no longer in the inventory is
deleted, and so is an element left with no files, unless a combination,
appearance or legacy row points at it: then the load stops and lists it.
Without --apply the transaction is rolled back after the counts are
printed. The database is DATABASE_URL, or --database-url.

The inventory is committed, so this runs anywhere a checkout does.
"""

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "migration"))

import audit  # noqa: E402
import common  # noqa: E402
import pg  # noqa: E402
from pg import Problems, connect, database_url, one  # noqa: E402

INVENTORY = Path("assets/inventory.tsv")
SLOTS = {"helmet", "hat", "jersey", "pants", "shorts", "socks"}
KINDS = {"modifier", "finish", "sequence", "shell", "cut", "style"}
FORM_KINDS = {"shell", "cut", "style"}
FILE_SCOPES = {"patch", "variation"}
YEAR = re.compile(r"^(\d{4}) (.+)$")
NUMBER = re.compile(r"(?<!\d)\d{1,2}(?!\d)")


# ------------------------------------------------------------------ vocabulary


def colorways(root: Path) -> list:
    """[(string as written, lowercased; colorway key)] from slots_global.yaml, longest first: key, token and label each match."""
    out = {}
    for key, v in (common.load_yaml(root / "configs" / "slots_global.yaml").get("colorways") or {}).items():
        out[str(key).replace("_", " ").lower()] = key
        if isinstance(v, dict):
            out.update({alt.lower(): key for alt in (v.get("token"), v.get("label")) if alt})
    return [(s, out[s]) for s in common.longest_first(out)]


def vocabulary(root: Path, sport: str) -> dict:
    """{token as written in names: its entry} for `sport`, `extends` followed."""
    tokens = common.load_vocabulary(root, sport).tokens
    return {common.token_name(v): v for v in tokens.values() if common.token_name(v)}


def token_rows(vocab: dict, sport: str, problems: list) -> list:
    """The `tokens` rows of one sport's vocabulary; a token with an unknown kind is a problem."""
    rows = []
    for token, v in sorted(vocab.items()):
        kind, scope = v.get("kind"), v.get("scope")
        if kind not in KINDS:
            problems.append(f"Token {token!r} ({sport}): kind {kind!r} is not one of {', '.join(sorted(KINDS))}.")
            continue
        operation = (v.get("operation") or "adds") if scope in FILE_SCOPES else None
        rows.append(
            (sport, token, v.get("label") or token, kind, scope, operation, v.get("theme"), bool(v.get("default")))
        )
    return rows


# ------------------------------------------------------------------ names


def whole(word: str, text: str):
    """The match of `word` as whole words in `text`, or None."""
    return re.search(rf"(?:^|(?<=\s)){re.escape(word)}(?=\s|$)", text)


def parse_element(name: str, cways: list, vocab: dict):
    """An element folder name -> its fields, or a string saying why it doesn't parse."""
    m = YEAR.match(name)
    year, rest = (int(m.group(1)), m.group(2)) if m else (None, name)
    found = next(((s, key) for s, key in cways if rest.lower() == s or rest.lower().startswith(s + " ")), None)
    if found is None:
        return f"no colorway of configs/slots_global.yaml after the year in {name!r}"
    tail = rest[len(found[0]) :].strip()
    sequence = finish = None
    last = tail.rsplit(" ", 1)[-1] if tail else ""
    if audit.SEQUENCE.fullmatch(last):
        sequence, tail = last, tail[: -len(last)].strip()
    for token in common.longest_first(t for t, v in vocab.items() if v.get("kind") == "finish"):
        if (m := whole(token, tail)) is not None:
            finish, tail = token, (tail[: m.start()] + tail[m.end() :]).strip()
            break
    return {
        "first_year": year,
        "colorway": found[1],
        "finish": finish,
        "design": " ".join(tail.split()) or None,
        "sequence": sequence,
    }


def parse_file(stem: str, element: str, slot: str, vocab: dict):
    """A file name (no extension) -> its form, sequence, number, surname and patches in order, or a string saying why not."""
    if stem != element and not stem.startswith(element + " "):
        return f"does not start with its element folder {element!r}"
    tail = " " + stem[len(element) :].strip() + " "
    wanted = [t for t, v in vocab.items() if v.get("kind") in FORM_KINDS or v.get("scope") in FILE_SCOPES]
    found = []
    for token in common.longest_first(wanted):
        while (m := whole(token, tail)) is not None:
            found.append((m.start(), token))
            tail = tail[: m.start()] + " " * len(token) + tail[m.end() :]
    found.sort()
    forms = [t for _, t in found if vocab[t].get("kind") in FORM_KINDS]
    if len(forms) > 1:
        return f"names more than one form: {', '.join(forms)}"
    number = None
    if (m := NUMBER.search(tail)) is not None:
        number, tail = m.group(0), tail[: m.start()] + tail[m.end() :]
    words = tail.split()
    letters = [w for w in words if audit.SEQUENCE.fullmatch(w)]
    words = [w for w in words if not audit.SEQUENCE.fullmatch(w)]
    if words and slot != "jersey":
        return f"{' '.join(words)!r} is not a token, number or sequence letter"
    return {
        "form": forms[0] if forms else None,
        "sequence": " ".join(letters) or None,
        "number": number,
        "surname": " ".join(words) or None,
        "patches": [t for _, t in found if vocab[t].get("scope") in FILE_SCOPES],
    }


# ------------------------------------------------------------------ build


def build(root: Path, inventory: Path) -> dict:
    """Everything the load writes: {"sports", "tokens", "elements", "files"}; raises Problems if any name doesn't parse."""
    cfg = common.load_config(root)
    assets = common.assets_root(root)
    cways = colorways(root)
    vocabs, sports, elements, files, problems = {}, {}, {}, [], []
    for row in audit.read_inventory(inventory):
        rel = Path(row["path"])
        place = audit.place_of(rel, assets, cfg)
        if row["kind"] != "png" or not isinstance(place, audit.Place) or place.tree not in ("sport", "Marks"):
            continue
        if place.slot not in SLOTS or len(rel.parts) != place.vi + 3:
            problems.append(
                f"{row['path']}: not {{team}}/{{slot}} {{viewpoint}}/{{element}}/{{file}} of a uniform slot."
            )
            continue
        sport = place.sport
        sports.setdefault(sport, rel.parts[1] if place.tree == "Marks" else rel.parts[0])
        if sport not in vocabs:
            vocabs[sport] = vocabulary(root, sport)
        name = rel.parts[place.vi + 1]
        key = (place.team, sport, place.slot, name)
        if key not in elements:
            parsed = parse_element(name, cways, vocabs[sport])
            if isinstance(parsed, str):
                problems.append(f"{row['path']}: {parsed}.")
                continue
            elements[key] = parsed
        parsed = parse_file(rel.stem, name, place.slot, vocabs[sport])
        if isinstance(parsed, str):
            problems.append(f"{row['path']}: {parsed}.")
            continue
        files.append(
            {
                **parsed,
                "element": key,
                "path": row["path"],
                "tree": "uniform" if place.tree == "sport" else "mark",
                "viewpoint": place.viewpoint,
                "sha256": row["sha256"],
                "era": row["era"] or None,
                "width": int(row["width"]),
                "height": int(row["height"]),
            }
        )
    tokens = {sport: token_rows(v, sport, problems) for sport, v in sorted(vocabs.items())}
    if problems:
        raise Problems(problems)
    return {"sports": sports, "tokens": tokens, "elements": elements, "files": files}


def report(result: dict, log=print) -> None:
    """Print what a load would write, per sport."""
    log(f"{len(result['elements'])} elements and {len(result['files'])} files.")
    for sport in sorted(result["sports"]):
        n_el = sum(1 for k in result["elements"] if k[1] == sport)
        n_files = sum(1 for f in result["files"] if f["element"][1] == sport)
        log(f"  {sport}: {n_el} elements, {n_files} files, {len(result['tokens'][sport])} tokens")


# ------------------------------------------------------------------ load

STALE_FILES = """
SELECT f.id, f.path, EXISTS (SELECT 1 FROM combination_elements c WHERE c.file_id = f.id)
                  OR EXISTS (SELECT 1 FROM appearance_files a WHERE a.file_id = f.id)
FROM element_files f WHERE NOT (f.path = ANY(%s))
"""

EMPTY_ELEMENTS = """
SELECT e.id, e.name, EXISTS (SELECT 1 FROM combination_elements c WHERE c.element_id = e.id)
                  OR EXISTS (SELECT 1 FROM legacy_rows l WHERE l.element_id = e.id)
FROM elements e WHERE NOT EXISTS (SELECT 1 FROM element_files f WHERE f.element_id = e.id)
"""


def load(conn, root: Path, result: dict) -> dict:
    """Write `result` in the caller's transaction; returns counts. Raises Problems if a stale row is still referenced."""
    counts = dict.fromkeys(
        ("tokens", "elements inserted", "elements updated", "files inserted", "files updated", "files deleted",
         "elements deleted"), 0,
    )  # fmt: skip
    with conn.cursor() as cur:
        for sport, directory in sorted(result["sports"].items()):
            pg.write_sport(cur, sport, directory)
        programs = pg.Programs(cur, pg.write_teams(cur, root))
        token_ids = {}
        for sport, rows in result["tokens"].items():
            for r in rows:
                token_ids[(sport, r[1])] = one(
                    cur,
                    "INSERT INTO tokens (sport, token, label, kind, scope, operation, theme, is_default) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (sport, token) DO UPDATE SET "
                    "label = EXCLUDED.label, kind = EXCLUDED.kind, scope = EXCLUDED.scope, "
                    "operation = EXCLUDED.operation, theme = EXCLUDED.theme, is_default = EXCLUDED.is_default RETURNING id",
                    r,
                )
                counts["tokens"] += 1
        element_ids = {}
        for (team, sport, slot, name), e in result["elements"].items():
            cur.execute(
                "INSERT INTO elements (program_id, slot, name, first_year, colorway, finish, design, sequence) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (program_id, slot, name) DO UPDATE SET "
                "first_year = EXCLUDED.first_year, colorway = EXCLUDED.colorway, finish = EXCLUDED.finish, "
                "design = EXCLUDED.design, sequence = EXCLUDED.sequence RETURNING id, xmax = 0",
                (programs.id(team, sport), slot, name, e["first_year"], e["colorway"], e["finish"], e["design"],
                 e["sequence"]),
            )  # fmt: skip
            element_ids[(team, sport, slot, name)], new = cur.fetchone()
            counts["elements inserted" if new else "elements updated"] += 1
        for f in result["files"]:
            cur.execute(
                "INSERT INTO element_files (element_id, tree, viewpoint, path, sha256, form, sequence, number, surname, "
                "era, width, height) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (path) DO "
                "UPDATE SET element_id = EXCLUDED.element_id, tree = EXCLUDED.tree, viewpoint = EXCLUDED.viewpoint, "
                "sha256 = EXCLUDED.sha256, form = EXCLUDED.form, sequence = EXCLUDED.sequence, number = EXCLUDED.number, "
                "surname = EXCLUDED.surname, era = EXCLUDED.era, width = EXCLUDED.width, height = EXCLUDED.height "
                "RETURNING id, xmax = 0",
                (element_ids[f["element"]], f["tree"], f["viewpoint"], f["path"], f["sha256"], f["form"],
                 f["sequence"], f["number"], f["surname"], f["era"], f["width"], f["height"]),
            )  # fmt: skip
            file_id, new = cur.fetchone()
            counts["files inserted" if new else "files updated"] += 1
            cur.execute("DELETE FROM element_file_tokens WHERE file_id = %s", (file_id,))
            for ordinal, token in enumerate(f["patches"], start=1):
                cur.execute(
                    "INSERT INTO element_file_tokens (file_id, token_id, ordinal) VALUES (%s, %s, %s)",
                    (file_id, token_ids[(f["element"][1], token)], ordinal),
                )
        problems = prune(cur, [f["path"] for f in result["files"]], counts)
    if problems:
        raise Problems(problems)
    return counts


def prune(cur, paths: list, counts: dict) -> list:
    """Delete files no longer in the inventory, then elements with no files; list those still referenced."""
    problems = []
    cur.execute(STALE_FILES, (paths,))
    for file_id, path, used in cur.fetchall():
        if used:
            problems.append(f"{path}: no longer in the inventory, but a combination or appearance shows it.")
        else:
            cur.execute("DELETE FROM element_files WHERE id = %s", (file_id,))
            counts["files deleted"] += 1
    cur.execute(EMPTY_ELEMENTS)
    for element_id, name, used in cur.fetchall():
        if used:
            problems.append(f"Element {name!r}: no files left, but a combination or legacy row points at it.")
        else:
            cur.execute("DELETE FROM elements WHERE id = %s", (element_id,))
            counts["elements deleted"] += 1
    return problems


# ------------------------------------------------------------------ main


def main(argv=None, connector=connect) -> int:
    """Parse arguments and run check or load; returns the exit status."""
    parser = argparse.ArgumentParser(
        description=__doc__.split("\n\n")[1], formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("command", choices=("check", "load"))
    parser.add_argument("--inventory", default=str(INVENTORY), help="the inventory, relative to the project root")
    parser.add_argument("--database-url", help="for load: the database (default: DATABASE_URL)")
    parser.add_argument("--apply", action="store_true", help="for load: commit, rather than roll back")
    common.add_root_arg(parser)
    args = parser.parse_args(argv)
    root = common.root_from(args)
    try:
        result = build(root, root / args.inventory)
        report(result)
        if args.command == "check":
            return 0
        with connector(database_url(args)) as conn:
            try:
                counts = load(conn, root, result)
            except Problems:
                conn.rollback()
                raise
            for k, v in counts.items():
                print(f"  {k}: {v}")
            if args.apply:
                conn.commit()
                print("Written.")
            else:
                conn.rollback()
                print("Dry run: nothing written. Add --apply to write.")
    except Problems as e:
        print(f"{len(e.lines)} problem(s):")
        for line in e.lines:
            print(f"  {line}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
