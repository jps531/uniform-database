#!/usr/bin/env python3
"""
Publish artwork to the image bucket (Cloudflare R2, served at images.unisdatabase.com) and write the export both sites read.

    uv run scripts/publish/publish.py --store DIR            # dry run against a local stand-in bucket
    uv run scripts/publish/publish.py --store DIR --apply    # write to it
    uv run scripts/publish/publish.py                        # dry run against R2 (credentials below)
    uv run scripts/publish/publish.py --apply                # publish

WHAT. For now, the football helmet marks (Marks/Football/{Team}/Helmets
Left|Right) and the logos (Marks/Logos/{Team}) of every Mississippi high
school (an `mshs` team in configs/teams.yaml). The committed inventory
decides which files those are, and each file's sha256 must match its
inventory row: only audited artwork is published. (the inventory keeps its first 16 hex characters). A
mismatch, or a missing file (download iCloud placeholders first), stops
before anything is written.

KEYS. A file's key is its path under assets/, slugged segment by segment
(lowercase; apostrophes, periods and every other character but letters,
digits and spaces dropped; spaces to underscores), without `.png`, then
the first 8 hex characters of its sha256 and a size:

    archive/marks/football/raleigh/helmets_left/2004_maroon/2004_maroon_speed/1a2b3c4d/512.webp

Sizes: original.png (the file as drawn), 512.webp (lossless), and 320, 192,
160 and 96 .webp (lossy, quality 90); each number is the longest side, and a
smaller original is never enlarged. A changed drawing gets a new hash, so a
key never changes content: images are cached as immutable.

EXPORT. archive/export/v1/football.json: the teams, helmet designs (each
shell and number's left and right drawings) and logos, with each file's key
prefix (up to and including `{hash}/`), artwork path and `hash` (the
inventory's 16 hex characters of its sha256). The playoff engine reads it and
never parses a key. An entry keeps its `updated_at` until it changes.

STADIUMS. archive/export/v1/venues.json: every venue of configs/venues.yaml
with a `key`, which are the ones the playoff engine shares: its name to show,
city, state, coordinates, years, and the names it had before, by date. A
reader links a stadium by its `key`, which outlives a rename; a key once
published can't be dropped, so one missing stops the run.

SWEEP. A published image no export points to is deleted 90 days after it
was first found unreferenced; archive/state/unreferenced.json records the
dates, and an image referenced again is taken off it. The finished
uniform pictures (archive/composed/) are pictures.py's, and left alone.

STORE. --store DIR is a local folder standing in for the bucket. Without
it, R2 through its S3 API, from the environment: R2_ACCOUNT_ID,
R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY and R2_BUCKET. Keep them in the
Mac's keychain or an untracked file, never in git.

Dry run until --apply: prints what would be uploaded, written and deleted.
"""

import argparse
import datetime as dt
import hashlib
import io
import json
import os
import re
import sys
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "migration"))
from audit import read_inventory  # noqa: E402
from common import (  # noqa: E402
    add_root_arg,
    assets_root,
    load_config,
    load_teams,
    load_venues,
    load_vocabulary,
    root_from,
    sport_slug,
    token_name,
)
from compose import split_tail  # noqa: E402
from inventory import INVENTORY  # noqa: E402

ARCHIVE = "archive/"
EXPORT = "archive/export/v1/"
STATE = "archive/state/unreferenced.json"
COMPOSED = "archive/composed/"  # finished uniform pictures: pictures.py's, recorded in the database, not in an export
SWEEP_DAYS = 90
PROGRESS = 50  # a progress line every this many files uploaded, and after the last
VERSION = 1
# (file name, longest side or None for the original, WebP options or None for the PNG as drawn)
SIZES = (
    ("original.png", None, None),
    ("512.webp", 512, {"lossless": True}),
    ("320.webp", 320, {"quality": 90}),
    ("192.webp", 192, {"quality": 90}),
    ("160.webp", 160, {"quality": 90}),
    ("96.webp", 96, {"quality": 90}),
)
IMMUTABLE = "public, max-age=31536000, immutable"
SHORT = "public, max-age=300"
HELMET_VIEWS = {"Helmets Left": "left", "Helmets Right": "right"}
LOGO_VIEWS = {"Logos Standard": "standard", "Logos Inverse": "inverse"}


# ---------------------------------------------------------------- keys


def slug(name: str) -> str:
    """One name as a key segment: lowercase, apostrophes and periods dropped, spaces to underscores, anything else dropped."""
    s = name.lower().replace("’", "").replace("'", "").replace(".", "").replace(" ", "_")
    return re.sub(r"[^a-z0-9_]", "", s)


def key_path(path: str) -> str:
    """An artwork path (relative to assets/) as a key path: every segment slugged, `.png` dropped."""
    parts = path.split("/")
    parts[-1] = parts[-1].removesuffix(".png")
    return "/".join(slug(p) for p in parts)


def prefix_of(path: str, sha256: str) -> str:
    """The key prefix of a file: archive/{key path}/{first 8 hex of its sha256}/."""
    return f"{ARCHIVE}{key_path(path)}/{sha256[:8]}/"


def collisions(paths) -> list:
    """Groups of different paths that slug to the same key path, sorted; empty when keys are unique."""
    seen = {}
    for p in paths:
        seen.setdefault(key_path(p), set()).add(p)
    return sorted(sorted(g) for g in seen.values() if len(g) > 1)


# ---------------------------------------------------------------- selection and parsing


def select(rows: list, teams: dict) -> tuple:
    """(helmet rows, logo rows) of the inventory: Marks/Football helmet views and Marks/Logos files of `mshs` teams."""
    helmets, logos = [], []
    for r in rows:
        parts = r["path"].split("/")
        if r["kind"] != "png" or len(parts) != 6 or not teams.get(parts[2], {}).get("mshs"):
            continue
        if parts[:2] == ["Marks", "Football"] and parts[3] in HELMET_VIEWS:
            helmets.append(r)
        elif parts[:2] == ["Marks", "Logos"] and parts[3] in LOGO_VIEWS:
            logos.append(r)
    return helmets, logos


def football_words(root: Path) -> dict:
    """The football vocabulary as the export needs it: every token, shells (label -> key, oldest first), finishes and colorways."""
    v = load_vocabulary(root, "football")
    shells = {token_name(e): k for k, e in v.tokens.items() if e.get("kind") == "shell"}
    finishes = {token_name(e) for e in v.tokens.values() if e.get("kind") == "finish"}
    tokens = sorted({token_name(e) for e in v.tokens.values() if token_name(e)}, key=lambda t: (-len(t), t))
    return {"tokens": tokens, "shells": shells, "finishes": finishes, "colorways": [c.lower() for c in v.colorways]}


def parse_design(element: str, words: dict) -> dict:
    """An element folder name as fields: year, colorway, finish, sequence and the design modifier left over.

    `2011 Maroon Matte A` is 2011, Maroon, Matte, A; `2023 Blue America` is
    2023, Blue, with the modifier America. The colorway is the longest one
    the vocabulary lists that the name starts with after its year, or None.
    """
    rest = element.split()[1:]
    sequence = rest.pop() if rest and re.fullmatch(r"[A-Z]", rest[-1]) else None
    finish = next((w for w in rest if w in words["finishes"]), None)
    rest = [w for w in rest if w != finish]
    colorway = None
    for c in sorted(words["colorways"], key=len, reverse=True):
        n = len(c.split())
        if [w.lower() for w in rest[:n]] == c.split():
            colorway, rest = " ".join(rest[:n]), rest[n:]
            break
    return {
        "year": int(element[:4]),
        "colorway": colorway,
        "finish": finish,
        "sequence": sequence,
        "modifier": " ".join(rest) or None,
    }


def parse_logo(element: str, cfg: dict) -> dict:
    """A logo element name ([year] program role [sequence]) as fields, with the program and role as lowercase codes."""
    spec = cfg["logos"]
    programs = "|".join(re.escape(p) for p in spec["programs"])
    roles = "|".join(re.escape(r) for r in spec["roles"])
    m = re.fullmatch(rf"(?:(\d{{4}}) )?({programs}) ({roles})(?: ([A-Z]))?", element)
    if m is None:
        sys.exit(f"Logo {element!r} does not match [year] program role [sequence]: run audit.py.")
    year, program, role, sequence = m.groups()
    return {
        "year_start": int(year) if year else None,
        "program": sport_slug(program),
        "role": role.lower(),
        "sequence": sequence,
    }


# ---------------------------------------------------------------- images


def renditions(data: bytes) -> dict:
    """Every size of one drawing: {file name: bytes}; the original as drawn, the rest WebP by longest side, never enlarged."""
    out = {}
    with Image.open(io.BytesIO(data)) as im:
        im = im.convert("RGBA")
        for name, side, opts in SIZES:
            if side is None:
                out[name] = data
                continue
            scale = min(1.0, side / max(im.size))
            size = (max(1, round(im.width * scale)), max(1, round(im.height * scale)))
            buf = io.BytesIO()
            (im if size == im.size else im.resize(size, Image.Resampling.LANCZOS)).save(buf, "WEBP", **opts)
            out[name] = buf.getvalue()
    return out


def content_type(name: str) -> str:
    """The media type of a key by its extension."""
    return {"png": "image/png", "webp": "image/webp", "json": "application/json"}[name.rsplit(".", 1)[-1]]


# ---------------------------------------------------------------- stores


class LocalStore:
    """A folder standing in for the bucket: a key is a path under it. For tests and dry runs; it ignores cache headers."""

    def __init__(self, root: Path):
        """Use `root` as the bucket."""
        self.root = Path(root)

    def keys(self, prefix: str) -> set:
        """Every key starting with `prefix`."""
        if not self.root.is_dir():
            return set()
        found = (p.relative_to(self.root).as_posix() for p in self.root.rglob("*") if p.is_file())
        return {k for k in found if k.startswith(prefix)}

    def get(self, key: str):
        """The object's bytes, or None if there is none."""
        p = self.root / key
        return p.read_bytes() if p.is_file() else None

    def put(self, key: str, data: bytes, cache: str) -> None:
        """Write the object."""
        p = self.root / key
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)

    def delete(self, key: str) -> None:
        """Remove the object, if present."""
        (self.root / key).unlink(missing_ok=True)


class R2Store:
    """The bucket through R2's S3 API (a boto3 S3 client)."""

    def __init__(self, client, bucket: str):
        """Use `client` on `bucket`."""
        self.client, self.bucket = client, bucket

    def keys(self, prefix: str) -> set:
        """Every key starting with `prefix`, through every page of the listing."""
        out, token = set(), None
        while True:
            kw = {"Bucket": self.bucket, "Prefix": prefix, **({"ContinuationToken": token} if token else {})}
            page = self.client.list_objects_v2(**kw)
            out.update(o["Key"] for o in page.get("Contents", []))
            token = page.get("NextContinuationToken")
            if not page.get("IsTruncated"):
                return out

    def get(self, key: str):
        """The object's bytes, or None if there is none."""
        try:
            return self.client.get_object(Bucket=self.bucket, Key=key)["Body"].read()
        except self.client.exceptions.NoSuchKey:
            return None

    def put(self, key: str, data: bytes, cache: str) -> None:
        """Write the object with its media type and cache header."""
        self.client.put_object(
            Bucket=self.bucket, Key=key, Body=data, ContentType=content_type(key), CacheControl=cache
        )

    def delete(self, key: str) -> None:
        """Remove the object."""
        self.client.delete_object(Bucket=self.bucket, Key=key)


R2_ENV = ("R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET")


def r2_store(env=os.environ) -> R2Store:
    """An R2Store from the R2_* environment variables; exits naming any that are missing."""
    missing = [k for k in R2_ENV if not env.get(k)]
    if missing:
        sys.exit(f"Set {', '.join(missing)} to publish to R2, or pass --store DIR for a local stand-in.")
    import boto3

    client = boto3.client(
        "s3",
        endpoint_url=f"https://{env['R2_ACCOUNT_ID']}.r2.cloudflarestorage.com",
        aws_access_key_id=env["R2_ACCESS_KEY_ID"],
        aws_secret_access_key=env["R2_SECRET_ACCESS_KEY"],
        region_name="auto",
    )
    return R2Store(client, env["R2_BUCKET"])


# ---------------------------------------------------------------- the export


def ref(row: dict) -> dict:
    """What the export says about one published file: its key prefix, artwork path and `hash` (the inventory's 16 hex of its sha256)."""
    return {"prefix": prefix_of(row["path"], row["sha256"]), "file": row["path"], "hash": row["sha256"]}


def build_export(helmets: list, logos: list, teams: dict, words: dict, cfg: dict) -> dict:
    """The export's teams, helmet designs and logos for these rows, without timestamps; sorted for stable output."""
    designs = {}
    for r in helmets:
        _, _, team, view, element, name = r["path"].split("/")
        toks, number, _ = split_tail(name.removesuffix(".png"), element, words["tokens"])
        shell = next((words["shells"][t] for t in toks if t in words["shells"]), None)
        d = designs.setdefault(
            (team, element),
            {"key": f"{team}/{element}", "team": team, "design": element, **parse_design(element, words)}
            | {"seasons": None, "shells": {}},
        )
        entry = d["shells"].setdefault(
            (shell or "", number or ""), {"shell": shell, "number": number, "left": None, "right": None}
        )
        entry[HELMET_VIEWS[view]] = ref(r)
    for d in designs.values():
        d["shells"] = [d["shells"][k] for k in sorted(d["shells"], key=lambda k: (k[0], len(k[1]), k[1]))]
    logo_rows = []
    for r in logos:
        _, _, team, view, element, _ = r["path"].split("/")
        treatment = LOGO_VIEWS[view]
        logo_rows.append(
            {"key": f"{team}/{element}/{treatment}", "team": team, "element": element}
            | parse_logo(element, cfg)
            | {"year_end": None, "treatment": treatment, **ref(r)}
        )
    named = sorted({r["path"].split("/")[2] for r in helmets + logos})
    return {
        "version": VERSION,
        "sizes": [name for name, _, _ in SIZES],
        "teams": [{"team": t, "slug": slug(t), "mshs": True, "level": "high_school"} for t in named],
        "helmet_designs": [designs[k] for k in sorted(designs)],
        "logos": sorted(logo_rows, key=lambda r: r["key"]),
    }


def build_venues(venues: dict) -> dict:
    """The stadium export, without timestamps: each registry venue with a `key`, by key; exits on one with no coordinates.

    `name` is the name to show, without a place in parentheses that only
    tells two venues apart (pg.write_venue_names stores the same). Dates are
    ISO strings, or None where a name's start or end isn't known.
    """
    out = []
    for name, v in venues.items():
        if v["key"] is None:
            continue
        if None in (v["city"], v["state"], v["latitude"], v["longitude"]):
            sys.exit(f"Venue {name!r} has a `key` in configs/venues.yaml, so it needs a city, state and coordinates.")
        former = [
            {"name": f["name"], **{k: f[k].isoformat() if f[k] else None for k in ("first", "last")}}
            for f in v["former_names"]
        ]
        fields = {k: v[k] for k in ("city", "state", "latitude", "longitude", "opened", "closed")}
        out.append({"key": v["key"], "name": re.sub(r" \([^)]*\)$", "", name), **fields, "former_names": former})
    return {"version": VERSION, "venues": sorted(out, key=lambda v: v["key"])}


def dropped_keys(export: dict, previous: dict | None) -> list:
    """The stadium keys the published export has and `export` doesn't, sorted."""
    return sorted({v["key"] for v in (previous or {}).get("venues", [])} - {v["key"] for v in export["venues"]})


def stamp(export: dict, previous: dict | None, now: str) -> dict:
    """`export` with `generated_at`, and each entry's `updated_at` carried from `previous` when the entry is unchanged."""
    old, sections = {}, [s for s in ("helmet_designs", "logos", "venues") if s in export]
    for section in sections:
        for e in (previous or {}).get(section, []):
            old[(section, e["key"])] = e
    for section in sections:
        for e in export[section]:
            prior = old.get((section, e["key"]))
            same = prior is not None and {k: v for k, v in prior.items() if k != "updated_at"} == e
            e["updated_at"] = prior["updated_at"] if same else now
    return {"version": export["version"], "generated_at": now} | {k: v for k, v in export.items() if k != "version"}


def prefixes_in(export: dict) -> set:
    """Every key prefix an export points to."""
    found = {lg["prefix"] for lg in export.get("logos", [])}
    for d in export.get("helmet_designs", []):
        for s in d["shells"]:
            found.update(s[v]["prefix"] for v in ("left", "right") if s.get(v))
    return found


# ---------------------------------------------------------------- the sweep


def sweep(stored: set, referenced: set, state: dict, today: dt.date) -> tuple:
    """(keys to delete, the new state) for the published images under archive/.

    `state` maps a prefix to the date it was first found unreferenced. A
    prefix no export points to joins it today; one 90 or more days on it
    is deleted, every size; one referenced again leaves it. The pictures
    under COMPOSED are never touched: pictures.py sweeps its own.
    """
    by_prefix = {}
    for k in stored:
        if k.startswith((EXPORT, "archive/state/", COMPOSED)):
            continue
        by_prefix.setdefault(k.rsplit("/", 1)[0] + "/", []).append(k)
    new_state, delete = {}, []
    for prefix, keys in sorted(by_prefix.items()):
        if prefix in referenced:
            continue
        since = dt.date.fromisoformat(state.get(prefix, today.isoformat()))
        if (today - since).days >= SWEEP_DAYS:
            delete.extend(sorted(keys))
        else:
            new_state[prefix] = since.isoformat()
    return delete, new_state


# ---------------------------------------------------------------- main


def read_files(rows: list, assets: Path) -> dict:
    """{path: bytes} for these rows; exits if any file is missing or differs from its inventory sha256."""
    out, bad = {}, []
    for r in rows:
        p = assets / r["path"]
        if not p.is_file():
            bad.append(f"{r['path']}: missing (an iCloud placeholder? download it first)")
            continue
        data = p.read_bytes()
        if hashlib.sha256(data).hexdigest()[: len(r["sha256"])] != r["sha256"]:
            bad.append(f"{r['path']}: differs from the inventory")
            continue
        out[r["path"]] = data
    if bad:
        print("\n".join(bad))
        sys.exit(f"{len(bad)} files can't be published: regenerate the inventory, audit it and commit it first.")
    return out


def load_json(store, key: str):
    """The JSON object at `key`, or None."""
    data = store.get(key)
    return json.loads(data) if data is not None else None


def publish(root: Path, store, inventory: Path, apply: bool, now: dt.datetime) -> dict:
    """Plan, print and (with `apply`) carry out one publish; returns the counts it printed."""
    teams = load_teams(root)
    helmets, logos = select(read_inventory(inventory), teams)
    rows = helmets + logos
    clash = collisions(r["path"] for r in rows)
    if clash:
        sys.exit("Paths with the same key: " + "; ".join(" / ".join(g) for g in clash))
    stored = store.keys(ARCHIVE)
    todo = [r for r in rows if any(prefix_of(r["path"], r["sha256"]) + n not in stored for n, _, _ in SIZES)]
    files = read_files(todo, assets_root(root))

    stamp_now = now.isoformat(timespec="seconds")
    export_key = f"{EXPORT}football.json"
    export = stamp(
        build_export(helmets, logos, teams, football_words(root), load_config(root)),
        load_json(store, export_key),
        stamp_now,
    )
    venues_key = f"{EXPORT}venues.json"
    published = load_json(store, venues_key)
    venues = stamp(build_venues(load_venues(root)), published, stamp_now)
    if dropped := dropped_keys(venues, published):
        sys.exit(f"Published stadium keys are permanent; put back in configs/venues.yaml: {', '.join(dropped)}.")
    others = [load_json(store, k) for k in sorted(store.keys(EXPORT)) if k != export_key and k.endswith(".json")]
    referenced = prefixes_in(export).union(*(prefixes_in(o) for o in others if o))
    delete, state = sweep(stored, referenced, load_json(store, STATE) or {}, now.date())

    counts = {
        "files": len(rows),
        "upload": len(todo),
        "designs": len(export["helmet_designs"]),
        "logos": len(export["logos"]),
        "venues": len(venues["venues"]),
        "delete": len(delete),
        "unreferenced": len(state),
    }
    print(
        f"{counts['files']} files ({len(helmets)} helmet views, {len(logos)} logos); "
        f"{counts['upload']} to upload, {counts['files'] - counts['upload']} already there."
    )
    print(f"Export {export_key}: {counts['designs']} helmet designs, {counts['logos']} logos.")
    print(f"Export {venues_key}: {counts['venues']} stadiums.")
    print(
        f"Sweep: {counts['delete']} keys to delete; {counts['unreferenced']} images unreferenced, waiting out {SWEEP_DAYS} days."
    )
    if not apply:
        print("DRY RUN: nothing written. Re-run with --apply.")
        return counts
    for i, r in enumerate(todo, 1):
        prefix = prefix_of(r["path"], r["sha256"])
        for name, data in renditions(files[r["path"]]).items():
            if prefix + name not in stored:
                store.put(prefix + name, data, IMMUTABLE)
        if i % PROGRESS == 0 or i == len(todo):
            print(f"Uploaded {i} of {len(todo)} files.", flush=True)
    store.put(export_key, json.dumps(export, indent=1, ensure_ascii=False).encode(), SHORT)
    store.put(venues_key, json.dumps(venues, indent=1, ensure_ascii=False).encode(), SHORT)
    for k in delete:
        store.delete(k)
    store.put(STATE, json.dumps(state, indent=1, sort_keys=True).encode(), SHORT)
    print("Published.")
    return counts


def main():
    """Publish to the --store folder, or to R2 from the environment; a dry run until --apply."""
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--store", type=Path, help="a local folder standing in for the bucket")
    ap.add_argument("--inventory", type=Path, help=f"the inventory to publish from (default: assets/{INVENTORY})")
    ap.add_argument("--apply", action="store_true", help="write; without it, only print the plan")
    add_root_arg(ap)
    args = ap.parse_args()
    root = root_from(args)
    store = LocalStore(args.store) if args.store else r2_store()
    inventory = args.inventory or assets_root(root) / INVENTORY
    publish(root, store, inventory, args.apply, dt.datetime.now(dt.UTC))


if __name__ == "__main__":
    main()
