#!/usr/bin/env python3
"""
Make a small preview of every piece, to label its attributes from (attributes.py) without the full artwork.

    uv run scripts/database/previews.py                       # every piece, into out/previews/
    uv run scripts/database/previews.py --sport baseball      # one sport; repeats, as --team does

WHAT. One WebP of each view of each piece, up to 640 px on its longer side
with a clear background, and another of each variation that changes it (a
bumper, `NoName`), of each lettered version, and of each form (a Classic and
a Speedflex helmet, say). Of the files that show the same thing, one is
taken: a plain one before one with a patch, and one with a number before one
without. An icon is used only for a piece with nothing
else. Opponents' helmets (Marks/) aren't labeled, so they aren't here.

OUT. Zip files, previews-{sport}-{n}.zip, none over 25 MB, so they can be
sent one at a time. In each, an image is at its artwork's own path, and
index.tsv lists them: the path, the artwork's sha256, and its most used
colors, measured from the full-size drawing (`#5d1725 61.2`, percent).

It reads the artwork (assets/) and assets/inventory.tsv, changes neither,
and needs no database. A drawing missing or still in iCloud stops it before
it starts. One that differs from the inventory is left out and listed, and
the run exits 1: regenerate the inventory (inventory.py) and run it again.
"""

import argparse
import hashlib
import io
import sys
import zipfile
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))

import common  # noqa: E402
import elements  # noqa: E402

SIZE = 640  # the longer side of a preview, in pixels
QUALITY = 85
PART = 25_000_000  # the most bytes of images in one zip
COLORS = 12  # how many colors of a drawing the index lists
LEAST = 0.05  # and the least of it one covers, in percent
NEAR = 8  # colors this close in red, green and blue count as the more used one
SHADES = 2000  # how many of a drawing's exact colors are looked at, most used first: a textured one has far more
JOBS = 4
PROGRESS = 200


def chosen(built: dict, sports: set, teams: set) -> list:
    """The files to preview, of elements.build's: one for each piece, view, form, variation and lettered version."""
    variations = {s: {r[1] for r in rows if r[4] == "variation"} for s, rows in built["tokens"].items()}
    groups, viewed = defaultdict(list), set()
    for f in built["files"]:
        team, sport, *_ = f["element"]
        if f["tree"] != "uniform" or (sports and sport not in sports) or (teams and team not in teams):
            continue
        changes = frozenset(variations[sport] & set(f["patches"]))
        groups[(f["element"], f["viewpoint"], f["form"], changes, f["sequence"])].append(f)
        if f["viewpoint"] != "icon":
            viewed.add(f["element"])

    def rank(f: dict) -> tuple:
        """Fewest patches, then a number, then the lowest."""
        return len(f["patches"]), f["number"] is None, len(f["number"] or ""), f["number"] or "", f["path"]

    out = [min(fs, key=rank) for (element, vp, *_), fs in groups.items() if vp != "icon" or element not in viewed]
    return sorted(out, key=lambda f: (f["element"][1], f["path"]))


def colors(im: Image.Image) -> str:
    """The colors of an RGBA image's solid pixels, most used first: `#5d1725 61.2, #ffffff 20.0`. Shades of one are counted together."""
    solid = [(n, c[:3]) for n, c in im.getcolors(im.width * im.height) if c[3] == 255]
    total = sum(n for n, _ in solid)
    kept = {}
    for n, c in sorted(solid, key=lambda nc: (-nc[0], nc[1]))[:SHADES]:
        same = next((k for k in kept if all(abs(a - b) <= NEAR for a, b in zip(k, c, strict=True))), None)
        if same:
            kept[same] += n
        elif len(kept) < COLORS:
            kept[c] = n
    top = sorted(kept.items(), key=lambda cn: (-cn[1], cn[0]))
    return ", ".join(
        "#{:02x}{:02x}{:02x} {:.1f}".format(*c, 100 * n / total) for c, n in top if 100 * n / total >= LEAST
    )


def preview(path: Path, sha: str):
    """(WebP bytes, colors) of one drawing, cropped to what is drawn; None if the file isn't the one with this hash."""
    data = path.read_bytes()
    if not hashlib.sha256(data).hexdigest().startswith(sha):
        return None
    with Image.open(io.BytesIO(data)) as raw:
        im = raw.convert("RGBA")
    found = colors(im)
    im = im.crop(common.alpha_box(im))  # all of it, if nothing is drawn
    im.thumbnail((SIZE, SIZE), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    im.save(out, "WEBP", quality=QUALITY, method=4)
    return out.getvalue(), found


def write_zip(path: Path, items: list) -> None:
    """A zip of these [(file, WebP bytes, colors)] and their index, under its own name only once whole."""
    index = ["path\tsha256\tcolors", *(f"{f['path']}\t{f['sha256']}\t{found}" for f, _, found in items)]
    part = path.with_suffix(".part")
    with zipfile.ZipFile(part, "w") as z:
        z.writestr("index.tsv", "\n".join(index) + "\n")
        for f, data, _ in items:
            z.writestr(str(Path(f["path"]).with_suffix(".webp")), data)
    part.replace(path)


def make(files: list, assets: Path, out: Path, jobs: int) -> tuple:
    """Preview these files into zips in `out`, replacing a chosen sport's old ones; returns (the zips, the files that differ from the inventory)."""
    out.mkdir(parents=True, exist_ok=True)
    for sport in {f["element"][1] for f in files}:
        for old in out.glob(f"previews-{sport}-*.zip"):
            old.unlink()
    zips, stale, items, size, count = [], [], [], 0, defaultdict(int)

    def finish() -> None:
        """Write what is waiting as the next zip of its sport."""
        sport = items[0][0]["element"][1]
        count[sport] += 1
        zips.append(out / f"previews-{sport}-{count[sport]}.zip")
        write_zip(zips[-1], items)

    with ThreadPoolExecutor(jobs) as pool:
        for i, (f, made) in enumerate(
            zip(files, pool.map(lambda f: preview(assets / f["path"], f["sha256"]), files), strict=True), 1
        ):
            if i % PROGRESS == 0 or i == len(files):
                print(f"{i:,} of {len(files):,}", flush=True)
            if made is None:
                stale.append(f["path"])
                continue
            if items and (size + len(made[0]) > PART or items[0][0]["element"][1] != f["element"][1]):
                finish()
                items, size = [], 0
            items.append((f, *made))
            size += len(made[0])
    if items:
        finish()
    return zips, stale


def main(argv=None) -> int:
    """Make the previews; returns 1 if any drawing isn't the inventory's."""
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sport", action="append", default=[], help="only this sport (baseball); repeats")
    ap.add_argument("--team", action="append", default=[], help='only this team ("Mississippi State"); repeats')
    ap.add_argument("--out", type=Path, default=Path("out/previews"), help="where to save (default: out/previews)")
    ap.add_argument("--jobs", type=int, default=JOBS, help=f"drawings read at once (default: {JOBS})")
    ap.add_argument("--inventory", default=str(elements.INVENTORY), help="the inventory, from the project root")
    common.add_root_arg(ap)
    args = ap.parse_args(argv)
    root = common.root_from(args)
    try:
        built = elements.build(root, root / args.inventory)
    except elements.Problems as e:
        sys.exit("\n".join(e.lines))
    files = chosen(built, {common.sport_slug(s) for s in args.sport}, set(args.team))
    if not files:
        sys.exit("No pieces match.")
    print(f"{len({f['element'] for f in files}):,} pieces, {len(files):,} drawings.")
    assets = common.assets_root(root)
    if missing := [f["path"] for f in files if not (assets / f["path"]).is_file()]:
        print("\n".join(missing[:20]))
        sys.exit(f"{len(missing):,} drawings are missing, or still in iCloud: download them first.")
    zips, stale = make(files, assets, args.out, args.jobs)
    for path in zips:
        print(f"{path}  {path.stat().st_size / 1e6:.1f} MB")
    if stale:
        print(f"Left out, as they differ from the inventory ({len(stale):,}):\n  " + "\n  ".join(stale[:20]))
    return 1 if stale else 0


if __name__ == "__main__":
    sys.exit(main())
