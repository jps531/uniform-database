#!/usr/bin/env python3
"""
Rename a team's folders in Marks/ and Venues/ to its name in configs/teams.yaml.

    uv run scripts/migration/rename_team.py OLD NEW [OLD NEW …]          # dry run
    uv run scripts/migration/rename_team.py OLD NEW [OLD NEW …] --apply  # do it

Each pair renames every Marks/{Sport}/{OLD} and Venues/{Sport}/{OLD} to
…/{NEW}, in the order given, so a swap works as two pairs:

    rename_team.py Louisville "Louisville Cardinals" "Louisville Wildcats" Louisville

NEW must be a team in configs/teams.yaml and OLD one of its `aliases`, so
the registry always records what a folder used to be called. Where NEW's
folder already exists the two are merged file by file: a file already there
and byte-identical is dropped from OLD; one already there and different is a
conflict, and --apply refuses while any remain. Nothing is written until
every pair has been planned.

MOVES, unlike the other migration scripts, which copy: a rename that copied
would leave the old folder for audit.py to fail, and nothing here rewrites
a pixel. .DS_Store files are deleted, and the emptied OLD folders removed.

Refuses a team with uniform data ({Sport}/{OLD} under assets/): renaming one
also touches the golden suite, its fixture and generated helmet markers, so
do that by hand. Refuses iCloud placeholders: download first.

Afterwards regenerate the inventory (inventory.py) and commit it.
"""

import argparse
import filecmp
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline"))
from common import add_root_arg, assets_root, load_teams, root_from  # noqa: E402

TREES = ("Marks", "Venues")
JUNK = ".DS_Store"


def check_pairs(pairs: list, teams: dict) -> None:
    """Exit unless each (OLD, NEW) has NEW in the registry and OLD among its aliases."""
    for old, new in pairs:
        if new not in teams:
            sys.exit(f"{new!r} is not a team in configs/teams.yaml.")
        if old not in teams[new]["aliases"] + [f["name"] for f in teams[new].get("former_names", [])]:
            sys.exit(f"{old!r} is not an alias of {new!r} in configs/teams.yaml: add it there first.")


def check_uniforms(assets: Path, pairs: list) -> None:
    """Exit if any OLD has a sport tree ({Sport}/{OLD} outside Marks/, Venues/ and temp/)."""
    for old, _ in pairs:
        for top in sorted(assets.iterdir()):
            if top.is_dir() and top.name not in (*TREES, "temp") and (top / old).is_dir():
                sys.exit(f"{old!r} has uniform data ({top.name}/{old}): rename it by hand, not with this script.")


def team_files(assets: Path, names: set) -> dict:
    """{path relative to assets/: real path} for every file under Marks/*/{name} and Venues/*/{name}, for each name."""
    files = {}
    for tree in TREES:
        for sport in sorted((assets / tree).glob("*/")):
            for name in names:
                for f in sorted((sport / name).rglob("*")):
                    if f.is_file():
                        files[f.relative_to(assets).as_posix()] = f
    return files


def plan(pairs: list, files: dict) -> tuple:
    """Plan every pair against a virtual copy of `files`; returns (ops, report lines, conflicts).

    An op is (kind, from, to) with paths relative to assets/: "move", or
    "drop" (a byte-identical duplicate, or a .DS_Store). Later pairs see the
    earlier pairs' results, so a swap plans correctly.
    """
    state = dict(files)
    ops, lines, conflicts = [], [], []
    for old, new in pairs:
        lines.append(f"{old} -> {new}")
        found = False
        for tree in TREES:
            sports = sorted({r.split("/")[1] for r in state if r.split("/")[0] == tree and r.split("/")[2] == old})
            for sport in sports:
                found = True
                prefix = f"{tree}/{sport}/{old}/"
                merge = any(r.startswith(f"{tree}/{sport}/{new}/") for r in state)
                moved = dropped = 0
                for rel in sorted(r for r in state if r.startswith(prefix)):
                    dest = f"{tree}/{sport}/{new}/{rel[len(prefix) :]}"
                    real = state.pop(rel)
                    if Path(rel).name == JUNK:
                        ops.append(("drop", rel, None))
                    elif rel.endswith(".icloud"):
                        conflicts.append(f"{rel}: an iCloud placeholder; download it first")
                    elif dest in state:
                        if filecmp.cmp(real, state[dest], shallow=False):
                            ops.append(("drop", rel, dest))
                            dropped += 1
                        else:
                            conflicts.append(f"{rel}: {dest} exists and differs")
                    else:
                        ops.append(("move", rel, dest))
                        state[dest] = real
                        moved += 1
                how = "merged into the existing folder" if merge else "moved"
                extra = f", {dropped} identical already there" if dropped else ""
                lines.append(f"  {tree}/{sport}: {moved} files {how}{extra}")
        if not found:
            lines.append(f"  nothing under Marks/ or Venues/ is named {old!r}")
    return ops, lines, conflicts


def apply(assets: Path, pairs: list, ops: list) -> None:
    """Carry out the planned ops in order, then remove the emptied OLD folders."""
    for kind, rel, dest in ops:
        src = assets / rel
        if kind == "drop":
            src.unlink()
            continue
        target = assets / dest
        if target.exists():
            sys.exit(f"{dest} appeared since planning; stopping. Re-run to re-plan.")
        target.parent.mkdir(parents=True, exist_ok=True)
        src.rename(target)
    for old, _ in pairs:
        for tree in TREES:
            for folder in sorted((assets / tree).glob(f"*/{glob_escape(old)}")):
                remove_empty(folder)


def glob_escape(name: str) -> str:
    """`name` with glob metacharacters bracketed, so a team name matches only itself."""
    return "".join(f"[{c}]" if c in "*?[" else c for c in name)


def remove_empty(folder: Path) -> None:
    """Remove `folder` and its subfolders, deepest first, where they hold nothing."""
    for d in sorted((p for p in folder.rglob("*") if p.is_dir()), key=lambda p: len(p.parts), reverse=True):
        if not any(d.iterdir()):
            d.rmdir()
    if folder.is_dir() and not any(folder.iterdir()):
        folder.rmdir()


def main():
    """Plan the renames, print them, and carry them out with --apply."""
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("names", nargs="+", metavar="OLD NEW", help="pairs of an old folder name and its registry name")
    ap.add_argument("--apply", action="store_true", help="rename; without it, only print the plan")
    add_root_arg(ap)
    args = ap.parse_args()
    if len(args.names) % 2:
        sys.exit("Names come in pairs: OLD NEW [OLD NEW …].")
    pairs = list(zip(args.names[::2], args.names[1::2], strict=True))
    root = root_from(args)
    assets = assets_root(root)
    check_pairs(pairs, load_teams(root))
    check_uniforms(assets, pairs)
    files = team_files(assets, {n for pair in pairs for n in pair})
    ops, lines, conflicts = plan(pairs, files)
    print("\n".join(lines))
    for c in conflicts:
        print(f"  CONFLICT {c}")
    moves = sum(1 for kind, _, _ in ops if kind == "move")
    if conflicts:
        sys.exit(f"{len(conflicts)} conflicts: nothing renamed.")
    if not args.apply:
        print(f"DRY RUN: {moves} files would move. Re-run with --apply.")
        return
    apply(assets, pairs, ops)
    print(f"Moved {moves} files. Regenerate the inventory: uv run scripts/migration/inventory.py")


if __name__ == "__main__":
    main()
