#!/usr/bin/env python3
"""
Bring logos in from a staging folder to Marks/Logos/{Team}/Logos {View}/, through a plan you review.

    uv run scripts/migration/migrate_logos.py plan [--src temp/Logos] [--out logos_plan.tsv]
    uv run scripts/migration/migrate_logos.py apply logos_plan.tsv            # dry run
    uv run scripts/migration/migrate_logos.py apply logos_plan.tsv --apply    # copy

`plan` reads every PNG under --src (relative to the artwork root, assets/)
and writes a TSV, one row per file, guessing each column from where the
file sits:

    source    the file, relative to assets/
    level     the first folder (FBS, FCS, HS, …): a note for the database
    archived  "yes" under an Archive folder: a note for the database
    team      the registry team (configs/teams.yaml) the file name starts
              with, longest match first; an alias maps to its team, except
              under an HS folder, where a team's own name wins (the Columbia
              in HS/ is the high school, the one in FCS/ the Columbia Lions)
    year      blank: fill in a first year where you know it
    program   a folder named for a program in the config's `logos`
              (Baseball, Men's Basketball, …), else Athletics
    role      Secondary under an Alternate folder, else Primary
    sequence  a letter when one team, year, program and role has more than
              one logo; the same logo in both views keeps the same letter
    view      Inverse under an Inverse folder, else Standard
    variant   what the file name had after the team ("M", "2", "Mascot"),
              which is what tells the sequences apart
    dest      the destination this row gives (recomputed by `apply`)

Edit any of team, year, program, role, sequence and view, then `apply`.
It recomputes every destination as

    Marks/Logos/{team}/Logos {view}/{element}/{element}.png
    element = [{year}] {program} {role} [{sequence}]

and refuses a team not in the registry, a program, role or view not in the
config, a sequence that is not one capital letter, or two different files
for one destination (byte-identical duplicates are copied once). It COPIES,
never moves, and never overwrites a different file already there. Then set
the DPI (fix_dpi.py set Marks/Logos 300 --apply), regenerate the inventory,
audit it, and clear the staging folder yourself.

--out and the plan path are taken from the current directory, not assets/.
"""

import argparse
import csv
import filecmp
import re
import shutil
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline"))
from common import add_root_arg, assets_root, load_config, load_teams, resolve, root_from  # noqa: E402

COLUMNS = ("source", "level", "archived", "team", "year", "program", "role", "sequence", "view", "variant", "dest")
SEQUENCE = re.compile(r"[A-Z]")
YEAR = re.compile(r"\d{4}")


def match_team(stem: str, teams: dict, hs: bool) -> tuple:
    """(team, variant) for a file stem: the longest registry name or alias it starts with, and what follows.

    A string that is one team's name and another's alias goes to the alias's
    owner, unless `hs`, when the name wins. (None, stem) if nothing matches.
    """
    names = {n: n for n in teams}
    aliases = {a: n for n, t in teams.items() for a in [*t["aliases"], *(f["name"] for f in t.get("former_names", []))]}
    best = None
    for prefix in sorted(set(names) | set(aliases), key=len, reverse=True):
        if stem == prefix or stem.startswith(prefix + " "):
            best = prefix
            break
    if best is None:
        return None, stem
    if best in names and (hs or best not in aliases):
        team = names[best]
    else:
        team = aliases[best]
    return team, stem[len(best) :].strip()


def element_of(row: dict) -> str:
    """A row's element name: [{year}] {program} {role} [{sequence}]."""
    return " ".join(w for w in (row["year"], row["program"], row["role"], row["sequence"]) if w)


def dest_of(row: dict) -> str:
    """A row's destination, relative to assets/."""
    element = element_of(row)
    return f"Marks/Logos/{row['team']}/Logos {row['view']}/{element}/{element}.png"


def guess(src: Path, assets: Path, spec: dict, teams: dict) -> list:
    """The plan's rows for every PNG under `src`, sequences assigned, sorted by destination."""
    rows = []
    for f in sorted(src.rglob("*.png"), key=lambda p: p.as_posix()):
        if f.name.startswith("."):
            continue
        folders = f.relative_to(src).parts[:-1]
        team, variant = match_team(f.stem, teams, hs="HS" in folders)
        program = next((d for d in folders if d in spec["programs"]), "Athletics")
        rows.append(
            {
                "source": f.relative_to(assets).as_posix(),
                "level": folders[0] if folders else "",
                "archived": "yes" if "Archive" in folders else "",
                "team": team or f"?? {f.stem}",
                "year": "",
                "program": program,
                "role": "Secondary" if "Alternate" in folders else "Primary",
                "sequence": "",
                "view": "Inverse" if "Inverse" in folders else "Standard",
                "variant": variant,
            }
        )
    groups = defaultdict(set)
    for r in rows:
        groups[(r["team"], r["program"], r["role"])].add((r["archived"], r["variant"]))
    for r in rows:
        ids = sorted(groups[(r["team"], r["program"], r["role"])])
        if len(ids) > 1:
            r["sequence"] = chr(ord("A") + ids.index((r["archived"], r["variant"])))
    for r in rows:
        r["dest"] = dest_of(r)
    return sorted(rows, key=lambda r: (r["dest"], r["source"]))


def write_plan(rows: list, path: Path) -> None:
    """Write the plan TSV."""
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, COLUMNS, delimiter="\t", lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def read_plan(path: Path) -> list:
    """The plan's rows; exits if the file is missing or its header is not the plan's."""
    if not path.is_file():
        sys.exit(f"No plan at {path}: run `plan` first.")
    with path.open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh, delimiter="\t")
        if tuple(reader.fieldnames or ()) != COLUMNS:
            sys.exit(f"{path} is not a plan: its header is not {' '.join(COLUMNS)}.")
        return [{k: (v or "").strip() for k, v in r.items()} for r in reader]


def problems(rows: list, assets: Path, spec: dict, teams: dict) -> list:
    """Everything that stops `apply`: bad values, missing sources, and two different files for one destination."""
    out, first = [], {}
    for n, r in enumerate(rows, start=2):
        where = f"line {n} ({r['source']})"
        if r["team"] not in teams:
            out.append(f"{where}: team {r['team']!r} is not in configs/teams.yaml")
        if r["program"] not in spec["programs"]:
            out.append(f"{where}: program {r['program']!r} is not one of {', '.join(spec['programs'])}")
        if r["role"] not in spec["roles"]:
            out.append(f"{where}: role {r['role']!r} is not one of {', '.join(spec['roles'])}")
        if r["view"] not in spec["views"]:
            out.append(f"{where}: view {r['view']!r} is not one of {', '.join(spec['views'])}")
        if r["sequence"] and not SEQUENCE.fullmatch(r["sequence"]):
            out.append(f"{where}: sequence {r['sequence']!r} is not one capital letter")
        if r["year"] and not YEAR.fullmatch(r["year"]):
            out.append(f"{where}: year {r['year']!r} is not four digits")
        src = assets / r["source"]
        if not src.is_file():
            out.append(f"{where}: no such file")
            continue
        dest = dest_of(r)
        if dest in first and not filecmp.cmp(assets / first[dest], src, shallow=False):
            out.append(f"{where}: {dest} is also {first[dest]}, a different file")
        first.setdefault(dest, r["source"])
    return out


def main():
    """Write a plan from a staging folder, or carry one out."""
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)
    p = sub.add_parser("plan", help="write a plan from the staging folder")
    p.add_argument("--src", default="temp/Logos", help="staging folder, relative to assets/ (default temp/Logos)")
    p.add_argument("--out", default="logos_plan.tsv", help="plan to write (default ./logos_plan.tsv)")
    a = sub.add_parser("apply", help="copy files as a plan says (dry run until --apply)")
    a.add_argument("plan", help="the plan TSV")
    a.add_argument("--apply", action="store_true", help="copy; without it, only check and print")
    add_root_arg(ap)
    args = ap.parse_args()
    root = root_from(args)
    assets = assets_root(root)
    spec = load_config(root)["logos"]
    teams = load_teams(root)

    if args.command == "plan":
        src = resolve(args.src, assets)
        if not src.is_dir():
            sys.exit(f"No folder {src}.")
        rows = guess(src, assets, spec, teams)
        out = Path(args.out).expanduser().resolve()
        write_plan(rows, out)
        unknown = [r["source"] for r in rows if r["team"].startswith("?? ")]
        print(f"Wrote {len(rows)} rows to {out}.")
        for s in unknown:
            print(f"  no registry team for {s}: fix its team column")
        return

    rows = read_plan(Path(args.plan).expanduser().resolve())
    bad = problems(rows, assets, spec, teams)
    for b in bad:
        print(f"  {b}")
    if bad:
        sys.exit(f"{len(bad)} problems: fix the plan and re-run.")
    copies, same, blocked, seen = {}, 0, [], set()
    for r in rows:
        dest = dest_of(r)
        target = assets / dest
        if dest in seen:
            continue
        seen.add(dest)
        if target.exists():
            if filecmp.cmp(assets / r["source"], target, shallow=False):
                same += 1
            else:
                blocked.append(f"{dest} exists and differs from {r['source']}")
            continue
        copies[dest] = r["source"]
    for b in blocked:
        print(f"  BLOCKED {b}")
    if blocked:
        sys.exit(f"{len(blocked)} destinations hold other files: nothing copied.")
    teams_used = len({d.split("/")[2] for d in copies})
    print(f"{len(rows)} rows: {len(copies)} files to copy for {teams_used} teams, {same} already there.")
    if not args.apply:
        print("DRY RUN. Re-run with --apply.")
        return
    for dest, source in copies.items():
        target = assets / dest
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(assets / source, target)
    print(f"Copied {len(copies)} files. Next: fix_dpi.py set Marks/Logos 300 --apply, then inventory.py and audit.py.")


if __name__ == "__main__":
    main()
