#!/usr/bin/env python3
"""
Draw every uniform picture the site needs, upload the ones not yet on the image bucket, and record in Postgres what shows each.

    uv run scripts/publish/pictures.py --store DIR            # dry run against a local stand-in bucket
    uv run scripts/publish/pictures.py --store DIR --apply    # draw into it
    uv run scripts/publish/pictures.py                        # dry run against R2 (publish.py's credentials)
    uv run scripts/publish/pictures.py --apply                # draw, upload and record

WHAT. Three kinds of picture, drawn by compose.py:

  games      what each tracked team wore in each game, in every layout that
             shows the whole uniform, with that game's number, player,
             patches, chosen files and helmet shell; a goalkeeper's or
             libero's kit too, alone and in the layouts of both.
  elements   each helmet, hat, jersey, pants and shorts by itself
             (Composer.piece()), with the number worn in the most games.
  patches    each patch or variation of an element, as the one drawing that
             shows it (Composer.variations()).

Games that look alike share a picture: its name is compose.py's
fingerprint, of the drawings in it and the layout.

    archive/composed/football/mississippi_state/full/9f31c0a47be2d815/1600.webp

THE INVENTORY DECIDES. Which drawings go in each picture is worked out from
assets/inventory.tsv alone, so a dry run needs no artwork and works
anywhere. The database's artwork must match it (elements.py loads it).
Before anything is drawn, every file needed must be here and match its
sha256 in the inventory: a missing one (download iCloud placeholders first)
or a changed one stops the run.

ONLY WHAT CHANGED. A picture already on the bucket is never drawn again, so
a second run does nothing, and a run stopped partway carries on from where
it was. The database is written last, in one transaction, once every
picture is uploaded: until then the site shows what it did before.

LOOKS THAT CAN'T BE DRAWN. A game whose uniform has no file for its number
in some layout is listed, and shows its combination's usual picture there.

UNUSED. A picture nothing shows any more is marked with the day it was
found, and deleted 90 days later.

DATABASE. --database-url, else DATABASE_URL.

Dry run until --apply.
"""

import argparse
import datetime as dt
import sys
import tempfile
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

for folder in ("pipeline", "migration", "database"):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / folder))
import compose  # noqa: E402
from audit import read_inventory  # noqa: E402
from common import add_root_arg, assets_root, root_from  # noqa: E402
from inventory import INVENTORY  # noqa: E402
from pg import connect, database_url  # noqa: E402
from publish import COMPOSED, IMMUTABLE, SWEEP_DAYS, LocalStore, r2_store, slug  # noqa: E402

PROGRESS = 100  # a progress line every this many pictures drawn, and after the last
JOBS = 4
SUFFIXES = {"Jr.", "Sr.", "II", "III", "IV"}
NOT_UNIFORMS = {"Marks", "Venues", "Graphics"}
NAMES = [f"{size}.webp" for size in compose.SIZES]

# Every game a tracked team has a uniform for, earliest first.
LOOKS = """
WITH worn AS (
  SELECT ce.combination_id, c.program_id, json_object_agg(ce.slot, e.name) AS elements
  FROM combinations c JOIN combination_elements ce ON ce.combination_id = c.id JOIN elements e ON e.id = ce.element_id
  GROUP BY 1, 2
)
SELECT a.id, w.program_id, t.name, g.sport, s.year_start, g.played_on,
       a.combination_id, w.elements, n.number, n.player,
       k.combination_id, kw.elements, k.number, k.player,
       (SELECT json_agg(json_build_array(f.keeper, f.slot, f.viewpoint, ef.path))
        FROM appearance_files f JOIN element_files ef ON ef.id = f.file_id WHERE f.appearance_id = a.id),
       (SELECT json_agg(json_build_array(x.keeper, x.slot, tk.token))
        FROM appearance_tokens x JOIN tokens tk ON tk.id = x.token_id WHERE x.appearance_id = a.id)
FROM appearances a
JOIN games g ON g.id = a.game_id
JOIN teams t ON t.id = a.team_id
JOIN seasons s ON s.id = a.season_id
JOIN worn w ON w.combination_id = a.combination_id
LEFT JOIN appearance_numbers n ON n.appearance_id = a.id
LEFT JOIN appearance_keepers k ON k.appearance_id = a.id
LEFT JOIN worn kw ON kw.combination_id = k.combination_id
ORDER BY g.played_on, a.id
"""
FILES = """
SELECT f.id, f.path, f.sha256, e.id, e.name, e.slot, p.id, p.sport, t.name
FROM element_files f JOIN elements e ON e.id = f.element_id
JOIN programs p ON p.id = e.program_id JOIN teams t ON t.id = p.team_id
WHERE f.tree = 'uniform' ORDER BY e.id, f.path
"""


@dataclass
class Wanted:
    """Every picture the database's games and elements need, and what shows each.

    A picture's key is (program id, view, fingerprint). `games` maps
    (appearance id, keeper, view) to (combination id, the keeper's in a view
    of both or None, key); `elements` maps (element id, file id or None) to a
    key.
    """

    pictures: dict = field(default_factory=dict)  # key -> Plan
    games: dict = field(default_factory=dict)
    elements: dict = field(default_factory=dict)
    undrawn: Counter = field(default_factory=Counter)  # (team, sport, view, what is missing) -> games
    counts: Counter = field(default_factory=Counter)


def surname(player: str | None) -> str | None:
    """The surname a file is named with: `Frank Gore Jr.` is `Gore`."""
    words = [w for w in (player or "").split() if w not in SUFFIXES]
    return words[-1] if words else None


class Planner:
    """Works out the pictures from the inventory alone: compose.py reads file names in `stand_in`, a tree of empty files."""

    def __init__(self, root: Path, rows: list, stand_in: Path):
        """Lay out an empty file for every uniform file of the inventory, beside the project's configs."""
        self.root = stand_in
        self.assets = assets_root(stand_in)
        (stand_in / "configs").symlink_to((root / "configs").resolve(), target_is_directory=True)
        self.rows = {r["path"]: r for r in rows if r["kind"] == "png" and r["path"].split("/")[0] not in NOT_UNIFORMS}
        for folder in {str(Path(p).parent) for p in self.rows}:
            (self.assets / folder).mkdir(parents=True, exist_ok=True)
        for p in self.rows:
            (self.assets / p).touch()
        self.eras = {p: r["era"] for p, r in self.rows.items()}
        self.shas = {str(self.assets / p): r["sha256"] for p, r in self.rows.items()}
        self.composers = {}

    def composer(self, sport: str) -> compose.Composer:
        """The sport's composer, made once."""
        if sport not in self.composers:
            self.composers[sport] = compose.Composer(self.root, sport, self.eras)
        return self.composers[sport]

    def key(self, program: int, plan: compose.Plan) -> tuple:
        """A picture's key."""
        return program, plan.view, compose.fingerprint(plan, self.shas)

    def look(self, sport: str, team: str, season: int, kits: dict) -> tuple:
        """([(view, whether it shows both kits, Plan)], [(view, what is missing)]) of one uniform, or two."""
        c, plans, undrawn = self.composer(sport), [], []
        for view in c.views(team, kits):
            plan = c.plan(team, view, kits, season)
            if plan.missing:
                undrawn.append((view, "; ".join(f"{label}: {why}" for label, why in plan.missing)))
            else:
                plans.append((view, any(p["uniform"] == 2 for p in plan.placements), plan))
        return plans, undrawn


def kit(elements: dict, number, player, files, tokens, keeper: bool) -> compose.Kit:
    """What a game's team, or its goalkeeper or libero, wore, as compose.py asks for it."""
    by_slot = defaultdict(set)
    for k, slot, token in tokens or []:
        if k == keeper:
            by_slot[slot].add(token)
    chosen = {(slot, vp): path for k, slot, vp, path in files or [] if k == keeper}
    return compose.Kit(elements, number, surname(player), set(), dict(by_slot), chosen)


def wanted(cur, planner: Planner) -> Wanted:
    """Every picture the database needs now; exits if its artwork isn't the inventory's."""
    files = cur.execute(FILES).fetchall()
    stored, listed = {(f[1], f[2]) for f in files}, {(p, r["sha256"]) for p, r in planner.rows.items()}
    if stored != listed:
        sys.exit(
            f"The database's artwork isn't the inventory's ({len(stored ^ listed)} files differ): "
            "run scripts/database/elements.py load --apply first."
        )
    out, worn, seen = Wanted(), defaultdict(Counter), {}
    for a, program, team, sport, season, _, combo, els, number, player, k_combo, *rest in cur.execute(LOOKS).fetchall():
        k_els, k_number, k_player, chosen, tokens = rest
        kits = {1: kit(els, number, player, chosen, tokens, False)}
        jobs = [(False, combo, kits)]
        if k_combo is not None:
            kits[2] = kit(k_els, k_number, k_player, chosen, tokens, True)
            jobs.append((True, k_combo, {1: kits[2]}))
        for k in kits.values():
            if k.number:
                for slot, element in k.elements.items():
                    worn[(program, slot, element)][(k.number, k.player)] += 1
        for keeper, own, ks in jobs:
            same = (program, season, repr(ks))
            if same not in seen:
                plans, undrawn = planner.look(sport, team, season, ks)
                seen[same] = [(v, both, planner.key(program, p), p) for v, both, p in plans], undrawn
            plans, undrawn = seen[same]
            for view, both, key, plan in plans:
                out.pictures.setdefault(key, plan)
                out.games[(a, keeper, view)] = (own, k_combo if both else None, key)
            for view, what in undrawn:
                out.undrawn[(team, sport, view, what)] += 1
            out.counts["games"] += not keeper
    out.counts["game pictures"] = len(out.pictures)

    ids = {f[1]: f[0] for f in files}
    for element, name, slot, program, sport, team in dict.fromkeys(f[3:] for f in files):
        c = planner.composer(sport)
        numbers = [n for n, _ in worn[(program, slot, name)].most_common()]
        shown = set()
        if piece := c.piece(team, slot, name, numbers):
            out.pictures.setdefault(key := planner.key(program, piece), piece)
            out.elements[(element, None)] = key
            out.counts["elements"] += 1
            shown = {p["file"] for p in piece.placements if p["status"] == "placed"}
        for vp, path in c.variations(team, slot, name, numbers):
            if str(path) in shown:
                continue
            rel = path.relative_to(planner.assets).as_posix()
            row = planner.rows[rel]
            plan = c.drawing(team, slot, vp, name, path, (int(row["width"]), int(row["height"])))
            out.pictures.setdefault(key := planner.key(program, plan), plan)
            out.elements[(element, ids[rel])] = key
            out.counts["patches"] += 1
    return out


def folder_of(key: tuple, plan: compose.Plan) -> str:
    """A picture's folder on the bucket, ending in `/`."""
    return f"{COMPOSED}{plan.sport}/{slug(plan.team)}/{plan.view}/{key[2]}/"


def ready(folder: str, stored: set) -> bool:
    """Whether every size of a picture is on the bucket."""
    return all(folder + name in stored for name in NAMES)


def originals(plans: list, planner: Planner, assets: Path) -> dict:
    """{stand-in path: the real file} for every file these plans use; exits if one is missing or isn't the inventory's."""
    out, bad = {}, []
    for f in sorted({p["file"] for plan in plans for p in plan.placements if p["status"] == "placed"}):
        rel = Path(f).relative_to(planner.assets)
        out[f] = assets / rel
        if not out[f].is_file():
            bad.append(f"{rel.as_posix()}: missing (an iCloud placeholder? download it first)")
        elif compose.file_sha(out[f]) != planner.shas[f]:
            bad.append(f"{rel.as_posix()}: differs from the inventory")
    if bad:
        print("\n".join(bad[:20]))
        sys.exit(
            f"Drawings that can't be used: {len(bad)}. Get them here, or regenerate and commit the inventory, first."
        )
    return out


def upload(todo: dict, files: dict, store, jobs: int) -> None:
    """Draw and upload these {folder: Plan}, `jobs` at a time, saying how far it is; the first failure stops the run."""

    def one(item):
        """Draw one picture and put its sizes on the bucket."""
        folder, plan = item
        for p in plan.placements:
            if p["status"] == "placed":
                p["file"] = str(files[p["file"]])
        for name, data in compose.web_pictures(compose.draw(plan)).items():
            store.put(folder + name, data, IMMUTABLE)

    with ThreadPoolExecutor(jobs) as pool:
        futures = [pool.submit(one, item) for item in todo.items()]
        try:
            for i, f in enumerate(futures, 1):
                f.result()
                if i % PROGRESS == 0 or i == len(futures):
                    print(f"Drew and uploaded {i:,} of {len(futures):,} pictures.", flush=True)
        except BaseException:
            pool.shutdown(cancel_futures=True)
            raise


def record(cur, want: Wanted, stored: set, today: dt.date) -> tuple:
    """Make the picture tables say exactly what `want` does, for the pictures on the bucket: (counts, folders to delete).

    A picture not on the bucket yet isn't recorded, nor anything that shows
    it. The rows of a picture unused for SWEEP_DAYS are deleted, and its
    folder is returned, to delete once this is committed.
    """
    have = {
        tuple(r[1:4]): r[0] for r in cur.execute("SELECT id, program_id, view, fingerprint FROM pictures").fetchall()
    }
    use = {k: f for k, p in want.pictures.items() if ready(f := folder_of(k, p), stored)}
    counts = Counter()
    for key in use.keys() - have.keys():
        cur.execute(
            "INSERT INTO pictures (program_id, view, fingerprint, width, height, image_prefix) "
            "VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
            (*key, *want.pictures[key].canvas, use[key]),
        )
        have[key] = cur.fetchone()[0]
        counts["pictures recorded"] += 1

    games = {(*k, *v[:2], have[v[2]]) for k, v in want.games.items() if v[2] in use}
    elements = {(*k, have[key]) for k, key in want.elements.items() if key in use}
    for what, table, columns, rows in (
        (
            "games",
            "appearance_pictures",
            "appearance_id, keeper, view, combination_id, with_combination_id, picture_id",
            games,
        ),
        ("elements", "element_pictures", "element_id, file_id, picture_id", elements),
    ):
        old = set(cur.execute(f"SELECT {columns} FROM {table}").fetchall())
        keys = 3 if what == "games" else 2
        match = " AND ".join(f"{c} IS NOT DISTINCT FROM %s" for c in columns.split(", ")[:keys])
        cur.executemany(f"DELETE FROM {table} WHERE {match}", [r[:keys] for r in old - rows])
        cur.executemany(
            f"INSERT INTO {table} ({columns}) VALUES ({', '.join(['%s'] * len(columns.split(', ')))})", list(rows - old)
        )
        counts[f"{what} linked"], counts[f"{what} unlinked"] = len(rows - old), len(old - rows)

    used = [have[k] for k in use]
    cur.execute("UPDATE pictures SET unused_since = NULL WHERE unused_since IS NOT NULL AND id = ANY(%s)", (used,))
    cur.execute("UPDATE pictures SET unused_since = %s WHERE unused_since IS NULL AND id <> ALL(%s)", (today, used))
    cur.execute(
        "DELETE FROM pictures WHERE unused_since <= %s AND id <> ALL(%s) RETURNING image_prefix",
        (today - dt.timedelta(days=SWEEP_DAYS), used),
    )
    gone = [r[0] for r in cur.fetchall()]
    counts["pictures deleted"] = len(gone)
    cur.execute("SELECT count(*) FROM pictures WHERE unused_since IS NOT NULL")
    counts["pictures unused, waiting"] = cur.fetchone()[0]
    return counts, gone


def report(want: Wanted, todo: dict) -> None:
    """Print what is needed, what can't be drawn, and how much is to draw."""
    c = want.counts
    print(
        f"{c['games']:,} games need {c['game pictures']:,} pictures; {c['elements']:,} elements by themselves and "
        f"{c['patches']:,} patches and variations bring it to {len(want.pictures):,}."
    )
    for (team, sport, view, what), n in sorted(want.undrawn.items()):
        print(f"  can't be drawn, {n} game{'s' if n != 1 else ''}: {team} {sport} {view}: {what}")
    print(f"{len(todo):,} to draw, {len(want.pictures) - len(todo):,} already there.")


def run(root: Path, store, inventory: Path, connection, apply: bool, today: dt.date, jobs: int = JOBS) -> dict:
    """Plan, print and (with `apply`) draw, upload and record; returns the counts it printed.

    `connection` makes a database connection. A long drawing isn't done
    inside a transaction: the needs are worked out again afterwards, and a
    game changed meanwhile keeps what it showed until the next run.
    """
    with tempfile.TemporaryDirectory() as tmp:
        planner = Planner(root, read_inventory(inventory), Path(tmp))
        with connection() as conn, conn.cursor() as cur:
            want = wanted(cur, planner)
        stored = store.keys(COMPOSED)
        folders = {folder_of(k, p): p for k, p in want.pictures.items()}
        todo = {f: p for f, p in folders.items() if not ready(f, stored)}
        report(want, todo)
        if apply and todo:
            upload(todo, originals(list(todo.values()), planner, assets_root(root)), store, jobs)
            stored |= {f + name for f in todo for name in NAMES}
        with connection() as conn, conn.cursor() as cur:
            if apply and todo:
                want = wanted(cur, planner)
            seen = stored if apply else stored | {f + name for f in folders for name in NAMES}
            counts, gone = record(cur, want, seen, today)
            for name, n in counts.items():
                print(f"  {name}: {n:,}")
            if not apply:
                conn.rollback()
                print("Dry run: nothing drawn, uploaded or written. Add --apply to do it.")
                return counts | {"to draw": len(todo)}
            conn.commit()
    for key in sorted(k for k in stored if k.startswith(tuple(gone))):
        store.delete(key)
    late = len(want.pictures) - sum(ready(folder_of(k, p), stored) for k, p in want.pictures.items())
    print("Done." if not late else f"Done, but the database changed meanwhile: run again for {late:,} more.")
    return counts | {"to draw": late}


def main(argv=None) -> int:
    """Draw into the --store folder, or to R2 from the environment; a dry run until --apply."""
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--store", type=Path, help="a local folder standing in for the bucket")
    ap.add_argument("--inventory", type=Path, help=f"the inventory to draw from (default: assets/{INVENTORY})")
    ap.add_argument("--database-url", help="the database (default: DATABASE_URL)")
    ap.add_argument("--jobs", type=int, default=JOBS, help=f"pictures drawn at once (default: {JOBS})")
    ap.add_argument("--apply", action="store_true", help="draw, upload and record; without it, only print the plan")
    add_root_arg(ap)
    args = ap.parse_args(argv)
    root, url = root_from(args), database_url(args)
    store = LocalStore(args.store) if args.store else r2_store()
    inventory = args.inventory or assets_root(root) / INVENTORY
    run(root, store, inventory, lambda: connect(url), args.apply, dt.datetime.now(dt.UTC).date(), args.jobs)
    return 0


if __name__ == "__main__":
    sys.exit(main())
