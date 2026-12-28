#!/usr/bin/env python3
"""
Make many full-size graphics at once: the uniforms in a list you write, or every uniform worn in our records.

    uv run scripts/pipeline/graphics.py graphics.yaml                     # a list of your own
    uv run scripts/pipeline/graphics.py --worn --team "Mississippi State" --sport football --season 2014
    uv run scripts/pipeline/graphics.py --worn --element "2012 Maroon" --view all
    uv run scripts/pipeline/graphics.py --worn --dry-run                  # only list them

Each is a PNG at the layout's full size with a clear background, exactly
what compose.py makes one at a time. It needs the artwork (assets/), and no
database.

A LIST. Any uniform, worn or not, one entry each. An element is its folder's
name; an entry that says nothing about team, sport or view takes the ones at
the top:

    team: Mississippi State
    sport: football
    combinations:
      - {helmet: 2025 Black, jersey: 2012 White, pants: 2025 Black, number: 0}
      - name: Mayo Bowl idea
        helmet: 2025 Black
        jersey: 2025 Black
        pants: 2012 White
        number: 25
        with: Mayo Bowl
        view: [full, condensed]

Every entry can have `name` (the file's name), `number`, `player` (when two
share a number). A mix of years often has no number drawn on every piece, so
a number can be given by piece: `number: {helmet: 1, jersey: 15}`. It can
have `with` (a patch or variation, or a list of them, or a list by slot),
`season` (for the helmet shell a team's rule gives that year), `view`,
`files` (a file to use for one view: `{jersey front: path under assets/}`)
and `second`: a goalkeeper's or libero's kit, with its own elements, number,
player, `with` and `files`.

WORN. data/worn.yaml, which scripts/database/worn.py writes from the game
data, holds every look worn: the pieces, number and patches, the seasons and
how many games. --team, --sport, --season and --element narrow it; they
repeat, and work on a list too. A basketball season is the year it began:
2016 is 2016-17.

VIEWS. One graphic each, in the first layout that shows the whole uniform
(`full`, for most). --view names another, for any sport: `condensed` finds
baseball-condensed, and its -tq for a three-quarter sleeve. It repeats;
`all` is every layout that fits. It replaces the views a list asks for.

FILES. {out}/{Sport}/{Team}/{seasons} - {name} {view}.png. One already there is
left alone, so a stopped run carries on, unless --overwrite.
"""

import argparse
import difflib
import re
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from common import DPI, add_root_arg, assets_root, load_yaml, root_from, sport_dir, sport_slug
from compose import Composer, Kit, draw

WORN = Path("data/worn.yaml")
JOBS = 4
PROGRESS = 50  # a progress line every this many graphics, and after the last
SHOWN = 30  # how many notes to print
ORDER = ("helmet", "hat", "jersey", "pants", "shorts", "socks")  # how a look's pieces are named, head to toe
CUT = r"(-tq|-ls|-(ss|ls)-(ss|ls))?"  # the sleeve cuts a layout's name can end in
KIT_KEYS = {"number", "player", "with", "files"}
ENTRY_KEYS = KIT_KEYS | {"team", "sport", "name", "season", "view", "second", "seasons", "games", "first", "last"}


@dataclass
class Look:
    """One entry of a list: a uniform, or two, to draw."""

    team: str
    sport: str
    kits: dict  # 1 -> Kit, and 2 -> the second
    name: str
    season: int | None = None
    seasons: list = field(default_factory=list)
    views: list = field(default_factory=list)


class Problem(Exception):
    """An entry that can't be drawn as written."""


def as_list(value) -> list:
    """A list as it is, one value as a list of it, nothing as an empty one."""
    return value if isinstance(value, list) else [] if value in (None, "") else [value]


def read_kit(entry: dict, slots, tokens, known: set) -> Kit:
    """The elements, number, player, patches and files of an entry, or of its `second`; `known` are the other keys it may have."""
    if extra := sorted(set(entry) - set(slots) - known):
        raise Problem(f"unknown: {', '.join(extra)} (its pieces are {', '.join(slots)})")
    elements = {s: entry[s] for s in slots if entry.get(s)}
    if not elements:
        raise Problem(f"name at least one of {', '.join(slots)}")
    given = entry.get("with")
    by_slot = {s: set(as_list(t)) for s, t in given.items()} if isinstance(given, dict) else {}
    want = set() if by_slot else set(as_list(given))
    if unknown := sorted(set().union(want, *by_slot.values()) - set(tokens)):
        raise Problem(f"no patch or variation is called {', '.join(unknown)}")
    number = entry.get("number") or None
    by_piece = number if isinstance(number, dict) else {}
    if extra := sorted(set(by_piece) - set(elements)):
        raise Problem(f"a number for {', '.join(extra)}, which it doesn't have")
    files = {tuple(k.rsplit(" ", 1)): f for k, f in (entry.get("files") or {}).items()}
    return Kit(elements, None if by_piece else number, entry.get("player") or None, want, by_slot, files, by_piece)


def describe(kits: dict) -> str:
    """A name for a look, from what is in it: `2025 Black helmet, 2012 White jersey 25 Mayo Bowl`."""
    out = []
    for k in kits.values():
        names = list(dict.fromkeys(k.elements.values()))
        text = names[0] if len(names) == 1 else ", ".join(f"{e} {s}" for s, e in k.elements.items())
        patches = sorted(set(k.tokens).union(*k.slot_tokens.values()))
        number = k.number or k.slot_numbers.get("jersey")
        out.append(" ".join([text, *filter(None, (number, k.player)), *patches]))
    return " with ".join(out)


class Maker:
    """Reads a list and works out its graphics, with each sport's composer made once."""

    def __init__(self, root: Path):
        """Nothing is loaded until it is needed."""
        self.root, self.assets, self.composers = root, assets_root(root), {}

    def composer(self, sport: str) -> Composer:
        """The sport's composer, from its name or its slug; a Problem if there is none."""
        slug = sport_slug(sport)
        if slug not in self.composers:
            if sport_dir(self.assets, slug) is None or not (self.root / "configs" / f"modifiers_{slug}.yaml").is_file():
                raise Problem(f"no artwork for a sport called {sport}")
            self.composers[slug] = Composer(self.root, slug)
        return self.composers[slug]

    def look(self, entry: dict) -> Look:
        """One entry, read; a Problem if it doesn't make sense."""
        for key in ("team", "sport"):
            if not entry.get(key):
                raise Problem(f"no {key}")
        c, team = self.composer(entry["sport"]), entry["team"]
        slots = sorted({p["slot"] for t in c.templates.values() for p in t["placements"]}, key=ORDER.index)
        kits = {1: read_kit(entry, slots, c.vocab[0], ENTRY_KEYS)}
        if entry.get("second"):
            kits[2] = read_kit(entry["second"], slots, c.vocab[0], KIT_KEYS)
        season = int(entry["season"]) if entry.get("season") else None
        seasons = [int(s) for s in as_list(entry.get("seasons"))]
        name = entry.get("name") or describe(kits)
        return Look(team, c.sport, kits, name, season, seasons, as_list(entry.get("view")))

    def check(self, look: Look) -> None:
        """A Problem if a look's artwork isn't all here."""
        for k in look.kits.values():
            for slot, element in k.elements.items():
                self.check_element(self.composer(look.sport), look.team, slot, element)

    def check_element(self, c: Composer, team: str, slot: str, element: str) -> None:
        """A Problem if an element has no folder, suggesting the nearest, or has drawings still in iCloud, which would be passed over."""
        base = sport_dir(self.assets, c.sport) / team
        if not base.is_dir():
            raise Problem(f"no {c.sport} artwork for {team}")
        folders = [d for d in sorted(base.glob(f"{c.slots[slot]} *")) if d.is_dir()]
        drawn = {e.name for d in folders for e in d.iterdir() if e.is_dir()}
        if element not in drawn:
            near = difflib.get_close_matches(element, sorted(drawn), 3, 0.6)
            raise Problem(f"no {slot} called {element}" + (f"; did you mean {' or '.join(near)}?" if near else ""))
        if waiting := [p for d in folders for p in (d / element).glob(".*.icloud")]:
            raise Problem(f"{len(waiting)} drawings of the {element} {slot} are still in iCloud: download them first")

    def views(self, look: Look, asked: list) -> list:
        """The layouts to draw a look in: those `asked` for that suit it, else the first that shows all of it."""
        c = self.composer(look.sport)
        whole = c.views(look.team, look.kits)
        if not asked:
            one = [v for v in whole if not any(p.get("uniform") == 2 for p in c.template(v)["placements"])]
            return one[:1]
        out = []
        for name in asked:
            out += whole if name == "all" else [v for v in layouts(name, c.templates) if self.suits(c, look, v)]
        return list(dict.fromkeys(out))

    def suits(self, c: Composer, look: Look, view: str) -> bool:
        """Whether a look has every piece a layout needs, in its sleeve cut."""
        need = {
            (p.get("uniform", 1), p["slot"])
            for p in c.template(view)["placements"]
            if p.get("requirement", "required") == "required"
        }
        have = {(u, s) for u, k in look.kits.items() for s in k.elements}
        return need <= have and c.fits(look.team, view, look.kits)


def layouts(name: str, templates) -> list:
    """The layouts a name means: its own, in every sleeve cut, or each sport's (`condensed` is baseball-condensed too)."""
    own = [v for v in templates if re.fullmatch(re.escape(name) + CUT, v)]
    return own or [v for v in templates if re.fullmatch(r"[a-z]+-" + re.escape(name) + CUT, v)]


def read_list(path: Path) -> list:
    """The entries of a list, each with the list's own team, sport and view where it names none. Everything is text: `03` stays `03`."""
    try:
        data = yaml.load(path.read_text(encoding="utf-8"), Loader=getattr(yaml, "CBaseLoader", yaml.BaseLoader))
    except yaml.YAMLError as e:
        sys.exit(f"{path} isn't a list this can read: {e}")
    top = data if isinstance(data, dict) else {"combinations": data}
    entries, shared = top.get("combinations"), {k: v for k, v in top.items() if k != "combinations"}
    if not isinstance(entries, list) or not all(isinstance(e, dict) for e in entries):
        sys.exit(f"{path} needs a list of `combinations`, each with its pieces.")
    return [shared | e for e in entries]


def notes(plan) -> list:
    """What was asked for but no drawing shows: the jersey's number, or a patch."""
    placed = [p for p in plan.placements if p["status"] == "placed"]
    out = []
    for u in sorted({p["uniform"] for p in placed}):
        mine = [p for p in placed if p["uniform"] == u]
        jersey = [p for p in mine if p["slot"] == "jersey" and p["viewpoint"] in ("front", "back")]
        number = jersey[0]["number_requested"] if jersey else None
        if number and not any(p["number_found"] for p in jersey):
            out.append(f"no #{number} is drawn, so it has no number")
        wanted = {t for p in mine for t in p["tokens_requested"]} - {t for p in mine for t in p["tokens_found"]}
        if wanted:
            out.append(f"no drawing here has {', '.join(sorted(wanted))}")
    return out


def span(look: Look) -> str:
    """The seasons a look was worn, first to last, to start its file's name: `2012-2014 - `, in basketball `2012-13 to 2014-15 - `."""
    ends = [str(y) for y in dict.fromkeys((min(look.seasons), max(look.seasons)))] if look.seasons else []
    if "basketball" in look.sport:
        return " to ".join(f"{y}-{(int(y) + 1) % 100:02}" for y in ends) + (" - " if ends else "")
    return "-".join(ends) + (" - " if ends else "")


def plan_all(maker: Maker, entries: list, args) -> tuple:
    """({file: Plan}, the entries that can't be drawn, notes): every graphic these entries make, once each.

    Looks with the same name are numbered in the list's order, the ones the
    options leave out too, so a file always means the same look.
    """
    out, bad, noted, names, drawn = {}, [], [], Counter(), set()
    for i, entry in enumerate(entries, 1):
        wanted = chosen(entry, args)
        label = f"{i}. {entry.get('name') or entry.get('team', '')}"
        try:
            look = maker.look(entry)
            names[same := (look.sport, look.team, span(look), look.name)] += 1
            if not wanted:
                continue
            maker.check(look)
            views = maker.views(look, args.view or look.views)
            if not views and not args.view:
                asked = ", ".join(look.views)
                raise Problem(
                    f"it doesn't suit {asked}" if asked else "no layout shows exactly these pieces: name a view"
                )
        except Problem as e:
            if wanted:
                bad.append(f"{label}: {e}")
            continue
        title = f"{span(look)}{look.name}{f' ({names[same]})' if names[same] > 1 else ''}"
        title = re.sub(r'[/\\:*?"<>|]', "", title)
        folder = Path(sport_dir(maker.assets, look.sport).name) / look.team
        for view in views:
            plan = maker.composer(look.sport).plan(look.team, view, look.kits, look.season)
            if plan.missing:
                bad.append(f"{label}, {view}: " + "; ".join(f"{what}: {why}" for what, why in plan.missing))
                continue
            picture = (view, *(p["file"] for p in plan.placements))
            if picture not in drawn:
                drawn.add(picture)
                out[folder / f"{title} {view}.png"] = plan
                noted += [f"{title}: {n}" for n in notes(plan)]
    return out, bad, noted


def chosen(entry: dict, args) -> bool:
    """Whether an entry passes --team, --sport, --season and --element."""
    seasons = {int(s) for s in as_list(entry.get("seasons")) or as_list(entry.get("season"))}
    pieces = {v for v in (*entry.values(), *(entry.get("second") or {}).values()) if isinstance(v, str)}
    return (
        (not args.team or entry.get("team") in args.team)
        and (not args.sport or sport_slug(entry.get("sport") or "") in {sport_slug(s) for s in args.sport})
        and (not args.season or bool(seasons & set(args.season)))
        and (not args.element or bool(pieces & set(args.element)))
    )


def save(todo: dict, out: Path, jobs: int) -> None:
    """Draw these {file: Plan} into `out`, `jobs` at a time. Each is written under another name first, so a stopped run leaves no half file."""

    def one(item):
        """Draw and save one."""
        name, plan = item
        path = out / name
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_suffix(".part")
        draw(plan).save(part, "PNG", dpi=(DPI, DPI))
        part.replace(path)

    with ThreadPoolExecutor(jobs) as pool:
        futures = [pool.submit(one, item) for item in todo.items()]
        try:
            for i, f in enumerate(futures, 1):
                f.result()
                if i % PROGRESS == 0 or i == len(futures):
                    print(f"Drew {i:,} of {len(futures):,}.", flush=True)
        except BaseException:
            pool.shutdown(cancel_futures=True)
            raise


def main(argv=None) -> int:
    """Make the graphics; returns 1 if any entry couldn't be drawn."""
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("list", nargs="?", type=Path, help="a list of your own (YAML), from the current directory")
    ap.add_argument("--worn", action="store_true", help=f"every uniform worn in our records ({WORN})")
    ap.add_argument("--team", action="append", help="only this team; repeats, as the next three do")
    ap.add_argument("--sport", action="append", help="only this sport")
    ap.add_argument("--season", action="append", type=int, help="only uniforms worn in this season")
    ap.add_argument("--element", action="append", help='only uniforms with this piece ("2012 Maroon")')
    ap.add_argument(
        "--view", action="append", help="the layout, for every entry; repeats; `all` for every one that fits"
    )
    ap.add_argument("--out", type=Path, default=Path("out/graphics"), help="where to save (default: out/graphics)")
    ap.add_argument("--jobs", type=int, default=JOBS, help=f"graphics drawn at once (default: {JOBS})")
    ap.add_argument("--overwrite", action="store_true", help="draw again the ones already there")
    ap.add_argument("--dry-run", action="store_true", help="only list what would be drawn")
    add_root_arg(ap)
    args = ap.parse_args(argv)
    if args.worn == bool(args.list):
        ap.error("give a list, or --worn")
    root = root_from(args)
    path = root / WORN if args.worn else args.list
    if not path.is_file():
        sys.exit(f"No list at {path}")
    every = [t["view_kind"] for t in load_yaml(root / "configs" / "view_templates.yaml")["templates"]]
    if unknown := [v for v in args.view or [] if v != "all" and not layouts(v, every)]:
        sys.exit(f"No layout is called {', '.join(unknown)}. They are in configs/view_templates.yaml.")
    plans, bad, noted = plan_all(Maker(root), read_list(path), args)
    todo = {f: p for f, p in plans.items() if args.overwrite or not (args.out / f).is_file()}
    if args.dry_run:
        print("\n".join(str(f) for f in plans))
    for title, lines in (("Can't be drawn", bad), ("Drawn, but", noted)):
        if lines:
            more = f"\n  and {len(lines) - SHOWN} more" if len(lines) > SHOWN else ""
            print(f"{title} ({len(lines)}):\n  " + "\n  ".join(lines[:SHOWN]) + more)
    print(f"{len(plans):,} graphics; {len(todo):,} to draw, {len(plans) - len(todo):,} already in {args.out}.")
    if not args.dry_run:
        save(todo, args.out, args.jobs)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
