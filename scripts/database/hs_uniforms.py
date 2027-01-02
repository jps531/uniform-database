#!/usr/bin/env python3
"""
Record what each legacy program wore in each game: the legacy database's uniform rows, mapped to elements.

    uv run scripts/database/hs_uniforms.py check --dump DIR            # map every game; writes nothing
    uv run scripts/database/hs_uniforms.py load --dump DIR             # dry run against the database
    uv run scripts/database/hs_uniforms.py load --dump DIR --apply     # write
    uv run scripts/database/hs_uniforms.py check --dump DIR --config configs/imports/cfb_uniforms.yaml
    uv run scripts/database/hs_uniforms.py check --dump DIR --config configs/imports/cbb_uniforms.yaml

WHAT. The legacy database gives each game a combination (`comboID`) of a
helmet, a jersey and pants row. The mapping config (--config; by default
configs/imports/hs_uniforms.yaml, Raleigh and Taylorsville;
cfb_uniforms.yaml is Southern Miss) maps each of those rows to the
elements it stands for; a game takes, for each, the listed element with
the latest first year no later than its season. The three elements a game
ends up with are its combination: one `combinations` row per program and
set of elements, however many legacy combinations or games it came from.
A config's `legacy` describes a sport whose dump is one table of whole
uniforms instead (men's basketball, cbb_uniforms.yaml: each game names a
`uniform` row, mapped once per slot), and `seasons: academic` one whose
seasons span two years (`19-2020` begins in 2019, and its elements are
2020's).

A program the legacy database lacks (Southern Miss baseball,
usm_baseball_uniforms.yaml) has no `schema`: its config names its `slots`
and lists what it wore in each of its `games`, from its owner's own
records, one element per slot. `files` says which drawing an element's
games show, by season, game or the patch worn; the last rule that fits wins,
view by view, so a helmet's back and front can each have their own. Such a config needs no
--dump.

A soccer program that lists its games also gives its goalkeepers' kits in a
`keeper` section, with its own `numbers`, `files`, `patches`, `games` and
`unconfirmed`, checked the same way; a game it leaves out has a keeper's kit
that isn't known. It loads into `appearance_keepers`, each kit with the
number and player its rules give it. A volleyball program gives its
libero's jersey the same way, in a `libero` section, into the same table.

NUMBERS. A program's `numbers` rules (see hs_uniforms.yaml) give each game
a number and, where known, its player: the narrowest rule that covers the
game, of game, combination, jersey, seasons and the program's default. They
load into `number_rules`, and the view `appearance_numbers` applies them;
the report lists each rule's games, and any piece that has neither its
game's number drawn nor an unnumbered file.

One table's rows can each be one event's uniform, so a jersey row may name
the `patches` its games wear (baseball's College World Series rows). The
two games of a doubleheader are told apart by the dump's `dh`: a game rule
gives `2017-06-05 game 2`.

A row may also be `held` (a throwback, or a piece kept on after a newer one
was drawn), name a `file` its games show (`appearance_files`), and a
program may give `files` rules, as one listing its games does (a row's own
`file` wins), list season `patches` and set `event_patches` (from the
season `event_patches_from`, if given), which put patches on games (`appearance_tokens`): see cfb_uniforms.yaml.

A game played since the dump was taken goes in the program's `later`, by its
date (with ` game 2` for a doubleheader's second): the legacy row worn, as
the dump's games name one (`2026-12-28: 116`), so its elements, number,
player and drawing are that row's. It is found in the database by its date,
having no legacy row of its own; one the dump turns out to have stops the
import.

A program's `unconfirmed` lists the games whose uniform isn't certain, each
group with its `reason` (`appearances.unconfirmed_reason`): no photo or video
of them was found, and the uniform is the likeliest.

CHECKS. Every helmet, jersey and pants row of the dump with a name must be
mapped, and every mapped row must exist; every element named must be in
the inventory, and must be taken by some game; a file named must be drawn;
every game, combination or jersey number rule must give some game its
number, and no two rules of one scope may cover the same season; every patch must be a patch or variation in the vocabulary and land on some
game; every `unconfirmed` game must be one of the program's, listed once;
every game must find an element for each slot; and no game may take
an element when a newer one of the same colorway, finish, design and
sequence was out by its season, unless its row is held. Anything off stops
the import and is listed, with every other problem.

LOAD. One transaction, after hs_games.py and elements.py have loaded the
games and elements. Combinations are matched by their elements, so the load
can run again. Each legacy game's tracked team gets its combination, found
through the game's `legacy_rows` row; a legacy game not in the database
(after hs_football.yaml's `engine_through`, or left out by decision) is counted,
not written. Every helmet, jersey, pants and combination row gets a
`legacy_rows` row: its element or combination, the first by season where
it was split, with the split in its notes. A combination of these programs
that nothing points at any more is deleted. The patches, shown files and
unconfirmed reason of every appearance it gives a combination are its own: a
rerun replaces them.
Without --apply the
transaction is rolled back after the counts are printed. The database is
DATABASE_URL, or --database-url.

The dump folder (`--dump`) is the legacy database's mysqldump files, which
stay on the Mac.
"""

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))

import common  # noqa: E402
import elements  # noqa: E402
import legacy_dump  # noqa: E402
from pg import PICTURES, Problems, connect, database_url, one  # noqa: E402

CONFIG = Path("configs/imports/hs_uniforms.yaml")
# Football's legacy layout, the default: slot: (id column, name column, image column) of the slot's own table,
# and a combination table naming one row of each, which each game names.
LEGACY = {
    "helmet": ("helmetID", "hName", "hImage"),
    "jersey": ("jerseyID", "jName", "jImage"),
    "pants": ("pantsID", "pName", "pImage"),
}
LATER = re.compile(r"\d{4}-\d\d-\d\d( game \d)?")  # a game played since the dump: its date
COMBINATION = ("combination", "comboID", "cName", "cImage")
KIND = ("colorway", "finish", "design", "sequence")
BESIDE = (
    "keeper",
    "libero",
)  # the section for the kit worn beside the team's: soccer's goalkeeper, volleyball's libero
FALL = ("football", "soccer", "volleyball")  # a season is the fall's, with the games after New Year's


# ------------------------------------------------------------------ config


def layout(cfg: dict) -> dict:
    """The legacy database's layout: {"slots": {slot: (table, id, name, image columns)}, "combination", "game"}.

    By default football's: a table per slot (`helmet`, `jersey`, `pants`)
    and a `combination` table naming one row of each, which each game names
    by `comboID`. A config's `legacy` (slots, table, id, name, image) says a
    sport's dump is one table instead, each of whose rows is a whole uniform
    that each game names by its id: men's basketball's `uniform`. Each slot
    then maps that table's rows, and `combination` is None.
    """
    spec = cfg.get("legacy")
    if cfg.get("slots"):
        if spec is not None or "jersey" not in cfg["slots"]:
            raise Problems(["`slots`: a jersey among them, and no `legacy`: it is for programs the dump lacks."])
        return {"slots": dict.fromkeys(cfg["slots"]), "combination": None, "game": None}
    if spec is None:
        return {"slots": {s: (s, *cols) for s, cols in LEGACY.items()}, "combination": COMBINATION, "game": "comboID"}
    keys = {"slots", "table", "id", "name", "image"}
    if not isinstance(spec, dict) or set(spec) != keys or not spec["slots"] or "jersey" not in spec["slots"]:
        raise Problems(["`legacy`: give slots (a jersey among them), and the table, id, name and image columns."])
    cols = (spec["table"], spec["id"], spec["name"], spec["image"])
    return {"slots": {s: cols for s in spec["slots"]}, "combination": None, "game": spec["id"]}


def season(yr, academic: bool) -> int:
    """A legacy season as the year it began: football's year as is; an academic `19-2020` as 2019."""
    return int(str(yr).split("-")[1]) - 1 if academic else yr


def entry(value) -> dict | None:
    """One row's mapping as {"elements", "held", "file", "by_game", "number", "player", "patches"}: from a list of names, or a dict with those keys; None if malformed.

    `held` lets a game wear the row's element after a newer one of its kind
    was out (a throwback, or a piece kept on); `file` is the file (its
    name, without .png) each of the row's games shows in every view drawn
    with it (`appearance_files`): one bowl's drawing where an element has two;
    or a list, in order, each file for the views it is drawn in that no
    earlier one has taken (a patched front, then a plain or lettered back);
    `by_game` maps a game's date to the listed element it takes, where the
    newest listed by its season isn't it: any older piece can come back in
    any later game (with `held`). A jersey row may give the `number` (text)
    and `player` its games show, where one row is one player's uniform (men's
    basketball); `row_rules` turns them into number rules. A jersey row's
    `patches` are the tokens its games wear, where the row is one event's
    uniform (baseball's `2019 cws maroon 85`).
    """
    if isinstance(value, list):
        value = {"elements": value}
    if not isinstance(value, dict) or not set(value) <= {
        "elements",
        "held",
        "file",
        "by_game",
        "number",
        "player",
        "patches",
    }:
        return None
    patches = value.get("patches") or []
    if not isinstance(patches, list) or not all(isinstance(t, str) for t in patches):
        return None
    number, player = value.get("number"), value.get("player")
    if not (number is None or isinstance(number, str) and number) or not (
        player is None or isinstance(player, str) and player
    ):
        return None
    if player is not None and number is None:
        return None
    names, held, file = value.get("elements"), value.get("held", False), value.get("file")
    by_game = value.get("by_game") or {}
    if not isinstance(names, list) or not names or not all(isinstance(n, str) for n in names):
        return None
    if isinstance(file, str):
        file = [file]
    if not isinstance(held, bool) or not (
        file is None or isinstance(file, list) and file and all(isinstance(f, str) and f for f in file)
    ):
        return None
    if not isinstance(by_game, dict) or not all(
        not isinstance(d, (int, float, bool)) and n in names for d, n in by_game.items()
    ):
        return None
    return {"elements": names, "held": held, "file": file, "by_game": {str(d): n for d, n in by_game.items()},
            "number": number, "player": player, "patches": patches}  # fmt: skip


SCOPES = ("game", "combination", "jersey", "season", "program")


def number_rule(value, slots: int = len(LEGACY)) -> dict | None:
    """One `numbers` rule, normalized; None if malformed.

    {number, player?, seasons?, jersey? | combination? | game?}: `number` is
    text (quote it: `"08"`); `seasons` a season or [first, last], either end
    null for open; `jersey` a jersey element's name; `combination` its
    [helmet, jersey, pants] element names; `game` the date of one game, with
    no seasons. Its scope is the narrowest it names: game, combination,
    jersey, season (seasons alone) or program (nothing). A combination names
    one element per slot (`slots` of them), in the config's slot order.
    """
    keys = {"number", "player", "seasons", "jersey", "combination", "game"}
    if not isinstance(value, dict) or not set(value) <= keys:
        return None
    number, player, seasons = value.get("number"), value.get("player"), value.get("seasons")
    if not isinstance(number, str) or not number or not (player is None or isinstance(player, str) and player):
        return None
    if isinstance(seasons, int) and not isinstance(seasons, bool):
        seasons = [seasons, seasons]
    if seasons is not None and not (
        isinstance(seasons, list) and len(seasons) == 2 and all(y is None or isinstance(y, int) for y in seasons)
    ):
        return None
    first, last = seasons or (None, None)
    if first is not None and last is not None and first > last:
        return None
    named = [k for k in ("game", "combination", "jersey") if k in value]
    if len(named) > 1 or ("game" in value and seasons is not None):
        return None
    combination = value.get("combination")
    if combination is not None and not (
        isinstance(combination, list) and len(combination) == slots and all(isinstance(n, str) for n in combination)
    ):
        return None
    if "jersey" in value and not isinstance(value["jersey"], str):
        return None
    scope = named[0] if named else ("season" if seasons is not None else "program")
    return {
        "number": number, "player": player, "first": first, "last": last, "scope": scope,
        "jersey": value.get("jersey"), "combination": tuple(combination) if combination else None,
        "game": str(value["game"]) if "game" in value else None,
    }  # fmt: skip


def unconfirmed_games(value) -> list | None:
    """A program's `unconfirmed` as [(game day, reason), …]; None if malformed.

    A list of {games, reason}: `games` the dates of games whose uniform isn't
    certain (a doubleheader's as `2011-02-19 game 1`), `reason` why, and what
    the uniform given is based on.
    """
    out = []
    if not isinstance(value, list):
        return None
    for group in value:
        if not isinstance(group, dict) or set(group) != {"games", "reason"}:
            return None
        days, reason = group["games"], group["reason"]
        if not isinstance(days, list) or not days or not isinstance(reason, str) or not reason.strip():
            return None
        out += [(str(day), reason.strip()) for day in days]
    return out


def file_rules(who: str, rules: list, slots: list) -> tuple:
    """(A program's `files` rules, normalized; [what is wrong with them]).

    A rule is {element, file, slot?, seasons?, games?, patch?}: the file, or
    the files in order as a row's `file` gives them, that the element's games
    show in those seasons ([first, last], either end null for open), on those
    days, or wearing that patch. `fitting_files` applies them.
    """
    out, wrong = [], []
    for rule in rules:
        stems = rule.get("file")
        stems = [stems] if isinstance(stems, str) else stems
        seasons = rule.get("seasons")
        if (
            not set(rule) <= {"element", "file", "slot", "seasons", "games", "patch"}
            or not isinstance(rule.get("element"), str)
            or not (isinstance(stems, list) and stems)
            or rule.get("slot", "jersey") not in slots
            or not (
                seasons is None
                or isinstance(seasons, list)
                and len(seasons) == 2
                and all(y is None or isinstance(y, int) for y in seasons)
            )
        ):
            wrong.append(f"{who} files {rule}: give an element and file, and optionally slot, seasons, games, patch.")
            continue
        days = {str(d) for d in rule["games"]} if "games" in rule else None
        out.append({"slot": "jersey", "seasons": None, "patch": None, **rule, "file": stems, "games": days})
    return out, wrong


def worn_program(program: dict, slots: list) -> dict:
    """A program listing its own `games`, checked: its number rules, games, `files` and `patches`.

    `games` maps a game's day (`2021-05-27 game 1` in a doubleheader) to
    its element names, one per slot in the config's order. `files` are
    `file_rules`. A `patches` rule is {token, games, slot?}.
    """
    team, wrong = program["team"], []
    rules = [number_rule(r, len(slots)) for r in program.get("numbers") or []]
    if None in rules:
        wrong.append(f"{team} numbers: a rule is malformed (see number_rule).")
    games = {str(day): names for day, names in (program.get("games") or {}).items()}
    wrong += [
        f"{team} {day}: give one element per slot ({', '.join(slots)})."
        for day, names in games.items()
        if not (isinstance(names, list) and len(names) == len(slots) and all(isinstance(n, str) for n in names))
    ]
    files, bad = file_rules(team, program.get("files") or [], slots)
    wrong += bad
    patches = []
    for rule in program.get("patches") or []:
        if not {"token", "games"} <= set(rule) <= {"token", "games", "slot"} or rule.get("slot", "jersey") not in slots:
            wrong.append(f"{team} patch {rule}: give a token and its games, and optionally a slot.")
            continue
        patches.append({"slot": "jersey", **rule, "games": [str(d) for d in rule["games"]]})
    unconfirmed = unconfirmed_games(program.get("unconfirmed") or [])
    if unconfirmed is None:
        wrong.append(f"{team} unconfirmed: list groups of games (their dates) and a reason.")
    if wrong:
        raise Problems(wrong)
    beside = next((section for section in BESIDE if program.get(section)), None)
    keeper = program.get(beside)
    return {**program, "numbers": rules, "games": games, "files": files, "patches": patches,
            "unconfirmed": unconfirmed, "beside": beside, "keeper": worn_program({**keeper, "team": team}, slots) if keeper else None}  # fmt: skip


def load_config(root: Path, path: Path = CONFIG) -> dict:
    """The mapping config at `path`, each slot's map normalized by `entry` and each program's patches checked.

    `seasons: academic` says a season spans two years (`19-2020`): it is
    the year it began, as the database keys it, and an element's first year
    is the year a season ends (`2020 White` is first worn in 2019-20).
    """
    cfg = common.load_yaml(root / path)
    cfg["layout"] = lay = layout(cfg)
    slots = list(lay["slots"])
    if cfg.get("seasons") not in (None, "academic"):
        raise Problems(["`seasons`: leave it out, or give `academic`."])
    if lay["game"] is None:
        cfg["programs"] = [worn_program(p, slots) for p in cfg["programs"]]
        return cfg
    for program in cfg["programs"]:
        for slot in slots:
            mapping = {}
            for legacy_id, value in (program.get(slot) or {}).items():
                mapping[legacy_id] = entry(value)
                if not isinstance(legacy_id, int) or mapping[legacy_id] is None:
                    raise Problems(
                        [f"{program['schema']} {slot} {legacy_id!r}: map a legacy id to a list of element names, "
                         "or to {elements, held, file, by_game, number, player, patches}."]
                    )  # fmt: skip
            program[slot] = mapping
        for key, what in (("number", "a number"), ("patches", "patches")):
            if given := sorted(i for slot in slots if slot != "jersey" for i, m in program[slot].items() if m[key]):
                raise Problems([f"{program['schema']}: only a jersey row gives {what} ({', '.join(map(str, given))})."])
        rules = [number_rule(r, len(slots)) for r in program.get("numbers") or []]
        if bad := [r for r, n in zip(program.get("numbers") or [], rules, strict=True) if n is None]:
            raise Problems(
                [f"{program['schema']} number rule {r}: give a quoted number, and optionally a player, seasons "
                 f"(a season or [first, last]), and one of jersey, combination [{', '.join(slots)}] or game (a date, "
                 "with no seasons)." for r in bad]
            )  # fmt: skip
        program["numbers"] = rules
        program["unconfirmed"] = unconfirmed_games(program.get("unconfirmed") or [])
        if program["unconfirmed"] is None:
            raise Problems([f"{program['schema']} unconfirmed: list groups of games (their dates) and a reason."])
        program["later"] = {str(day): row for day, row in (program.get("later") or {}).items()}
        if bad := [d for d, row in program["later"].items() if not LATER.fullmatch(d) or type(row) is not int]:
            raise Problems([f"{program['schema']} later {d}: give a date and the legacy row worn." for d in bad])
        program["files"], wrong = file_rules(program["schema"], program.get("files") or [], slots)
        if wrong:
            raise Problems(wrong)
        program["patches"] = program.get("patches") or []
        for rule in program["patches"]:
            seasons = rule.get("seasons")
            if (
                not isinstance(rule.get("token"), str)
                or not (isinstance(seasons, list) and len(seasons) == 2 and all(isinstance(y, int) for y in seasons))
                or rule.get("slot", "jersey") not in slots
                or not set(rule) <= {"token", "seasons", "slot", "drawn", "elements", "from", "to"}
                or not isinstance(rule.get("elements", []), list)
                or not all(re.fullmatch(r"\d{4}-\d\d-\d\d", str(rule.get(k, "2000-01-01"))) for k in ("from", "to"))
            ):
                raise Problems([f"{program['schema']} patch {rule}: give a token, seasons [first, last], "
                                "and optionally a slot, drawn, elements (a list), and from and to (days)."])  # fmt: skip
        if program.get("event_patches") not in (None, *slots):
            raise Problems([f"{program['schema']} event_patches: name a slot ({', '.join(slots)})."])
        since = program.get("event_patches_from")
        if since is not None and (not isinstance(since, int) or isinstance(since, bool)):
            raise Problems([f"{program['schema']} event_patches_from: give a season (a year)."])
    return cfg


# ------------------------------------------------------------------ building


def pick(names: list, known: dict, year: int):
    """The listed element with the latest first year no later than `year`, or None."""
    fits = [n for n in names if known[n]["first_year"] is not None and known[n]["first_year"] <= year]
    return max(fits, key=lambda n: known[n]["first_year"]) if fits else None


def newer(name: str, known: dict, year: int) -> list:
    """Elements of the same colorway, finish, design and sequence as `name`, first worn after it and by `year`."""
    e = known[name]
    return sorted(
        n
        for n, o in known.items()
        if tuple(o[k] for k in KIND) == tuple(e[k] for k in KIND)
        and o["first_year"] is not None
        and e["first_year"] < o["first_year"] <= year
    )


def game_day(g: dict) -> str:
    """A legacy game's date, with its number in a doubleheader (`dh`, baseball's): `2017-06-05 game 2`."""
    return f"{g['gameday']} game {g['dh']}" if g.get("dh") else str(g["gameday"])


def later_games(program: dict, column: str, academic: bool) -> list:
    """The program's `later` games as rows of the dump's game table, with no `gameID`; `column` names the row worn.

    A season that spans two years begins by July; another sport's January
    game (a bowl) is the season's before.
    """
    out = []
    for when, row in program["later"].items():
        day, _, number = when.partition(" game ")
        year, month = int(day[:4]), int(day[5:7])
        start = year - (month < 7 if academic else month == 1)
        yr = f"{start % 100:02d}-{start + 1}" if academic else start
        out.append({"gameID": None, "yr": yr, "gameday": day, "dh": int(number) if number else None, column: row})
    return out


def postseason(g: dict) -> bool:
    """Whether a legacy game's `location` names a tournament (`secT`, `ncaaCWS`, `nit`, `wnit`), not a home or road game."""
    return str(g.get("location") or "").startswith(("secT", "ncaa", "nit", "wnit"))


def spans(worn: list) -> list:
    """[(key, first season, last season, games), …] from [(season, key), …], ordered by first season."""
    out = {}
    for year, key in worn:
        first, last, n = out.get(key, (year, year, 0))
        out[key] = (min(first, year), max(last, year), n + 1)
    return sorted(((k, *v) for k, v in out.items()), key=lambda s: (s[1], str(s[0])))


def shown_files(matches: list) -> list:
    """The files of each list in turn, for the views no earlier list has taken."""
    files = []
    for found in matches:
        taken = {f["viewpoint"] for f in files}
        files += [f for f in found if f["viewpoint"] not in taken]
    return files


def fitting_files(rules: list, by_element: dict, element: tuple, year: int, day: str, worn: set) -> tuple:
    """(The files `rules` choose for an element in one game, {the rules that chose one}).

    `element` is its (team, sport, slot, name), `worn` the game's (slot,
    patch) pairs. The last rule that fits wins, view by view: a helmet's back
    and its front can each have their own.
    """
    _, _, slot, name = element
    files, used = [], set()
    for n, r in reversed(list(enumerate(rules))):
        first, last = r["seasons"] or (None, None)
        if (
            (r["slot"], r["element"]) != (slot, name)
            or (first is not None and year < first)
            or (last is not None and year > last)
            or (r["games"] is not None and day not in r["games"])
            or (r["patch"] is not None and (slot, r["patch"]) not in worn)
        ):
            continue
        more = shown_files([files, *(named(by_element, element, stem) for stem in r["file"])])
        if len(more) > len(files):
            used.add(n)
        files = more
    return files, used


def file_problems(who: str, rules: list, by_element: dict, team: str, sport: str, used: set, days: set) -> list:
    """What is wrong with `files` rules once their games are built: a file not drawn, a day with no game, a rule no game shows."""
    undrawn = {
        (n, stem)
        for n, r in enumerate(rules)
        for stem in r["file"]
        if not named(by_element, (team, sport, r["slot"], r["element"]), stem)
    }
    problems = [
        f"{who} {rules[n]['slot']} {rules[n]['element']!r} has no file {stem!r}." for n, stem in sorted(undrawn)
    ]
    problems += [
        f"{who} files {r['element']} {r['file'][0]!r}: no game on {day}."
        for r in rules
        for day in sorted((r["games"] or set()) - days)
    ]
    return problems + [
        f"{who} files {r['element']} {r['file'][0]!r}: no game shows it."
        for n, r in enumerate(rules)
        if n not in used and not any((n, stem) in undrawn for stem in r["file"])
    ]


def build_worn(program: dict, slots: list, sport: str, known: dict, by_element: dict, patches: set) -> tuple:
    """(What the load writes for a program that lists its own games, [problems])."""
    team, problems, games = program["team"], [], []
    used_files, dated = set(), {}
    for rule in program["patches"]:
        if rule["token"] not in patches:
            problems.append(f"{team} patch {rule['token']!r} is not a {sport} patch or variation in the vocabulary.")
        problems += [
            f"{team} patch {rule['token']}: no game on {d}." for d in rule["games"] if d not in program["games"]
        ]
        for day in rule["games"]:
            dated.setdefault(day, set()).add((rule["slot"], rule["token"]))
    for day, names in sorted(program["games"].items()):
        year = int(day[:4]) - (sport in FALL and int(day[5:7]) < 7)
        if bad := [(s, e) for s, e in zip(slots, names, strict=True) if e not in known[s]]:
            problems += [f"{team} {day}: {e!r} is not a {team} {s} element in the inventory." for s, e in bad]
            continue
        worn, shown = dated.get(day, set()), []
        for slot, name in zip(slots, names, strict=True):
            found, chose = fitting_files(program["files"], by_element, (team, sport, slot, name), year, day, worn)
            used_files |= chose
            shown += [(slot, f["viewpoint"], f["path"]) for f in found]
        rule = number_for(program["numbers"], tuple(names), year, day, slots.index("jersey"))
        said = program["numbers"][rule] if rule is not None else {}
        games.append(
            {"id": None, "year": year, "date": day, "elements": tuple(names), "patches": sorted(worn),
             "files": sorted(shown), "rule": rule, "number": said.get("number"), "player": said.get("player"),
             "unconfirmed": dict(program["unconfirmed"]).get(day)}
        )  # fmt: skip
    problems += file_problems(team, program["files"], by_element, team, sport, used_files, set(program["games"]))
    problems += [f"{team} unconfirmed {d}: no game was played then." for d, _ in program["unconfirmed"] if d not in program["games"]]  # fmt: skip
    problems += rule_problems(team, program["numbers"], games)
    keeper = None
    if program["keeper"]:
        keeper, wrong = build_worn(program["keeper"], slots, sport, known, by_element, patches)
        label = program["beside"].title()
        problems += [f"{label}: {line}" for line in wrong]
        stray = sorted(set(program["keeper"]["games"]) - set(program["games"]))
        problems += [f"{label}: {team} {day}: the team has no uniform listed that day." for day in stray]
    return {
        "team": team,
        "keeper": keeper,
        "beside": program["beside"],
        "schema": None,
        "event_patches": None,
        "event_patches_from": None,
        "games": games,
        "combinations": sorted({g["elements"] for g in games}),
        "numbers": program["numbers"],
        "unshown": unshown(games, by_element, team, sport, slots),
        "legacy_rows": [],
    }, problems


def build(root: Path, dump: Path | None, inventory: Path, config: Path = CONFIG) -> dict:
    """Everything the load writes: {"programs": […]}; raises Problems if any row, element, file, patch or game doesn't map."""
    cfg = load_config(root, config)
    sport, lay = cfg["sport"], cfg["layout"]
    slots, academic = list(lay["slots"]), cfg.get("seasons") == "academic"
    inv = elements.build(root, inventory)
    found = inv["elements"]
    patches = {row[1] for row in inv["tokens"].get(sport, []) if row[4] in elements.FILE_SCOPES}
    drawn = {}
    for f in inv["files"]:
        drawn.setdefault(f["element"], set()).update(f["patches"])
    by_element = {}
    for f in inv["files"]:
        if f["tree"] == "uniform":
            by_element.setdefault(f["element"], []).append(f)
    problems, programs = [], []
    for program in cfg["programs"]:
        team, schema = program["team"], program.get("schema")
        known = {
            slot: {name: e for (t, s, sl, name), e in found.items() if (t, s, sl) == (team, sport, slot)}
            for slot in slots
        }
        if lay["game"] is None:
            worn, wrong = build_worn(program, slots, sport, known, by_element, patches)
            programs.append(worn)
            problems += wrong
            continue
        if dump is None:
            raise Problems([f"{schema}: give the legacy dump's folder with --dump."])
        legacy = legacy_dump.read_schema(dump, schema)
        in_dump = {game_day(g) for g in legacy["game"]}
        problems += [f"{schema} later {d}: the dump has that game." for d in program["later"] if d in in_dump]
        legacy["game"] = [*legacy["game"], *later_games(program, lay["game"], academic)]
        rows = {slot: {r[lay["slots"][slot][1]]: r for r in legacy[lay["slots"][slot][0]]} for slot in slots}
        empty = {slot: {i for i, r in rows[slot].items() if r[lay["slots"][slot][2]] is None} for slot in slots}
        if lay["combination"] is None:  # a row no game names is a combination never worn: it needn't be mapped
            named_rows = {g[lay["game"]] for g in legacy["game"]}
            empty = {slot: empty[slot] | (set(rows[slot]) - named_rows) for slot in slots}
        before = len(problems)
        for slot, mapping in ((s, program[s]) for s in slots):
            problems += [f"{schema} {slot} {i} ({rows[slot][i][lay['slots'][slot][2]]!r}) is not mapped." for i in sorted(set(rows[slot]) - set(mapping) - empty[slot])]  # fmt: skip
            problems += [f"{schema} {slot} {i} is mapped, but the legacy database has no such row." for i in sorted(set(mapping) - set(rows[slot]))]  # fmt: skip
            problems += [
                f"{schema} {slot} {i}: {name!r} is not a {team} {slot} element in the inventory."
                for i, m in sorted(mapping.items())
                for name in m["elements"]
                if name not in known[slot]
            ]
            problems += [
                f"{schema} {slot} {i}: no element it lists has a file {stem!r}."
                for i, m in sorted(mapping.items())
                for stem in m["file"] or []
                if not any(named(by_element, (team, sport, slot, n), stem) for n in m["elements"])
            ]
        problems += [
            f"{schema} patch {rule['token']!r} is not a {sport} patch or variation in the vocabulary."
            for rule in program["patches"]
            if rule["token"] not in patches
        ]
        problems += [
            f"{schema} patch {rule['token']!r}: {name!r} is not a {team} {rule.get('slot', 'jersey')} element."
            for rule in program["patches"]
            for name in rule.get("elements") or []
            if name not in known[rule.get("slot", "jersey")]
        ]
        problems += [
            f"{schema} jersey {i}: {token!r} is not a {sport} patch or variation in the vocabulary."
            for i, m in sorted(program["jersey"].items())
            for token in m["patches"]
            if token not in patches
        ]
        problems += [
            f"{schema} number rule {r['number']}: jersey {r['jersey']!r} is not a {team} jersey element."
            for r in program["numbers"]
            if r["jersey"] and r["jersey"] not in known["jersey"]
        ]
        if len(problems) > before:
            continue
        combos = {c[COMBINATION[1]]: c for c in legacy[COMBINATION[0]]} if lay["combination"] else {}
        games, worn, used, applied, used_files = [], {}, set(), set(), set()
        for g in sorted(legacy["game"], key=lambda g: (str(g["gameday"]), g["gameID"] or 0)):
            year = season(g["yr"], academic)
            pieces = year + 1 if academic else year  # an element's first year is the year a season ends
            if lay["combination"]:
                combo = combos.get(g[lay["game"]])
                if combo is None:
                    problems.append(f"{schema} game {g['gameID']}: combination {g[lay['game']]} is not in the dump.")
                    continue
                ids, row = {slot: combo[lay["slots"][slot][1]] for slot in slots}, combo[COMBINATION[1]]
            else:
                row = g[lay["game"]]
                if row not in rows["jersey"]:
                    problems.append(
                        f"{schema} game {g['gameID']}: {lay['slots']['jersey'][0]} {row} is not in the dump."
                    )
                    continue
                ids = dict.fromkeys(slots, row)
            chosen, shown, by_row = {}, [], {}
            for slot, legacy_id in ids.items():
                name_column = lay["slots"][slot][2]
                if legacy_id not in program[slot]:
                    problems.append(f"{schema} combination {row}: {slot} {legacy_id} is not mapped.")
                    continue
                m = program[slot][legacy_id]
                name = m["by_game"].get(str(g["gameday"])) or pick(m["elements"], known[slot], pieces)
                if str(g["gameday"]) in m["by_game"]:
                    used.add((slot, legacy_id, "by_game", str(g["gameday"])))
                if name is None:
                    problems.append(
                        f"{schema} game {g['gameID']} ({g['yr']}): no element of {slot} {legacy_id} "
                        f"({rows[slot][legacy_id][name_column]!r}) was out by then."
                    )
                    continue
                if not m["held"] and (later := newer(name, known[slot], pieces)):
                    problems.append(
                        f"{schema} game {g['gameID']} ({g['yr']}): {slot} {legacy_id} takes {name!r}, "
                        f"but {', '.join(map(repr, later))} was out by then."
                    )
                chosen[slot] = name
                files = []
                for stem in m["file"] or []:
                    matches = named(by_element, (team, sport, slot, name), stem)
                    if not matches:
                        problems.append(f"{schema} game {g['gameID']} ({g['yr']}): {name!r} has no file {stem!r}.")
                    taken = {f["viewpoint"] for f in files}
                    files += [f for f in matches if f["viewpoint"] not in taken]
                by_row[slot] = files
                used.add((slot, legacy_id, name))
                worn.setdefault((slot, legacy_id), []).append((year, name))
            if len(chosen) == len(slots):
                key = tuple(chosen[s] for s in slots)
                worn.setdefault(("combination", row), []).append((year, key))
                worn_patches = []
                for n, rule in enumerate(program["patches"]):
                    slot = rule.get("slot", "jersey")
                    first, last = rule["seasons"]
                    on = (team, sport, slot, chosen[slot])
                    if (
                        first <= year <= last
                        and str(rule.get("from", "")) <= game_day(g) <= str(rule.get("to", "9999"))
                        and (not rule.get("drawn") or rule["token"] in drawn.get(on, ()))
                        and ("elements" not in rule or chosen[slot] in rule["elements"])
                    ):
                        worn_patches.append((slot, rule["token"]))
                        applied.add(n)
                worn_patches += [("jersey", token) for token in program["jersey"][ids["jersey"]]["patches"]]
                for slot, name in chosen.items():
                    ruled, chose = fitting_files(
                        program["files"], by_element, (team, sport, slot, name), year, game_day(g), set(worn_patches)
                    )
                    used_files |= chose
                    shown += [(slot, f["viewpoint"], f["path"]) for f in shown_files([by_row[slot], ruled])]
                games.append(
                    {"id": g["gameID"], "year": year, "date": game_day(g), "elements": key,
                     "postseason": postseason(g),
                     "row": program["jersey"][ids["jersey"]], "patches": sorted(set(worn_patches)), "files": sorted(shown)}
                )  # fmt: skip
        jersey = slots.index("jersey")
        program["numbers"] = program["numbers"] + row_rules(games, jersey)
        for g in games:
            g.pop("row")
            g.pop("postseason")
            by_rule = number_for(program["numbers"], g["elements"], g["year"], g["date"], jersey)
            rule = program["numbers"][by_rule] if by_rule is not None else {}
            g.update(rule=by_rule, number=rule.get("number"), player=rule.get("player"))
            g["unconfirmed"] = dict(program["unconfirmed"]).get(g["date"])
        listed, days = Counter(day for day, _ in program["unconfirmed"]), {g["date"] for g in games}
        problems += [f"{schema} unconfirmed {day}: no game was played then." for day in listed if day not in days]
        problems += [f"{schema} unconfirmed {day} is listed {n} times." for day, n in listed.items() if n > 1]
        problems += [
            f"{schema} {slot} {i}: by_game {day} is no game of this row."
            for slot in slots
            for i, m in sorted(program[slot].items())
            for day in m["by_game"]
            if (slot, i, "by_game", day) not in used
        ]
        problems += [
            f"{schema} {slot} {i}: {name!r} is listed, but no game takes it."
            for slot in slots
            for i, m in sorted(program[slot].items())
            for name in m["elements"]
            if (slot, i, name) not in used
        ]
        problems += [
            f"{schema} patch {rule['token']!r} ({rule['seasons'][0]}–{rule['seasons'][1]}) is on no game."
            for n, rule in enumerate(program["patches"])
            if n not in applied
        ]
        problems += file_problems(schema, program["files"], by_element, team, sport, used_files, days)
        problems += rule_problems(schema, program["numbers"], games)
        programs.append(
            {
                "team": team,
                "keeper": None,
                "beside": None,
                "schema": schema,
                "event_patches": program.get("event_patches"),
                "event_patches_from": program.get("event_patches_from"),
                "games": games,
                "combinations": sorted({g["elements"] for g in games}),
                "numbers": program["numbers"],
                "unshown": unshown(games, by_element, team, sport, slots),
                "legacy_rows": legacy_rows(lay, rows, combos, program, worn),
            }
        )
    if problems:
        raise Problems(problems)
    return {"sport": sport, "slots": slots, "reviewed_by": cfg.get("reviewed_by"), "programs": programs}


def legacy_rows(lay: dict, rows: dict, combos: dict, program: dict, worn: dict) -> list:
    """Every legacy row the load records, as {table, id, name, image, spans, held, kind}.

    Football's slot rows each become an element (`kind` the slot) and its
    combination rows a combination; a one-table layout's rows (basketball's
    `uniform`) are each a whole uniform, so a combination.
    """
    out = []
    if lay["combination"] is None:
        table, _, name_column, image_column = lay["slots"]["jersey"]
        for i, r in sorted(rows["jersey"].items()):
            out.append(
                {"table": table, "id": i, "name": r[name_column], "image": r[image_column], "kind": "combination",
                 "spans": spans(worn.get(("combination", i), [])), "held": i in program["jersey"] and program["jersey"][i]["held"]}
            )  # fmt: skip
        return out
    for slot, (_, _, name_column, image_column) in lay["slots"].items():
        for i, r in sorted(rows[slot].items()):
            out.append(
                {"table": slot, "id": i, "name": r[name_column], "image": r[image_column], "kind": slot,
                 "spans": spans(worn.get((slot, i), [])), "held": i in program[slot] and program[slot][i]["held"]}
            )  # fmt: skip
    _, _, name_column, image_column = lay["combination"]
    for i, c in sorted(combos.items()):
        out.append(
            {"table": "combination", "id": i, "name": c[name_column], "image": c[image_column], "kind": "combination",
             "spans": spans(worn.get(("combination", i), [])), "held": False}
        )  # fmt: skip
    return out


def row_rules(games: list, jersey: int) -> list:
    """Number rules from the jersey rows that give a `number`: few that give each of their games its number.

    The games of one jersey element in one season that all show the same
    number and player share one jersey rule, joined with the next season's
    where that continues. Where rows give one jersey in one season different
    numbers, each combination it was worn in gets a combination rule for the
    number most of its regular-season games show, and a game showing another
    gets a game rule (a postseason row's player, in a combination worn all
    year). Postseason games count only to break a tie, or where it was worn
    in no other game; still tied, each of its games gets a game rule.
    """
    groups = {}
    for g in games:
        if g["row"]["number"] is not None:
            groups.setdefault((g["elements"][jersey], g["year"]), []).append(g)
    rules, runs = [], {}

    def shown(g: dict) -> tuple:
        """The number and player a game's row gives."""
        return g["row"]["number"], g["row"]["player"]

    def span(scope: str, key, said: tuple, year: int) -> None:
        """A jersey or combination rule for `year`, joined with the same rule of the year before."""
        run = runs.get((scope, key, said))
        if run is not None and run["last"] == year - 1:
            run["last"] = year
            return
        runs[(scope, key, said)] = run = {
            "number": said[0], "player": said[1], "first": year, "last": year, "scope": scope,
            "jersey": key if scope == "jersey" else None, "combination": key if scope == "combination" else None,
            "game": None,
        }  # fmt: skip
        rules.append(run)

    for (element, year), worn in sorted(groups.items()):
        if len({shown(g) for g in worn}) == 1:
            span("jersey", element, shown(worn[0]), year)
            continue
        for key in sorted({g["elements"] for g in worn}):
            same = [g for g in worn if g["elements"] == key]
            total, regular = Counter(map(shown, same)), Counter(shown(g) for g in same if not g["postseason"])
            ranked = sorted(((regular[s], n, s) for s, n in total.items()), key=lambda r: r[:2], reverse=True)
            usual = ranked[0][2] if len(ranked) == 1 or ranked[0][:2] > ranked[1][:2] else None
            if usual is not None:
                span("combination", key, usual, year)
            rules += [
                {"number": n, "player": p, "first": None, "last": None, "scope": "game", "jersey": None,
                 "combination": None, "game": g["date"]}
                for (n, p), g in sorted(((shown(g), g) for g in same), key=lambda x: (x[0][0], x[0][1] or "", x[1]["date"]))
                if (n, p) != usual
            ]  # fmt: skip
    return rules


def number_for(rules: list, elements: tuple, year: int, day: str, jersey: int = 1) -> int | None:
    """The index of the rule giving a game its number: the narrowest scope that covers it, the first listed of a scope."""

    def covers(r):
        """Whether rule `r` covers this game."""
        if r["scope"] == "game":
            return r["game"] == day
        if not ((r["first"] is None or r["first"] <= year) and (r["last"] is None or year <= r["last"])):
            return False
        return {"combination": r["combination"] == elements, "jersey": r["jersey"] == elements[jersey]}.get(
            r["scope"], True
        )

    found = [(SCOPES.index(r["scope"]), i) for i, r in enumerate(rules) if covers(r)]
    return min(found)[1] if found else None


def rule_problems(schema: str, rules: list, games: list) -> list:
    """A game, combination or jersey rule that gives no game its number, and two rules of one scope that overlap.

    A program's or seasons rule may cover no imported game: it records the
    program's numbers, games or not (Taylorsville's 2004 games aren't in yet).
    """
    out = [
        f"{schema} number rule {r['number']} ({r['scope']}{', ' + r['game'] if r['game'] else ''}) gives no game its number."
        for i, r in enumerate(rules)
        if r["scope"] not in ("program", "season") and not any(g["rule"] == i for g in games)
    ]
    for i, a in enumerate(rules):
        for b in rules[i + 1 :]:
            same = all(a[k] == b[k] for k in ("scope", "jersey", "combination", "game"))
            apart = (a["last"] is not None and b["first"] is not None and a["last"] < b["first"]) or (
                b["last"] is not None and a["first"] is not None and b["last"] < a["first"]
            )
            if same and not apart:
                out.append(
                    f"{schema} number rules {a['number']} and {b['number']} ({a['scope']}) cover the same seasons."
                )
    return out


def unshown(games: list, by_element: dict, team: str, sport: str, slots: tuple = tuple(LEGACY)) -> list:
    """[(slot, element, number, seasons)] where a game's number isn't drawn on a piece it wore and the piece has no unnumbered file.

    Such a piece has nothing to show in that view until the number is drawn
    or the rules change; the report lists them.
    """
    out = {}
    for g in games:
        for slot, name in zip(slots, g["elements"], strict=True):
            files = by_element.get((team, sport, slot, name), [])
            numbers = {f["number"] for f in files if f["number"]}
            if not numbers or g["number"] in numbers or any(f["number"] is None for f in files):
                continue
            out.setdefault((slot, name, g["number"]), set()).add(g["year"])
    return [
        (s, n, num, sorted(y))
        for (s, n, num), y in sorted(out.items(), key=lambda kv: (kv[0][0], kv[0][1], str(kv[0][2])))
    ]


def named(by_element: dict, element: tuple, stem: str) -> list:
    """The element's files named `stem` (without .png), one per view."""
    return one_per_view([f for f in by_element.get(element, []) if Path(f["path"]).stem == stem])


def one_per_view(files: list) -> list:
    """`files` kept only where each is the one of its view, in view order."""
    views = Counter(f["viewpoint"] for f in files)
    return sorted((f for f in files if views[f["viewpoint"]] == 1), key=lambda f: f["viewpoint"])


def label(key) -> str:
    """A span's key as text: an element name, or a combination's elements joined by ' / '."""
    return " / ".join(key) if isinstance(key, tuple) else key


def split_note(row: dict) -> str | None:
    """A legacy row worn as more than one element or combination: which, and in which seasons."""
    if len(row["spans"]) < 2:
        return None
    parts = [f"{label(k)} {a}–{b}" if a != b else f"{label(k)} {a}" for k, a, b, _ in row["spans"]]
    return "Split by season: " + "; ".join(parts) + "."


def row_note(row: dict) -> str | None:
    """The notes a legacy row's `legacy_rows` record carries: its split, that it was held, or that nothing wears it."""
    if not row["spans"]:
        return "No game wears it."
    notes = [
        n
        for n in (split_note(row), "Held: worn after a newer element of its kind was out." if row["held"] else None)
        if n
    ]
    return " ".join(notes) or None


def report(result: dict, log=print) -> None:
    """Print what an import would write, program by program and its keepers' or liberos' kits, with each split row."""
    beside = {p["team"]: p.get("beside") for p in result["programs"]}
    for p, keeper in kits(result):
        rows = p["legacy_rows"]
        unworn = [r for r in rows if not r["spans"]]
        log(
            f"{p['team']}{f' {beside[p["team"]]}s' if keeper else ''}: {len(p['games'])} games, {len(p['combinations'])} combinations, "
            f"from {sum(1 for r in rows if r['kind'] == 'combination')} legacy combinations."
        )
        for r in rows:
            if note := split_note(r):
                log(f"  {r['table']} {r['id']} ({r['name']!r}): {note}")
        if unworn:
            log(f"  {len(unworn)} legacy row(s) no game wears: " + ", ".join(f"{r['table']} {r['id']}" for r in unworn))
        if held := [r for r in rows if r["held"]]:
            log(
                "  held (worn after a newer element of its kind): " + ", ".join(f"{r['table']} {r['id']}" for r in held)
            )
        patches = Counter(t for g in p["games"] for _, t in g["patches"])
        if patches:
            log("  season patches: " + ", ".join(f"{t} on {n} game(s)" for t, n in sorted(patches.items())))
        if shown := [g for g in p["games"] if g["files"]]:
            stems = sorted({Path(f[2]).stem for g in shown for f in g["files"]})
            log(f"  {len(shown)} game(s) show a chosen file: " + ", ".join(stems))
        if unconfirmed := [g["date"] for g in p["games"] if g["unconfirmed"]]:
            log(f"  {len(unconfirmed)} game(s) with an unconfirmed uniform: " + ", ".join(unconfirmed))
        for i, r in enumerate(p["numbers"]):
            n = sum(1 for g in p["games"] if g["rule"] == i)
            log(f"  number {r['number']}{' (' + r['player'] + ')' if r['player'] else ''}, {r['scope']}: {n} game(s).")
        for slot, name, number, years in p["unshown"]:
            what = f"no {number} drawn" if number else "no number set and every file numbered"
            log(f"  {what} on {slot} {name!r}: nothing to show in " + ", ".join(map(str, years)) + ".")
        if p["event_patches"]:
            since = f", from {p['event_patches_from']}" if p.get("event_patches_from") else ""
            log(
                f"  a game at an event wears that event's patch on its {p['event_patches']}{since}, as the load finds it."
            )


# ------------------------------------------------------------------ load


def kits(result: dict) -> list:
    """[(what was worn, whether it is the keepers')]: each program, then its keepers' kits if it has them."""
    return [
        (worn, keeper) for p in result["programs"] for worn, keeper in ((p, False), (p.get("keeper"), True)) if worn
    ]


def element_ids(cur, team: str, sport: str) -> dict:
    """{(slot, element name): id} for one team's program in `sport`."""
    cur.execute(
        "SELECT e.slot::text, e.name, e.id FROM elements e JOIN programs p ON p.id = e.program_id "
        "JOIN teams t ON t.id = p.team_id WHERE t.name = %s AND p.sport = %s",
        (team, sport),
    )
    return {(slot, name): i for slot, name, i in cur.fetchall()}


def combination_id(cur, program: int, chosen: dict, counts: dict) -> int:
    """The id of `program`'s combination of exactly these {slot: element id}, inserted if none."""
    found = one(
        cur,
        "SELECT c.id FROM combinations c WHERE c.program_id = %s AND "
        "(SELECT jsonb_object_agg(ce.slot, ce.element_id) FROM combination_elements ce WHERE ce.combination_id = c.id) "
        "= %s::jsonb ORDER BY c.id LIMIT 1",
        (program, json.dumps(chosen)),
    )
    if found is not None:
        return found
    cid = one(cur, "INSERT INTO combinations (program_id) VALUES (%s) RETURNING id", (program,))
    for slot, element in chosen.items():
        cur.execute(
            "INSERT INTO combination_elements (combination_id, slot, element_id) VALUES (%s, %s, %s)",
            (cid, slot, element),
        )
    counts["combinations inserted"] += 1
    return cid


def write_numbers(cur, program: int, rules: list, ids: dict, combos: dict, appearances: dict, counts: dict) -> None:
    """Replace the program's number rules with the config's; a game rule whose game isn't in the database is skipped."""
    cur.execute("DELETE FROM number_rules WHERE program_id = %s", (program,))
    for r in rules:
        appearance = appearances.get(r["game"]) if r["game"] else None
        if r["game"] and appearance is None:
            counts["number rules for games not in the database"] += 1
            continue
        cur.execute(
            "INSERT INTO number_rules (program_id, first_season, last_season, element_id, combination_id, "
            "appearance_id, number, player) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
            (program, r["first"], r["last"], ids[("jersey", r["jersey"])] if r["jersey"] else None,
             combos[r["combination"]] if r["combination"] else None, appearance, r["number"], r["player"]),
        )  # fmt: skip
        counts["number rules"] += 1


def game_id(cur, team: int, sport: str, schema: str | None, g: dict) -> int | None:
    """The database's game for one the import read: by its legacy row, or, without one, by the team's own date and doubleheader game."""
    if schema is not None and g["id"] is not None:
        return one(
            cur,
            "SELECT game_id FROM legacy_rows WHERE schema = %s AND \"table\" = 'game' AND legacy_id = %s",
            (schema, str(g["id"])),
        )
    day, _, number = g["date"].partition(" game ")
    return one(
        cur,
        "SELECT g.id FROM games g JOIN appearances a ON a.game_id = g.id WHERE a.team_id = %s AND g.sport = %s "
        "AND g.played_on = %s AND g.game_of_day IS NOT DISTINCT FROM %s",
        (team, sport, day, int(number) if number else None),
    )


def file_ids(cur, paths: set) -> dict:
    """{artwork path: element_files id} for those of `paths` in the database."""
    cur.execute("SELECT path, id FROM element_files WHERE path = ANY(%s)", (sorted(paths),))
    return dict(cur.fetchall())


def load(conn, result: dict) -> dict:
    """Write `result` in the caller's transaction; returns counts. Raises Problems if an element, file, token or program is missing.

    Patches: a program's season patches, and with `event_patches` the patch
    whose label is the game's event (`Hawaii Bowl`), go in
    `appearance_tokens`, and a row's chosen file in `appearance_files`. The
    import owns both for every appearance it gives a combination: a rerun
    replaces them with what the config says, so a correction to one of
    these games goes in the config. The keepers' kits, written after the
    team's, are the same: writing a game's team uniform clears its keeper's.
    """
    sport = result["sport"]
    counts = {
        "combinations inserted": 0,
        "appearances given a combination": 0,
        "keeper kits recorded": 0,
        "games not in the database": 0,
        "unconfirmed uniforms": 0,
        "patches recorded": 0,
        "files shown": 0,
        "event patches not drawn on the element": 0,
        "number rules": 0,
        "number rules for games not in the database": 0,
    }
    with conn.cursor() as cur:
        for p, keeper in kits(result):
            program = one(
                cur,
                "SELECT p.id FROM programs p JOIN teams t ON t.id = p.team_id WHERE t.name = %s AND p.sport = %s",
                (p["team"], sport),
            )
            ids = element_ids(cur, p["team"], sport)
            slots = result["slots"]
            missing = sorted({(s, n) for names in p["combinations"] for s, n in zip(slots, names, strict=True)} - set(ids))  # fmt: skip
            if program is None or missing:
                raise Problems(
                    [f"{p['team']} {sport} has no program: run hs_games.py load first."]
                    if program is None
                    else [
                        f"{p['team']} {s} {n!r} is not in the database: run elements.py load first." for s, n in missing
                    ]
                )
            paths = {f[2] for g in p["games"] for f in g["files"]}
            files = file_ids(cur, paths)
            problems = [
                f"{path}: not in the database: run elements.py load first." for path in sorted(paths - set(files))
            ]
            if problems:
                raise Problems(problems)
            combos = {}
            for key in p["combinations"]:
                chosen = {s: ids[(s, n)] for s, n in zip(slots, key, strict=True)}
                combos[key] = combination_id(cur, program, chosen, counts)
            tokens = {}
            for token in sorted({t for g in p["games"] for _, t in g["patches"]}):
                tokens[token] = one(cur, "SELECT id FROM tokens WHERE sport = %s AND token = %s", (sport, token))
                if tokens[token] is None:
                    problems.append(f"Token {token!r} ({sport}) is not in the database: run elements.py load first.")
            if problems:
                raise Problems(problems)
            team = one(cur, "SELECT id FROM teams WHERE name = %s", (p["team"],))
            appearances = {}
            for g in p["games"]:
                game = game_id(cur, team, sport, p["schema"], g)
                if game is None:
                    counts["games not in the database"] += 1
                    continue
                if keeper:
                    cur.execute(
                        "INSERT INTO appearance_keepers (appearance_id, combination_id, number, player, unconfirmed_reason) "
                        "SELECT id, %s, %s, %s, %s FROM appearances WHERE game_id = %s AND team_id = %s "
                        "RETURNING appearance_id",
                        (combos[g["elements"]], g["number"], g["player"], g["unconfirmed"], game, team),
                    )
                else:
                    cur.execute(
                        "UPDATE appearances SET combination_id = %s, unconfirmed_reason = %s "
                        "WHERE game_id = %s AND team_id = %s RETURNING id",
                        (combos[g["elements"]], g["unconfirmed"], game, team),
                    )
                appearance = cur.fetchone()
                if appearance is None:
                    continue
                counts["keeper kits recorded" if keeper else "appearances given a combination"] += 1
                counts["unconfirmed uniforms"] += g["unconfirmed"] is not None
                appearances[g["date"]] = appearance[0]
                worn = [(s, tokens[t]) for s, t in g["patches"]]
                if p["event_patches"] and g["year"] >= (p.get("event_patches_from") or g["year"]):
                    slot = p["event_patches"]
                    cur.execute(
                        "SELECT t.id FROM games g JOIN tokens t ON t.label = g.event AND t.sport = g.sport "
                        "AND t.scope = 'patch' WHERE g.id = %s",
                        (game,),
                    )
                    for (token,) in cur.fetchall():
                        worn.append((slot, token))
                        element = ids[(slot, g["elements"][slots.index(slot)])]
                        drawn = one(
                            cur,
                            "SELECT count(*) FROM element_files f JOIN element_file_tokens ft ON ft.file_id = f.id "
                            "WHERE f.element_id = %s AND ft.token_id = %s",
                            (element, token),
                        )
                        counts["event patches not drawn on the element"] += not drawn
                if not keeper:
                    for table in ("appearance_tokens", "appearance_files", "appearance_keepers"):
                        cur.execute(f"DELETE FROM {table} WHERE appearance_id = %s", (appearance[0],))
                for slot, view, path in g["files"]:
                    cur.execute(
                        "INSERT INTO appearance_files (appearance_id, keeper, slot, viewpoint, file_id) "
                        "VALUES (%s, %s, %s, %s, %s)",
                        (appearance[0], keeper, slot, view, files[path]),
                    )
                    counts["files shown"] += 1
                for slot, token in sorted(set(worn)):
                    cur.execute(
                        "INSERT INTO appearance_tokens (appearance_id, keeper, slot, token_id) VALUES (%s, %s, %s, %s)",
                        (appearance[0], keeper, slot, token),
                    )
                    counts["patches recorded"] += 1
            if keeper:  # each kit has its own number
                continue
            write_numbers(cur, program, p["numbers"], ids, combos, appearances, counts)
            for r in p["legacy_rows"]:
                first = r["spans"][0][0] if r["spans"] else None
                element = ids[(r["kind"], first)] if first and r["kind"] != "combination" else None
                combination = combos[first] if first and r["kind"] == "combination" else None
                cur.execute(
                    'INSERT INTO legacy_rows (schema, "table", legacy_id, name, image_url, element_id, combination_id, '
                    "reviewed_by, notes) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) "
                    'ON CONFLICT (schema, "table", legacy_id) DO UPDATE SET name = EXCLUDED.name, '
                    "image_url = EXCLUDED.image_url, element_id = EXCLUDED.element_id, "
                    "combination_id = EXCLUDED.combination_id, reviewed_by = EXCLUDED.reviewed_by, notes = EXCLUDED.notes",
                    (p["schema"], r["table"], str(r["id"]), r["name"], r["image"], element, combination,
                     result["reviewed_by"], row_note(r)),
                )  # fmt: skip
        cur.execute(
            "DELETE FROM combinations c WHERE c.program_id IN (SELECT p.id FROM programs p JOIN teams t ON t.id = p.team_id "
            "WHERE t.name = ANY(%s) AND p.sport = %s) "
            "AND NOT EXISTS (SELECT 1 FROM appearances a WHERE a.combination_id = c.id) "
            "AND NOT EXISTS (SELECT 1 FROM appearance_keepers k WHERE k.combination_id = c.id) "
            "AND NOT EXISTS (SELECT 1 FROM legacy_rows l WHERE l.combination_id = c.id)",
            ([p["team"] for p in result["programs"]], sport),
        )
        counts["combinations deleted"] = cur.rowcount
    return counts


# ------------------------------------------------------------------ main


def main(argv=None, connector=connect) -> int:
    """Parse arguments and run check or load; returns the exit status."""
    parser = argparse.ArgumentParser(
        description=__doc__.split("\n\n")[1], formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("command", choices=("check", "load"))
    parser.add_argument("--dump", help="the folder of legacy mysqldump files, for programs it has")
    parser.add_argument("--config", help=f"the mapping config, from the project root (default: {CONFIG})")
    parser.add_argument("--inventory", help=f"the inventory to read elements from (default: {elements.INVENTORY})")
    parser.add_argument("--database-url", help="for load: the database (default: DATABASE_URL)")
    parser.add_argument("--apply", action="store_true", help="for load: commit, rather than roll back")
    common.add_root_arg(parser)
    args = parser.parse_args(argv)
    root = common.root_from(args)
    inventory = Path(args.inventory) if args.inventory else root / elements.INVENTORY
    config = Path(args.config) if args.config else CONFIG
    try:
        result = build(root, Path(args.dump).expanduser() if args.dump else None, inventory, config)
    except Problems as e:
        print(f"{len(e.lines)} problem(s) to settle in {config.as_posix()}:")
        for line in e.lines:
            print(f"  {line}")
        return 1
    report(result)
    if args.command == "check":
        return 0
    with connector(database_url(args)) as conn:
        try:
            counts = load(conn, result)
        except Problems as e:
            conn.rollback()
            print(f"{len(e.lines)} problem(s) in the database; nothing written:")
            for line in e.lines:
                print(f"  {line}")
            return 1
        for k, v in counts.items():
            print(f"  {k}: {v}")
        if args.apply:
            conn.commit()
            print("Written.")
            print(PICTURES)
        else:
            conn.rollback()
            print("Dry run: nothing written. Add --apply to write.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
