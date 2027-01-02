"""Cross-config checks: every sport the configs name has the vocabulary its scripts load."""

import re
from collections import Counter
from datetime import date
from pathlib import Path

import attributes
import common
import compose
import conferences
import elements
import nest_elements
import pytest
import seeds
import tags
import yaml
from helpers import REPO


def sports() -> list[str]:
    """Every sport with a view template or a canvas assignment."""
    templates = yaml.safe_load((REPO / "configs" / "view_templates.yaml").read_text())["templates"]
    assignments = yaml.safe_load((REPO / "configs" / "canvas_definitions.yaml").read_text())["assignments"]
    return sorted({t["sport"] for t in templates} | set(assignments))


@pytest.mark.parametrize("sport", sports())
def test_every_sport_resolves_a_vocabulary(sport):
    """compose.load_vocab finds a non-empty vocabulary, shared tokens included, for every configured sport."""
    tokens, _, _ = compose.load_vocab(REPO, sport)
    assert tokens, f"no configs/modifiers_{sport}.yaml, or nothing it extends has tokens"
    assert "NCAA" in tokens, "shared tokens should arrive through `extends`"


@pytest.mark.parametrize("sport", sports())
def test_every_sport_nests(sport):
    """nest_elements.load_vocab finds patch tokens and colorways for every configured sport rather than exiting."""
    strip, _, _, _, known = nest_elements.load_vocab(REPO, sport)
    assert strip
    assert known


@pytest.mark.parametrize(
    ("sport", "base"),
    [("softball", "baseball"), ("mens_basketball", "basketball"), ("womens_basketball", "basketball")],
)
def test_alias_vocabularies_match_their_base(sport, base):
    """Softball reads baseball's vocabulary and both basketball programs read basketball's, token for token."""
    assert compose.load_vocab(REPO, sport) == compose.load_vocab(REPO, base)
    assert nest_elements.load_vocab(REPO, sport) == nest_elements.load_vocab(REPO, base)


# --- cross-file invariants ---------------------------------------------------

CONFIGS = REPO / "configs"
FOLDER_SCOPES, FILE_SCOPES = {"design"}, {"patch", "variation"}
FOLDER_KINDS, FILE_KINDS = {"finish"}, set(compose.FORM_KINDS)


def load(name: str) -> dict:
    """One config file under configs/, parsed."""
    return yaml.safe_load((CONFIGS / name).read_text()) or {}


def vocabularies() -> list[str]:
    """Every vocabulary name: modifiers_{name}.yaml in configs/."""
    return sorted(p.stem.removeprefix("modifiers_") for p in CONFIGS.glob("modifiers_*.yaml"))


@pytest.mark.parametrize("name", vocabularies())
def test_no_token_at_both_folder_and_file_scope(name):
    """No token string is both folder-level (design, finish) and file-level (patch, variation, form) in a resolved vocabulary."""
    tokens = common.load_vocabulary(REPO, name).tokens
    folder, file = {}, {}
    for key, v in tokens.items():
        s = v.get("token") or v.get("label")
        if v.get("scope") in FOLDER_SCOPES or v.get("kind") in FOLDER_KINDS:
            folder.setdefault(s, []).append(key)
        elif v.get("scope") in FILE_SCOPES or v.get("kind") in FILE_KINDS:
            file.setdefault(s, []).append(key)
    both = {s: (folder[s], file[s]) for s in folder.keys() & file.keys()}
    assert not both, f"tokens at both levels (folder keys, file keys): {both}"


@pytest.mark.parametrize("name", vocabularies())
def test_operation_only_on_patches_and_variations(name):
    """`operation` is `removes` or `adds`, and only a patch or variation has one (the tokens table's check)."""
    tokens = common.load_vocabulary(REPO, name).tokens
    bad = {
        key: (v.get("scope"), v["operation"])
        for key, v in tokens.items()
        if "operation" in v and (v["operation"] not in ("adds", "removes") or v.get("scope") not in FILE_SCOPES)
    }
    assert not bad, f"operation on a token that isn't a patch or variation, or not adds/removes: {bad}"


def test_empty_shoulders_removes():
    """The one subtractive variation so far says so."""
    assert common.load_vocabulary(REPO, "football").tokens["empty_shoulders"]["operation"] == "removes"


def test_every_colorway_is_global():
    """Every colorway any modifiers file lists is in slots_global.yaml, by key, token or label."""
    known = set()
    for key, v in load("slots_global.yaml")["colorways"].items():
        known |= {s.lower() for s in (key.replace("_", " "), v.get("token"), v.get("label")) if s}
    missing = {
        f"{name}: {c}"
        for name in vocabularies()
        for c in load(f"modifiers_{name}.yaml").get("colorways") or []
        if c.lower() not in known
    }
    assert not missing, f"add these to configs/slots_global.yaml: {sorted(missing)}"


def test_every_named_canvas_exists_with_a_size():
    """Every canvas an assignment or an era `canvas:` names is defined with a positive integer width and height."""
    cfg = load("canvas_definitions.yaml")
    named = {cv for slots in cfg["assignments"].values() for vps in slots.values() for cv in vps.values()}
    named |= {e["canvas"] for eras in cfg["profiles"].values() for e in eras if "canvas" in e}
    for name in sorted(named):
        canvas = cfg["canvases"].get(name)
        assert canvas, f"canvas {name} is used but not defined"
        for side in ("width", "height"):
            assert isinstance(canvas.get(side), int) and canvas[side] > 0, f"{name} needs a positive {side}"


def test_tolerance_is_below_the_closest_era_gap():
    """`tolerance` is smaller than the smallest gap between two distinct era sizes in any one profile."""
    cfg = load("canvas_definitions.yaml")
    gaps = [
        (max(abs(a["size"][0] - b["size"][0]), abs(a["size"][1] - b["size"][1])), key, a["era"], b["era"])
        for key, eras in cfg["profiles"].items()
        for i, a in enumerate(eras)
        for b in eras[i + 1 :]
        if a["size"] != b["size"]
    ]
    gap, key, a, b = min(gaps)
    assert cfg["tolerance"] < gap, f"tolerance {cfg['tolerance']} reaches {key} {a} vs {b}, {gap}px apart"


# --- the team registry -------------------------------------------------------


def test_team_names_are_unique_keys():
    """No team is listed twice: PyYAML would silently keep only the last of two equal keys."""
    names = [
        ln.split(":")[0].strip().strip('"')
        for ln in (CONFIGS / "teams.yaml").read_text().splitlines()
        if ln.startswith("  ") and not ln.startswith("   ")
    ]
    assert len(names) == len(set(names))
    assert set(names) == set(common.load_teams(REPO))


SAINT = {"Saint Louis"}  # the one exception to "St.", as the university writes it (teams.yaml's rules)


def test_team_names_follow_the_rules():
    """Names are trimmed, fit in a folder, write "St." with its period (Saint Louis aside) and use straight apostrophes."""
    for name in common.load_teams(REPO):
        assert name == name.strip() and "  " not in name and "/" not in name, name
        if name not in SAINT:
            assert not re.search(r"\bSt\b(?!\.)|\bSaint\b", name), f"{name}: write St. with a period"
        assert "’" not in name, f"{name}: straight apostrophe"


def test_display_names_differ_and_are_not_another_teams():
    """A display name differs from its folder name, is no other team's name, and uses straight apostrophes."""
    teams = common.load_teams(REPO)
    shown = {}
    for name, t in teams.items():
        display = t["display"]
        if display is None:
            continue
        assert display != name and display == display.strip(), f"{name}: display {display!r}"
        assert "’" not in display, f"{name}: straight apostrophe in its display name"
        assert display not in teams or display == name, f"{name}: {display!r} is another team's name"
        assert display not in shown, f"{display!r} is the display name of {shown[display]!r} and {name!r}"
        shown[display] = name
    assert shown, "no team has a display name"


def test_aliases_are_unambiguous():
    """An alias or former name belongs to one team and is never the team's own name; only an mshs team says engine: false.

    One team may have had a former name twice (LSU New Orleans).
    """
    teams = common.load_teams(REPO)
    seen = {}
    for name, t in teams.items():
        assert name not in t["aliases"], name
        assert t["engine"] or t["mshs"], f"{name}: engine: false only means something for an mshs team"
        for a in dict.fromkeys(t["aliases"] + [f["name"] for f in t["former_names"]]):
            assert a not in seen, f"{a!r} is an alias or former name of both {seen[a]!r} and {name!r}"
            assert a != name, f"{name}: its own name can't be an alias or former name"
            seen[a] = name
    for name, t in teams.items():
        # Only a Mississippi high school keeps a plain name a college team has as an alias (Louisville).
        assert name not in seen or t["mshs"], f"{name} is also an alias of {seen[name]!r}: use that team"


def test_former_names_cover_seasons_once():
    """A former name covers at least one bounded end, in order, and a team's former names never overlap."""
    for name, t in common.load_teams(REPO).items():
        spans = []
        for f in t["former_names"]:
            assert f["first"] is not None or f["last"] is not None, f"{name}: {f['name']} needs a first or last season"
            first, last = f["first"] or 0, f["last"] or 9999
            assert first <= last, f"{name}: {f['name']} ends before it starts"
            assert all(last < a or first > b for a, b in spans), f"{name}: former names overlap"
            spans.append((first, last))


def test_published_venues_keep_their_keys():
    """The stadiums the playoff engine shares keep these keys for good, one each: add to the list, never change it."""
    keys = [v["key"] for v in common.load_venues(REPO).values() if v["key"] is not None]
    assert sorted(keys) == [
        "davis_wade_stadium",
        "mississippi_veterans_memorial_stadium",
        "renasant_stadium",
        "vaught_hemingway_stadium",
    ]


def test_venue_names_cover_days_once():
    """Every venue has a city and home teams configs/teams.yaml has; no name is another venue's alias; former names are bounded, in order and never overlap."""
    venues, teams = common.load_venues(REPO), common.load_teams(REPO)
    for name, v in venues.items():
        assert set(v["home"]) <= set(teams), f"{name}: a home team is not in configs/teams.yaml"
        assert v["city"], name
        assert v["opened"] is None or 1850 < v["opened"] <= (v["closed"] or 2100), name
        assert not {name, *(f["name"] for f in v["former_names"])} & set(v["aliases"]), name
        assert not set(v["aliases"]) & set(venues), f"{name}: an alias is another venue"
        spans = []
        for f in v["former_names"]:
            assert f["first"] or f["last"], f"{name}: {f['name']} needs a first or last date"
            first, last = f["first"] or date.min, f["last"] or date.max
            assert first <= last, f"{name}: {f['name']} ends before it starts"
            assert all(last < a or first > b for a, b in spans), f"{name}: former names overlap"
            spans.append((first, last))


@pytest.mark.parametrize(
    "config",
    [
        "hs_uniforms.yaml",
        "cfb_uniforms.yaml",
        "cbb_uniforms.yaml",
        "cbb_womens_uniforms.yaml",
        "baseball_uniforms.yaml",
    ],
)
def test_uniform_mapping_names_real_elements(config):
    """Every element a uniform mapping config names, in its rows and number rules, is that team's element in the inventory, with any file it names.

    hs_uniforms.py checks this and more, but needs the legacy dump, which
    stays on the Mac; this catches a renamed element folder or file in CI.
    """
    import elements
    import hs_uniforms

    cfg = hs_uniforms.load_config(REPO, Path("configs/imports") / config)
    inv = elements.build(REPO, REPO / elements.INVENTORY)
    stems = {f["element"] + (Path(f["path"]).stem,) for f in inv["files"]}
    missing = []
    slots = list(cfg["layout"]["slots"])
    for p in cfg["programs"]:
        for slot in slots:
            for i, m in p[slot].items():
                keys = [(p["team"], cfg["sport"], slot, name) for name in m["elements"]]
                missing += [f"{p['team']} {slot} {i}: {k[3]}" for k in keys if k not in inv["elements"]]
                missing += [f"{p['team']} {slot} {i}: file {stem}" for stem in m["file"] or []
                            if not any(k + (stem,) in stems for k in keys)]  # fmt: skip
        for r in p["numbers"]:
            named = [("jersey", r["jersey"])] if r["jersey"] else list(zip(slots, r["combination"] or ()))
            missing += [f"{p['team']} number rule {r['number']}: {n}" for s, n in named
                        if (p["team"], cfg["sport"], s, n) not in inv["elements"]]  # fmt: skip
    assert missing == []


@pytest.mark.parametrize(
    "config",
    [
        "usm_baseball_uniforms.yaml",
        "hs_baseball_uniforms.yaml",
        "softball_uniforms.yaml",
        "hs_softball_uniforms.yaml",
        "soccer_uniforms.yaml",
        "volleyball_uniforms.yaml",
        "juco_uniforms.yaml",
        "mississippi_college_uniforms.yaml",
    ],
)
def test_uniforms_listed_by_game_build(config):
    """A uniform config that lists its own games needs no dump, so CI builds it whole against the inventory."""
    import elements
    import hs_uniforms

    path = Path("configs/imports") / config
    for p in hs_uniforms.build(REPO, None, REPO / elements.INVENTORY, path)["programs"]:
        for kit in filter(None, (p, p["keeper"])):
            assert kit["games"] and kit["unshown"] == [] and all(g["number"] for g in kit["games"]), p["team"]


@pytest.mark.parametrize("config", ["cfb_uniforms.yaml", "hs_uniforms.yaml"])
def test_chosen_files_are_drawn(config):
    """A config that needs the dump can't be built in CI, but each drawing its `files` rules choose must be in the inventory."""
    import elements
    import hs_uniforms

    paths = {line.split("\t")[0] for line in (REPO / elements.INVENTORY).read_text().splitlines()}
    drawn = {(p.split("/")[1], p.split("/")[3], Path(p).stem) for p in paths if p.startswith("Football/")}
    chosen = [
        (program["team"], rule["element"], stem)
        for program in hs_uniforms.load_config(REPO, Path("configs/imports") / config)["programs"]
        for rule in program["files"]
        for stem in rule["file"]
    ]
    assert chosen and [c for c in chosen if c not in drawn] == []


def test_every_football_opponent_is_somewhere_today():
    """Every college with a helmet in football's opponents is in a conference this school year, independent, or known not to be.

    The other sports' opponents aren't listed in any config, so
    conferences.py's load checks them.
    """
    listed = {
        g["opponent"] for games in load("imports/juco_opponent_helmets.yaml")["games"].values() for g in games.values()
    }
    listed |= set(load("imports/opponent_helmets.yaml")["images"])
    teams = common.load_teams(REPO)
    index = conferences.name_index(teams, college=True)
    colleges = {t for t in (conferences.resolve(index, name) for name in listed) if t and not teams[t]["mshs"]}
    colleges -= {"Madison LA"}  # a Louisiana high school
    year = conferences.school_year(date.today())
    cfg = conferences.load_config(REPO)
    assert len(colleges) > 100
    assert conferences.unsettled(cfg, {(t, "football") for t in colleges}, year) == []


def test_opponent_helmets_listed_by_game_build():
    """The junior colleges' opponents need no dump either, so every helmet listed is checked against the inventory."""
    import elements
    import opponent_helmets

    path = Path("configs/imports/juco_opponent_helmets.yaml")
    for p in opponent_helmets.build(REPO, None, REPO / elements.INVENTORY, path)["programs"]:
        assert p["games"]


# --- logos and graphics ------------------------------------------------------


def test_logos_and_graphics_name_real_canvases():
    """The `logos` and `graphics` sections point at declared canvases, and logo programs are sports or Athletics."""
    cfg = load("canvas_definitions.yaml")
    assert cfg["logos"]["canvas"] in cfg["canvases"]
    for name, spec in cfg["graphics"].items():
        assert spec["canvas"] in cfg["canvases"], name
        re.compile(spec["names"])
    slugs = {common.sport_slug(p) for p in cfg["logos"]["programs"]} - {"athletics"}
    assert slugs <= set(cfg["assignments"]), slugs - set(cfg["assignments"])


@pytest.mark.parametrize("sport", sports())
def test_shell_rules_name_real_shells_in_order(sport):
    """Every shell rule is a level's or a registry team's, names the sport's own shells, with `through` seasons rising and only the last step open."""
    order = compose.shell_order(REPO, sport)
    teams = common.load_teams(REPO)
    for level, steps in common.load_shell_rules(REPO, sport).items():
        assert level in ("high_school",) or level in teams, level
        assert steps, level
        assert all(shell in order for _, shell in steps), (level, steps)
        throughs = [t for t, _ in steps]
        assert throughs[-1] is None and None not in throughs[:-1], (level, steps)
        assert throughs[:-1] == sorted(throughs[:-1]) and len(set(throughs[:-1])) == len(throughs) - 1, (level, steps)


def test_sources_cover_every_games_source():
    """Every `source` an importer writes, or a guide's in an import config, is a sources.yaml entry marked `games`.

    Every entry has a name and a use.
    """
    sources = yaml.safe_load((REPO / "configs" / "sources.yaml").read_text())["sources"]
    written = set()
    for path in (REPO / "scripts" / "database").glob("*.py"):
        written |= set(re.findall(r'"source": "([a-z-]+)"', path.read_text()))
    for path in (REPO / "configs" / "imports").glob("*.yaml"):
        programs = yaml.safe_load(path.read_text()).get("programs") or []
        written |= {g["source"] for p in programs for g in p.get("guides") or []}
        written |= {p["source"] for p in programs if "source" in p}
    assert written and written <= {k for k, v in sources.items() if v.get("games")}
    for key, entry in sources.items():
        assert entry.get("name") and entry.get("used_for"), key
        assert str(entry.get("url", "https://")).startswith("https://"), key


@pytest.mark.parametrize("config", sorted((REPO / "configs" / "imports").glob("*_seeds.yaml")), ids=lambda p: p.stem)
def test_seeds_are_well_formed(config):
    """Every seeds config loads: real teams, one seed of a kind each; no field or group gives two teams one seed.

    But a basketball region can: two teams meet for one seed in the First Four. A `regional` seed whose group
    isn't named can't be told from another group's.
    """
    first_four = "basketball" in config.stem
    for (event, season), t in seeds.load_config(REPO, config)["tournaments"].items():
        given = [(kind, group, seed) for rows in t["seeds"].values() for kind, seed, group in rows]
        for (kind, group, seed), n in Counter(given).items():
            allowed = 2 if first_four and kind == "regional" else 1
            assert n <= allowed or (kind, group) == ("regional", None), (
                f"{season} {event}: {n} teams with {kind} {seed}"
            )


def test_tags_are_well_formed():
    """The tags config loads: known groups, teams, sports and rules; and it has a day the regular season ends for every sport."""
    assert set(tags.load_config(REPO)["regular_season_ends"]) == {
        p.stem.removeprefix("modifiers_") for p in (REPO / "configs").glob("modifiers_*.yaml")
    } - {"shared", "basketball", "courts"}


def test_conferences_are_well_formed():
    """The real conference list loads: every year a listed sport is recorded has a conference, or says it is unknown."""
    cfg = conferences.load_config(REPO)
    assert cfg["programs"]
    reasons = common.load_yaml(REPO / conferences.CONFIG)["unconfirmed"]["reasons"]
    assert {why for rows in cfg["programs"].values() for *_, why in rows} == {None, *reasons.values()}


@pytest.mark.parametrize("path", sorted((REPO / "configs").rglob("*.yaml")), ids=lambda p: p.stem)
def test_no_key_is_given_twice(path):
    """No mapping in a config repeats a key: YAML keeps only the last one and drops the first without a word."""
    twice, nodes = [], [yaml.compose(path.read_text(), Loader=yaml.CSafeLoader)]
    while nodes:
        node = nodes.pop()
        if isinstance(node, yaml.MappingNode):
            keys = Counter(k.value for k, _ in node.value if k.tag != "tag:yaml.org,2002:merge")
            twice += [f"{k} (from line {node.start_mark.line + 1})" for k, n in keys.items() if n > 1]
            nodes += [v for _, v in node.value]
        elif isinstance(node, yaml.SequenceNode):
            nodes += node.value
    assert not twice


def test_jerseys_describe_every_patch_a_game_records():
    """The labels say what a jersey's patch is; its games only that it was worn (data/worn.yaml)."""
    built = elements.build(REPO, REPO / elements.INVENTORY)
    labels = attributes.load_labels(REPO, attributes.load_attributes(REPO), built)
    patches = {(sport, r[1]) for sport, rows in built["tokens"].items() for r in rows if r[4] == "patch"}
    missing = set()
    for look in load("../data/worn.yaml"):
        for slot, tokens in (look.get("with") or {}).items():
            rows = labels.get((look["team"], look["sport"], slot, look[slot]), ())
            described = {token for attribute, _, token, *_ in rows if attribute == "patch"}
            if any(attribute == "patch" for attribute, *_ in rows):
                worn = {t for t in tokens if (look["sport"], t) in patches}
                missing |= {(look["team"], look[slot], t) for t in worn - described}
    assert not missing


def test_football_patches_and_logos_say_where_they_are():
    """Each patch and manufacturer logo of a labeled football jersey has its location."""
    built = elements.build(REPO, REPO / elements.INVENTORY)
    missing = []
    for (team, sport, slot, name), rows in attributes.load_labels(
        REPO, attributes.load_attributes(REPO), built
    ).items():
        if (sport, slot) != ("football", "jersey"):
            continue
        for group in ("patch", "maker_logo"):
            has = {
                (r[2], r[3], r[6])
                for r in rows
                if r[0] == f"{group}_color" and group == "maker_logo" and r[1] != "none"
            }
            has |= {(r[2], r[3], r[6]) for r in rows if r[0] == "patch_name" and group == "patch" and r[1] != "none"}
            placed = {(r[2], r[3], r[6]) for r in rows if r[0] == f"{group}_location" and r[1] != "none"}
            missing += [(team, name, group, where) for where in has - placed]
    assert not missing


def test_every_slot_has_a_view_of_its_own():
    """`pieces` gives every uniform slot of every sport real views, and each shows that slot and nothing else."""
    layouts = common.load_yaml(REPO / "configs" / "view_templates.yaml")
    slots = {(t["sport"], t["view_kind"]): {p["slot"] for p in t["placements"]} for t in layouts["templates"]}
    worn = {}
    for (sport, _), named in slots.items():
        worn.setdefault(sport, set()).update(named)
    assert {s: set(p) for s, p in layouts["pieces"].items()} == worn
    for sport, pieces in layouts["pieces"].items():
        for slot, views in pieces.items():
            assert views and {frozenset(slots[(sport, v)]) for v in views} == {frozenset({slot})}


def test_piece_patches_are_the_graduation_and_conference_patches():
    """`piece_patches` names exactly the Grad patch and every patch the vocabularies call a conference's."""
    allowed = {"Grad"}
    for path in (REPO / "configs").glob("modifiers_*.yaml"):
        for t in (common.load_yaml(path).get("tokens") or {}).values():
            if t.get("theme") == "conference":
                allowed.add(t.get("token") or t["label"])
    assert set(common.load_yaml(REPO / "configs" / "view_templates.yaml")["piece_patches"]) == allowed
