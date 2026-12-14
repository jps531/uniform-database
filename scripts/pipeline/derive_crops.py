#!/usr/bin/env python3
"""
Derive cropped renditions from their authored source, driven by config.

Any canvas in canvas_definitions.yaml carrying a `derived_from` block is
built by this script:

    football_field_cropped:
      width: 3432
      height: 1597
      derived_from:
        canvas: football_field_full
        crop_at: [108, 287]

The source VIEWPOINT is resolved from `assignments` by finding which
viewpoint of the same sport+slot uses the source canvas. So adding
basketball_court_cropped or baseball_field_cropped needs no code change.

    uv sync

    uv run scripts/pipeline/derive_crops.py                 # dry run, all sports
    uv run scripts/pipeline/derive_crops.py --apply
    uv run scripts/pipeline/derive_crops.py --sport football --apply

Reads from the AUTHORED tree (e.g. Fields Full) and writes the derived one
(Fields Cropped) with a .generated marker recording the source folder, the
crop canvas and the crop origin. Never reads from temp/ — staging gets
cleared, and this must stay re-runnable.

Refuses to --apply into a destination folder that holds PNGs but no
.generated marker: like `standardize.py pad`, it treats such a folder as
authored artwork and will not overwrite it. Remove or rename the folder by
hand if it really is stale output.
"""

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

try:
    from PIL import Image, ImageOps
except ImportError:
    sys.exit("Missing dependencies: run `uv sync`")

from common import DPI, MARKER, add_root_arg, assets_root, load_config, open_rgba, pngs, root_from, slot_dirs, sport_dir


def jobs_for(cfg, sport_filter):
    """Yield one rule per derived canvas, tagged by status.

    ("OK", sport, slot, src_viewpoint, dst_viewpoint, canvas_src, canvas_dst, crop)
    when the source canvas is assigned to a viewpoint of the same slot, else the
    shorter ("ERROR", sport, slot, dst_viewpoint, reason). Check element 0 before
    unpacking.
    """
    canvases, assignments = cfg["canvases"], cfg.get("assignments", {})
    for sport, slots in assignments.items():
        if sport_filter and sport != sport_filter:
            continue
        for slot, views in slots.items():
            for vp, cname in views.items():
                c = canvases.get(cname) or {}
                d = c.get("derived_from")
                if not d:
                    continue
                src_canvas = d["canvas"]
                src_vp = next((v for v, n in views.items() if n == src_canvas), None)
                if src_vp is None:
                    yield (
                        "ERROR",
                        sport,
                        slot,
                        vp,
                        f"no viewpoint of {sport}/{slot} uses {src_canvas}",
                    )
                    continue
                yield (
                    "OK",
                    sport,
                    slot,
                    src_vp,
                    vp,
                    canvases[src_canvas],
                    c,
                    tuple(d["crop_at"]),
                )


def authored_pngs(folder: Path) -> int:
    """How many PNGs `folder` holds if it has no .generated marker (so must be treated as authored), else 0.

    Hidden files and anything inside a hidden directory are not counted, as
    in `standardize.py pad`'s guard.
    """
    if not folder.is_dir() or (folder / MARKER).exists():
        return 0
    return len(pngs(folder))


def main():
    """Plan every crop from the config, then write the cropped files with --apply.

    Writes each derived tree with a .generated marker. Refuses to apply while
    any source file is off its canvas, a crop box falls outside it, or a
    destination folder holds PNGs without a marker (authored artwork).
    """
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    add_root_arg(ap)
    ap.add_argument("--sport")
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    root = root_from(args)
    assets = assets_root(root)
    cfg = load_config(root)
    dir_for_slot = slot_dirs(cfg)

    rules = list(jobs_for(cfg, args.sport))
    errs = [r for r in rules if r[0] == "ERROR"]
    rules = [r for r in rules if r[0] == "OK"]
    for _, sport, slot, vp, why in errs:
        print(f"!! {sport}/{slot}/{vp}: {why}")
    if not rules:
        sys.exit(
            "No canvases carry a `derived_from` block" + (f" for sport '{args.sport}'" if args.sport else "") + "."
        )

    total, problems, per_rule = [], [], []
    for _, sport, slot, src_vp, dst_vp, csrc, cdst, (cx, cy) in rules:
        sdir = dir_for_slot.get(slot)
        if not sdir:
            problems.append((f"{sport}/{slot}", "slot missing from directory_slots"))
            continue
        # Playing surfaces live under assets/Venues/; uniforms under the
        # sport tree in assets/. Matched by slug, so a sport directory need
        # not be its title-cased slug.
        tree = sport_dir(assets / "Venues", sport) or sport_dir(assets, sport)
        cw, ch = cdst["width"], cdst["height"]
        sw, sh = csrc["width"], csrc["height"]
        dst_name = cfg["assignments"][sport][slot][dst_vp]
        src_name = cdst["derived_from"]["canvas"]
        if cx + cw > sw or cy + ch > sh:
            problems.append((f"{sport}/{slot}/{dst_vp}", "crop box falls outside the source canvas"))
            continue
        print(f"{sport}/{slot}: {sdir} {src_vp.title()} -> {sdir} {dst_vp.title()}")
        print(
            f"   crop {cw}x{ch} from ({cx}, {cy}) of {sw}x{sh}"
            f"   margins {cx}/{sw - cx - cw} horizontal, {cy}/{sh - cy - ch} vertical"
        )

        found = []
        if tree is not None:
            for team_dir in sorted(d for d in tree.iterdir() if d.is_dir()):
                src = team_dir / f"{sdir} {src_vp.title()}"
                if not src.is_dir():
                    continue
                dst = team_dir / f"{sdir} {dst_vp.title()}"
                # Provenance guard, as in `pad`: PNGs without a marker are
                # authored artwork, and a crop must never overwrite them.
                held = authored_pngs(dst)
                if held:
                    problems.append(
                        (
                            str(dst.relative_to(assets)),
                            f"holds {held} PNGs but no {MARKER} marker, so it looks like AUTHORED artwork",
                        )
                    )
                written = 0
                for f in pngs(src):
                    # Measure what will be cropped: an EXIF rotation swaps
                    # the axes, and a stored size alone would hide it.
                    with Image.open(f) as im:
                        size = ImageOps.exif_transpose(im).size
                    if size != (sw, sh):
                        problems.append(
                            (
                                str(f.relative_to(assets)),
                                f"{size[0]}x{size[1]}, expected {sw}x{sh}",
                            )
                        )
                        continue
                    found.append((f, dst / f.relative_to(src), (cx, cy, cw, ch)))
                    written += 1
                if written:
                    per_rule.append((dst, written, src, dst_name, src_name, (cx, cy), (cw, ch)))
        print(f"   {len(found)} files\n")
        total += found

    if problems:
        print(f"!! {len(problems)} problems:")
        for a, b in problems[:15]:
            print(f"     {a}  ({b})")
        print()

    if not args.apply:
        print(f"DRY RUN — {len(total)} files would be written. Re-run with --apply.")
        return
    if problems:
        sys.exit("Refusing to apply while problems remain.")

    for s, d, (cx, cy, cw, ch) in total:
        d.parent.mkdir(parents=True, exist_ok=True)
        with open_rgba(s) as im:
            im.crop((cx, cy, cx + cw, cy + ch)).save(d, dpi=(DPI, DPI))
    for dst, n, src, dst_name, src_name, (cx, cy), (cw, ch) in per_rule:
        dst.mkdir(parents=True, exist_ok=True)
        (dst / MARKER).write_text(
            json.dumps(
                {
                    "generated_by": "scripts/pipeline/derive_crops.py",
                    "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
                    "source": str(src),
                    "source_canvas": src_name,
                    "canvas": f"{cw}x{ch}",
                    "canvas_name": dst_name,
                    "crop_at": [cx, cy],
                    "files_written": n,
                    "note": "Generated output. Regenerate from the source viewpoint rather than editing by hand.",
                },
                indent=2,
            )
            + "\n"
        )
    print(f"Wrote {len(total)} files.")


if __name__ == "__main__":
    main()
