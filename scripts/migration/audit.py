#!/usr/bin/env python3
"""
Audit the committed artwork inventory, assets/inventory.tsv, against the configs.

The inventory (scripts/migration/inventory.py) records every artwork file's
path, size, DPI and content box. This reads ONLY that file, never the
artwork, so it runs anywhere a checkout does: CI runs it on every pull
request, which checks a config change against every real file.

    uv run scripts/migration/audit.py                        # audit assets/inventory.tsv
    uv run scripts/migration/audit.py --inventory FILE       # another inventory (relative to the project root)
    uv run scripts/migration/audit.py --all                  # every finding, not the first 20 of each check
    uv run scripts/migration/audit.py --warnings-as-errors   # exit 1 on warnings too

Everything is recomputed from the CURRENT configs; the inventory's own era
column is only compared, to say when it is stale. temp/, the staging area,
is ignored. Paths are relative to assets/. Logos and graphics are not
uniform elements: they have no profile, so the era, anchor, provenance and
numbering checks never see them.

ERRORS (exit 1):
  era        a PNG's content matches no era of its profile (closest within
             `tolerance`; post-scale, except native football helmet marks
             under Marks/Football/*/Helmets Left|Right), or is blank; or a
             PNG whose path has no profile
  canvas     a standardized PNG not on its canvas: the matched era's own
             `canvas:` if it has one, else the slot canvas
  dpi        a PNG not tagged 300x300
  kinds      iCloud placeholders, AppleDouble files and unreadable PNGs
             anywhere; hidden or other files in an artwork tree
  provenance a generated helmet (Football/*/Helmets Left|Right) without its
             Marks/Football source, or a Marks helmet of a team with a
             Football/ tree without its generated copy; a derived venue view
             (… Cropped) without its source (… Full) or the reverse; a
             generated folder without a .generated marker, or a marker
             anywhere else
  naming     unexpected depth; a viewpoint folder not named "{Slot}
             {Viewpoint}"; an element folder not starting with a 4-digit
             year (Marks/Baseball hats excepted); an element folder naming a
             form (a shell, cut or style: `Speedflex`, `Vest`), which belongs
             in the file name; a file whose name does not start with its
             element folder's; outside jerseys (where a player's surname may
             end the name), a word after the element that is not a token of
             the sport's vocabulary, a number or a sequence letter
             (`Speedlfex`); two sequence letters side by side (`C D`)
  numbering  within one (team, viewpoint, element, form, sequence letter),
             some files numbered and some not
  logos      a logo (Marks/Logos/{Team}/Logos {View}/{element}/{element}.png)
             off the `logos` canvas, blank, at the wrong depth, in a view
             folder not named "Logos {View}", or with an element name not
             [{year}] {program} {role} [{sequence}] from the config's lists
  graphics   a graphic (Graphics/{Set}/{name}.png) in a set the config's
             `graphics` does not list, off its canvas, blank, or with a name
             not matching the set's `names`
  teams      a team folder ({Sport}/{Team}, Marks/{Sport}/{Team},
             Venues/{Sport}/{Team}) not named in configs/teams.yaml; one
             that is another team's alias says so, for rename_team.py

WARNINGS (exit 0 unless --warnings-as-errors):
  icons      a football element with no icon for its slot, or an icon with
             no element (an element drawn only as generated helmet views
             still counts)
  views      a helmet drawn only as generated Left/Right views, with no
             authored front or back
  numbers    a number one numbered viewpoint of an element has and another
             numbered viewpoint lacks
  anchor     content not where `pad` puts it on a padded canvas
             (top-centre plus the era's dx/dy, ±1px across)
  near-miss  content within tolerance of its era but not exact
  mode       a PNG that is not RGBA
  non-png    a PSD in an artwork tree, or a file outside every artwork tree
  stale      the inventory's era column disagrees with the configs: the
             inventory needs regenerating (on the Mac, which holds the art)

anchor and near-miss are summarised by profile and era, with an example
each; --all lists every file. Read-only: writes nothing.
"""

import argparse
import re
import sys
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline"))
from common import (  # noqa: E402
    MARKER,
    add_root_arg,
    assets_root,
    era_size,
    load_config,
    load_teams,
    match_era,
    resolve,
    root_from,
    slot_dirs,
    sport_slug,
    tolerance,
)
from compose import load_vocab, split_tail  # noqa: E402
from derive_crops import jobs_for  # noqa: E402
from inventory import COLUMNS, HEADER, INVENTORY  # noqa: E402
from standardize import lookup, parse_dest, placement  # noqa: E402

SHOW = 20
DPI_TAG = "300x300"
ANCHOR = "top-center"
YEAR = re.compile(r"\d{4}(\s|$)")
SEQUENCE = re.compile(r"[A-Z]")
TREES = ("Marks", "Venues")

# (key, level, title) in report order.
CHECKS = (
    ("era", "ERROR", "Content matches no era of its profile, or the path has no profile"),
    ("canvas", "ERROR", "Not on its canvas"),
    ("dpi", "ERROR", "DPI not 300x300"),
    ("kinds", "ERROR", "Files that should not be in the inventory"),
    ("provenance", "ERROR", "Provenance: generated trees, their sources and markers"),
    ("naming", "ERROR", "Naming and depth"),
    ("numbering", "ERROR", "Numbered and unnumbered files mixed in one discriminator set"),
    ("teams", "ERROR", "Team folders not in configs/teams.yaml"),
    ("logos", "ERROR", "Logos: canvas, depth and names"),
    ("graphics", "ERROR", "Graphics: set, canvas and names"),
    ("icons", "WARNING", "Icons and elements that don't match"),
    ("views", "WARNING", "Helmets with generated side views only, no front or back"),
    ("numbers", "WARNING", "A number in one numbered viewpoint, missing from another"),
    ("anchor", "WARNING", "Content not at its anchor on a padded canvas"),
    ("near-miss", "WARNING", "Content within tolerance of its era, not exact"),
    ("mode", "WARNING", "Not RGBA"),
    ("non-png", "WARNING", "PSDs in artwork trees, and files outside them"),
    ("stale", "WARNING", "Inventory era column stale against the configs: regenerate it on the Mac"),
)
LEVEL = {key: level for key, level, _ in CHECKS}
# Checks printed as counts per group (profile and era) unless --all.
SUMMARISED = ("anchor", "near-miss")


@dataclass(frozen=True)
class Finding:
    """One problem: its check, the path relative to assets/, a detail, and (for summarised checks) its group."""

    check: str
    path: str
    detail: str = ""
    group: str = ""


@dataclass(frozen=True)
class Place:
    """Where a path sits: its tree ("sport", "Marks" or "Venues"), the index of its viewpoint folder, and what that resolves to."""

    tree: str
    vi: int
    sport: str | None = None
    team: str | None = None
    slot: str | None = None
    viewpoint: str | None = None


# ---------------------------------------------------------------- reading


def unclean(cell: str) -> str:
    """A TSV cell back to its value: the inverse of inventory.clean's escapes."""
    out, i = [], 0
    while i < len(cell):
        c = cell[i]
        if c == "\\" and i + 1 < len(cell):
            out.append({"t": "\t", "n": "\n", "r": "\r"}.get(cell[i + 1], cell[i + 1]))
            i += 2
        else:
            out.append(c)
            i += 1
    return "".join(out)


def read_inventory(path: Path) -> list:
    """The inventory's rows as dicts keyed by column; exits if the file is missing or its header is not inventory.py's."""
    if not path.is_file():
        sys.exit(f"No inventory at {path}: run scripts/migration/inventory.py on the Mac and commit it.")
    lines = path.read_text(encoding="utf-8").split("\n")
    if lines[0] != HEADER:
        sys.exit(f"{path} has another header than inventory.py writes: regenerate it with inventory.py.")
    rows = []
    for n, ln in enumerate(lines[1:], start=2):
        cells = ln.split("\t")
        if not ln:
            continue
        if len(cells) != len(COLUMNS):
            sys.exit(f"{path}, line {n}: {len(cells)} cells, not {len(COLUMNS)}: regenerate it with inventory.py.")
        rows.append(dict(zip(COLUMNS, (unclean(c) for c in cells), strict=True)))
    return rows


# ---------------------------------------------------------------- places


def place_of(rel: Path, assets: Path, cfg: dict):
    """The Place of a path; None under temp/, which is ignored; the string "outside" outside every artwork tree."""
    top = rel.parts[0]
    if top == "temp":
        return None
    if rel.parts[:2] == ("Marks", "Logos"):
        return Place("logos", 3)
    if top == "Graphics":
        return Place("graphics", 1)
    if top in TREES:
        tree, vi = top, 3
    elif len(rel.parts) > 1 and sport_slug(top) in cfg.get("assignments", {}):
        tree, vi = "sport", 2
    else:
        return "outside"
    parsed = parse_dest(assets / rel.parent, assets, cfg) if len(rel.parts) > vi + 1 else None
    if parsed is None:
        return Place(tree, vi)
    return Place(tree, vi, *parsed)


def is_native(p: Place) -> bool:
    """True for football helmet marks (Marks/Football/*/Helmets Left|Right): native source, matched pre-scale."""
    return p.tree == "Marks" and p.sport == "football" and p.slot == "helmet" and p.viewpoint in ("left", "right")


def is_helmet_copy(p: Place) -> bool:
    """True for a football helmet view generated from Marks (Football/*/Helmets Left|Right)."""
    return p.tree == "sport" and p.sport == "football" and p.slot == "helmet" and p.viewpoint in ("left", "right")


def derived_views(cfg: dict) -> dict:
    """{(sport, slot, derived viewpoint): source viewpoint} for every canvas with a `derived_from` block."""
    return {(j[1], j[2], j[4]): j[3] for j in jobs_for(cfg, None) if j[0] == "OK"}


def view_folder(cfg: dict, slot: str, viewpoint: str) -> str:
    """The canonical viewpoint folder name: "Jerseys Front", "Fields Cropped"."""
    return f"{slot_dirs(cfg)[slot]} {viewpoint.title()}"


def swap_view(rel: Path, p: Place, name: str) -> str:
    """`rel` with its viewpoint folder replaced by `name`, as a POSIX path."""
    parts = list(rel.parts)
    parts[p.vi] = name
    return "/".join(parts)


# ---------------------------------------------------------------- per-file checks


def size_of(row: dict):
    """(content_w, content_h) of a PNG row as ints, or None when the file is blank."""
    if row["content_w"] in ("", "blank"):
        return None
    return int(row["content_w"]), int(row["content_h"])


def check_png_basics(row: dict, path: str, out: list) -> None:
    """DPI and mode findings, which every PNG in an artwork tree gets."""
    if row["dpi"] != DPI_TAG:
        out.append(Finding("dpi", path, f"dpi {row['dpi']}"))
    if row["mode"] != "RGBA":
        out.append(Finding("mode", path, f"mode {row['mode']}"))


def check_png(row: dict, rel: Path, p: Place, cfg: dict, tol: int, out: list) -> None:
    """Era, canvas, DPI, mode, anchor, near-miss and stale-era findings for one PNG row."""
    path = row["path"]
    check_png_basics(row, path, out)
    profile = canvas = None
    names = (None, None)
    if p.slot:
        canvas, profile, names = lookup(cfg, p.sport, p.slot, p.viewpoint)
    native = is_native(p)
    size = size_of(row)
    e = match_era(profile, size, tol, post_scale=not native) if profile and size else None
    expected_era = e["era"] if e else ("none" if profile else "")
    if row["era"] != expected_era:
        out.append(Finding("stale", path, f"inventory says {row['era'] or '(blank)'!r}, configs give {expected_era!r}"))
    if not profile:
        out.append(Finding("era", path, f"no profile for this path ({names[1] or 'unrecognised viewpoint folder'})"))
        return
    if size is None:
        out.append(Finding("era", path, "fully transparent"))
        return
    if e is None:
        how = "native" if native else "post-scale"
        out.append(Finding("era", path, f"content {size[0]}x{size[1]} matches no era of {names[1]} ({how})"))
        return
    ew, eh = era_size(e, post_scale=not native)
    if (ew, eh) != size:
        d = f"{size[0] - ew:+d}x{size[1] - eh:+d}"
        out.append(
            Finding(
                "near-miss",
                path,
                f"content {size[0]}x{size[1]}, era {e['era']} {ew}x{eh}",
                f"{names[1]} era {e['era']} {d}",
            )
        )
    if native:
        return
    target = cfg["canvases"].get(e.get("canvas") or "") or canvas
    if not target or not target.get("width"):
        out.append(Finding("canvas", path, f"{names[1]} has no canvas assigned"))
        return
    w, h = int(row["width"]), int(row["height"])
    if (w, h) != (target["width"], target["height"]):
        out.append(Finding("canvas", path, f"{w}x{h}, expected {target['width']}x{target['height']} (era {e['era']})"))
        return
    if target.get("fills") != "pad":
        return
    x, y = int(row["content_x"]), int(row["content_y"])
    ex, ey = placement(e.get("anchor", ANCHOR), e, w, h, *size)
    if abs(x - ex) > 1 or y != ey:
        out.append(
            Finding(
                "anchor",
                path,
                f"content at ({x},{y}), expected ({ex},{ey})",
                f"{names[1]} era {e['era']} {x - ex:+d},{y - ey:+d}",
            )
        )


def form_in(element: str, forms: set):
    """The first form token (longest first) that `element` names as a whole word, or None."""
    for t in sorted(forms, key=lambda t: (-len(t), t)):
        if re.search(rf"(?:^|\s){re.escape(t)}(?:\s|$)", element):
            return t
    return None


def unknown_words(stem: str, element: str, tokens: list) -> list:
    """Words of a file name after its element that are not a vocabulary token, a number or a sequence letter."""
    return [w for w in split_tail(stem, element, tokens)[2] if not SEQUENCE.fullmatch(w)]


def adjacent_letters(stem: str, element: str, tokens: list) -> list:
    """Pairs of sequence letters side by side in a file name after its element (`C D`), with its tokens set aside first.

    A name takes one letter in a place: one after its form or number, and
    one after a patch for a variant of it (`34 A NCAA B` is fine). Two in a
    row is a typo. Tokens are blanked out first, so a patch with a capital
    in it (`Beef O Bradys Bowl`) is never read as letters.
    """
    tail = " " + stem[len(element) :] + " "
    for t in tokens:
        tail = re.sub(rf"(?<=\s){re.escape(t)}(?=\s)", "·", tail)
    words = tail.split()
    return [
        f"{a} {b}" for a, b in zip(words, words[1:], strict=False) if SEQUENCE.fullmatch(a) and SEQUENCE.fullmatch(b)
    ]


def check_naming(rel: Path, p: Place, cfg: dict, out: list, vocab: tuple = ((), frozenset(), frozenset())) -> None:
    """Depth, viewpoint folder, element folder year, form-in-folder, file-name and unknown-word findings for one PNG.

    `vocab` is the sport's (tokens, forms, defaults) from compose.load_vocab:
    a form names a file, never an element folder; and outside jerseys, whose
    files may end in a player's surname, every word of a file name after its
    element is a token, a number or a sequence letter.
    """
    tokens, forms = vocab[0], vocab[1]
    path = rel.as_posix()
    rest = rel.parts[p.vi + 1 :]
    if p.slot and rel.parts[p.vi] != view_folder(cfg, p.slot, p.viewpoint):
        out.append(Finding("naming", path, f"viewpoint folder is not named {view_folder(cfg, p.slot, p.viewpoint)!r}"))
    if len(rest) == 2:
        element = rest[0]
        stem = Path(rest[1]).stem
        if stem != element and not stem.startswith(element + " "):
            out.append(Finding("naming", path, f"file name does not start with its element folder {element!r}"))
        elif pairs := adjacent_letters(stem, element, tokens):
            out.append(
                Finding(
                    "naming", path, f"{pairs[0]!r}: two sequence letters in a row, where a name takes one (a typo?)"
                )
            )
        elif p.slot and p.slot != "jersey" and (words := unknown_words(stem, element, tokens)):
            out.append(
                Finding(
                    "naming",
                    path,
                    f"{' '.join(words)!r} is not a token, number or sequence letter: a misspelling, or a token to add",
                )
            )
    elif len(rest) == 1 and p.tree == "Venues":
        element = Path(rest[0]).stem
    else:
        out.append(Finding("naming", path, "unexpected depth"))
        return
    if len(rest) == 2 and (form := form_in(element, forms)):
        out.append(
            Finding("naming", path, f"element folder {element!r} names the form {form!r}: it belongs in the file name")
        )
    hats = p.tree == "Marks" and p.sport == "baseball" and p.slot == "hat"
    if not hats and not YEAR.match(element):
        out.append(Finding("naming", path, f"element {element!r} does not start with a 4-digit year"))


# ---------------------------------------------------------------- whole-tree checks


def check_provenance(pngs: dict, markers: set, cfg: dict, out: list) -> None:
    """Generated helmets against their Marks, derived venue views against their sources, and markers.

    `pngs` maps each PNG path to its Place; `markers` holds the paths of
    marker rows.
    """
    derived = derived_views(cfg)
    sources = {(s, sl, src): dst for (s, sl, dst), src in derived.items()}
    football_teams = {p.team for p in pngs.values() if p.tree == "sport" and p.sport == "football"}
    generated = set()
    for path, p in sorted(pngs.items()):
        rel = Path(path)
        if is_helmet_copy(p):
            generated.add("/".join(rel.parts[: p.vi + 1]))
            if "Marks/" + path not in pngs:
                out.append(Finding("provenance", path, "generated helmet with no Marks/Football source"))
        elif is_native(p) and p.team in football_teams and path[len("Marks/") :] not in pngs:
            out.append(Finding("provenance", path, "Marks helmet of a tracked team with no generated copy"))
        key = (p.sport, p.slot, p.viewpoint)
        if key in derived:
            generated.add("/".join(rel.parts[: p.vi + 1]))
            twin = swap_view(rel, p, view_folder(cfg, p.slot, derived[key]))
            if twin not in pngs:
                out.append(Finding("provenance", path, f"derived view with no source {twin!r}"))
        elif key in sources:
            twin = swap_view(rel, p, view_folder(cfg, p.slot, sources[key]))
            if twin not in pngs:
                out.append(Finding("provenance", path, f"source with no derived copy {twin!r}"))
    folders = {str(Path(m).parent.as_posix()) for m in markers}
    for d in sorted(generated - folders):
        out.append(Finding("provenance", d, f"generated folder with no {MARKER} marker"))
    allowed = generated | {d for d in folders if generated_folder(d, cfg, derived)}
    for m in sorted(markers):
        if str(Path(m).parent.as_posix()) not in allowed:
            out.append(
                Finding("provenance", m, "marker in a folder that is not generated (authored work marked rebuildable)")
            )


def generated_folder(folder: str, cfg: dict, derived: dict) -> bool:
    """True if `folder` is a viewpoint folder of a generated view (it may hold no PNGs yet)."""
    rel = Path(folder) / "x"
    parts = rel.parts
    vi = 3 if parts[0] in TREES else 2
    if len(parts) != vi + 2:
        return False
    tree = parts[0] if parts[0] in TREES else "sport"
    parsed = parse_dest(Path("/") / rel.parent, Path("/"), cfg)
    if parsed is None:
        return False
    p = Place(tree, vi, *parsed)
    return parts[vi] == view_folder(cfg, p.slot, p.viewpoint) and (
        is_helmet_copy(p) or (p.sport, p.slot, p.viewpoint) in derived
    )


def check_numbering(pngs: dict, root: Path, out: list) -> tuple:
    """The all-or-none numbering invariant per discriminator set, in sport trees and Marks; returns the numbers found.

    Numbers come from compose.split_tail with the sport's vocabulary; the
    sequence is a leftover single capital letter. Returns {(tree prefix,
    team, slot, element): {viewpoint: set of numbers}} for the numbers
    check, icons left out.
    """
    vocabs = {}
    groups = defaultdict(lambda: ([], []))
    numbers = defaultdict(lambda: defaultdict(set))
    for path, p in sorted(pngs.items()):
        rel = Path(path)
        rest = rel.parts[p.vi + 1 :]
        if p.tree == "Venues" or not p.slot or len(rest) != 2:
            continue
        if p.sport not in vocabs:
            vocabs[p.sport] = load_vocab(root, p.sport)
        tokens, form, _ = vocabs[p.sport]
        found, num, left = split_tail(rel.stem, rest[0], tokens)
        seq = tuple(w for w in left if SEQUENCE.fullmatch(w))
        key = ("/".join(rel.parts[: p.vi + 1]), rest[0], tuple(sorted(found & form)), seq)
        groups[key][0 if num is None else 1].append(path)
        if p.viewpoint != "icon":
            prefix = "/".join(rel.parts[: p.vi])
            n = numbers[(prefix, rel.parts[p.vi].split()[0], rest[0])][p.viewpoint]
            if num is not None:
                n.add(num)
    for (folder, element, form, seq), (plain, numbered) in sorted(groups.items()):
        if plain and numbered:
            what = ", ".join(
                x for x in (f"form {' '.join(form)}" * bool(form), f"sequence {' '.join(seq)}" * bool(seq)) if x
            )
            out.append(
                Finding(
                    "numbering",
                    f"{folder}/{element}",
                    f"{len(numbered)} numbered, {len(plain)} unnumbered" + (f" ({what})" if what else ""),
                )
            )
    return numbers


def number_key(n: str) -> tuple:
    """Sort key for opaque number strings: by length, then text, so 3 < 03 < 12 without int()."""
    return len(n), n


def check_numbers(numbers: dict, out: list) -> None:
    """Numbers present in one numbered viewpoint of an element but missing from another numbered viewpoint."""
    for (prefix, word, element), byvp in sorted(numbers.items()):
        numbered = {vp: s for vp, s in byvp.items() if s}
        if len(numbered) < 2:
            continue
        every = set().union(*numbered.values())
        for vp, s in sorted(numbered.items()):
            missing = sorted(every - s, key=number_key)
            if missing:
                out.append(Finding("numbers", f"{prefix}/{word} {vp.title()}/{element}", f"lacks {', '.join(missing)}"))


def check_icons(pngs: dict, cfg: dict, out: list) -> None:
    """Elements with no icon, and icons with no element, per (sport tree, team, slot) for slots that have an icon view.

    Icons are nested like elements, {Slot} Icon/{element}/{file}. An icon
    folder covers an element when its name equals the element or starts with
    the element and a space (an icon named for a number or patch). A helmet
    drawn only as generated Left/Right views is still an element (it has an
    icon, or should); that it has no authored front or back is reported
    separately, as a `views` warning.
    """
    with_icons = {
        (s, sl) for s, slots in cfg.get("assignments", {}).items() for sl, vps in slots.items() if "icon" in vps
    }
    elements, icons, authored = defaultdict(set), defaultdict(set), defaultdict(set)
    for path, p in pngs.items():
        rel = Path(path)
        rest = rel.parts[p.vi + 1 :]
        if p.tree != "sport" or (p.sport, p.slot) not in with_icons or len(rest) != 2:
            continue
        key = (rel.parts[0], p.team, slot_dirs(cfg)[p.slot])
        if p.viewpoint == "icon":
            icons[key].add(rest[0])
        else:
            elements[key].add(rest[0])
            if not is_helmet_copy(p):
                authored[key].add(rest[0])

    def covers(icon: str, element: str) -> bool:
        """True if `icon` names `element`, possibly with a number or patch after it."""
        return icon == element or icon.startswith(element + " ")

    for key in sorted(set(elements) | set(icons)):
        where = "/".join(key)
        for el in sorted(elements[key]):
            if not any(covers(i, el) for i in icons[key]):
                out.append(Finding("icons", f"{where}/{el}", "element with no icon"))
        for i in sorted(i for i in icons[key] if not any(covers(i, el) for el in elements[key])):
            out.append(Finding("icons", f"{where} Icon/{i}", "icon with no element"))
        for el in sorted(elements[key] - authored[key]):
            out.append(Finding("views", f"{where}/{el}", "generated side views only: no front or back"))


# ---------------------------------------------------------------- logos and graphics


def logo_pattern(spec: dict) -> re.Pattern:
    """The element grammar of the config's `logos` section: [{year}] {program} {role} [{sequence}]."""

    def alts(words):
        """A regex alternation matching any of `words` exactly."""
        return "|".join(re.escape(w) for w in words)

    return re.compile(rf"(?:\d{{4}} )?(?:{alts(spec['programs'])}) (?:{alts(spec['roles'])})(?: [A-Z])?")


def check_canvas_of(row: dict, path: str, check: str, canvas: dict, name: str, out: list) -> None:
    """A `check` finding if the file is not exactly the size of `canvas`, or is fully transparent."""
    w, h = int(row["width"]), int(row["height"])
    if (w, h) != (canvas["width"], canvas["height"]):
        out.append(Finding(check, path, f"{w}x{h}, expected {canvas['width']}x{canvas['height']} ({name})"))
    if row["content_w"] in ("", "blank"):
        out.append(Finding(check, path, "fully transparent"))


def check_logo(row: dict, rel: Path, cfg: dict, out: list) -> None:
    """Canvas, depth, view folder and element-name findings for one logo PNG."""
    path, spec = rel.as_posix(), cfg["logos"]
    check_canvas_of(row, path, "logos", cfg["canvases"][spec["canvas"]], spec["canvas"], out)
    if len(rel.parts) != 6:
        out.append(Finding("logos", path, "unexpected depth: Marks/Logos/{Team}/Logos {View}/{element}/{element}.png"))
        return
    _, _, _, view, element, _ = rel.parts
    words = view.split(" ", 1)
    if words[0] != "Logos" or len(words) < 2 or words[1] not in spec["views"]:
        out.append(Finding("logos", path, f"view folder {view!r} is not 'Logos' and one of {', '.join(spec['views'])}"))
    if not logo_pattern(spec).fullmatch(element):
        out.append(Finding("logos", path, f"element {element!r} is not [{{year}}] {{program}} {{role}} [{{sequence}}]"))
    if rel.stem != element:
        out.append(Finding("logos", path, f"file name is not its element folder's, {element!r}"))


def check_graphic(row: dict, rel: Path, cfg: dict, out: list) -> None:
    """Set, canvas and name findings for one graphic PNG."""
    path = rel.as_posix()
    sets = cfg.get("graphics") or {}
    if len(rel.parts) != 3:
        out.append(Finding("graphics", path, "unexpected depth: Graphics/{Set}/{name}.png"))
        return
    spec = sets.get(rel.parts[1])
    if spec is None:
        out.append(Finding("graphics", path, f"no graphics set {rel.parts[1]!r} in canvas_definitions.yaml"))
        return
    check_canvas_of(row, path, "graphics", cfg["canvases"][spec["canvas"]], spec["canvas"], out)
    if not re.fullmatch(spec["names"], rel.stem):
        out.append(Finding("graphics", path, f"name {rel.stem!r} does not match {spec['names']!r}"))


def team_folder(rel: Path, p: Place):
    """The team folder a path sits under ("Football/Ole Miss", "Marks/Football/Ole Miss") and its team name; None if it is not that deep."""
    ti = p.vi - 1
    if len(rel.parts) <= ti + 1:
        return None
    return "/".join(rel.parts[: ti + 1]), rel.parts[ti]


def check_teams(folders: dict, teams: dict, out: list) -> None:
    """Team folders whose name is not in the registry; one that is another team's alias names the team to rename it to."""
    owner = {
        a: name for name, t in teams.items() for a in [*t["aliases"], *(f["name"] for f in t.get("former_names", []))]
    }
    for folder, team in sorted(folders.items()):
        if team in teams:
            continue
        hint = f": an alias of {owner[team]!r}, rename it with rename_team.py" if team in owner else ""
        out.append(Finding("teams", folder, f"{team!r} is not in configs/teams.yaml{hint}"))


# ---------------------------------------------------------------- the audit


def audit(rows: list, root: Path, cfg: dict, teams: dict | None = None) -> list:
    """Every finding for the inventory's rows, against the configs at `root`.

    `teams` is the team registry (common.load_teams); by default it is read
    from `root`.
    """
    assets = assets_root(root)
    tol = tolerance(cfg)
    teams = load_teams(root) if teams is None else teams
    out, pngs, markers, folders, forms = [], {}, set(), {}, {}
    for row in rows:
        path, kind = row["path"], row["kind"]
        rel = Path(path)
        p = place_of(rel, assets, cfg)
        if p is None:
            continue
        if isinstance(p, Place) and p.tree != "graphics" and (tf := team_folder(rel, p)):
            folders[tf[0]] = tf[1]
        if kind == "marker":
            markers.add(path)
            continue
        if kind in ("icloud-evicted", "appledouble", "error"):
            detail = {"error": f"would not open: {row['width']}"}.get(kind, kind)
            out.append(Finding("kinds", path, detail))
            continue
        if p == "outside":
            if kind == "png":
                out.append(Finding("era", path, "PNG outside every artwork tree (no profile)"))
            else:
                out.append(Finding("non-png", path, f"{kind} outside every artwork tree"))
            continue
        if kind in ("hidden", "other"):
            out.append(Finding("kinds", path, f"{kind} file in an artwork tree"))
        elif kind == "psd":
            out.append(Finding("non-png", path, "PSD in an artwork tree"))
        elif kind != "png":
            out.append(Finding("kinds", path, f"unknown kind {kind!r}"))
        elif p.tree == "logos":
            check_png_basics(row, path, out)
            check_logo(row, rel, cfg, out)
        elif p.tree == "graphics":
            check_png_basics(row, path, out)
            check_graphic(row, rel, cfg, out)
        else:
            check_png(row, rel, p, cfg, tol, out)
            # Courts have their own vocabulary (modifiers_courts.yaml); everything else its sport's.
            name = "courts" if p.slot == "court" else p.sport
            if name and name not in forms:
                forms[name] = load_vocab(root, name)
            if name:
                check_naming(rel, p, cfg, out, forms[name])
            else:
                check_naming(rel, p, cfg, out)
            if p.slot:
                pngs[path] = p
    check_teams(folders, teams, out)
    check_provenance(pngs, markers, cfg, out)
    numbers = check_numbering(pngs, root, out)
    check_numbers(numbers, out)
    check_icons(pngs, cfg, out)
    return out


def report(findings: list, show_all: bool) -> list:
    """The report's lines: each check with findings, under its level and title, then the totals line."""
    by = defaultdict(list)
    for f in findings:
        by[f.check].append(f)
    lines = []
    for key, level, title in CHECKS:
        found = by.get(key)
        if not found:
            continue
        lines.append(f"{level} {key}: {title} ({len(found)})")
        if key in SUMMARISED and not show_all:
            groups = defaultdict(list)
            for f in found:
                groups[f.group].append(f)
            ranked = sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0]))
            for group, fs in ranked[:SHOW]:
                lines.append(f"  {len(fs):>5}  {group}   e.g. {fs[0].path}")
            if len(ranked) > SHOW:
                lines.append(f"  … and {len(ranked) - SHOW} more groups (--all lists every file)")
        else:
            shown = found if show_all else found[:SHOW]
            lines.extend(f"  {f.path}" + (f"   {f.detail}" if f.detail else "") for f in shown)
            if len(found) > len(shown):
                lines.append(f"  … and {len(found) - len(shown)} more (--all lists every one)")
        lines.append("")
    errors = sum(LEVEL[f.check] == "ERROR" for f in findings)
    lines.append(f"{errors} errors, {len(findings) - errors} warnings")
    return lines


def main():
    """Audit the inventory and print the report; exit 1 on any error (or warning, with --warnings-as-errors)."""
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument(
        "--inventory", help=f"the inventory to audit (default assets/{INVENTORY}); relative to the project root"
    )
    ap.add_argument("--all", action="store_true", help="print every finding, not the first 20 of each check")
    ap.add_argument("--warnings-as-errors", action="store_true", help="exit 1 on warnings as well as errors")
    add_root_arg(ap)
    args = ap.parse_args()

    root = root_from(args)
    path = resolve(args.inventory, root) if args.inventory else assets_root(root) / INVENTORY
    rows = read_inventory(path)
    findings = audit(rows, root, load_config(root))
    print("\n".join(report(findings, args.all)))
    errors = any(LEVEL[f.check] == "ERROR" for f in findings)
    if errors or (args.warnings_as_errors and findings):
        sys.exit(1)


if __name__ == "__main__":
    main()
