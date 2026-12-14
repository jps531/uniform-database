#!/usr/bin/env python3
"""
List every file under the artwork root, assets/, in one committed TSV.

`assets/inventory.tsv` is the tracked record of the untracked artwork: one
row per file, so `git diff` on it shows exactly which files a change added,
removed or altered. Regenerate it and commit it with any artwork change.

    uv run scripts/migration/inventory.py            # write assets/inventory.tsv
    uv run scripts/migration/inventory.py --check    # compare with the committed one
    uv run scripts/migration/inventory.py --full     # ignore the cache, re-measure all
    uv run scripts/migration/inventory.py --out FILE # write somewhere else

Columns, tab-separated, with a header row, one row per file sorted by its
POSIX path relative to assets/:

    path              relative to assets/
    kind              png | psd | marker (.generated) | icloud-evicted
                      (.name.png.icloud placeholder) | appledouble (._*) |
                      hidden (any other dot-file, or a file in a dot-folder)
                      | other | error (a PNG that would not open)
    bytes, sha256     file size, and the first 16 hex chars of its SHA-256;
                      blank for an iCloud placeholder (not the file itself)
    width, height     image size after EXIF orientation (png only); for
                      `error`, width holds the message instead
    mode              Pillow mode as stored (RGBA, P, …)
    dpi               "300x300" (rounded), or "untagged"
    exif_orientation  the EXIF Orientation tag, blank if none
    content_w/_h/_x/_y  the opaque content box after EXIF orientation;
                      content_w is "blank" for a fully transparent file
    era               the era its content size matches, closest within the
                      config's `tolerance`; `none` if the path has a profile
                      but nothing matches (or the file is blank); blank if
                      the path has no profile (temp/, say)

The profile comes from the path as `pad` reads a destination:
{Sport}/{Team}/{Slot} {Viewpoint}/…, with Marks/ and Venues/ resolving like
sport trees. Everything is matched POST-scale (standardized), except football
helmet marks under Marks/Football/*/Helmets Left|Right, which are native
source and matched pre-scale.

Read-only over the artwork. It writes only the inventory and its cache,
assets/.inventory-cache.json (not tracked), which keeps each file's row
keyed by path with its size and mtime; an unchanged file reuses its row, so
re-runs measure only what changed. A change to canvas_definitions.yaml
discards the cache, since eras come from it. `--check` never writes either
file, and exits 1 if the inventory differs from the committed one.

iCloud placeholders are listed but not measured: download them first
(`find assets -name "*.icloud" -exec brctl download {} \\;`) and re-run.
"""

import argparse
import hashlib
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline"))
from common import (  # noqa: E402
    MARKER,
    ROOT_MARKER,
    add_root_arg,
    assets_root,
    content_box,
    load_config,
    match_era,
    resolve,
    root_from,
    sport_slug,
    tolerance,
)
from PIL import Image  # noqa: E402
from standardize import lookup, parse_dest  # noqa: E402

COLUMNS = (
    "path",
    "kind",
    "bytes",
    "sha256",
    "width",
    "height",
    "mode",
    "dpi",
    "exif_orientation",
    "content_w",
    "content_h",
    "content_x",
    "content_y",
    "era",
)
HEADER = "\t".join(COLUMNS)
# The committed listing and its cache, both at the top of assets/.
INVENTORY = "inventory.tsv"
CACHE = ".inventory-cache.json"
# Bump when a row's meaning changes, so old caches are discarded.
CACHE_VERSION = 1
PROGRESS_EVERY = 500
SHOW = 20
ORIENTATION = 0x0112
ICLOUD_HINT = 'find assets -name "*.icloud" -exec brctl download {} \\;'


# ---------------------------------------------------------------- classifying


def kind_of(rel: Path) -> str:
    """The kind of a file from its path relative to assets/ (see the module docstring); png is a guess until opened."""
    name = rel.name
    if name == MARKER:
        return "marker"
    if name.startswith(".") and name.endswith(".icloud"):
        return "icloud-evicted"
    if name.startswith("._"):
        return "appledouble"
    if any(part.startswith(".") for part in rel.parts):
        return "hidden"
    suffix = rel.suffix.lower()
    if suffix == ".png":
        return "png"
    if suffix == ".psd":
        return "psd"
    return "other"


def walk(assets: Path, skip: set) -> list:
    """Every file under `assets`, as paths relative to it, sorted by POSIX path; `.DS_Store` and `skip` left out."""
    out = []
    for dirpath, dirnames, filenames in os.walk(assets):
        dirnames.sort()
        for name in filenames:
            if name == ".DS_Store":
                continue
            p = Path(dirpath) / name
            if p in skip or not p.is_file():
                continue
            out.append(p.relative_to(assets))
    return sorted(out, key=lambda r: r.as_posix())


def clean(value) -> str:
    """A value as a TSV cell: tabs and newlines escaped so one file stays one row."""
    return str(value).replace("\\", "\\\\").replace("\t", "\\t").replace("\n", "\\n").replace("\r", "\\r")


# ---------------------------------------------------------------- eras


def profile_for(rel: Path, assets: Path, cfg: dict):
    """(profile, post_scale) for a file's path, as `pad` resolves a destination; (None, True) when it has none.

    Football helmet marks (Marks/Football/*/Helmets Left|Right) are native
    source, so they match pre-scale; everything else is standardized.
    """
    parsed = parse_dest(assets / rel.parent, assets, cfg)
    if parsed is None:
        return None, True
    sport, _team, slot, viewpoint = parsed
    _canvas, profile, _names = lookup(cfg, sport, slot, viewpoint)
    native = (
        rel.parts[0] == "Marks"
        and sport_slug(rel.parts[1]) == "football"
        and slot == "helmet"
        and viewpoint in ("left", "right")
    )
    return profile, not native


def era_of(rel: Path, assets: Path, cfg: dict, tol: int, size) -> str:
    """The era cell for a PNG whose content is `size` (None if blank): era name, `none`, or blank with no profile."""
    profile, post_scale = profile_for(rel, assets, cfg)
    if not profile:
        return ""
    e = match_era(profile, size, tol, post_scale=post_scale) if size else None
    return e["era"] if e else "none"


# ---------------------------------------------------------------- measuring


def digest(path: Path) -> str:
    """The first 16 hex chars of a file's SHA-256."""
    with path.open("rb") as fh:
        return hashlib.file_digest(fh, "sha256").hexdigest()[:16]


def dpi_text(info: dict) -> str:
    """A PNG's DPI tag as "300x300" (rounded), or "untagged"."""
    dpi = info.get("dpi")
    if not dpi:
        return "untagged"
    return f"{round(dpi[0])}x{round(dpi[1])}"


def measure(rel: Path, assets: Path, cfg: dict, tol: int) -> list:
    """One file's row, as a list of strings in COLUMNS order. Reads the file; writes nothing."""
    path = assets / rel
    kind = kind_of(rel)
    row = dict.fromkeys(COLUMNS, "")
    row["path"] = rel.as_posix()
    row["kind"] = kind
    if kind != "icloud-evicted":
        row["bytes"] = str(path.stat().st_size)
        row["sha256"] = digest(path)
    if kind == "png":
        try:
            with Image.open(path) as raw:
                mode, dpi = raw.mode, dpi_text(raw.info)
                orientation = raw.getexif().get(ORIENTATION)
            (w, h), box = content_box(path)
        except Exception as e:  # any unreadable file is reported, not fatal
            row["kind"] = "error"
            msg = f"{type(e).__name__}: {e}".replace(str(path), rel.as_posix())
            row["width"] = msg
        else:
            row.update(width=str(w), height=str(h), mode=mode, dpi=dpi)
            row["exif_orientation"] = "" if orientation is None else str(orientation)
            if box is None:
                row["content_w"] = "blank"
                size = None
            else:
                size = (box[2] - box[0], box[3] - box[1])
                row.update(content_w=str(size[0]), content_h=str(size[1]), content_x=str(box[0]), content_y=str(box[1]))
            row["era"] = era_of(rel, assets, cfg, tol, size)
    return [clean(row[c]) for c in COLUMNS]


# ---------------------------------------------------------------- cache


def config_stamp(root: Path) -> str:
    """A fingerprint of what a row depends on besides the file: the cache version and canvas_definitions.yaml."""
    return f"{CACHE_VERSION}:{digest(root / ROOT_MARKER)}"


def load_cache(path: Path, stamp: str) -> dict:
    """The cached rows {path: {"size", "mtime_ns", "row"}}; empty if missing, unreadable, or from another config."""
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict) or data.get("stamp") != stamp:
        return {}
    return data.get("files") or {}


def save_cache(path: Path, stamp: str, files: dict) -> None:
    """Write the cache through a temporary file, so an interrupted run never leaves half of one."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps({"stamp": stamp, "files": files}, sort_keys=True))
    tmp.replace(path)


# ---------------------------------------------------------------- building


def build(root: Path, assets: Path, skip: set, use_cache: bool):
    """The inventory rows for every file under `assets`, and (cache entries, reused count, measured count).

    Rows whose file has the size and mtime it had in the cache are reused;
    the rest are measured in a thread pool. Progress goes to stderr.
    """
    cfg = load_config(root)
    tol = tolerance(cfg)
    stamp = config_stamp(root)
    cached = load_cache(assets / CACHE, stamp) if use_cache else {}
    files = walk(assets, skip)
    rows, entries, todo = {}, {}, []
    for rel in files:
        key = rel.as_posix()
        st = (assets / rel).stat()
        hit = cached.get(key)
        entries[key] = {"size": st.st_size, "mtime_ns": st.st_mtime_ns}
        if hit and hit.get("size") == st.st_size and hit.get("mtime_ns") == st.st_mtime_ns:
            rows[key] = hit["row"]
        else:
            todo.append(rel)
    reused = len(rows)

    def progress(done: int) -> None:
        """Report progress to stderr every PROGRESS_EVERY files."""
        if done % PROGRESS_EVERY == 0:
            print(f"  {done}/{len(files)} files", file=sys.stderr)

    done = reused
    with ThreadPoolExecutor() as pool:
        for rel, row in zip(todo, pool.map(lambda r: measure(r, assets, cfg, tol), todo), strict=True):
            rows[rel.as_posix()] = row
            done += 1
            progress(done)
    for key, entry in entries.items():
        entry["row"] = rows[key]
    ordered = [rows[k] for k in sorted(rows)]
    return ordered, (entries, stamp), reused, len(todo)


def render(rows: list) -> str:
    """The TSV text: header, then one line per row, each ending "\\n"."""
    return "".join(line + "\n" for line in [HEADER, *("\t".join(r) for r in rows)])


def parse_tsv(text: str) -> tuple:
    """(header, {path: line}) of an inventory's text."""
    lines = text.split("\n")
    body = [ln for ln in lines[1:] if ln]
    return lines[0], {ln.split("\t", 1)[0]: ln for ln in body}


def compare(old_text: str, new_text: str) -> bool:
    """Print how the committed inventory differs from a fresh one; True if they are identical."""
    old_head, old = parse_tsv(old_text)
    new_head, new = parse_tsv(new_text)
    if old_head != new_head:
        print("The header differs: the committed inventory was written by another version of inventory.py.")
        return False
    added = sorted(set(new) - set(old))
    removed = sorted(set(old) - set(new))
    changed = sorted(k for k in set(old) & set(new) if old[k] != new[k])
    for label, paths in (("added", added), ("removed", removed), ("changed", changed)):
        if not paths:
            continue
        print(f"{len(paths)} {label}:")
        for p in paths[:SHOW]:
            print(f"  {p}")
        if len(paths) > SHOW:
            print(f"  … and {len(paths) - SHOW} more")
    return not (added or removed or changed)


def summary(rows: list, reused: int, measured: int) -> str:
    """One line: files by kind, and how many rows were reused from the cache or measured."""
    kinds = {}
    for r in rows:
        kinds[r[1]] = kinds.get(r[1], 0) + 1
    by_kind = ", ".join(f"{k} {n}" for k, n in sorted(kinds.items()))
    return f"{len(rows)} files ({by_kind or 'none'}); {reused} reused, {measured} measured"


# ---------------------------------------------------------------- main


def main():
    """Build the inventory and write it, or with --check compare it with the committed one."""
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument(
        "--check", action="store_true", help="compare with the committed inventory; exit 1 if it differs; write nothing"
    )
    ap.add_argument("--full", action="store_true", help="ignore the cache and measure every file")
    ap.add_argument("--out", help=f"the inventory file (default assets/{INVENTORY}); relative to the project root")
    add_root_arg(ap)
    args = ap.parse_args()

    root = root_from(args)
    assets = assets_root(root)
    if not assets.is_dir():
        sys.exit(f"No artwork root at {assets}")
    out = resolve(args.out, root) if args.out else assets / INVENTORY
    skip = {assets / INVENTORY, assets / CACHE, assets / (CACHE + ".tmp"), out}
    rows, (entries, stamp), reused, measured = build(root, assets, skip, use_cache=not args.full)
    text = render(rows)

    evicted = sum(r[1] == "icloud-evicted" for r in rows)
    if evicted:
        print(
            f"WARNING: {evicted} iCloud placeholders were not measured. Download them, then re-run:\n  {ICLOUD_HINT}",
            file=sys.stderr,
        )

    if args.check:
        if not out.is_file():
            sys.exit(f"No committed inventory at {out}: run inventory.py without --check to write one.")
        same = compare(out.read_text(encoding="utf-8"), text)
        print(summary(rows, reused, measured) + ("; identical" if same else "; DIFFERS from the committed inventory"))
        if not same:
            sys.exit(1)
        return

    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="\n", encoding="utf-8") as fh:
        fh.write(text)
    save_cache(assets / CACHE, stamp, entries)
    print(summary(rows, reused, measured) + f" -> {out.relative_to(root) if out.is_relative_to(root) else out}")


if __name__ == "__main__":
    main()
