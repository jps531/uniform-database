"""Tests for hs_uniforms.py: mapping the legacy database's uniform rows to elements, and loading the combinations.

Synthetic throughout: an inventory of a few Raleigh elements (test_elements'
writer), a mapping config and a dump file written here. The load tests need
a Postgres server (TEST_DATABASE_URL; see conftest.database) and skip
without one; they load the elements with elements.py and write the games
the legacy rows point at directly.
"""

from datetime import date
from pathlib import Path

import elements
import helpers
import hs_uniforms
import pytest
import yaml
from test_elements import write
from test_hs_games import sql_value

INVENTORY = [
    "Football/Raleigh/Helmets Front/2012 Maroon/2012 Maroon.png",
    "Football/Raleigh/Helmets Front/2014 White/2014 White.png",
    "Football/Raleigh/Jerseys Front/2015 White/2015 White.png",
    "Football/Raleigh/Jerseys Front/2018 White/2018 White.png",
    "Football/Raleigh/Jerseys Front/2018 White Egg Bowl/2018 White Egg Bowl.png",
    "Football/Raleigh/Pants Front/2011 Maroon/2011 Maroon.png",
    "Football/Raleigh/Pants Front/2018 Maroon/2018 Maroon.png",
]

MAPPING = {
    "sport": "football",
    "reviewed_by": "reviewer",
    "programs": [
        {
            "team": "Raleigh",
            "schema": "raleightabledata",
            "helmet": {1: ["2012 Maroon"], 2: ["2014 White"]},
            "jersey": {1: ["2015 White", "2018 White"]},
            "pants": {1: ["2011 Maroon", "2018 Maroon"]},
        }
    ],
}

# legacy tables: (columns, rows)
TABLES = {
    "helmet": (["helmetID", "hColor", "hName", "hImage"], [(1, "maroon", "2012 maroon helmet", "h1.png"), (2, "white", "2014 white helmet", "h2.png")]),
    "jersey": (["jerseyID", "jColor", "jName", "jImage"], [(1, "white", "2015 white jersey", "j1.png")]),
    "pants": (["pantsID", "pColor", "pName", "pImage"], [(1, "maroon", "maroon pants", "p1.png")]),
    "combination": (
        ["comboID", "helmetID", "jerseyID", "pantsID", "cName", "cImage", "cThumb"],
        [(1, 1, 1, 1, "maroon/white/maroon", "c1.png", "t1.png"), (2, 2, 1, 1, "maroon/white/maroon", "c2.png", "t2.png"),
         (3, 2, 1, 1, "unworn", "c3.png", "t3.png")],
    ),
    "game": (
        ["gameID", "yr", "gameday", "opponentName", "comboID"],
        [(1, 2015, "2015-09-04", "Mize", 1), (2, 2016, "2016-09-02", "Mize", 2), (3, 2018, "2018-09-07", "Mize", 2),
         (4, 2019, "2019-09-06", "Mize", 2), (5, 2025, "2025-09-05", "Mize", 2)],
    ),
}  # fmt: skip


def dump_tables(folder: Path, schema: str, tables: dict) -> None:
    """Write one schema's dump file with every table of `tables`."""
    parts = []
    for table, (cols, rows) in tables.items():
        body = ",\n".join(f"  `{c}` text" for c in cols)
        parts.append(f"CREATE TABLE `{table}` (\n{body}\n) ENGINE=InnoDB;")
        if rows:
            values = ",".join("(" + ",".join(sql_value(v) for v in r) + ")" for r in rows)
            parts.append(f"INSERT INTO `{table}` VALUES {values};")
    (folder / f"dump-{schema}-202612171821.sql").write_text("\n".join(parts) + "\n")


@pytest.fixture
def site(project, tmp_path) -> dict:
    """A project with the inventory, the mapping config and a dump folder."""
    write(project, INVENTORY)
    (project / "configs" / "imports").mkdir(exist_ok=True)
    (project / hs_uniforms.CONFIG).write_text(yaml.safe_dump(MAPPING))
    dump = tmp_path / "dump"
    dump.mkdir()
    dump_tables(dump, "raleightabledata", TABLES)
    return {"root": project, "dump": dump}


def build(site) -> dict:
    """hs_uniforms.build on the site."""
    return hs_uniforms.build(site["root"], site["dump"], site["root"] / elements.INVENTORY)


def with_tables(site, **changes) -> None:
    """Rewrite the dump with some tables' rows replaced."""
    dump_tables(site["dump"], "raleightabledata", {t: (c, changes.get(t, r)) for t, (c, r) in TABLES.items()})


def with_mapping(site, **slots) -> None:
    """Rewrite the config with some slots' maps replaced."""
    program = {**MAPPING["programs"][0], **slots}
    (site["root"] / hs_uniforms.CONFIG).write_text(yaml.safe_dump({**MAPPING, "programs": [program]}))


BACKS = [f"Football/Raleigh/Helmets Back/2014 White/2014 White {x}.png" for x in "AB"]
FRONTS = [f"Football/Raleigh/Helmets Front/2014 White/2014 White {x}.png" for x in ("Cats", "JC")]


def test_file_rules_choose_a_back_and_a_front(site):
    """A program the dump gives has `files` rules: the last that fits wins in its own view, by season (open-ended or not) or game."""
    write(site["root"], [*(p for p in INVENTORY if "2014 White" not in p), *BACKS, *FRONTS])
    rule = {"element": "2014 White", "slot": "helmet"}
    files = [
        {**rule, "seasons": [None, 2018], "file": "2014 White A"},
        {**rule, "seasons": [2019, None], "file": "2014 White B"},
        {**rule, "games": ["2018-09-07"], "file": "2014 White B"},
        {**rule, "seasons": [2018, 2019], "file": "2014 White JC"},
        {**rule, "patch": "SBC", "file": "2014 White Cats"},
    ]
    with_mapping(site, files=files[:4])
    (p,) = build(site)["programs"]
    assert [[Path(path).stem.removeprefix("2014 White ") for _, _, path in g["files"]] for g in p["games"]] == [
        [], ["A"], ["B", "JC"], ["B", "JC"], ["B"],
    ]  # fmt: skip
    with_mapping(site, files=files)
    with pytest.raises(hs_uniforms.Problems) as e:
        build(site)
    assert e.value.lines == ["raleightabledata files 2014 White '2014 White Cats': no game shows it."]


def test_file_rules_that_are_off(site):
    """A malformed rule, a file not drawn, a day with no game and a rule no game shows each stop the import."""
    good = {"element": "2014 White", "slot": "helmet", "file": "2014 White"}
    for bad in (
        {"file": "x"},
        {**good, "seasons": [2018]},
        {**good, "seasons": ["2018", None]},
        {**good, "slot": "hat"},
    ):
        with_mapping(site, files=[bad])
        with pytest.raises(hs_uniforms.Problems) as e:
            build(site)
        assert "give an element and file" in e.value.lines[0]
    with_mapping(site, files=[{**good, "file": "Nope"}, {**good, "games": ["2016-01-01"]}])
    with pytest.raises(hs_uniforms.Problems) as e:
        build(site)
    assert e.value.lines == [
        "raleightabledata helmet '2014 White' has no file 'Nope'.",
        "raleightabledata files 2014 White '2014 White': no game on 2016-01-01.",
        "raleightabledata files 2014 White '2014 White': no game shows it.",
    ]


def test_build_maps_every_game(site, capsys):
    """Each game takes the latest listed element out by its season; combinations are its elements, once each."""
    result = build(site)
    (p,) = result["programs"]
    assert [g["elements"] for g in p["games"]] == [
        ("2012 Maroon", "2015 White", "2011 Maroon"),
        ("2014 White", "2015 White", "2011 Maroon"),
        ("2014 White", "2018 White", "2018 Maroon"),
        ("2014 White", "2018 White", "2018 Maroon"),
        ("2014 White", "2018 White", "2018 Maroon"),
    ]
    assert len(p["combinations"]) == 3
    rows = {(r["table"], r["id"]): r for r in p["legacy_rows"]}
    assert rows[("pants", 1)]["spans"] == [("2011 Maroon", 2015, 2016, 2), ("2018 Maroon", 2018, 2025, 3)]
    assert (
        hs_uniforms.split_note(rows[("pants", 1)]) == "Split by season: 2011 Maroon 2015–2016; 2018 Maroon 2018–2025."
    )
    assert hs_uniforms.split_note(rows[("helmet", 1)]) is None
    assert hs_uniforms.split_note(rows[("combination", 2)]) == (
        "Split by season: 2014 White / 2015 White / 2011 Maroon 2016; 2014 White / 2018 White / 2018 Maroon 2018–2025."
    )
    assert rows[("combination", 3)]["spans"] == []
    assert result["reviewed_by"] == "reviewer"
    hs_uniforms.report(result)
    out = capsys.readouterr().out
    assert "Raleigh: 5 games, 3 combinations, from 3 legacy combinations." in out
    assert "  pants 1 ('maroon pants'): Split by season" in out
    assert "  1 legacy row(s) no game wears: combination 3" in out


def test_row_problems_are_listed_together(site):
    """An unmapped row, a mapped row the dump lacks and an element not in the inventory are all listed."""
    with_mapping(site, helmet={1: ["2012 Maroon"], 9: ["2014 White"]}, pants={1: ["2011 Maroon", "2011 Plaid"]})
    with pytest.raises(hs_uniforms.Problems) as e:
        build(site)
    assert e.value.lines == [
        "raleightabledata helmet 2 ('2014 white helmet') is not mapped.",
        "raleightabledata helmet 9 is mapped, but the legacy database has no such row.",
        "raleightabledata pants 1: '2011 Plaid' is not a Raleigh pants element in the inventory.",
    ]


def test_game_problems_are_listed_together(site):
    """A missing combination, an unmapped piece, no element out yet, a newer one passed over, and an unworn listing."""
    with_mapping(site, jersey={1: ["2015 White"]}, helmet={1: ["2012 Maroon"], 2: ["2014 White", "2012 Maroon"]})
    with_tables(
        site,
        combination=TABLES["combination"][1] + [(4, 7, 1, 1, "odd", "c4.png", "t4.png")],
        game=[*TABLES["game"][1], (6, 2014, "2014-09-05", "Mize", 1), (7, 2015, "2015-09-11", "Mize", 4),
              (8, 2015, "2015-09-18", "Mize", 9)],
    )  # fmt: skip
    with pytest.raises(hs_uniforms.Problems) as e:
        build(site)
    assert e.value.lines == [
        "raleightabledata game 6 (2014): no element of jersey 1 ('2015 white jersey') was out by then.",
        "raleightabledata combination 4: helmet 7 is not mapped.",
        "raleightabledata game 8: combination 9 is not in the dump.",
        "raleightabledata game 3 (2018): jersey 1 takes '2015 White', but '2018 White' was out by then.",
        "raleightabledata game 4 (2019): jersey 1 takes '2015 White', but '2018 White' was out by then.",
        "raleightabledata game 5 (2025): jersey 1 takes '2015 White', but '2018 White' was out by then.",
        "raleightabledata helmet 2: '2012 Maroon' is listed, but no game takes it.",
    ]


def test_a_bad_mapping_is_refused(site):
    """A slot map must be {legacy id: [element name, …]}."""
    with_mapping(site, helmet={1: "2012 Maroon"})
    with pytest.raises(hs_uniforms.Problems) as e:
        build(site)
    assert e.value.lines == [
        "raleightabledata helmet 1: map a legacy id to a list of element names, or to {elements, held, file, by_game, number, player, patches}."
    ]


def run(site, *args, **kw) -> int:
    """hs_uniforms.main with --root and --dump."""
    return hs_uniforms.main([*args, "--dump", str(site["dump"]), "--root", str(site["root"])], **kw)


def test_main_check_and_problems(site, capsys):
    """check prints the summary; problems are listed and exit 1."""
    assert run(site, "check") == 0
    assert "Raleigh: 5 games" in capsys.readouterr().out
    with_mapping(site, pants={})
    assert run(site, "check") == 1
    assert "1 problem(s) to settle in configs/imports/hs_uniforms.yaml:" in capsys.readouterr().out


def test_load_needs_a_database(site, monkeypatch):
    """load without DATABASE_URL or --database-url exits with a message."""
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(SystemExit, match="DATABASE_URL"):
        run(site, "load")


# ------------------------------------------------------------------ Postgres


def games(database: str) -> None:
    """Raleigh's legacy games 1 to 4 in the database, as hs_games.py leaves them; game 5 (2025) is not loaded."""
    with helpers.psycopg_connect(database) as conn:
        mize = conn.execute("SELECT id FROM teams WHERE name = 'Mize'").fetchone()[0]
        raleigh = conn.execute("SELECT id FROM teams WHERE name = 'Raleigh'").fetchone()[0]
        for legacy_id, _, day, _, _ in TABLES["game"][1][:4]:
            game = conn.execute(
                "INSERT INTO games (sport, played_on, source) VALUES ('football', %s, 'ahsfhs') RETURNING id", (day,)
            ).fetchone()[0]
            conn.execute(
                "INSERT INTO appearances (game_id, team_id, side) VALUES (%s, %s, 'home'), (%s, %s, 'away')",
                (game, raleigh, game, mize),
            )
            conn.execute(
                "INSERT INTO legacy_rows (schema, \"table\", legacy_id, game_id) VALUES ('raleightabledata', 'game', %s, %s)",
                (str(legacy_id), game),
            )


WORN = """
SELECT g.played_on, t.name, string_agg(e.name, ' / ' ORDER BY ce.slot)
FROM appearances a JOIN games g ON g.id = a.game_id JOIN teams t ON t.id = a.team_id
LEFT JOIN combination_elements ce ON ce.combination_id = a.combination_id LEFT JOIN elements e ON e.id = ce.element_id
GROUP BY a.id, g.played_on, t.name ORDER BY 1, 2
"""

LEGACY = """
SELECT l."table", l.legacy_id, e.name, l.combination_id IS NOT NULL, l.reviewed_by, l.notes, l.image_url
FROM legacy_rows l LEFT JOIN elements e ON e.id = l.element_id WHERE l."table" <> 'game' ORDER BY 1, 2
"""


def test_load_dry_run_then_apply_twice(site, database, capsys):
    """A dry run writes nothing; --apply writes; again matches the same combinations; an unused one is deleted."""
    assert run(site, "load") == 1
    assert "Raleigh football has no program: run hs_games.py load first." in capsys.readouterr().out
    assert elements.main(["load", "--apply", "--root", str(site["root"])]) == 0
    games(database)
    assert run(site, "load") == 0
    assert "Dry run" in capsys.readouterr().out
    assert helpers.rows(database, "SELECT count(*) FROM combinations") == [(0,)]
    assert run(site, "load", "--apply") == 0
    out = capsys.readouterr().out
    assert "combinations inserted: 3" in out and "appearances given a combination: 4" in out
    assert "  games not in the database: 1" in out and "combinations deleted: 0" in out
    first = helpers.rows(database, WORN)
    assert [(str(r[0]), r[2]) for r in first if r[1] == "Raleigh"] == [
        ("2015-09-04", "2012 Maroon / 2015 White / 2011 Maroon"),
        ("2016-09-02", "2014 White / 2015 White / 2011 Maroon"),
        ("2018-09-07", "2014 White / 2018 White / 2018 Maroon"),
        ("2019-09-06", "2014 White / 2018 White / 2018 Maroon"),
    ]
    assert {r[1:] for r in first if r[1] == "Mize"} == {("Mize", None)}
    legacy = helpers.rows(database, LEGACY)
    assert legacy == [
        ("combination", "1", None, True, "reviewer", None, "c1.png"),
        ("combination", "2", None, True, "reviewer", legacy[1][5], "c2.png"),
        ("combination", "3", None, False, "reviewer", "No game wears it.", "c3.png"),
        ("helmet", "1", "2012 Maroon", False, "reviewer", None, "h1.png"),
        ("helmet", "2", "2014 White", False, "reviewer", None, "h2.png"),
        ("jersey", "1", "2015 White", False, "reviewer", legacy[5][5], "j1.png"),
        ("pants", "1", "2011 Maroon", False, "reviewer", legacy[6][5], "p1.png"),
    ]
    assert legacy[6][5] == "Split by season: 2011 Maroon 2015–2016; 2018 Maroon 2018–2025."
    assert run(site, "load", "--apply") == 0
    out = capsys.readouterr().out
    assert "combinations inserted: 0" in out and "appearances given a combination: 4" in out
    assert helpers.rows(database, WORN) == first
    # Game 1 moved to 2018 wears 2018 White and 2018 Maroon: its old combination is left unused.
    with_tables(site, game=[(1, 2018, "2015-09-04", "Mize", 1), *TABLES["game"][1][1:]])
    assert run(site, "load", "--apply") == 0
    assert "combinations deleted: 1" in capsys.readouterr().out
    assert helpers.rows(database, "SELECT count(*) FROM combinations") == [(3,)]


def test_an_element_not_loaded_stops_the_load(site, database, capsys):
    """An element in the inventory but not yet in the database: load elements.py first."""
    write(site["root"], [p for p in INVENTORY if "2018 Maroon" not in p])
    assert elements.main(["load", "--apply", "--root", str(site["root"])]) == 0
    write(site["root"], INVENTORY)
    assert run(site, "load", "--apply") == 1
    assert "Raleigh pants '2018 Maroon' is not in the database: run elements.py load first." in capsys.readouterr().out
    assert helpers.rows(database, "SELECT count(*) FROM combinations") == [(0,)]


# ------------------------------------------------------------------ held rows, numbers, files and patches

EXTRA = [
    "Football/Raleigh/Helmets Front/2012 Maroon/2012 Maroon.png",
    "Football/Raleigh/Helmets Back/2012 Maroon/2012 Maroon 44.png",
    "Football/Raleigh/Helmets Front/2016 Maroon/2016 Maroon.png",
    "Football/Raleigh/Jerseys Front/2015 White/2015 White 9.png",
    "Football/Raleigh/Jerseys Front/2015 White/2015 White 44.png",
    "Football/Raleigh/Jerseys Back/2015 White/2015 White 44.png",
    "Football/Raleigh/Jerseys Left/2015 White/2015 White 44.png",
    "Football/Raleigh/Jerseys Left/2015 White/2015 White A 44.png",
    "Football/Raleigh/Jerseys Front/2015 White/2015 White 44 SBC.png",
    "Football/Raleigh/Jerseys Front/2015 White/2015 White 9 SBC.png",
    "Football/Raleigh/Jerseys Front/2015 White/2015 White 9 Liberty Bowl A.png",
    "Football/Raleigh/Jerseys Icon/2015 White/2015 White 9 Liberty Bowl A.png",
    "Football/Raleigh/Jerseys Front/2015 White/2015 White 9 Liberty Bowl B.png",
    "Football/Raleigh/Jerseys Front/2018 White/2018 White.png",
    "Football/Raleigh/Pants Front/2011 Maroon/2011 Maroon.png",
]

EXTRA_MAPPING = {
    "sport": "football",
    "reviewed_by": "reviewer",
    "programs": [
        {
            "team": "Raleigh",
            "schema": "raleightabledata",
            "event_patches": "jersey",
            "patches": [
                {"token": "SBC", "seasons": [2015, 2016], "drawn": True},
                {"token": "CFB150", "seasons": [2019, 2019]},
            ],
            "helmet": {1: ["2012 Maroon"], 2: {"elements": ["2012 Maroon"], "held": True}},
            "jersey": {
                1: ["2015 White"],
                2: {"elements": ["2015 White"], "file": "2015 White 9 Liberty Bowl A"},
                3: ["2018 White"],
            },
            "pants": {1: ["2011 Maroon"]},
            "numbers": [
                {"number": "1"},
                {"number": "44", "player": "Jersey Rule", "jersey": "2015 White", "seasons": [2016, None]},
                {"number": "9", "combination": ["2012 Maroon", "2018 White", "2011 Maroon"], "seasons": 2019},
                {"number": "44", "player": "Game Rule", "game": "2015-09-04"},
                {"number": "3", "seasons": 1990},
            ],
        }
    ],
}

EXTRA_TABLES = {
    "helmet": (["helmetID", "hColor", "hName", "hImage"], [(1, "maroon", "2012 maroon helmet", "h1.png"), (2, "maroon", "throwback helmet", "h2.png")]),
    "jersey": (["jerseyID", "jColor", "jName", "jImage"], [(0, None, None, None), (1, "white", "2015 white 44 jersey", "j1.png"),
               (2, "white", "2015 white jersey (liberty bowl)", "j2.png"), (3, "white", "2018 white jersey", "j3.png")]),
    "pants": (["pantsID", "pColor", "pName", "pImage"], [(1, "maroon", "maroon pants", "p1.png")]),
    "combination": (
        ["comboID", "helmetID", "jerseyID", "pantsID", "cName", "cImage", "cThumb"],
        [(1, 1, 1, 1, "a", "c1.png", "t1.png"), (2, 2, 2, 1, "b", "c2.png", "t2.png"), (3, 2, 3, 1, "c", "c3.png", "t3.png")],
    ),
    "game": (
        ["gameID", "yr", "gameday", "opponentName", "comboID"],
        [(1, 2015, "2015-09-04", "Mize", 1), (2, 2016, "2016-12-30", "Mize", 2), (3, 2019, "2019-09-06", "Mize", 3)],
    ),
}  # fmt: skip

EXTRA_CONFIG = Path("configs/imports/extra.yaml")
R = "Football/Raleigh/"


@pytest.fixture
def extra(project, tmp_path) -> dict:
    """A project with the extra inventory and mapping (at EXTRA_CONFIG) and a dump folder."""
    write(project, EXTRA)
    (project / "configs" / "imports").mkdir(exist_ok=True)
    (project / EXTRA_CONFIG).write_text(yaml.safe_dump(EXTRA_MAPPING))
    dump = tmp_path / "dump"
    dump.mkdir()
    dump_tables(dump, "raleightabledata", EXTRA_TABLES)
    return {"root": project, "dump": dump}


def extra_mapping(extra, **changes) -> None:
    """Rewrite the extra config with some program keys replaced."""
    program = {**EXTRA_MAPPING["programs"][0], **changes}
    (extra["root"] / EXTRA_CONFIG).write_text(yaml.safe_dump({**EXTRA_MAPPING, "programs": [program]}))


def build_extra(extra) -> dict:
    """hs_uniforms.build on the extra site."""
    return hs_uniforms.build(extra["root"], extra["dump"], extra["root"] / elements.INVENTORY, EXTRA_CONFIG)


def test_held_rows_numbers_files_and_patches(extra, capsys):
    """A held row may wear an outdated element; each game takes its narrowest number rule; a file shows in every view."""
    result = build_extra(extra)
    (p,) = result["programs"]
    assert [(g["elements"], g["number"], g["player"], g["patches"], g["files"]) for g in p["games"]] == [
        (("2012 Maroon", "2015 White", "2011 Maroon"), "44", "Game Rule", [("jersey", "SBC")], []),
        (("2012 Maroon", "2015 White", "2011 Maroon"), "44", "Jersey Rule", [("jersey", "SBC")],
         [("jersey", "front", R + "Jerseys Front/2015 White/2015 White 9 Liberty Bowl A.png"),
          ("jersey", "icon", R + "Jerseys Icon/2015 White/2015 White 9 Liberty Bowl A.png")]),
        (("2012 Maroon", "2018 White", "2011 Maroon"), "9", None, [("jersey", "CFB150")], []),
    ]  # fmt: skip
    assert p["combinations"] == [
        ("2012 Maroon", "2015 White", "2011 Maroon"),
        ("2012 Maroon", "2018 White", "2011 Maroon"),
    ]
    assert p["unshown"] == []
    assert p["event_patches"] == "jersey"
    rows = {(r["table"], r["id"]): r for r in p["legacy_rows"]}
    assert rows[("jersey", 0)]["spans"] == [] and hs_uniforms.row_note(rows[("jersey", 0)]) == "No game wears it."
    assert hs_uniforms.row_note(rows[("helmet", 2)]) == "Held: worn after a newer element of its kind was out."
    assert hs_uniforms.row_note(rows[("helmet", 1)]) is None
    assert hs_uniforms.label(("a", "b")) == "a / b"
    hs_uniforms.report(result)
    out = capsys.readouterr().out
    assert "held (worn after a newer element of its kind): helmet 2" in out
    assert "season patches: CFB150 on 1 game(s), SBC on 2 game(s)" in out
    assert "1 game(s) show a chosen file: 2015 White 9 Liberty Bowl A" in out
    assert "number 1, program: 0 game(s)." in out and "number 44 (Game Rule), game: 1 game(s)." in out
    # A seasons rule may cover no imported game.
    assert "number 3, season: 0 game(s)." in out
    assert "wears that event's patch on its jersey, as the load finds it." in out
    hs_uniforms.report({"programs": [{**p, "event_patches_from": 1981}]})
    assert "wears that event's patch on its jersey, from 1981" in capsys.readouterr().out


def test_pieces_without_their_number(capsys):
    """A piece all of whose files are numbered, none with its game's number, is listed by season; a number-less game too."""
    files = {("T", "football", "jersey", "J"): [{"number": "3"}], ("T", "football", "helmet", "H"): [{"number": None}]}
    games = [{"elements": ("H", "J", "P"), "number": "8", "year": 2001}, {"elements": ("H", "J", "P"), "number": None, "year": 2000},
             {"elements": ("H", "J", "P"), "number": "3", "year": 2002}]  # fmt: skip
    gaps = hs_uniforms.unshown(games, files, "T", "football")
    assert gaps == [("jersey", "J", "8", [2001]), ("jersey", "J", None, [2000])]
    hs_uniforms.report({"programs": [{"team": "T", "games": [], "combinations": [], "legacy_rows": [], "numbers": [],
                                      "unshown": gaps, "event_patches": None}]})  # fmt: skip
    out = capsys.readouterr().out
    assert "no number set and every file numbered on jersey 'J': nothing to show in 2000." in out
    assert "no 8 drawn on jersey 'J': nothing to show in 2001." in out


def test_a_program_after_one_with_chosen_files(extra):
    """A program whose rows name files leaves the next program its elements (Southern Miss, then Mississippi State)."""
    first = EXTRA_MAPPING["programs"][0]
    cfg = {**EXTRA_MAPPING, "programs": [first, {**first, "schema": "secondtabledata"}]}
    (extra["root"] / EXTRA_CONFIG).write_text(yaml.safe_dump(cfg))
    dump_tables(extra["dump"], "secondtabledata", EXTRA_TABLES)
    one, two = build_extra(extra)["programs"]
    assert two["schema"] == "secondtabledata" and two["games"] == one["games"]


def test_by_game_picks_a_listed_element(extra):
    """`by_game` gives a game a listed element other than the newest out by its season; a date of no such game is a problem."""
    extra_mapping(
        extra,
        numbers=[],
        jersey={**EXTRA_MAPPING["programs"][0]["jersey"],
                3: {"elements": ["2015 White", "2018 White"], "held": True, "by_game": {"2019-09-06": "2015 White"}}},
    )  # fmt: skip
    games = EXTRA_TABLES["game"]
    dump_tables(extra["dump"], "raleightabledata", {**EXTRA_TABLES, "game": (games[0], [*games[1], (4, 2020, "2020-09-04", "Mize", 3)])})  # fmt: skip
    (p,) = build_extra(extra)["programs"]
    assert [g["elements"][1] for g in p["games"]][2:] == ["2015 White", "2018 White"]
    extra_mapping(
        extra,
        numbers=[],
        jersey={**EXTRA_MAPPING["programs"][0]["jersey"],
                3: {"elements": ["2015 White", "2018 White"], "held": True, "by_game": {"2019-09-07": "2015 White"}}},
    )  # fmt: skip
    with pytest.raises(hs_uniforms.Problems) as e:
        build_extra(extra)
    assert "raleightabledata jersey 3: by_game 2019-09-07 is no game of this row." in e.value.lines


def test_drawn_patches_skip_undrawn_jerseys(extra):
    """With `drawn`, a patch lands only on games whose element in that slot has a file drawn with it."""
    extra_mapping(extra, patches=[{"token": "SBC", "seasons": [2015, 2019], "drawn": True}])
    (p,) = build_extra(extra)["programs"]
    assert [g["patches"] for g in p["games"]] == [[("jersey", "SBC")], [("jersey", "SBC")], []]


def test_a_patch_can_be_on_some_jerseys_only(extra):
    """With `elements`, it lands only on games in one of them; a name that isn't one stops the import."""
    extra_mapping(extra, patches=[{"token": "SBC", "seasons": [2015, 2019], "elements": ["2018 White"]}])
    (p,) = build_extra(extra)["programs"]
    worn = [(g["elements"][1], bool(g["patches"])) for g in p["games"]]
    assert {jersey for jersey, patched in worn if patched} == {"2018 White"} and not all(patched for _, patched in worn)
    extra_mapping(extra, patches=[{"token": "SBC", "seasons": [2015, 2019], "elements": ["2018 Wite"]}])
    with pytest.raises(hs_uniforms.Problems) as e:
        build_extra(extra)
    assert e.value.lines == ["raleightabledata patch 'SBC': '2018 Wite' is not a Raleigh jersey element."]


def test_a_patch_can_start_partway_through_its_seasons(extra):
    """With `from`, a patch lands only on games that day or later."""
    days = [g["date"] for g in build_extra(extra)["programs"][0]["games"]]
    extra_mapping(extra, patches=[{"token": "SBC", "seasons": [2015, 2019], "from": days[1]}])
    (p,) = build_extra(extra)["programs"]
    assert [g["patches"] for g in p["games"]] == [[], [("jersey", "SBC")], [("jersey", "SBC")]]


def test_a_variation_can_end_partway_through_its_seasons(extra):
    """With `to`, it lands only on games through that day; a variation is recorded as a patch is."""
    days = [g["date"] for g in build_extra(extra)["programs"][0]["games"]]
    extra_mapping(extra, patches=[{"token": "NoName", "seasons": [2015, 2019], "to": days[1]}])
    (p,) = build_extra(extra)["programs"]
    assert [g["patches"] for g in p["games"]] == [[("jersey", "NoName")], [("jersey", "NoName")], []]


def test_extra_problems_are_listed_together(extra):
    """Undrawn files, unknown or unworn patches, an unknown jersey, rules that number no game or overlap, and a held row worn unheld."""
    extra_mapping(
        extra,
        patches=[{"token": "Nope", "seasons": [2015, 2015]}],
        helmet={1: ["2012 Maroon"], 2: ["2012 Maroon"]},
        jersey={1: ["2015 White"], 2: {"elements": ["2015 White"], "file": "Nothing"}, 3: ["2018 White"]},
        numbers=[{"number": "1", "jersey": "Nope"}],
    )  # fmt: skip
    with pytest.raises(hs_uniforms.Problems) as e:
        build_extra(extra)
    assert e.value.lines == [
        "raleightabledata jersey 2: no element it lists has a file 'Nothing'.",
        "raleightabledata patch 'Nope' is not a football patch or variation in the vocabulary.",
        "raleightabledata number rule 1: jersey 'Nope' is not a Raleigh jersey element.",
    ]
    extra_mapping(
        extra,
        patches=[{"token": "SBC", "seasons": [1990, 1990]}],
        helmet={1: ["2012 Maroon"], 2: ["2012 Maroon"]},
        jersey={1: ["2015 White"], 2: {"elements": ["2015 White", "2018 White"], "file": "2015 White 9 Liberty Bowl A"}, 3: ["2018 White"]},
        numbers=[{"number": "7", "seasons": [2015, 2016]}, {"number": "8", "seasons": [2016, None]},
                 {"number": "5", "game": "1999-01-01"}],
    )  # fmt: skip
    dump_tables(extra["dump"], "raleightabledata", {**EXTRA_TABLES, "game": (EXTRA_TABLES["game"][0], [*EXTRA_TABLES["game"][1], (4, 2018, "2018-12-30", "Mize", 2)])})  # fmt: skip
    with pytest.raises(hs_uniforms.Problems) as e:
        build_extra(extra)
    assert e.value.lines == [
        "raleightabledata game 2 (2016): helmet 2 takes '2012 Maroon', but '2016 Maroon' was out by then.",
        "raleightabledata game 4 (2018): helmet 2 takes '2012 Maroon', but '2016 Maroon' was out by then.",
        "raleightabledata game 4 (2018): '2018 White' has no file '2015 White 9 Liberty Bowl A'.",
        "raleightabledata game 3 (2019): helmet 2 takes '2012 Maroon', but '2016 Maroon' was out by then.",
        "raleightabledata patch 'SBC' (1990–1990) is on no game.",
        "raleightabledata number rule 5 (game, 1999-01-01) gives no game its number.",
        "raleightabledata number rules 7 and 8 (season) cover the same seasons.",
    ]


@pytest.mark.parametrize(
    "changes",
    [
        {"patches": [{"token": "SBC", "seasons": [2015]}]},
        {"patches": [{"token": "SBC", "seasons": [2015, 2016], "slot": "hat"}]},
        {"patches": [{"token": "SBC", "seasons": [2015, 2016], "from": "November"}]},
        {"patches": [{"token": "SBC", "seasons": [2015, 2016], "to": "November"}]},
        {"patches": [{"token": "SBC", "seasons": [2015, 2016], "elements": "2015 White"}]},
        {"event_patches": "socks"},
        {"unconfirmed": {"games": ["2015-09-04"], "reason": "No photo."}},
        {"unconfirmed": ["2015-09-04"]},
        {"unconfirmed": [{"games": ["2015-09-04"]}]},
        {"unconfirmed": [{"games": [], "reason": "No photo."}]},
        {"unconfirmed": [{"games": ["2015-09-04"], "reason": " "}]},
        {"event_patches_from": "1981"},
        {"jersey": {1: {"elements": ["2015 White"], "number": "44"}}},
        {"numbers": [{"number": 44}]},
        {"numbers": [{"number": "4", "seasons": [2000]}]},
        {"numbers": [{"number": "4", "seasons": [2001, 2000]}]},
        {"numbers": [{"number": "4", "game": "2015-09-04", "seasons": 2015}]},
        {"numbers": [{"number": "4", "jersey": "2015 White", "combination": ["a", "b", "c"]}]},
        {"numbers": [{"number": "4", "combination": ["a", "b"]}]},
        {"numbers": [{"number": "4", "jersey": 7}]},
        {"numbers": [{"number": "4", "colour": "white"}]},
        {"jersey": {1: {"elements": ["2015 White"], "colour": "white"}}},
        {"jersey": {1: {"elements": [], "held": True}}},
        {"jersey": {1: {"elements": ["2015 White"], "by_game": {"2015-09-04": "2018 White"}}}},
        {"jersey": {1: {"elements": ["2015 White"], "by_game": ["2015 White"]}}},
        {"jersey": {1: {"elements": ["2015 White"], "by_game": {2015: "2015 White"}}}},
    ],
)
def test_malformed_extras_are_refused(extra, changes):
    """A patch needs a token and [first, last]; event_patches names a slot; a row's dict keys are checked."""
    extra_mapping(extra, **changes)
    with pytest.raises(hs_uniforms.Problems):
        build_extra(extra)


def test_main_reads_another_config(extra, capsys):
    """--config names the mapping, from the project root; its problems name it too."""
    argv = ["check", "--dump", str(extra["dump"]), "--root", str(extra["root"]), "--config", str(EXTRA_CONFIG)]
    assert hs_uniforms.main(argv) == 0
    assert "Raleigh: 3 games" in capsys.readouterr().out
    extra_mapping(extra, pants={})
    assert hs_uniforms.main(argv) == 1
    assert "problem(s) to settle in configs/imports/extra.yaml:" in capsys.readouterr().out


PATCHES = """
SELECT g.played_on, t.label FROM appearance_tokens at JOIN tokens t ON t.id = at.token_id
JOIN appearances a ON a.id = at.appearance_id JOIN games g ON g.id = a.game_id ORDER BY 1, 2
"""
NUMBERS = """
SELECT g.played_on, n.number, n.player FROM appearance_numbers n JOIN appearances a ON a.id = n.appearance_id
JOIN games g ON g.id = a.game_id ORDER BY 1
"""
APPEARANCE_FILES = (
    "SELECT af.viewpoint::text, f.path FROM appearance_files af JOIN element_files f ON f.id = af.file_id ORDER BY 1"
)


def extra_games(database: str) -> None:
    """Raleigh's three extra games in the database, each in its season, the second at the Liberty Bowl."""
    with helpers.psycopg_connect(database) as conn:
        mize = conn.execute("SELECT id FROM teams WHERE name = 'Mize'").fetchone()[0]
        raleigh = conn.execute("SELECT id FROM teams WHERE name = 'Raleigh'").fetchone()[0]
        for legacy_id, _, day, _, _ in EXTRA_TABLES["game"][1]:
            event = "Liberty Bowl" if legacy_id == 2 else None
            game = conn.execute(
                "INSERT INTO games (sport, played_on, source, event) VALUES ('football', %s, 'cfbd', %s) RETURNING id",
                (day, event),
            ).fetchone()[0]
            season = conn.execute(
                "INSERT INTO seasons (program_id, year_start, label) SELECT p.id, %s, %s FROM programs p "
                "WHERE p.team_id = %s AND p.sport = 'football' "
                "ON CONFLICT (program_id, year_start) DO UPDATE SET label = EXCLUDED.label RETURNING id",
                (int(day[:4]), day[:4], raleigh),
            ).fetchone()[0]
            conn.execute(
                "INSERT INTO appearances (game_id, team_id, side, season_id) "
                "VALUES (%s, %s, 'home', %s), (%s, %s, 'away', NULL)",
                (game, raleigh, season, game, mize),
            )
            conn.execute(
                "INSERT INTO legacy_rows (schema, \"table\", legacy_id, game_id) VALUES ('raleightabledata', 'game', %s, %s)",
                (str(legacy_id), game),
            )


def test_load_writes_files_and_patches(extra, database, capsys):
    """The number rules load, and each game gets its number; patches and the chosen files are on their games."""
    assert elements.main(["load", "--apply", "--root", str(extra["root"])]) == 0
    extra_games(database)
    argv = [
        "load",
        "--apply",
        "--dump",
        str(extra["dump"]),
        "--root",
        str(extra["root"]),
        "--config",
        str(EXTRA_CONFIG),
    ]
    assert hs_uniforms.main(argv) == 0
    out = capsys.readouterr().out
    assert "combinations inserted: 2" in out and "patches recorded: 4" in out and "files shown: 2" in out
    assert "event patches not drawn on the element: 0" in out and "number rules: 5" in out
    assert [(str(d), n, p) for d, n, p in helpers.rows(database, NUMBERS)] == [
        ("2015-09-04", "44", "Game Rule"), ("2016-12-30", "44", "Jersey Rule"), ("2019-09-06", "9", None),
    ]  # fmt: skip
    first = helpers.rows(database, PATCHES)
    assert [(str(d), t) for d, t in first] == [
        ("2015-09-04", "Sun Belt"), ("2016-12-30", "Liberty Bowl"), ("2016-12-30", "Sun Belt"),
        ("2019-09-06", "CFB 150"),
    ]  # fmt: skip
    assert helpers.rows(database, APPEARANCE_FILES) == [
        ("front", R + "Jerseys Front/2015 White/2015 White 9 Liberty Bowl A.png"),
        ("icon", R + "Jerseys Icon/2015 White/2015 White 9 Liberty Bowl A.png"),
    ]
    # A rerun with B chosen and no CFB150 replaces the patches and files of these appearances.
    extra_mapping(
        extra,
        patches=EXTRA_MAPPING["programs"][0]["patches"][:1],
        jersey={**EXTRA_MAPPING["programs"][0]["jersey"], 2: {"elements": ["2015 White"], "file": "2015 White 9 Liberty Bowl B"}},
    )  # fmt: skip
    assert hs_uniforms.main(argv) == 0
    assert "combinations inserted: 0" in capsys.readouterr().out
    assert [t for _, t in helpers.rows(database, PATCHES)] == [
        "Sun Belt",
        "Liberty Bowl",
        "Sun Belt",
    ]
    assert helpers.rows(database, APPEARANCE_FILES) == [
        ("front", R + "Jerseys Front/2015 White/2015 White 9 Liberty Bowl B.png")
    ]
    # With event_patches_from after it, the 2016 Liberty Bowl gets no event patch.
    extra_mapping(extra, event_patches_from=2017)
    assert hs_uniforms.main(argv) == 0
    assert "Liberty Bowl" not in [t for _, t in helpers.rows(database, PATCHES)]
    capsys.readouterr()
    # The rules are the config's: a rerun replaces them; a game rule for a game not in the database is skipped.
    extra_mapping(extra, numbers=[{"number": "2"}, {"number": "5", "game": "2016-12-30"}])
    with helpers.psycopg_connect(database) as conn:
        conn.execute("DELETE FROM legacy_rows WHERE \"table\" = 'game' AND legacy_id = '2'")
    assert hs_uniforms.main(argv) == 0
    out = capsys.readouterr().out
    assert "number rules: 1" in out and "number rules for games not in the database: 1" in out
    assert [n for _, n, _ in helpers.rows(database, NUMBERS)] == ["2", "2", "2"]


def test_load_stops_on_missing_tokens_and_files(extra, database, capsys):
    """A shown file or a patch token missing from the database stops the load before anything is written."""
    write(extra["root"], [p for p in EXTRA if "Icon" not in p])
    assert elements.main(["load", "--apply", "--root", str(extra["root"])]) == 0
    with helpers.psycopg_connect(database) as conn:
        raleigh = conn.execute("SELECT id FROM teams WHERE name = 'Raleigh'").fetchone()[0]
        conn.execute("INSERT INTO programs (team_id, sport) VALUES (%s, 'football') ON CONFLICT DO NOTHING", (raleigh,))
    write(extra["root"], EXTRA)
    argv = [
        "load",
        "--apply",
        "--dump",
        str(extra["dump"]),
        "--root",
        str(extra["root"]),
        "--config",
        str(EXTRA_CONFIG),
    ]
    assert hs_uniforms.main(argv) == 1
    out = capsys.readouterr().out
    assert f"{R}Jerseys Icon/2015 White/2015 White 9 Liberty Bowl A.png: not in the database" in out
    write(extra["root"], EXTRA)
    assert elements.main(["load", "--apply", "--root", str(extra["root"])]) == 0
    with helpers.psycopg_connect(database) as conn:
        conn.execute("DELETE FROM element_file_tokens WHERE token_id IN (SELECT id FROM tokens WHERE token = 'CFB150')")
        conn.execute("DELETE FROM tokens WHERE token = 'CFB150'")
    assert hs_uniforms.main(argv) == 1
    assert "Token 'CFB150' (football) is not in the database: run elements.py load first." in capsys.readouterr().out
    assert helpers.rows(database, "SELECT count(*) FROM combinations") == [(0,)]


# ------------------------------------------------------------------ one table per uniform (men's basketball)

MBK = "Men's Basketball/Mississippi State"
MBK_INVENTORY = [
    f"{MBK}/Jerseys Front/2017 White/2017 White 11.png",
    f"{MBK}/Jerseys Front/2017 White/2017 White 11 NCAA.png",
    f"{MBK}/Jerseys Back/2017 White/2017 White 11 B.png",
    f"{MBK}/Jerseys Front/2018 Gray/2018 Gray 0.png",
    f"{MBK}/Jerseys Front/2018 Gray/2018 Gray 5.png",
    f"{MBK}/Jerseys Front/2020 White/2020 White 1.png",
    f"{MBK}/Shorts Left/2018 Gray/2018 Gray.png",
    f"{MBK}/Shorts Left/2019 White/2019 White.png",
    f"{MBK}/Shorts Left/2020 White/2020 White.png",
]
MBK_MAPPING = {
    "sport": "mens_basketball",
    "reviewed_by": "reviewer",
    "seasons": "academic",
    "legacy": {
        "slots": ["jersey", "shorts"],
        "table": "uniform",
        "id": "uniformID",
        "name": "uName",
        "image": "uImage",
    },
    "programs": [
        {
            "team": "Mississippi State",
            "schema": "mbktabledata",
            "jersey": {
                1: {"elements": ["2020 White"], "number": "1", "player": "Reggie Perry"},
                2: {"elements": ["2018 Gray"], "number": "0", "player": "Nick Weatherspoon"},
                3: {"elements": ["2018 Gray"], "number": "5"},
                4: {
                    "elements": ["2017 White"],
                    "number": "11",
                    "player": "Quinndary Weatherspoon",
                    "file": ["2017 White 11 NCAA", "2017 White 11 B"],
                },
            },
            "shorts": {1: ["2020 White"], 2: ["2018 Gray"], 3: ["2018 Gray"], 4: ["2019 White"]},
        }
    ],
}
MBK_TABLES = {
    "uniform": (
        ["uniformID", "uColor", "uName", "uImage", "uDesign"],
        [(1, "white", "2020 white uniforms perry", "u1.png", "banner"), (2, "gray", "2020 gray uniforms n weatherspoon", "u2.png", "banner"),
         (3, "gray", "2020 gray uniforms molinar", "u3.png", "banner"), (4, "white", "2019 white uniforms q weatherspoon", "u4.png", "banner"),
         (5, "white", "unworn", "u5.png", "banner"), (6, "white", None, None, None)],
    ),
    "game": (
        ["gameID", "yr", "gameday", "opponentName", "uniformID"],
        [(1, "19-2020", "2019-11-05", "Ole Miss", 1), (2, "19-2020", "2019-11-08", "Ole Miss", 1),
         (3, "19-2020", "2020-01-01", "Ole Miss", 2), (4, "19-2020", "2020-01-04", "Ole Miss", 3),
         (5, "18-2019", "2018-11-06", "Ole Miss", 4), (6, "20-2021", "2020-11-25", "Ole Miss", 1)],
    ),
}  # fmt: skip
MBK_CONFIG = Path("configs/imports/mbk_test.yaml")


@pytest.fixture
def mbk(project, tmp_path) -> dict:
    """A project with men's basketball's inventory, a one-table mapping config and its dump."""
    write(project, MBK_INVENTORY)
    (project / "configs" / "imports").mkdir(exist_ok=True)
    (project / MBK_CONFIG).write_text(yaml.safe_dump(MBK_MAPPING))
    dump = tmp_path / "dump"
    dump.mkdir()
    dump_tables(dump, "mbktabledata", MBK_TABLES)
    return {"root": project, "dump": dump}


def mbk_mapping(mbk, **changes) -> None:
    """Rewrite the basketball config with top-level `changes`, and program keys under `program`."""
    program = {**MBK_MAPPING["programs"][0], **changes.pop("program", {})}
    (mbk["root"] / MBK_CONFIG).write_text(yaml.safe_dump({**MBK_MAPPING, **changes, "programs": [program]}))


def build_mbk(mbk) -> dict:
    """hs_uniforms.build on the basketball site."""
    return hs_uniforms.build(mbk["root"], mbk["dump"], mbk["root"] / elements.INVENTORY, MBK_CONFIG)


def test_a_one_table_layout_with_academic_seasons_and_row_numbers(mbk, capsys):
    """Each game names a uniform row; seasons are the year they began; a row's number becomes the fewest rules."""
    result = build_mbk(mbk)
    assert result["slots"] == ["jersey", "shorts"]
    (p,) = result["programs"]
    assert [(g["date"], g["year"], g["elements"], g["number"], g["player"]) for g in p["games"]] == [
        ("2018-11-06", 2018, ("2017 White", "2019 White"), "11", "Quinndary Weatherspoon"),
        ("2019-11-05", 2019, ("2020 White", "2020 White"), "1", "Reggie Perry"),
        ("2019-11-08", 2019, ("2020 White", "2020 White"), "1", "Reggie Perry"),
        ("2020-01-01", 2019, ("2018 Gray", "2018 Gray"), "0", "Nick Weatherspoon"),
        ("2020-01-04", 2019, ("2018 Gray", "2018 Gray"), "5", None),
        ("2020-11-25", 2020, ("2020 White", "2020 White"), "1", "Reggie Perry"),
    ]
    rules = [(r["scope"], r["number"], r["jersey"], r["game"], r["first"], r["last"]) for r in p["numbers"]]
    assert rules == [
        ("jersey", "11", "2017 White", None, 2018, 2018),
        ("game", "0", None, "2020-01-01", None, None),
        ("game", "5", None, "2020-01-04", None, None),
        ("jersey", "1", "2020 White", None, 2019, 2020),
    ]
    rows = {r["id"]: r for r in p["legacy_rows"]}
    assert sorted(rows) == [1, 2, 3, 4, 5, 6] and {r["table"] for r in rows.values()} == {"uniform"}
    assert {r["kind"] for r in rows.values()} == {"combination"}
    assert rows[1]["spans"] == [(("2020 White", "2020 White"), 2019, 2020, 3)] and rows[5]["spans"] == []
    hs_uniforms.report(result)
    out = capsys.readouterr().out
    assert "Mississippi State: 6 games, 3 combinations, from 6 legacy combinations." in out
    assert "  2 legacy row(s) no game wears: uniform 5, uniform 6" in out


def test_a_file_for_each_view(mbk):
    """A row's files each show in the views they are drawn in, the first listed first; one not drawn is refused."""
    (p,) = build_mbk(mbk)["programs"]
    (game,) = [g for g in p["games"] if g["date"] == "2018-11-06"]
    assert [(slot, view, Path(path).stem) for slot, view, path in game["files"]] == [
        ("jersey", "back", "2017 White 11 B"), ("jersey", "front", "2017 White 11 NCAA"),
    ]  # fmt: skip
    jersey = {**MBK_MAPPING["programs"][0]["jersey"]}
    jersey[4] = {"elements": ["2017 White"], "file": ["2017 White 11 NCAA", "2017 White 11", "2017 White 11 B"]}
    mbk_mapping(mbk, program={"jersey": jersey})
    (p,) = build_mbk(mbk)["programs"]
    (game,) = [g for g in p["games"] if g["date"] == "2018-11-06"]
    assert [Path(path).stem for _, _, path in game["files"]] == ["2017 White 11 B", "2017 White 11 NCAA"]
    jersey[4] = {"elements": ["2017 White"], "file": ["2017 White 11", "Nope"]}
    mbk_mapping(mbk, program={"jersey": jersey})
    with pytest.raises(hs_uniforms.Problems) as e:
        build_mbk(mbk)
    assert e.value.lines == ["mbktabledata jersey 4: no element it lists has a file 'Nope'."]


def test_row_patches_and_doubleheaders(mbk):
    """A row's patches are on its games; the two games of a doubleheader each get their own number rule."""
    columns = [*MBK_TABLES["game"][0], "dh"]
    games = [(*g, {3: 1, 4: 2}.get(g[0], 0)) for g in MBK_TABLES["game"][1]]
    games = [(*g[:2], "2020-01-01", *g[3:]) if g[0] == 4 else g for g in games]
    dump_tables(mbk["dump"], "mbktabledata", {**MBK_TABLES, "game": (columns, games)})
    jersey = {**MBK_MAPPING["programs"][0]["jersey"]}
    jersey[4] = {**jersey[4], "patches": ["NCAA"]}
    mbk_mapping(mbk, program={"jersey": jersey})
    (p,) = build_mbk(mbk)["programs"]
    by_day = {g["date"]: g for g in p["games"]}
    assert (by_day["2020-01-01 game 1"]["number"], by_day["2020-01-01 game 2"]["number"]) == ("0", "5")
    assert by_day["2018-11-06"]["patches"] == [("jersey", "NCAA")]
    assert [g["date"] for g in p["games"] if g["patches"]] == ["2018-11-06"]


def test_unconfirmed_games(mbk, capsys):
    """A listed game carries its reason, one game of a doubleheader alone; a date with no game, or listed twice, is a problem."""
    columns = [*MBK_TABLES["game"][0], "dh"]
    games = [(*g, {3: 1, 4: 2}.get(g[0], 0)) for g in MBK_TABLES["game"][1]]
    games = [(*g[:2], "2020-01-01", *g[3:]) if g[0] == 4 else g for g in games]
    dump_tables(mbk["dump"], "mbktabledata", {**MBK_TABLES, "game": (columns, games)})
    mbk_mapping(mbk, program={"unconfirmed": [{"games": ["2020-01-01 game 2"], "reason": "No photo.\n"}]})
    result = build_mbk(mbk)
    assert {g["date"]: g["unconfirmed"] for g in result["programs"][0]["games"] if g["unconfirmed"]} == {
        "2020-01-01 game 2": "No photo."
    }
    hs_uniforms.report(result)
    assert "  1 game(s) with an unconfirmed uniform: 2020-01-01 game 2\n" in capsys.readouterr().out
    twice = [
        {"games": ["2020-01-01", "2020-01-01 game 1"], "reason": "a"},
        {"games": ["2020-01-01 game 1"], "reason": "b"},
    ]
    mbk_mapping(mbk, program={"unconfirmed": twice})
    with pytest.raises(hs_uniforms.Problems) as e:
        build_mbk(mbk)
    assert e.value.lines == [
        "mbktabledata unconfirmed 2020-01-01: no game was played then.",
        "mbktabledata unconfirmed 2020-01-01 game 1 is listed 2 times.",
    ]


UNCONFIRMED = """
SELECT g.played_on, t.name, a.unconfirmed_reason FROM appearances a JOIN games g ON g.id = a.game_id
JOIN teams t ON t.id = a.team_id WHERE a.unconfirmed_reason IS NOT NULL ORDER BY 1, 2
"""


def test_load_marks_unconfirmed_games(site, database, capsys):
    """The team's appearance gets the reason, its opponent's none; a game taken off the list is confirmed by a rerun."""
    assert elements.main(["load", "--apply", "--root", str(site["root"])]) == 0
    games(database)
    with_mapping(site, unconfirmed=[{"games": ["2016-09-02", "2018-09-07"], "reason": "No photo."}])
    assert run(site, "load", "--apply") == 0
    assert "unconfirmed uniforms: 2" in capsys.readouterr().out
    assert [(str(d), t, r) for d, t, r in helpers.rows(database, UNCONFIRMED)] == [
        ("2016-09-02", "Raleigh", "No photo."), ("2018-09-07", "Raleigh", "No photo."),
    ]  # fmt: skip
    with_mapping(site, unconfirmed=[{"games": ["2018-09-07"], "reason": "No photo."}])
    assert run(site, "load", "--apply") == 0
    assert "unconfirmed uniforms: 1" in capsys.readouterr().out
    assert [str(d) for d, _, _ in helpers.rows(database, UNCONFIRMED)] == ["2018-09-07"]


def test_postseason():
    """A tournament's location is postseason; home, road, neutral and none are not."""
    for location in ("secT", "ncaaCWS", "nitSemis", "wnit"):
        assert hs_uniforms.postseason({"location": location})
    for g in ({"location": "home"}, {"location": "neutral"}, {"location": None}, {}):
        assert not hs_uniforms.postseason(g)


def test_a_combination_rule_for_the_usual_number():
    """A combination's usual number is one rule over its seasons, its exceptions game rules; a tie is all game rules.

    Regular-season games decide it, even against more postseason ones, which
    count only to break a tie or where there are no others.
    """

    def game(day: str, year: int, pants: str, number: str | None, postseason: bool = False) -> dict:
        """A game in the maroon jersey with `pants`, showing `number`."""
        return {
            "date": day,
            "year": year,
            "elements": ("H", "Maroon", pants),
            "row": {"number": number, "player": None},
            "postseason": postseason,
        }

    games = [
        game("a", 2019, "White", "44"), game("b", 2019, "White", "44"), game("c", 2019, "White", "5"),
        game("d", 2019, "Gray", "24"), game("e", 2020, "White", "44"), game("f", 2020, "Gray", "3"),
        game("g", 2020, "Black", "1"), game("h", 2020, "Black", "2"), game("i", 2020, "Black", None),
        game("j", 2021, "White", "14"), game("k", 2021, "White", "21", True), game("l", 2021, "White", "21", True),
        game("m", 2021, "Gray", "7", True), game("n", 2021, "Gray", "8", True), game("o", 2021, "Gray", "8", True),
        game("p", 2021, "Black", "1"), game("q", 2021, "Black", "2"), game("r", 2021, "Black", "2", True),
    ]  # fmt: skip
    rules = hs_uniforms.row_rules(games, 1)
    found = [
        (r["scope"], r["number"], (r["combination"] or ("",))[-1], r["game"], r["first"], r["last"]) for r in rules
    ]
    assert sorted(found, key=str) == sorted([
        ("combination", "44", "White", None, 2019, 2020), ("combination", "24", "Gray", None, 2019, 2019),
        ("combination", "3", "Gray", None, 2020, 2020), ("game", "5", "", "c", None, None),
        ("game", "1", "", "g", None, None), ("game", "2", "", "h", None, None),
        ("combination", "14", "White", None, 2021, 2021), ("game", "21", "", "k", None, None),
        ("game", "21", "", "l", None, None), ("combination", "8", "Gray", None, 2021, 2021),
        ("game", "7", "", "m", None, None), ("combination", "2", "Black", None, 2021, 2021),
        ("game", "1", "", "p", None, None),
    ], key=str)  # fmt: skip


def test_one_table_problems(mbk):
    """An element not out by its season's end, a game naming no row, and a bad layout or seasons are refused."""
    games = [
        *MBK_TABLES["game"][1],
        (7, "17-2018", "2017-11-10", "Ole Miss", 1),
        (8, "19-2020", "2019-12-01", "Ole Miss", 9),
    ]
    dump_tables(mbk["dump"], "mbktabledata", {**MBK_TABLES, "game": (MBK_TABLES["game"][0], games)})
    with pytest.raises(hs_uniforms.Problems) as e:
        build_mbk(mbk)
    assert e.value.lines == [
        "mbktabledata game 7 (17-2018): no element of jersey 1 ('2020 white uniforms perry') was out by then.",
        "mbktabledata game 7 (17-2018): no element of shorts 1 ('2020 white uniforms perry') was out by then.",
        "mbktabledata game 8: uniform 9 is not in the dump.",
    ]
    for changes, start in (
        ({"legacy": {"slots": ["shorts"], "table": "uniform", "id": "uniformID", "name": "uName", "image": "uImage"}}, "`legacy`"),
        ({"legacy": ["jersey"]}, "`legacy`"),
        ({"seasons": "calendar"}, "`seasons`"),
        ({"program": {"shorts": {**MBK_MAPPING["programs"][0]["shorts"], 1: {"elements": ["2020 White"], "number": "1"}}}},
         "mbktabledata: only a jersey row gives a number (1)."),
        ({"program": {"shorts": {**MBK_MAPPING["programs"][0]["shorts"], 1: {"elements": ["2020 White"], "patches": ["NCAA"]}}}},
         "mbktabledata: only a jersey row gives patches (1)."),
        ({"program": {"jersey": {**MBK_MAPPING["programs"][0]["jersey"], 1: {"elements": ["2020 White"], "patches": "NCAA"}}}},
         "mbktabledata jersey 1: map a legacy id"),
        ({"program": {"jersey": {**MBK_MAPPING["programs"][0]["jersey"], 1: {"elements": ["2020 White"], "patches": ["Nope"]}}}},
         "mbktabledata jersey 1: 'Nope' is not a mens_basketball patch"),
        ({"program": {"jersey": {**MBK_MAPPING["programs"][0]["jersey"], 1: {"elements": ["2020 White"], "player": "X"}}}},
         "mbktabledata jersey 1: map a legacy id"),
        ({"program": {"numbers": [{"number": "1", "combination": ["a", "b", "c"]}]}}, "mbktabledata number rule"),
    ):  # fmt: skip
        mbk_mapping(mbk, **changes)
        with pytest.raises(hs_uniforms.Problems) as e:
            build_mbk(mbk)
        assert e.value.lines[0].startswith(start), e.value.lines


def test_one_table_load(mbk, database, capsys):
    """Each game's appearance gets its combination; each uniform row is recorded as its combination; rules load."""
    assert elements.main(["load", "--apply", "--root", str(mbk["root"])]) == 0
    with helpers.psycopg_connect(database) as conn:
        conn.execute("INSERT INTO sports (slug, directory, label) VALUES ('mens_basketball', 'Men''s Basketball', 'x') "
                     "ON CONFLICT DO NOTHING")  # fmt: skip
        msu, rebels = (
            conn.execute("SELECT id FROM teams WHERE name = %s", (n,)).fetchone()[0]
            for n in ("Mississippi State", "Ole Miss")
        )
        for legacy_id, _, day, _, _ in MBK_TABLES["game"][1]:
            game = conn.execute(
                "INSERT INTO games (sport, played_on, source) VALUES ('mens_basketball', %s, 'cbbd') RETURNING id",
                (day,),
            ).fetchone()[0]
            conn.execute("INSERT INTO appearances (game_id, team_id, side) VALUES (%s, %s, 'home'), (%s, %s, 'away')",
                         (game, msu, game, rebels))  # fmt: skip
            conn.execute(
                "INSERT INTO legacy_rows (schema, \"table\", legacy_id, game_id) VALUES ('mbktabledata', 'game', %s, %s)",
                (str(legacy_id), game),
            )
    run = ["load", "--apply", "--dump", str(mbk["dump"]), "--root", str(mbk["root"]), "--config", str(MBK_CONFIG)]
    assert hs_uniforms.main(run) == 0
    out = capsys.readouterr().out
    assert (
        "combinations inserted: 3" in out and "appearances given a combination: 6" in out and "number rules: 4" in out
    )
    assert helpers.rows(database, LEGACY)[0] == ("uniform", "1", None, True, "reviewer", None, "u1.png")
    assert helpers.rows(database, "SELECT count(*) FROM legacy_rows WHERE \"table\" = 'uniform'") == [(6,)]
    worn = [r for r in helpers.rows(database, WORN) if r[1] == "Mississippi State"]
    assert [(str(d), c) for d, _, c in worn][:2] == [
        ("2018-11-06", "2017 White / 2019 White"),
        ("2019-11-05", "2020 White / 2020 White"),
    ]


def test_a_game_since_the_dump(mbk, database, capsys):
    """A `later` game takes the legacy row it names, and its number, and is found in the database by its date."""
    mbk_mapping(mbk, program={"later": {date(2020, 12, 28): 1, "2021-01-02 game 2": 2}})
    (p,) = build_mbk(mbk)["programs"]
    game, second = p["games"][-2:]
    assert (game["id"], game["date"], game["year"]) == (None, "2020-12-28", 2020)
    assert (game["elements"], game["number"], game["player"]) == (("2020 White", "2020 White"), "1", "Reggie Perry")
    assert (second["date"], second["year"], second["number"]) == ("2021-01-02 game 2", 2020, "0")
    assert elements.main(["load", "--apply", "--root", str(mbk["root"])]) == 0
    with helpers.psycopg_connect(database) as conn:
        conn.execute("INSERT INTO sports (slug, directory, label) VALUES ('mens_basketball', 'Men''s Basketball', 'x') "
                     "ON CONFLICT DO NOTHING")  # fmt: skip
        team = conn.execute("SELECT id FROM teams WHERE name = 'Mississippi State'").fetchone()[0]
        new = conn.execute(
            "INSERT INTO games (sport, played_on, source) VALUES ('mens_basketball', '2020-12-28', 'cbbd') RETURNING id"
        ).fetchone()[0]
        conn.execute("INSERT INTO appearances (game_id, team_id, side) VALUES (%s, %s, 'home')", (new, team))
    run = ["load", "--apply", "--dump", str(mbk["dump"]), "--root", str(mbk["root"]), "--config", str(MBK_CONFIG)]
    assert hs_uniforms.main(run) == 0
    assert "appearances given a combination: 1" in capsys.readouterr().out
    assert [(str(d), c) for d, _, c in helpers.rows(database, WORN)] == [("2020-12-28", "2020 White / 2020 White")]


def test_later_problems(mbk):
    """A `later` game the dump has, or one with no date or row, stops the import."""
    mbk_mapping(mbk, program={"later": {"2020-11-25": 1}})
    with pytest.raises(hs_uniforms.Problems) as e:
        build_mbk(mbk)
    assert e.value.lines == ["mbktabledata later 2020-11-25: the dump has that game."]
    mbk_mapping(mbk, program={"later": {"December": 1, "2020-12-28": "white"}})
    with pytest.raises(hs_uniforms.Problems) as e:
        build_mbk(mbk)
    assert e.value.lines == [
        "mbktabledata later 2020-12-28: give a date and the legacy row worn.",
        "mbktabledata later December: give a date and the legacy row worn.",
    ]


@pytest.mark.parametrize(
    ("day", "academic", "yr"),
    [
        ("2026-12-28", True, "26-2027"),
        ("2027-01-02", True, "26-2027"),
        ("2027-01-01", False, 2026),
        ("2026-09-05", False, 2026),
    ],
)
def test_later_games_have_their_season(day, academic, yr):
    """A two-year season began the July before; a January bowl is the season before's."""
    (g,) = hs_uniforms.later_games({"later": {day: 7}}, "comboID", academic)
    assert (g["yr"], g["comboID"], hs_uniforms.season(g["yr"], academic)) == (yr, 7, 2026)


# --- a program that lists its own games ---------------------------------------

OWN_CONFIG = Path("configs/imports/own.yaml")
OWN = {
    "sport": "mens_basketball",
    "slots": ["jersey", "shorts"],
    "programs": [
        {
            "team": "Mississippi State",
            "numbers": [{"number": "1", "player": "Reggie Perry"}],
            "patches": [{"token": "NCAA", "games": ["2020-01-01 game 2"]}],
            "files": [
                {"element": "2020 White", "seasons": [2020, 2020], "file": "2020 White 1"},
                {"element": "2020 White", "patch": "NCAA", "games": ["2020-01-01 game 2"], "file": ["2020 White 1"]},
            ],
            "unconfirmed": [{"games": ["2020-01-01 game 1"], "reason": "No photo."}],
            "games": {
                "2020-01-01 game 1": ["2020 White", "2020 White"],
                "2020-01-01 game 2": ["2020 White", "2020 White"],
                "2021-01-04": ["2018 Gray", "2020 White"],
            },
        }
    ],
}


def own(mbk, **changes) -> dict:
    """hs_uniforms.build, with no dump, of the config that lists its own games, its program changed."""
    program = {**OWN["programs"][0], **changes}
    (mbk["root"] / OWN_CONFIG).write_text(yaml.safe_dump({**OWN, "programs": [program]}))
    return hs_uniforms.build(mbk["root"], None, mbk["root"] / elements.INVENTORY, OWN_CONFIG)


def own_problems(mbk, **changes) -> str:
    """The problems `own` raises, as text."""
    with pytest.raises(hs_uniforms.Problems) as e:
        own(mbk, **changes)
    return "\n".join(e.value.lines)


def test_a_program_that_lists_its_own_games(mbk):
    """Each game's elements, number, patch, chosen file (the last rule that fits) and doubt come from the config alone."""
    (p,) = own(mbk)["programs"]
    first, second, third = p["games"]
    assert (first["elements"], first["number"], first["unconfirmed"]) == (
        ("2020 White", "2020 White"),
        "1",
        "No photo.",
    )
    assert (second["patches"], second["unconfirmed"]) == ([("jersey", "NCAA")], None)
    assert first["files"] == second["files"] and first["files"] and third["files"] == []
    assert p["combinations"] == [("2018 Gray", "2020 White"), ("2020 White", "2020 White")]
    assert p["schema"] is None and p["legacy_rows"] == []


def test_a_program_that_lists_its_own_games_problems(mbk):
    """Malformed entries are refused together; so is anything that names no element, file, patch or game."""
    text = own_problems(
        mbk, numbers=[{"number": 1}], games={"2020-01-01": ["2020 White"]}, files=[{"element": "2020 White"}],
        patches=[{"token": "NCAA"}], unconfirmed=[{"games": []}],
    )  # fmt: skip
    for expected in ("numbers: a rule is malformed", "2020-01-01: give one element per slot (jersey, shorts)",
                     "give an element and file", "give a token and its games", "unconfirmed: list groups"):  # fmt: skip
        assert expected in text, expected
    text = own_problems(
        mbk,
        games={"2020-01-01": ["No Such", "2020 White"], "2020-01-02": ["2020 White", "2020 White"]},
        files=[{"element": "2020 White", "file": "Nope"}, {"element": "2018 Gray", "file": "2018 Gray 0"}],
        patches=[{"token": "Nope", "games": ["2019-01-01"]}],
        unconfirmed=[{"games": ["2019-01-01"], "reason": "x"}],
    )
    for expected in ("'No Such' is not a Mississippi State jersey element", "'2020 White' has no file 'Nope'",
                     "patch 'Nope' is not", "patch Nope: no game on 2019-01-01", "2018 Gray '2018 Gray 0': no game shows it",
                     "unconfirmed 2019-01-01: no game"):  # fmt: skip
        assert expected in text, expected
    (mbk["root"] / OWN_CONFIG).write_text(yaml.safe_dump({**OWN, "slots": ["shorts"]}))
    with pytest.raises(hs_uniforms.Problems, match="1 problem"):
        hs_uniforms.build(mbk["root"], None, mbk["root"] / elements.INVENTORY, OWN_CONFIG)
    with pytest.raises(hs_uniforms.Problems) as e:
        hs_uniforms.build(mbk["root"], None, mbk["root"] / elements.INVENTORY, MBK_CONFIG)
    assert "with --dump" in e.value.lines[0]


KEEPER = {
    "numbers": [{"jersey": "2020 White", "number": "00", "player": "Mac Titus"}],
    "patches": [{"token": "NCAA", "games": ["2020-01-01 game 2"]}],
    "files": [{"element": "2020 White", "file": "2020 White 1"}],
    "unconfirmed": [{"games": ["2020-01-01 game 2"], "reason": "Not seen."}],
    "games": {"2020-01-01 game 2": ["2020 White", "2020 White"]},
}


def test_keepers_kits_are_checked_as_the_teams_are(mbk, capsys):
    """A `keeper` section has its own rules and games; its problems say so, and its games are among the team's."""
    result = own(mbk, keeper=KEEPER)
    (p,) = result["programs"]
    (kit,) = p["keeper"]["games"]
    assert (kit["number"], kit["player"], kit["patches"]) == ("00", "Mac Titus", [("jersey", "NCAA")])
    assert own(mbk)["programs"][0]["keeper"] is None
    hs_uniforms.report(result)
    assert "Mississippi State keepers: 1 games, 1 combinations" in capsys.readouterr().out
    text = own_problems(mbk, keeper={**KEEPER, "games": {"2020-02-02": ["No Such", "2020 White"]}})
    assert "Keeper: Mississippi State 2020-02-02: 'No Such' is not a" in text
    assert "Keeper: Mississippi State 2020-02-02: the team has no uniform listed that day." in text


def test_a_libero_is_given_as_a_keeper_is(mbk, capsys):
    """Volleyball's `libero` section is read as a `keeper` one, and named for what it is."""
    result = own(mbk, libero=KEEPER)
    (p,) = result["programs"]
    assert (p["beside"], p["keeper"]["games"][0]["number"]) == ("libero", "00")
    hs_uniforms.report(result)
    assert "Mississippi State liberos: 1 games, 1 combinations" in capsys.readouterr().out
    text = own_problems(mbk, libero={**KEEPER, "games": {"2020-02-02": ["No Such", "2020 White"]}})
    assert "Libero: Mississippi State 2020-02-02: 'No Such' is not a" in text


def test_a_fall_sports_spring_game_is_in_its_season():
    """Soccer's match of February 2021 takes 2020's number rules, where softball's game takes 2021's."""
    rule = hs_uniforms.number_rule({"number": "7", "seasons": 2020}, 1)
    program = {"team": "X", "numbers": [rule], "files": [], "patches": [], "unconfirmed": [], "keeper": None, "beside": None,
               "games": {"2020-09-18": ["2020 Maroon"], "2021-02-28": ["2020 Maroon"]}}  # fmt: skip
    for sport, numbers in (("soccer", ["7", "7"]), ("softball", ["7", None])):
        worn, _ = hs_uniforms.build_worn(program, ["jersey"], sport, {"jersey": {"2020 Maroon": {}}}, {}, set())
        assert [g["number"] for g in worn["games"]] == numbers


def test_a_program_that_lists_its_own_games_loads(mbk, database, capsys):
    """A game is found by its date and doubleheader game; one the database lacks is counted; no dump is needed."""
    own(mbk)
    assert elements.main(["load", "--apply", "--root", str(mbk["root"])]) == 0
    with helpers.psycopg_connect(database) as conn:
        team = conn.execute("SELECT id FROM teams WHERE name = 'Mississippi State'").fetchone()[0]
        for n in (1, 2):
            game = conn.execute(
                "INSERT INTO games (sport, played_on, game_of_day, source) "
                "VALUES ('mens_basketball', '2020-01-01', %s, 'cbbd') RETURNING id",
                (n,),
            ).fetchone()[0]
            conn.execute("INSERT INTO appearances (game_id, team_id, side) VALUES (%s, %s, 'home')", (game, team))
    run = ["load", "--apply", "--root", str(mbk["root"]), "--config", str(OWN_CONFIG)]
    capsys.readouterr()
    assert hs_uniforms.main(run) == 0
    out = capsys.readouterr().out
    assert "appearances given a combination: 2" in out and "\n  games not in the database: 1" in out
    assert "patches recorded: 1" in out and "unconfirmed uniforms: 1" in out
    assert helpers.rows(
        database,
        "SELECT g.game_of_day, a.unconfirmed_reason FROM appearances a JOIN games g ON g.id = a.game_id ORDER BY 1",
    ) == [(1, "No photo."), (2, None)]
    # The keeper's kit goes beside the team's, with its own patch, file and number; a rerun without one clears it.
    kits = (
        "SELECT g.game_of_day, k.number, k.player, k.unconfirmed_reason, k.combination_id = a.combination_id "
        "FROM appearance_keepers k JOIN appearances a ON a.id = k.appearance_id JOIN games g ON g.id = a.game_id"
    )
    marks = "SELECT (SELECT count(*) FROM {0} WHERE keeper), (SELECT count(*) FROM {0} WHERE NOT keeper)"
    own(mbk, keeper=KEEPER)
    for _ in range(2):
        assert hs_uniforms.main(run) == 0
        assert "keeper kits recorded: 1" in capsys.readouterr().out
        assert helpers.rows(database, kits) == [(2, "00", "Mac Titus", "Not seen.", True)]
        assert helpers.rows(database, marks.format("appearance_tokens")) == [(1, 1)]
        assert helpers.rows(database, marks.format("appearance_files"))[0][0] > 0
    own(mbk)
    assert hs_uniforms.main(run) == 0
    assert helpers.rows(database, kits) == [] and helpers.rows(database, marks.format("appearance_tokens")) == [(0, 1)]
