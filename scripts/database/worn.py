#!/usr/bin/env python3
"""
Write data/worn.yaml: every look worn in the games in Postgres, for graphics.py to draw without a database.

    uv run scripts/database/worn.py --database-url URL            # say what would change
    uv run scripts/database/worn.py --database-url URL --apply    # write it

A look is a uniform as worn: its pieces, number, player, patches, chosen
files and the helmet shell of its season, and a goalkeeper's or libero's kit
beside it (`second`), or by itself. Each has the seasons and number of games
it was worn in, and its first and last days. Load every program first: the
file is written whole, and a program not loaded would be missing from it.
Commit it with the change to the games or uniforms that called for it.
"""

import argparse
import sys
from pathlib import Path

import yaml

for folder in ("pipeline", "publish"):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / folder))
import common  # noqa: E402
import compose  # noqa: E402
from graphics import ORDER, WORN  # noqa: E402
from pg import connect, database_url  # noqa: E402
from pictures import LOOKS, kit  # noqa: E402

HEAD = """\
# Every look worn in the games we have, for scripts/pipeline/graphics.py --worn.
# Generated from the database by scripts/database/worn.py: never edit it by hand.
"""


def entry(k: compose.Kit) -> dict:
    """A kit as graphics.py reads it, without what it doesn't have."""
    out = {s: k.elements[s] for s in ORDER if s in k.elements}
    if k.number:
        out["number"] = k.number
    if k.player:
        out["player"] = k.player
    if k.slot_tokens:
        out["with"] = {s: sorted(t) for s, t in sorted(k.slot_tokens.items())}
    if k.files:
        out["files"] = {f"{s} {vp}": path for (s, vp), path in sorted(k.files.items())}
    return out


def looks(rows: list, root: Path) -> list:
    """The distinct looks of these games (pictures.LOOKS), by team, sport and the day each was first worn."""
    rules, teams, found = {}, common.load_teams(root), {}
    for _, _, team, sport, season, day, _, els, number, player, _, k_els, k_number, k_player, files, tokens in rows:
        if sport not in rules:
            rules[sport] = common.load_shell_rules(root, sport)
        shell = compose.rule_shell(root, sport, team, season, rules[sport], teams)
        one = entry(kit(els, number, player, files, tokens, False))
        worn = [one]
        if k_els:
            second = entry(kit(k_els, k_number, k_player, files, tokens, True))
            worn = [one | {"second": second}, second]
        for look in worn:
            e = found.setdefault(
                (team, sport, shell, repr(look)),
                {"team": team, "sport": sport, **look, "season": season, "seasons": [], "games": 0, "first": str(day)},
            )
            e["seasons"] = sorted({*e["seasons"], season})
            e["games"] += 1
            e["last"] = str(day)
    return sorted(found.values(), key=lambda e: (e["team"], e["sport"], e["first"]))


def render(found: list) -> str:
    """The file: one look a line."""
    dump = [
        yaml.safe_dump(e, default_flow_style=True, sort_keys=False, width=100000, allow_unicode=True) for e in found
    ]
    return HEAD + "".join(f"- {line}" for line in dump)


def main(argv=None, connector=connect) -> int:
    """Write the file, or say whether it would change."""
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--database-url", help="the database (default: DATABASE_URL)")
    ap.add_argument("--apply", action="store_true", help="write the file")
    common.add_root_arg(ap)
    args = ap.parse_args(argv)
    root = common.root_from(args)
    with connector(database_url(args)) as conn, conn.cursor() as cur:
        rows = cur.execute(LOOKS).fetchall()
    found = looks(rows, root)
    text, path = render(found), root / WORN
    old = path.read_text(encoding="utf-8") if path.is_file() else ""
    gone, new = len(set(old.splitlines()) - set(text.splitlines())), len(set(text.splitlines()) - set(old.splitlines()))
    print(f"{len(found):,} looks in {len(rows):,} games; {new:,} lines new or changed, {gone:,} gone.")
    if not args.apply:
        print("Dry run: nothing written. Add --apply to write.")
    elif text != old:
        path.parent.mkdir(exist_ok=True)
        path.write_text(text, encoding="utf-8")
        print(f"Wrote {WORN}: commit it.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
