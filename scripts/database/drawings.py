#!/usr/bin/env python3
"""
Record which drawing of each piece every game shows, so a search knows which version of a helmet it wore.

    uv run scripts/database/drawings.py load               # dry run against the database
    uv run scripts/database/drawings.py load --apply       # write

One helmet can have many backs: the 1996 Maroon's back B has the Keffer
McGee sticker, and only 1997's games wore it. The drawing a game shows from
each side is the one its import chose (`appearance_files`), else the one its
number, helmet type and patches pick. pictures.py and this work it out the
same way, with compose.py and the inventory, so a search and a picture never
disagree. The labels true of some drawings only (attributes.py) are found
through it.

Run it after anything that changes games, what they wore, or the elements.
The table (`appearance_drawings`) becomes exactly what the games show, in
one transaction. Without --apply it is rolled back. The database is
DATABASE_URL, or --database-url; its artwork must be the inventory's.
"""

import argparse
import sys
import tempfile
from pathlib import Path

for folder in ("pipeline", "migration", "publish"):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / folder))
import common  # noqa: E402
import elements  # noqa: E402
import pictures  # noqa: E402
from audit import read_inventory  # noqa: E402
from pg import connect, database_url  # noqa: E402

COLUMNS = "appearance_id, keeper, slot, viewpoint, file_id"
# Uniforms with a label that differs by drawing, and no drawing from that side.
UNKNOWN = """
SELECT count(DISTINCT (w.id, w.keeper)) FROM (
  SELECT id, false AS keeper, combination_id FROM appearances
  UNION ALL SELECT appearance_id, true, combination_id FROM appearance_keepers
) w
JOIN combination_elements ce ON ce.combination_id = w.combination_id
JOIN element_attributes ea ON ea.element_id = ce.element_id
JOIN element_attribute_files ef ON ef.label_id = ea.id
JOIN element_files f ON f.id = ef.file_id
WHERE NOT EXISTS (SELECT 1 FROM appearance_drawings d WHERE d.appearance_id = w.id AND d.keeper = w.keeper
                  AND d.slot = ce.slot AND d.viewpoint = f.viewpoint)
"""


def shown(planner: pictures.Planner, sport: str, team: str, season: int, kit) -> dict:
    """{(slot, viewpoint): path} of the drawings a kit shows, in every layout of its sport."""
    composer, found = planner.composer(sport), {}
    for view in composer.views(team, {1: kit}):
        for p in composer.plan(team, view, {1: kit}, season).placements:
            if p["file"]:
                path = Path(p["file"]).relative_to(planner.assets).as_posix()
                found[(p["slot"], p["viewpoint"])] = path
    return found


def wanted(cur, planner: pictures.Planner) -> set:
    """Every row the games need now."""
    ids = dict(cur.execute("SELECT path, id FROM element_files WHERE tree = 'uniform'").fetchall())
    rows, seen = set(), {}
    for look in cur.execute(pictures.LOOKS).fetchall():
        a, _, team, sport, season, _, _, els, number, player, k_combo, k_els, k_number, k_player, files, tokens = look
        kits = [(False, pictures.kit(els, number, player, files, tokens, False))]
        if k_combo is not None:
            kits.append((True, pictures.kit(k_els, k_number, k_player, files, tokens, True)))
        for keeper, kit in kits:
            same = (team, sport, season, repr(kit))
            if same not in seen:
                seen[same] = shown(planner, sport, team, season, kit)
            if absent := sorted(p for p in seen[same].values() if p not in ids):
                sys.exit(f"{absent[0]} is not in the database: run scripts/database/elements.py load --apply first.")
            rows |= {(a, keeper, slot, view, ids[path]) for (slot, view), path in seen[same].items()}
    return rows


def write(cur, rows: set) -> dict:
    """Make the table exactly these rows; returns counts."""
    old = set(cur.execute(f"SELECT {COLUMNS} FROM appearance_drawings").fetchall())
    cur.executemany(
        "DELETE FROM appearance_drawings WHERE (appearance_id, keeper, slot, viewpoint) = (%s, %s, %s, %s)",
        [r[:4] for r in old - rows],
    )
    cur.executemany(f"INSERT INTO appearance_drawings ({COLUMNS}) VALUES (%s, %s, %s, %s, %s)", list(rows - old))
    return {"drawings": len(rows), "new": len(rows - old), "gone": len(old - rows)}


def main(argv=None, connector=connect) -> int:
    """Parse arguments and run load; returns the exit status."""
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=("load",))
    ap.add_argument("--inventory", default=str(elements.INVENTORY), help="the inventory, relative to the project root")
    ap.add_argument("--database-url", help="the database (default: DATABASE_URL)")
    ap.add_argument("--apply", action="store_true", help="commit, rather than roll back")
    common.add_root_arg(ap)
    args = ap.parse_args(argv)
    root = common.root_from(args)
    with tempfile.TemporaryDirectory() as tmp, connector(database_url(args)) as conn, conn.cursor() as cur:
        rows = wanted(cur, pictures.Planner(root, read_inventory(root / args.inventory), Path(tmp)))
        print(f"{len({r[0] for r in rows}):,} games show a drawing.")
        for what, n in write(cur, rows).items():
            print(f"  {what}: {n:,}")
        if unknown := cur.execute(UNKNOWN).fetchone()[0]:
            print(f"  {unknown:,} wore a piece whose labels differ by version, with no drawing to say which.")
        if args.apply:
            conn.commit()
            print("Written.")
        else:
            conn.rollback()
            print("Dry run: nothing written. Add --apply to write.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
