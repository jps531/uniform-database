#!/usr/bin/env python3
"""
Compose a combination graphic from standardized elements.

It reads a view template from configs/view_templates.yaml, resolves each
placement to a file on disk, and pastes. Run it for one graphic, or import it:

    c = Composer(root, "football")
    plan = c.plan("Mississippi State", "full", {1: Kit({"helmet": "2025 Black", …}, number="0")}, season=2025)
    fingerprint(plan)            # the recipe's name
    save_pictures(draw(plan), folder)

RECIPES. A plan is every file chosen and where it goes, before anything is
drawn. Its recipe is what decides the finished picture and nothing else: the
canvas, each file's sha256 with its position, scale and rotation in drawing
order, the sizes saved, and VERSION. fingerprint() is the recipe's hash, so
two games that look alike share one picture, and any change to a drawing or
a layout gives a new one. RAISE VERSION when a change to draw() or
save_pictures() makes the same recipe come out differently. A test holds
draw() to it (test_drawing_is_pinned_to_the_version); nothing checks
save_pictures().

VIEWS. views() lists the layouts that show a whole combination and fit its
sleeve cut. The wrong cut would clip silently (`-tq`, `-ls`). piece() is
the picture that stands for one element by itself.

    uv sync

    uv run scripts/pipeline/compose.py \\
        --team "Mississippi State" \\
        --helmet "2025 Black" --jersey "2025 Black" --pants "2025 Black" \\
        --number 0 \\
        --out out/2025-black.png

    # show the left helmet inset (only when the two sides differ)
    uv run scripts/pipeline/compose.py ... --helmet-left

    # compare against a hand-made composite
    uv run scripts/pipeline/compose.py ... --diff "path/to/existing.png"

    # also save the web pictures, as {fingerprint}/{1600,800,400}.webp
    uv run scripts/pipeline/compose.py ... --pictures out/pictures

RESOLUTION per placement, when a number is requested:
    1. {element}/{element} … {number} … .png   carrying exactly that number
    2. {element}/{element} … .png              else an unnumbered file
    3. otherwise FAIL — a file carrying ANOTHER number is never used
With no number requested, any file in the folder is a candidate, unnumbered
ones first.

SHELLS: with --season, a high school (an `mshs` team in configs/teams.yaml)
shows the shell its level's `shell_rules` name for that season
(modifiers_football.yaml), or the nearest shell the element has, the earlier
on a tie. Without --season, or for any other team, the `default: true`
shell (Speedflex) wins. --with naming a shell overrides both. Within each tier, files rank as candidates() describes.
Failing: `required` errors (exit 1), `if_available` skips, `explicit` skips.

There is NO generic fallback. Generic pants were replaced by explicit
per-element duplicates, so an unresolved placement is a real gap.
"""

import argparse
import hashlib
import io
import json
import math
import re
import sys
from collections import defaultdict
from dataclasses import dataclass, field, replace
from pathlib import Path

try:
    from PIL import Image
except ImportError:
    sys.exit("Missing dependencies: run `uv sync`")

from common import (
    DPI,
    FORM_KINDS,
    add_root_arg,
    alpha_box,
    assets_root,
    content_size,
    load_config,
    load_shell_rules,
    load_teams,
    load_vocabulary,
    load_yaml,
    longest_first,
    match_era,
    nearest_shell,
    open_rgba,
    pngs,
    root_from,
    season_shell,
    slot_dirs,
    sport_dir,
    token_name,
    tolerance,
)

# Part of every recipe. Raise it when a change to draw() or save_pictures()
# makes the same recipe come out differently, so every picture is redrawn.
VERSION = 1

# The web pictures' longest sides and WebP quality; a smaller canvas is never enlarged.
SIZES = (1600, 800, 400)
QUALITY = 90


def load_vocab(root: Path, sport: str):
    """Return (all_tokens_longest_first, form_tokens, default_form_tokens) for a sport, `extends` followed.

    Exits naming the file when the sport's vocabulary, or one it extends, is
    missing, or the chain loops.
    """
    allt, form, default = [], set(), set()
    for v in load_vocabulary(root, sport).tokens.values():
        t = token_name(v)
        if not t or v.get("kind") == "sequence":
            continue
        allt.append(t)
        if v.get("kind") in FORM_KINDS:
            form.add(t)
            if v.get("default"):
                default.add(t)
    return longest_first(allt), form, default


def split_tail(stem, element, vocab_tokens):
    """Tokens and number found after the element name."""
    tail = stem[len(element) :].strip() if stem.startswith(element) else stem
    found = []
    changed = True
    while changed:
        changed = False
        for t in vocab_tokens:
            m = re.match(rf"^(.*?)(?:^|\s){re.escape(t)}(\s.*)?$", tail)
            if m:
                tail = (m.group(1) + (m.group(2) or "")).strip()
                found.append(t)
                changed = True
                break
    num = None
    m = re.search(r"(?<![\d])(\d{1,2})(?![\d])", tail)
    if m:
        num = m.group(1)
        tail = (tail[: m.start()] + " " + tail[m.end() :]).strip()
    leftover = [w for w in tail.split() if w]
    return set(found), num, leftover


def candidates(folder: Path, element: str, number, want, vocab, player=None):
    """Files in an element folder that may stand for this request, best match first.

    With a number requested, a file carrying a DIFFERENT number is not a
    candidate at all: resolution is that number, else an unnumbered file,
    else nothing. It used to rank such files last but keep them, so a
    folder with no #7 and no unnumbered file composed #3 for a request of
    #7. Numbers are OPAQUE STRINGS — "03" != "3", "00" != "0".

    Ranked by, in order:
      1. the requested number matches (with no number requested,
         unnumbered files first)
      2. every explicitly requested token is present
      3. the requested PLAYER matches, where one was asked for. Baseball has
         the same number on the same design worn by different players —
         "18 Girodo" and "18 Heck" are both number 18. Without --player they
         tie and fall through to filename order.
      4. FEWEST unrequested extra tokens — so "2026 White 85s.png" beats
         "2026 White 85s Grad NCAA.png" when no patch was asked for
      5. a default form token (e.g. the modern hat) beats a non-default one
      6. filename, for stability

    Before this, ranking ignored tokens entirely and fell back to alphabetical
    order, which quietly picked patched artwork nobody asked for.
    """
    files = pngs(folder, recursive=False)
    if not files:
        return []
    allt, form_tokens, default_form = vocab
    want = set(want or ())

    scored = []
    for f in files:
        toks, num, leftover = split_tail(f.stem, element, allt)
        if number is not None and num is not None and num != number:
            continue  # another number: never a stand-in for the one asked for
        missing = want - toks
        extras = toks - want - default_form
        has_default = bool(toks & default_form)
        non_default_form = bool((toks & form_tokens) - default_form)
        if number is not None and num == number:
            num_rank = 0
        elif num is None:
            num_rank = 1
        else:
            num_rank = 2  # only reachable with no number requested
        # leftover words after tokens and the number are the player surname
        who = " ".join(leftover) if leftover else None
        if not player:
            play_rank = 0 if who is None else 1
        elif who and who.lower() == player.lower():
            play_rank = 0
        elif who is None:
            play_rank = 1
        else:
            play_rank = 2
        scored.append(
            (
                (
                    num_rank,
                    len(missing),
                    play_rank,
                    len(extras),
                    0 if (has_default or not non_default_form) else 1,
                    f.name,
                ),
                f,
            )
        )
    scored.sort(key=lambda s: s[0])
    return [f for _, f in scored]


def shell_order(root: Path, sport: str) -> list:
    """The sport's shell labels, oldest first: its `kind: shell` tokens in the order they are declared."""
    return [token_name(v) for v in load_vocabulary(root, sport).tokens.values() if v.get("kind") == "shell"]


def rule_shell(root: Path, sport: str, team: str, season, rules=None, teams=None) -> str | None:
    """The shell the team's rule names for `season`: its own, else its level's; None without a season or a rule.

    A rule keyed by the team's name wins (Mississippi State went to
    Speedflex in 2015, Southern Miss in 2018); else the level comes from the
    team registry: an `mshs` team is high_school. `rules` and `teams` are
    those two configs already loaded, for a caller asking many times.
    """
    if season is None:
        return None
    rules = load_shell_rules(root, sport) if rules is None else rules
    teams = load_teams(root) if teams is None else teams
    level = "high_school" if teams.get(team, {}).get("mshs") else None
    steps = rules.get(team) or (rules.get(level) if level else None)
    return season_shell(steps, season) if steps else None


def pick_shell(folder: Path, element: str, vocab, target, order: list):
    """The shell to ask for in this element folder: `target`, else the nearest one its files carry; None if they carry none."""
    if target is None:
        return None
    have = {t for f in pngs(folder, recursive=False) for t in split_tail(f.stem, element, vocab[0])[0]}
    return nearest_shell(target, have & set(order), order)


def resolve(
    root: Path,
    team: str,
    sport: str,
    slot: str,
    viewpoint: str,
    element: str,
    number,
    want,
    vocab,
    player=None,
    shell=None,
    slots=None,
    order=None,
):
    """Return (path, how) or (None, reason).

    The sport's directory under the artwork root (assets/) is matched by
    slug (common.sport_dir), so mens_basketball finds "Men's Basketball";
    the slot's directory word comes from `directory_slots`. `shell` is the
    season rule's shell (rule_shell): unless `want` already names a shell,
    the element's file in that shell, or the nearest it has, is asked for.
    `slots` and `order` are slot_dirs() and shell_order() already loaded.
    """
    slots = slot_dirs(load_config(root)) if slots is None else slots
    view_dir = f"{slots[slot]} {viewpoint.title()}"
    sd = sport_dir(assets_root(root), sport)
    if sd is None:
        return None, f"no file under {view_dir}/{element} (no directory for sport '{sport}')"
    base = sd / team / view_dir

    order = (shell_order(root, sport) if order is None else order) if shell else []
    if shell and not set(want or ()) & set(order):
        chosen = pick_shell(base / element, element, vocab, shell, order)
        want = set(want or ()) | ({chosen} if chosen else set())

    hits = candidates(base / element, element, number, want, vocab, player)
    if hits:
        toks, num, leftover = split_tail(hits[0].stem, element, vocab[0])
        bits = ["#" + num if num else "no number"]
        if leftover:
            bits.append(" ".join(leftover))
        if toks:
            bits.append("+".join(sorted(toks)))
        return hits[0], ", ".join(bits)

    folder = base / element
    if number is not None and folder.is_dir():
        others = sorted(
            {
                n
                for f in pngs(folder, recursive=False)
                for n in [split_tail(f.stem, element, vocab[0])[1]]
                if n is not None
            }
        )
        if others:
            has = ", ".join("#" + n for n in others)
            return None, f"no #{number} or unnumbered file under {base.name}/{element} (has {has})"

    # NOTE: there is no `Generic {colorway}` fallback any more. Generic pants
    # were eliminated in favour of explicit per-element duplicates, so every
    # element names its own artwork. A miss here is a real gap, not something
    # to paper over.
    return None, f"no file under {base.name}/{element}"


def constraints(view, sport, names):
    """The jersey a template is laid out for, as {uniform: {rule: value}}; empty when any fits.

    The rules: `cut`, the jersey eras the uniform must have; `no_cut`, those
    it must not (its variant covers them); `keeper`, True for a keeper's
    jersey only and False for a field player's only.

    `names` is every template name for the sport: a view whose `-tq` or `-ls`
    sibling exists must leave that cut to the sibling.
    """
    c = defaultdict(dict)
    if sport in ("baseball", "softball"):
        if view.endswith("-tq"):
            c[1]["cut"] = {"tq"}
        elif f"{view}-tq" in names:
            c[1]["no_cut"] = {"tq"}
    if sport == "soccer":
        if "combo" in view:
            c[1].update(keeper=False, cut={"ss"})
            c[2]["keeper"] = True
            if view.endswith("-ls"):
                c[2]["cut"] = {"ls"}
            elif f"{view}-ls" in names:
                c[2]["cut"] = {"ss"}
        elif view.endswith("-ls"):
            c[1]["cut"] = {"ls"}
        elif f"{view}-ls" in names:
            c[1]["no_cut"] = {"ls"}
    if sport == "volleyball":
        m = re.search(r"-(ss|ls)-(ss|ls)$", view)
        if m:
            c[1]["cut"] = {m.group(1)}
            c[2]["cut"] = {m.group(2)}
    return c


@dataclass
class Kit:
    """One uniform to draw: the element in each slot, and what picks among each element's files."""

    elements: dict  # slot -> element name
    number: str | None = None
    player: str | None = None  # the surname in the filename
    tokens: set = field(default_factory=set)  # asked for in every slot
    slot_tokens: dict = field(default_factory=dict)  # slot -> tokens asked for in that slot alone
    files: dict = field(default_factory=dict)  # (slot, viewpoint) -> the file to show, whatever would rank first
    slot_numbers: dict = field(default_factory=dict)  # slot -> number, where one piece shows another than `number`

    def want(self, slot: str) -> set:
        """The tokens asked for in a slot."""
        return set(self.tokens) | set(self.slot_tokens.get(slot, ()))

    def number_of(self, slot: str) -> str | None:
        """The number asked for in a slot."""
        return self.slot_numbers.get(slot, self.number)


@dataclass
class Plan:
    """Every placement of one view with the file chosen for it, before anything is drawn.

    `placements` has one record per placement in drawing order; its `status`
    is placed, missing (required, no file), skipped (if_available, no file),
    not requested (explicit) or no element. `missing` lists (label, reason).
    """

    sport: str
    view: str
    team: str
    season: int | None
    shell: str | None
    canvas: tuple
    placements: list
    missing: list


def file_sha(path: Path) -> str:
    """The first 16 hex characters of a file's sha256, as assets/inventory.tsv keeps it."""
    with Path(path).open("rb") as fh:
        return hashlib.file_digest(fh, "sha256").hexdigest()[:16]


class Composer:
    """Plans the views of one sport, with its configs loaded once.

    `eras` maps a file, relative to the artwork root, to its era, from the
    inventory; views() measures a jersey that isn't in it.
    """

    def __init__(self, root: Path, sport: str, eras: dict | None = None):
        """Load the sport's templates, vocabulary, slots and shell rules."""
        self.root, self.sport, self.eras = root, sport, eras or {}
        self.cfg = load_config(root)
        self.slots = slot_dirs(self.cfg)
        self.vocab = load_vocab(root, sport)
        self.order = shell_order(root, sport)
        self.rules, self.teams = load_shell_rules(root, sport), load_teams(root)
        layouts = load_yaml(root / "configs" / "view_templates.yaml")
        self.templates = {t["view_kind"]: t for t in layouts["templates"] if t["sport"] == sport}
        self.pieces = layouts.get("pieces", {}).get(sport, {})
        self.patches = set(layouts.get("piece_patches", ()))

    def template(self, view: str) -> dict:
        """The sport's template for this view; exits if there is none."""
        if view not in self.templates:
            sys.exit(f"No template for {self.sport}/{view}")
        return self.templates[view]

    def find(self, team: str, slot: str, viewpoint: str, kit: Kit, shell=None):
        """(path, how) for one view of a kit's element, or (None, reason); a file chosen for the view comes first."""
        chosen = kit.files.get((slot, viewpoint))
        if chosen is not None:
            path = assets_root(self.root) / chosen
            return (path, "chosen") if path.is_file() else (None, f"the chosen file {chosen} is not there")
        return resolve(
            self.root,
            team,
            self.sport,
            slot,
            viewpoint,
            kit.elements[slot],
            kit.number_of(slot),
            kit.want(slot),
            self.vocab,
            kit.player,
            shell if slot == "helmet" else None,
            self.slots,
            self.order,
        )

    def plan(self, team: str, view: str, kits: dict, season=None, helmet_left=False) -> Plan:
        """The files one view of these kits ({1: Kit, 2: Kit}) is made from; exits if the sport has no such view."""
        tpl = self.template(view)
        shell = rule_shell(self.root, self.sport, team, season, self.rules, self.teams)
        placements, missing = [], []
        for p in sorted(tpl["placements"], key=lambda p: p.get("z", 0)):
            slot, vp, u = p["slot"], p["viewpoint"], p.get("uniform", 1)
            req = p.get("requirement", "required")
            kit = kits.get(u) or Kit({})
            label = f"{slot}/{vp}" + (f" #{u}" if u != 1 else "")
            rec = {
                "label": label,
                "slot": slot,
                "viewpoint": vp,
                "uniform": u,
                "requirement": req,
                "element": kit.elements.get(slot),
                "file": None,
            }
            placements.append(rec)
            if req == "explicit" and not (slot == "helmet" and vp == "left" and helmet_left):
                rec["status"] = "not requested"
                continue
            if slot not in kit.elements:
                rec["status"] = "no element"
                if req == "required":
                    missing.append((label, "no element given"))
                continue
            path, how = self.find(team, slot, vp, kit, shell)
            if path is None:
                rec |= {"status": "missing" if req == "required" else "skipped", "reason": how}
                if req == "required":
                    missing.append((label, how))
                continue
            toks, num, leftover = split_tail(path.stem, kit.elements[slot], self.vocab[0])
            rec |= {
                "file": str(path),
                "status": "placed",
                "how": how,
                "number_requested": kit.number_of(slot),
                "number_found": num,
                "player_requested": kit.player,
                "player_found": " ".join(leftover) or None,
                "tokens_requested": sorted(kit.want(slot)),
                "tokens_found": sorted(toks),
                "anchor": [p["x"], p["y"]],
                "scale": float(p.get("scale", 1.0)),
                "rotation": float(p.get("rotation", p.get("rotate", 0))),
            }
        size = (tpl["output"]["width"], tpl["output"]["height"])
        return Plan(self.sport, view, team, season, shell, size, placements, missing)

    def cut(self, team: str, kit: Kit) -> str | None:
        """The era of a kit's jersey front, which is its sleeve cut (tq, ls, ss); None without a jersey, a file or an era."""
        if "jersey" not in kit.elements:
            return None
        path, _ = self.find(team, "jersey", "front", kit)
        if path is None:
            return None
        rel = path.relative_to(assets_root(self.root)).as_posix()
        if rel in self.eras:
            return self.eras[rel] or None
        size = content_size(path)
        profile = self.cfg["profiles"].get(f"{self.sport}-jersey-front")
        found = match_era(profile, size, tolerance(self.cfg), post_scale=True) if size else None
        return found["era"] if found else None

    def fits(self, team: str, view: str, kits: dict) -> bool:
        """Whether a view is laid out for these kits' jerseys: their sleeve cuts, and a keeper's or a field player's (constraints())."""
        for u, r in constraints(view, self.sport, self.templates).items():
            cut = self.cut(team, kits[u])
            keeper = "Keeper" in kits[u].elements.get("jersey", "").split()
            if cut not in r.get("cut", {cut}) or cut in r.get("no_cut", ()) or keeper != r.get("keeper", keeper):
                return False
        return True

    def views(self, team: str, kits: dict) -> list:
        """The views that show a whole combination and fit it, in the config's order.

        Whole: every slot of each uniform the view places, so a one-piece
        view (helmets-3) is left out, and a combo is in only when there is a
        second kit. Fits: see fits().
        """
        out = []
        for view, tpl in self.templates.items():
            placed = defaultdict(set)
            for p in tpl["placements"]:
                placed[p.get("uniform", 1)].add(p["slot"])
            if any(u not in kits or placed[u] != set(kits[u].elements) for u in placed):
                continue
            if self.fits(team, view, kits):
                out.append(view)
        return out

    def piece(self, team: str, slot: str, element: str, worn=()) -> Plan | None:
        """The one picture that stands for an element by itself, as a history page shows it; None if nothing is drawn.

        The view is the first in the config's `pieces` that fits the
        element and has every drawing it needs. Of the numbers drawn in all
        of its views, the plainest wins: no patch where there is a drawing
        without one (the config's `piece_patches` don't count as patches),
        then the number `worn` lists first ((number, surname) pairs, most
        games first), then the lowest. Its views show the same one of those
        patches where they can. The shell is the one its first season calls
        for.
        """
        first = int(element[:4]) if element[:4].isdigit() else None
        for view in self.pieces.get(slot, ()):
            if not self.fits(team, view, {1: Kit({slot: element})}):
                continue
            viewpoints = {p["viewpoint"] for p in self.templates[view]["placements"]}
            drawn = {n for vp in viewpoints for n in self.numbers(team, slot, vp, element)}
            tries = [*worn, *((n, None) for n in sorted(drawn, key=lambda n: (len(n), n))), (None, None)]
            plans = [self.matched(team, view, Kit({slot: element}, n, who), first) for n, who in tries]
            whole = [p for p in plans if not p.missing]
            if whole:
                return min(whole, key=self.extras)
        return None

    def variations(self, team: str, slot: str, element: str, worn=()) -> list:
        """One file for each patch or variation an element is drawn with, in each view but the icon: [(viewpoint, path)].

        A set of patches drawn together (`Grad NCAA`) is one. Of its files,
        the number `worn` lists first is taken, then the lowest, in the
        shell the element's first season calls for.
        """
        first = int(element[:4]) if element[:4].isdigit() else None
        shell = rule_shell(self.root, self.sport, team, first, self.rules, self.teams)
        out = []
        for vp in ("front", "back", "left", "right"):
            drawn = defaultdict(list)
            for f in self.files(team, slot, vp, element):
                toks, number, _ = split_tail(f.stem, element, self.vocab[0])
                if extra := frozenset(toks - self.vocab[1]):
                    drawn[extra].append((f, number))
            for extra in sorted(drawn, key=sorted):
                files = {f for f, _ in drawn[extra]}
                numbers = sorted({n for _, n in drawn[extra] if n}, key=lambda n: (len(n), n))
                tries = [*worn, *((n, None) for n in numbers), (None, None)]
                kits = (Kit({slot: element}, n, who, set(extra)) for n, who in tries)
                found = (self.find(team, slot, vp, kit, shell)[0] for kit in kits)
                out.append((vp, next((f for f in found if f in files), drawn[extra][0][0])))
        return out

    def drawing(self, team: str, slot: str, viewpoint: str, element: str, path: Path, size: tuple) -> Plan:
        """The plan that shows one file by itself, at its own `size`; its view is the viewpoint."""
        at = {"anchor": [size[0] / 2, 0], "scale": 1.0, "rotation": 0.0}
        placed = {"label": f"{slot}/{viewpoint}", "slot": slot, "viewpoint": viewpoint, "uniform": 1}
        placed |= {"element": element, "file": str(path), "status": "placed", "how": "by itself", **at}
        return Plan(self.sport, viewpoint, team, None, None, tuple(size), [placed], [])

    def matched(self, team: str, view: str, kit: Kit, season: int | None) -> Plan:
        """The plan of one element, asking for whichever of its `piece_patches` leaves its views showing the fewest different ones."""

        def shown(plan):
            """The `piece_patches` a plan's files show."""
            return {t for p in plan.placements if p["status"] == "placed" for t in p["tokens_found"]} & self.patches

        plan = self.plan(team, view, {1: kit}, season)
        asked = [self.plan(team, view, {1: replace(kit, tokens=(t,))}, season) for t in sorted(shown(plan))]
        return (
            min([plan, *asked], key=lambda p: (bool(p.missing), self.extras(p), len(shown(p))))
            if len(asked) > 1
            else plan
        )

    def numbers(self, team: str, slot: str, viewpoint: str, element: str) -> set:
        """The numbers an element is drawn with in one view."""
        found = (split_tail(f.stem, element, self.vocab[0])[1] for f in self.files(team, slot, viewpoint, element))
        return {n for n in found if n}

    def files(self, team: str, slot: str, viewpoint: str, element: str) -> list:
        """An element's files in one view."""
        sport = sport_dir(assets_root(self.root), self.sport)
        return pngs(sport / team / f"{self.slots[slot]} {viewpoint.title()}" / element, recursive=False)

    def extras(self, plan: Plan) -> int:
        """How many patches and variations a plan's files show, not counting shells, styles and `piece_patches`."""
        placed = [p for p in plan.placements if p["status"] == "placed"]
        return len({t for p in placed for t in p["tokens_found"]} - self.vocab[1] - self.patches)


def recipe(plan: Plan, shas: dict | None = None) -> dict:
    """What decides a plan's finished pictures: canvas, files and where each goes, saved sizes and VERSION.

    `shas` maps a file's full path to its sha256 (16 hex), as the inventory
    has it; any other file is hashed. A plan with something missing has no
    recipe.
    """
    if plan.missing:
        raise ValueError(f"{plan.team} {plan.view}: nothing to draw for {plan.missing}")
    shas = shas or {}
    return {
        "version": VERSION,
        "canvas": list(plan.canvas),
        "layers": [
            {
                "sha256": shas.get(p["file"]) or file_sha(p["file"]),
                "at": [float(n) for n in p["anchor"]],
                "scale": p["scale"],
                "rotation": p["rotation"],
            }
            for p in plan.placements
            if p["status"] == "placed"
        ],
        "saved": {"format": "webp", "quality": QUALITY, "sizes": list(SIZES)},
    }


def fingerprint(plan: Plan, shas: dict | None = None) -> str:
    """A plan's recipe as 16 hex characters: the same recipe, the same pictures."""
    text = json.dumps(recipe(plan, shas), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def draw(plan: Plan) -> Image.Image:
    """Paste a plan's placed files onto its canvas, at full size.

    Adds to each placed record where it went (`at`, `size`), the box of its
    artwork on the canvas, and how far that runs past each edge.
    """
    W, H = plan.canvas
    canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    for p in plan.placements:
        if p["status"] != "placed":
            continue
        px, py = p["anchor"]
        with open_rgba(Path(p["file"])) as img:
            s = p["scale"]
            if not math.isclose(s, 1.0):
                img = img.resize((round(img.width * s), round(img.height * s)), Image.Resampling.LANCZOS)
            rot = p["rotation"]
            if rot:
                # Rotate about the TOP-CENTRE ANCHOR, not the image centre.
                # Photoshop pivots on the transform reference point, so the
                # anchor coordinate keeps its meaning and the element swings
                # around it. Positive = clockwise (Photoshop); PIL rotates
                # counter-clockwise, hence the negation.
                h0 = img.height
                img = img.rotate(-rot, resample=Image.Resampling.BICUBIC, expand=True)
                th = math.radians(rot)
                # anchor offset (0, -h0/2) under a clockwise rotation, y-down
                ax = img.width / 2 + (h0 / 2) * math.sin(th)
                ay = img.height / 2 - (h0 / 2) * math.cos(th)
                x = int(round(px - ax))
                y = int(round(py - ay))
            else:
                x = int(px - img.width / 2)  # top-CENTRE anchor
                y = int(py)
            canvas.alpha_composite(img, (x, y))
            # Clipping is judged on the ARTWORK, not the padded element canvas.
            # Transparent padding hanging past the edge is harmless; only opaque
            # pixels landing outside the view are a defect.
            ab = alpha_box(img)
            size = list(img.size)
        box = [x + ab[0], y + ab[1], x + ab[2], y + ab[3]] if ab else [0, 0, 0, 0]
        over = {"L": -box[0], "T": -box[1], "R": box[2] - W, "B": box[3] - H}
        p |= {"at": [x, y], "size": size, "artwork_bbox": box, "clipped": {k: v for k, v in over.items() if v > 0}}
    return canvas


def web_pictures(image: Image.Image) -> dict:
    """The web pictures of a drawn view, {`{size}.webp`: bytes}: transparent, never enlarged."""
    out = {}
    for longest in SIZES:
        s = min(1.0, longest / max(image.size))
        size = (max(1, round(image.width * s)), max(1, round(image.height * s)))
        small = image if size == image.size else image.resize(size, Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        small.save(buf, "WEBP", quality=QUALITY)
        out[f"{longest}.webp"] = buf.getvalue()
    return out


def save_pictures(image: Image.Image, folder: Path) -> list:
    """Save the web pictures of a drawn view (web_pictures()) in `folder`; return their paths."""
    folder.mkdir(parents=True, exist_ok=True)
    out = []
    for name, data in web_pictures(image).items():
        out.append(folder / name)
        out[-1].write_bytes(data)
    return out


def print_plan(plan: Plan) -> None:
    """Print one line per placement of a drawn plan: the file, why it was chosen and where it went."""
    print(f"{'placement':<22} {'source':<44} {'how':<20} at")
    print("-" * 108)
    blank = {"not requested": "not requested", "no element": "no element given", "skipped": "skipped (absent)"}
    for p in plan.placements:
        label = f"{p['label']:<22}"
        if p["status"] == "missing":
            print(f"{label} {'—':<44} {'MISSING':<20} {p['reason']}")
        elif p["status"] != "placed":
            print(f"{label} {'—':<44} {blank[p['status']]:<20}")
        else:
            extra = f" rot {p['rotation']:g}deg" if p["rotation"] else ""
            clip = "  CLIPPED " + ",".join(f"{k}{v}" for k, v in p["clipped"].items()) if p["clipped"] else ""
            (x, y), (w, h) = p["at"], p["size"]
            print(f"{label} {Path(p['file']).name[:40]:<40} {p['how']:<18} ({x}, {y}) {w}x{h}{extra}{clip}")


def main():
    """Resolve every placement the template asks for, paste them onto its canvas and save the result.

    With --json, also writes the structured result (placements, missing,
    clipping), including when nothing could be written.
    """
    # The project is found first: the slot flags come from its config.
    pre = argparse.ArgumentParser(add_help=False)
    add_root_arg(pre)
    root = root_from(pre.parse_known_args()[0])
    # Only slots a template places get flags: `directory_slots` also lists the
    # venue slots (field, court), which are never part of a combination.
    placed = {
        p["slot"] for t in load_yaml(root / "configs" / "view_templates.yaml")["templates"] for p in t["placements"]
    }
    SLOTS = tuple(s for s in slot_dirs(load_config(root)) if s in placed)

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    add_root_arg(ap)
    ap.add_argument("--team", default="Mississippi State")
    ap.add_argument("--sport", default="football")
    ap.add_argument("--view", default="full")
    # One flag per slot. None is required at parse time: the TEMPLATE decides
    # which slots it needs, and a missing one is reported against the
    # placement that wanted it. Baseball needs --hat and no --helmet;
    # football the reverse.
    # One flag per slot, plus a `2` form for the SECOND uniform in a combo
    # view. A combo shows two kits side by side — soccer pairs a field kit
    # with a keeper kit, volleyball pairs two jerseys that may differ in
    # sleeve length. Placements carry `uniform: 2` to select the second set.
    # The slots are those of `directory_slots` in canvas_definitions.yaml.
    for slot in SLOTS:
        ap.add_argument(f"--{slot}")
        ap.add_argument(f"--{slot}2", dest=f"{slot}2")
    ap.add_argument(
        "--element",
        action="append",
        default=[],
        metavar="SLOT=NAME",
        help='any other slot, e.g. --element sock="2019 White"',
    )
    ap.add_argument(
        "--with",
        dest="want",
        action="append",
        default=[],
        metavar="TOKEN",
        help="require a token, e.g. --with Grad --with Classic. Without it the PLAINEST matching file wins.",
    )
    ap.add_argument(
        "--season",
        type=int,
        metavar="YEAR",
        help="the season shown: a high school's helmet takes the shell its rule names "
        "for it (modifiers_football.yaml, shell_rules); without it the default shell",
    )
    ap.add_argument("--number", help="jersey number, as a STRING ('03' != '3')")
    ap.add_argument("--number2", help="jersey number for the SECOND uniform")
    ap.add_argument(
        "--with2",
        dest="want2",
        action="append",
        default=[],
        metavar="TOKEN",
        help="require a token on the SECOND uniform",
    )
    ap.add_argument("--player2", metavar="SURNAME", help="surname for the SECOND uniform")
    ap.add_argument(
        "--player",
        metavar="SURNAME",
        help="pick between files sharing a number, e.g. baseball's "
        '"18 Girodo" and "18 Heck". A surname is a parsed '
        "FIELD, not a vocabulary token, so it is not "
        "validated — check the `how` column reports it.",
    )
    ap.add_argument(
        "--helmet-left",
        action="store_true",
        help="show the left-helmet inset (sides differ)",
    )
    ap.add_argument("--out", default="out/composed.png")
    ap.add_argument(
        "--json",
        metavar="PATH",
        help="also write a machine-readable result: every placement, "
        "the file chosen, the tokens and number it carries, and "
        "how far its ARTWORK runs past the canvas. Written even "
        "when a required placement is missing.",
    )
    ap.add_argument(
        "--pictures",
        metavar="DIR",
        help="also save the web pictures, as DIR/{fingerprint}/{size}.webp",
    )
    ap.add_argument("--diff", help="hand-made composite to compare against")
    args = ap.parse_args()

    composer = Composer(root, args.sport)
    tpl = composer.template(args.view)
    elements = {
        1: {s: getattr(args, s) for s in SLOTS if getattr(args, s)},
        2: {s: getattr(args, f"{s}2") for s in SLOTS if getattr(args, f"{s}2")},
    }
    for pair in args.element:
        if "=" not in pair:
            sys.exit(f"--element expects SLOT=NAME, got {pair!r}")
        k, v = pair.split("=", 1)
        k = k.strip()
        u = 1
        if k.endswith("2") and k[:-1] in SLOTS:
            k, u = k[:-1], 2
        elements[u][k] = v.strip()

    # Per-uniform number, tokens and player. Uniform 2 falls back to
    # uniform 1's where not given, so a combo of the same kit in two
    # colourways needs only the element names.
    number = {1: args.number, 2: args.number2 or args.number}
    want = {1: set(args.want), 2: set(args.want2) or set(args.want)}
    player = {1: args.player, 2: args.player2 or args.player}
    unknown = (want[1] | want[2]) - set(composer.vocab[0])
    if unknown:
        sys.exit(f"Unknown token(s): {', '.join(sorted(unknown))}\nNot in configs/modifiers_{args.sport}.yaml")

    need = {
        (p.get("uniform", 1), p["slot"]) for p in tpl["placements"] if p.get("requirement", "required") == "required"
    }
    absent = sorted((u, s) for u, s in need if s not in elements[u])
    if absent:
        hint = ", ".join(f"--{s}{'2' if u == 2 else ''}" for u, s in absent)
        uniforms = sorted({u for u, _ in need})
        sys.exit(
            f"Template '{args.view}' needs "
            f"{'TWO uniforms' if 2 in uniforms else 'these slots'}: "
            + ", ".join(f"--{s}{'2' if u == 2 else ''}" for u, s in sorted(need))
            + f"\nNot supplied: {hint}"
        )

    kits = {u: Kit(elements[u], number[u], player[u], want[u]) for u in (1, 2)}
    plan = composer.plan(args.team, args.view, kits, args.season, args.helmet_left)
    canvas = draw(plan)
    W, H = plan.canvas

    two = any(p.get("uniform", 1) == 2 for p in tpl["placements"])
    print(
        f"{W} x {H}  team={args.team}  number={args.number or '-'}"
        + (f"  season={args.season} ({plan.shell or 'no shell rule'})" if args.season is not None else "")
        + (f"  |  uniform 2 number={number[2] or '-'}" if two else "")
        + "\n"
    )
    print_plan(plan)
    missing = plan.missing
    record = [p for p in plan.placements if p["status"] in ("placed", "missing", "skipped")]

    def dump(written):
        """Write the --json result if one was asked for; `written` says whether the PNG was saved."""
        if not args.json:
            return
        jp = Path(args.json)
        jp.parent.mkdir(parents=True, exist_ok=True)
        jp.write_text(
            json.dumps(
                {
                    "sport": args.sport,
                    "view": args.view,
                    "team": args.team,
                    "season": args.season,
                    "shell_rule": plan.shell,
                    "canvas": [W, H],
                    "output": str(args.out) if written else None,
                    "fingerprint": fingerprint(plan) if written else None,
                    "missing": [{"label": label, "reason": reason} for label, reason in missing],
                    "placements": record,
                },
                indent=2,
            )
        )

    if missing:
        print(f"\n!! {len(missing)} required placements unresolved:")
        for label, why in missing:
            print(f"   {label}: {why}")
        dump(False)
        sys.exit(1)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out, dpi=(DPI, DPI))
    dump(True)
    print(f"\nWrote {out}")
    if args.pictures:
        for f in save_pictures(canvas, Path(args.pictures) / fingerprint(plan)):
            print(f"Wrote {f}")

    if args.diff:
        ref_path = Path(args.diff)
        if not ref_path.is_file():
            sys.exit(f"Reference not found: {ref_path}")
        with Image.open(ref_path) as raw, raw.convert("RGBA") as ref:
            print(f"\nreference {ref.size}  composed {canvas.size}")
            if ref.size != canvas.size:
                print("  sizes differ — scaling reference to compare")
                ref = ref.resize(canvas.size, Image.Resampling.LANCZOS)
            import numpy as np

            a = np.array(canvas).astype(int)
            b = np.array(ref).astype(int)
            ink = (a[..., 3] > 20) | (b[..., 3] > 20)
            diff = (np.abs(a[..., :3] - b[..., :3]).sum(axis=2) > 40) & ink
            pct = 100 * diff.sum() / max(ink.sum(), 1)
            print(f"  differing pixels: {diff.sum():,} of {ink.sum():,} inked ({pct:.2f}%)")
            ys, xs = np.nonzero(diff)
            if len(xs):
                print(f"  differences span x {xs.min()}-{xs.max()}, y {ys.min()}-{ys.max()}")
                Image.fromarray((diff * 255).astype("uint8")).save(out.with_name(out.stem + "-diff.png"))
                print(f"  wrote {out.with_name(out.stem + '-diff.png')}")


if __name__ == "__main__":
    main()
