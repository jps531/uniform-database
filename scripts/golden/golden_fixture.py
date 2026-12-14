#!/usr/bin/env python3
"""
Sync golden/fixture/: the copy of the artwork that CI runs the golden suite on.

The real artwork lives in iCloud, under assets/, and isn't in git. CI gets a
COPY of just the files the golden suite needs, at the same paths relative to
assets/, under golden/fixture/: assets/Marks/… is golden/fixture/Marks/….
This script builds that copy from a full golden run on the Mac, so run the
suite first:

    uv run scripts/golden/golden_run.py                  # full run, on the real tree
    uv run scripts/golden/golden_fixture.py              # dry run: what would change
    uv run scripts/golden/golden_fixture.py --apply      # copy, update, remove

What goes in:

  COMPOSITIONS  for every placement the last run placed, the files in its
                element folder that compose could have picked from: those
                carrying the requested number, plus the unnumbered ones. A
                file with another number is never a candidate (compose
                fails rather than place it), so it is left out. With no
                number requested, the unnumbered files, or the whole folder
                if there are none.
  HELMETS       for every Helmets Left|Right element used, the WHOLE generated
                folder and its source folder in Marks/, so CI can re-pad the
                marks and compare. Any helmet era (A-F, per side) not reached
                that way gets one more element that has it.
  VENUES        for every Fields|Courts Full folder with a Cropped sibling, its
                first and last file and their cropped copies.

Only ever writes or deletes inside golden/fixture/. The real tree is read,
never changed. `.generated` markers aren't copied (they record local paths).
Dry-runs until --apply.
"""

import argparse
import filecmp
import json
import shutil
import sys
from pathlib import Path

# common.py and compose.py live in scripts/pipeline/.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline"))
from common import (  # noqa: E402
    add_root_arg,
    assets_root,
    content_size,
    load_config,
    load_yaml,
    match_era,
    pngs,
    root_from,
    slot_dirs,
    tolerance,
)
from compose import load_vocab, split_tail  # noqa: E402

FIXTURE = Path("golden") / "fixture"
SIDES = ("Left", "Right")
WARN_MB = 250


def evicted(path: Path) -> bool:
    """True when iCloud has swapped the file for a `.name.icloud` placeholder."""
    return (path.parent / f".{path.name}.icloud").exists()


def composition_files(placement, vocab) -> list[Path]:
    """The files in a placed element's folder that compose could have chosen between.

    Mirrors compose.candidates(). With a number requested, only files
    carrying that number or none: a file with another number is never a
    candidate. With none requested, the unnumbered files rank above every
    numbered one, so they are kept if any exist, else the whole folder.
    The placed file itself is always kept.
    """
    placed_file = Path(placement["file"])
    element, req = placement["element"], placement.get("number_requested")
    files = pngs(placed_file.parent, recursive=False)
    nums = [split_tail(f.stem, element, vocab[0])[1] for f in files]
    if req is not None:
        keep = [f for f, n in zip(files, nums, strict=True) if n in (req, None)]
    else:
        keep = [f for f, n in zip(files, nums, strict=True) if n is None] or files
    return keep if placed_file in keep else sorted([*keep, placed_file])


def helmet_eras(folder: Path, profile, tol) -> set:
    """The profile eras (pre-scale, as authored in Marks, closest within `tol`) that a Marks element folder's files match."""
    found = set()
    for f in pngs(folder, recursive=False):
        cs = content_size(f)
        era = match_era(profile, cs, tol) if cs else None
        if era:
            found.add(era["era"])
    return found


def plan(root: Path) -> tuple[set, list]:
    """Every source file the fixture needs, as paths relative to the artwork root (assets/), and any errors."""
    cfg = load_config(root)
    assets = assets_root(root)
    tol = tolerance(cfg)
    helmets = slot_dirs(cfg)["helmet"]
    manifest = load_yaml(root / "golden" / "manifest.yaml") or []
    run = root / "golden" / "run"
    mtime = (root / "golden" / "manifest.yaml").stat().st_mtime
    need, errors, vocab = set(), [], {}
    helmet_dirs = set()  # (team, side, element)

    for ex in manifest:
        if not ex.get("approved", True):
            continue
        js = run / ex["sport"] / ex["view"] / f"{ex['id']}.json"
        if not js.is_file():
            errors.append(f"no result for {ex['id']}: run scripts/golden/golden_run.py first")
            continue
        if js.stat().st_mtime < mtime:
            errors.append(f"{ex['id']}: result is older than manifest.yaml, re-run scripts/golden/golden_run.py")
            continue
        result = json.loads(js.read_text())
        if ex["sport"] not in vocab:
            vocab[ex["sport"]] = load_vocab(root, ex["sport"])
        for p in result.get("placements", []):
            if p.get("status") != "placed":
                continue
            file = Path(p["file"])
            try:
                rel = file.relative_to(assets)
            except ValueError:
                errors.append(f"{ex['id']}: {file} is outside the artwork root, assets/")
                continue
            if p["slot"] == "helmet" and p["viewpoint"] in ("left", "right") and ex["sport"] == "football":
                helmet_dirs.add((rel.parts[1], p["viewpoint"].title(), p["element"]))
            else:
                need.update(f.relative_to(assets) for f in composition_files(p, vocab[ex["sport"]]))

    # Helmets: every generated folder used, whole, plus its Marks source.
    covered = {s: set() for s in SIDES}
    for team, side, element in sorted(helmet_dirs):
        gen = Path("Football") / team / f"{helmets} {side}" / element
        src = Path("Marks") / gen
        if not (assets / src).is_dir():
            errors.append(f"{gen} has no source in Marks ({src})")
            continue
        need.update(f.relative_to(assets) for f in pngs(assets / gen, recursive=False))
        need.update(f.relative_to(assets) for f in pngs(assets / src, recursive=False))
        covered[side] |= helmet_eras(assets / src, cfg["profiles"][f"football-helmet-{side.lower()}"], tol)

    # Any helmet era no example reached: add one element that has it.
    for side in SIDES:
        profile = cfg["profiles"][f"football-helmet-{side.lower()}"]
        missing = {e["era"] for e in profile} - covered[side]
        teams = sorted(d.name for d in (assets / "Football").iterdir() if d.is_dir()) if missing else []
        for team in teams:
            if not missing:
                break
            marks = assets / "Marks" / "Football" / team / f"{helmets} {side}"
            for el in sorted(d for d in marks.iterdir() if d.is_dir()) if marks.is_dir() else []:
                got = helmet_eras(el, profile, tol) & missing
                gen = assets / "Football" / team / f"{helmets} {side}" / el.name
                if got and gen.is_dir():
                    need.update(f.relative_to(assets) for f in pngs(el, recursive=False) + pngs(gen, recursive=False))
                    missing -= got
                    if not missing:
                        break
        for era in sorted(missing):
            errors.append(f"no tracked team has a {side.lower()} helmet mark of era {era}")

    # Venues: first and last of every Full folder that has a Cropped sibling.
    venues = assets / "Venues"
    for full in sorted(venues.glob("*/*/* Full")) if venues.is_dir() else []:
        cropped = full.with_name(full.name.removesuffix(" Full") + " Cropped")
        files = pngs(full)
        if not cropped.is_dir() or not files:
            continue
        for f in {files[0], files[-1]}:
            c = cropped / f.relative_to(full)
            if not c.is_file():
                errors.append(f"{f.relative_to(assets)} has no cropped copy at {c.relative_to(assets)}")
                continue
            need.update({f.relative_to(assets), c.relative_to(assets)})

    for rel in sorted(need):
        if evicted(assets / rel):
            errors.append(f"{rel} is in iCloud only: run brctl download on it first")
    return need, errors


def main():
    """Plan the fixture from the last golden run, report the changes, and apply them with --apply."""
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    add_root_arg(ap)
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    root = root_from(args)
    dest = (root / FIXTURE).resolve()
    if not dest.is_relative_to(root / "golden"):
        sys.exit(f"Refusing: fixture path {dest} is outside golden/")

    need, errors = plan(root)
    assets = assets_root(root)
    if errors:
        print(f"!! {len(errors)} problems:")
        for e in errors[:30]:
            print(f"     {e}")
        sys.exit("Fix these before syncing the fixture.")

    have = {f.relative_to(dest) for f in dest.rglob("*") if f.is_file()} if dest.is_dir() else set()
    add = sorted(need - have)
    update = sorted(r for r in need & have if not filecmp.cmp(assets / r, dest / r, shallow=False))
    remove = sorted(have - need)
    size = sum((assets / r).stat().st_size for r in need)

    by_tree = {}
    for r in need:
        by_tree[r.parts[0]] = by_tree.get(r.parts[0], 0) + 1
    print(f"fixture: {len(need)} files, {size / 1e6:.1f} MB")
    for tree, n in sorted(by_tree.items()):
        print(f"   {tree:<22} {n} files")
    print(f"\n   add {len(add)}, update {len(update)}, remove {len(remove)}")
    for label, rels in (("+", add), ("~", update), ("-", remove)):
        for r in rels[:10]:
            print(f"     {label} {r}")
        if len(rels) > 10:
            print(f"     {label} … {len(rels) - 10} more")
    if size > WARN_MB * 1e6:
        print(f"\n!! over {WARN_MB} MB: every change to these files grows the repository's history for good.")

    if not args.apply:
        print("\nDRY RUN — nothing written. Re-run with --apply.")
        return
    for r in add + update:
        (dest / r).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(assets / r, dest / r)
    for r in remove:
        (dest / r).unlink()
    for d in sorted((p for p in dest.rglob("*") if p.is_dir()), reverse=True):
        if not any(d.iterdir()):
            d.rmdir()
    print(f"\nWrote {len(add) + len(update)} files, removed {len(remove)}. Commit golden/fixture/.")


if __name__ == "__main__":
    main()
