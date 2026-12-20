"""Tests for elements.py: parsing element and file names from the inventory, and loading them into Postgres.

Synthetic inventories on the real configs, written into a throwaway
project. The load tests need a Postgres server (TEST_DATABASE_URL; see
conftest.database) and skip without one.
"""

import elements
import helpers
import inventory
import pytest
import yaml

ROWS = [
    "Football/Raleigh/Helmets Front/2017 Maroon/2017 Maroon Speedflex.png",
    "Football/Raleigh/Helmets Front/2017 Maroon/2017 Maroon Speed.png",
    "Marks/Football/Raleigh/Helmets Left/2017 Maroon/2017 Maroon Speedflex.png",
    "Football/Raleigh/Pants Front/2013 Dark Gray/2013 Dark Gray.png",
    "Football/Mississippi State/Helmets Back/2011 Maroon Matte A/2011 Maroon Matte A Speedflex C D 26.png",
    "Football/Mississippi State/Jerseys Front/2019 Maroon Egg Bowl/2019 Maroon Egg Bowl 03.png",
    "Football/Mississippi State/Jerseys Front/2025 Maroon/2025 Maroon 1 Jones.png",
    "Baseball/Mississippi State/Jerseys Back/2021 Cream/2021 Cream 20 Grad Captain.png",
    "Marks/Baseball/Alabama/Hats Front/Camo/Camo.png",
    "Marks/Logos/Raleigh/Logos Standard/Athletics Primary/Athletics Primary.png",
    "Venues/Football/Mississippi State/Fields Full/2024 Davis Wade/2024 Davis Wade.png",
    "temp/stray.png",
]


def write(project, paths: list) -> None:
    """Write an inventory of `paths` (PNGs, one marker) into the project's assets/inventory.tsv."""
    lines = [inventory.HEADER]
    for n, path in enumerate(paths):
        row = dict.fromkeys(inventory.COLUMNS, "")
        row.update(path=path, kind="png", sha256=f"{n:016x}", width="100", height="80", era="A" if n % 2 else "")
        lines.append("\t".join(inventory.clean(row[c]) for c in inventory.COLUMNS))
    marker = dict.fromkeys(inventory.COLUMNS, "")
    marker.update(path="Football/Raleigh/Helmets Left/.generated", kind="marker")
    lines.append("\t".join(inventory.clean(marker[c]) for c in inventory.COLUMNS))
    (project / "assets" / "inventory.tsv").write_text("\n".join(lines) + "\n")


def build(project, paths=ROWS) -> dict:
    """elements.build on an inventory of `paths`."""
    write(project, paths)
    return elements.build(project, project / elements.INVENTORY)


def by_path(result: dict) -> dict:
    """The built files keyed by path."""
    return {f["path"]: f for f in result["files"]}


def test_build_parses_elements_and_files(project):
    """Year, colorway key, finish, design and sequence from folders; form, letters, number, surname and patches from files."""
    result = build(project)
    els = result["elements"]
    assert len(els) == 7 and len(result["files"]) == 9
    assert els[("Raleigh", "football", "helmet", "2017 Maroon")] == {
        "first_year": 2017, "colorway": "maroon", "finish": None, "design": None, "sequence": None,
    }  # fmt: skip
    assert els[("Raleigh", "football", "pants", "2013 Dark Gray")]["colorway"] == "dark_gray"
    matte = els[("Mississippi State", "football", "helmet", "2011 Maroon Matte A")]
    assert (matte["finish"], matte["design"], matte["sequence"]) == ("Matte", None, "A")
    assert els[("Mississippi State", "football", "jersey", "2019 Maroon Egg Bowl")]["design"] == "Egg Bowl"
    assert els[("Alabama", "baseball", "hat", "Camo")]["first_year"] is None
    files = by_path(result)
    flex, speed, mark = (files[p] for p in ROWS[:3])
    assert (flex["form"], flex["tree"], flex["viewpoint"], flex["era"]) == ("Speedflex", "uniform", "front", None)
    assert (speed["form"], speed["era"], speed["width"], speed["sha256"]) == ("Speed", "A", 100, "0000000000000001")
    assert (mark["tree"], mark["viewpoint"], mark["element"]) == ("mark", "left", flex["element"])
    letters = files[ROWS[4]]
    assert (letters["form"], letters["sequence"], letters["number"], letters["patches"]) == (
        "Speedflex",
        "C D",
        "26",
        [],
    )
    assert files[ROWS[5]]["number"] == "03"
    assert (files[ROWS[6]]["number"], files[ROWS[6]]["surname"]) == ("1", "Jones")
    assert files[ROWS[7]]["patches"] == ["Grad", "Captain"]
    assert sorted(result["sports"].items()) == [("baseball", "Baseball"), ("football", "Football")]
    assert {r[1] for r in result["tokens"]["football"]} >= {"Speedflex", "Matte", "A"}
    grad = next(r for r in result["tokens"]["baseball"] if r[1] == "Grad")
    assert (grad[3], grad[4], grad[5]) == ("modifier", "patch", "adds")


def test_problems_are_listed_together(project):
    """A colorway that isn't one, a file not named for its folder, a stray word, two forms and a bad depth all stop it."""
    bad = [
        "Football/Raleigh/Helmets Front/2017 Plaid/2017 Plaid Speedflex.png",
        "Football/Raleigh/Helmets Front/2017 Maroon/2018 Maroon Speedflex.png",
        "Football/Raleigh/Helmets Front/2017 Maroon/2017 Maroon Speedlfex.png",
        "Football/Raleigh/Helmets Front/2017 Maroon/2017 Maroon Speed Speedflex.png",
        "Football/Raleigh/Helmets Front/2017 Maroon.png",
    ]
    with pytest.raises(elements.Problems) as e:
        build(project, bad)
    assert e.value.lines == [
        f"{bad[0]}: no colorway of configs/slots_global.yaml after the year in '2017 Plaid'.",
        f"{bad[1]}: does not start with its element folder '2017 Maroon'.",
        f"{bad[2]}: 'Speedlfex' is not a token, number or sequence letter.",
        f"{bad[3]}: names more than one form: Speed, Speedflex.",
        f"{bad[4]}: not {{team}}/{{slot}} {{viewpoint}}/{{element}}/{{file}} of a uniform slot.",
    ]


def test_a_token_of_unknown_kind_is_a_problem(project):
    """A vocabulary entry with a kind the tokens table doesn't take stops the load."""
    path = project / "configs" / "modifiers_baseball.yaml"
    data = yaml.safe_load(path.read_text())
    data["tokens"]["odd"] = {"label": "Odd", "kind": "sticker"}
    path.write_text(yaml.safe_dump(data))
    with pytest.raises(elements.Problems, match="1 problem"):
        build(project)


def run(project, *args, **kw) -> int:
    """elements.main with --root."""
    return elements.main([*args, "--root", str(project)], **kw)


def test_main_check_and_problems(project, capsys):
    """check prints the counts per sport; problems are listed and exit 1."""
    write(project, ROWS)
    assert run(project, "check") == 0
    out = capsys.readouterr().out
    assert "7 elements and 9 files." in out and "  football: 5 elements, 7 files" in out
    write(project, ["Football/Raleigh/Helmets Front/2017 Plaid/2017 Plaid.png"])
    assert run(project, "check") == 1
    assert "1 problem(s):" in capsys.readouterr().out


def test_load_needs_a_database(project, monkeypatch):
    """load without --database-url or DATABASE_URL exits with a message."""
    write(project, ROWS)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(SystemExit, match="DATABASE_URL"):
        run(project, "load")


FILES = """
SELECT f.path, t.name, e.slot, e.name, f.tree, f.form, f.number, string_agg(k.token, ',' ORDER BY ft.ordinal)
FROM element_files f JOIN elements e ON e.id = f.element_id JOIN programs p ON p.id = e.program_id
JOIN teams t ON t.id = p.team_id LEFT JOIN element_file_tokens ft ON ft.file_id = f.id
LEFT JOIN tokens k ON k.id = ft.token_id GROUP BY 1, 2, 3, 4, 5, 6, 7 ORDER BY 1
"""


def test_load_dry_run_then_apply_twice_then_prune(project, database, capsys):
    """A dry run writes nothing; --apply writes; again updates; a file gone from the inventory is deleted with its element."""
    write(project, ROWS)
    assert run(project, "load") == 0
    assert "Dry run" in capsys.readouterr().out
    assert helpers.rows(database, "SELECT count(*) FROM elements") == [(0,)]
    assert run(project, "load", "--apply") == 0
    assert "elements inserted: 7" in capsys.readouterr().out
    first = helpers.rows(database, FILES)
    assert run(project, "load", "--apply") == 0
    out = capsys.readouterr().out
    assert "elements updated: 7" in out and "files updated: 9" in out
    assert helpers.rows(database, FILES) == first
    grad = next(r for r in first if r[0] == ROWS[7])
    assert grad[1:] == ("Mississippi State", "jersey", "2021 Cream", "uniform", None, "20", "Grad,Captain")
    assert helpers.rows(database, "SELECT slug, directory FROM sports ORDER BY 1") == [
        ("baseball", "Baseball"),
        ("football", "Football"),
    ]
    write(project, [p for p in ROWS if "Dark Gray" not in p and "Speed.png" not in p])
    assert run(project, "load", "--apply") == 0
    out = capsys.readouterr().out
    assert "files deleted: 2" in out and "elements deleted: 1" in out
    assert helpers.rows(database, "SELECT count(*) FROM elements WHERE name = '2013 Dark Gray'") == [(0,)]


def test_stale_rows_still_referenced_stop_the_load(project, database, capsys):
    """A file gone from the inventory that an appearance shows, or an emptied element a legacy row holds, is listed; nothing is written."""
    write(project, ROWS)
    assert run(project, "load", "--apply") == 0
    with helpers.psycopg_connect(database) as conn:
        conn.execute(
            "INSERT INTO combinations (program_id) SELECT program_id FROM elements WHERE name = '2013 Dark Gray'"
        )
        conn.execute(
            "INSERT INTO combination_elements (combination_id, slot, element_id) "
            "SELECT c.id, 'pants', e.id FROM combinations c, elements e WHERE e.name = '2013 Dark Gray'"
        )
        conn.execute("INSERT INTO games (sport, played_on, source) VALUES ('baseball', '2013-03-01', 'csv')")
        conn.execute(
            "INSERT INTO appearances (game_id, team_id, side) SELECT g.id, p.team_id, 'home' FROM games g, programs p "
            "JOIN elements e ON e.program_id = p.id WHERE e.name = '2013 Dark Gray'"
        )
        conn.execute(
            "INSERT INTO appearance_files (appearance_id, slot, viewpoint, file_id) "
            "SELECT a.id, 'pants', f.viewpoint, f.id FROM appearances a, elements e JOIN element_files f ON f.element_id = e.id "
            "WHERE e.name = '2013 Dark Gray'"
        )
        conn.execute(
            'INSERT INTO legacy_rows (schema, "table", legacy_id, element_id) '
            "SELECT 'baseballtabledata', 'hat', '1', id FROM elements WHERE name = 'Camo'"
        )
    capsys.readouterr()
    write(project, [p for p in ROWS if "Dark Gray" not in p and "Camo" not in p])
    assert run(project, "load", "--apply") == 1
    out = capsys.readouterr().out
    assert f"{ROWS[3]}: no longer in the inventory, but an appearance shows it." in out
    assert "Element 'Camo': no files left, but a combination or legacy row points at it." in out
    assert helpers.rows(database, "SELECT count(*) FROM element_files") == [(9,)]


def test_a_team_stored_under_an_old_name_is_renamed(project, database):
    """A team row named for an alias (its name before rename_team.py) keeps its id under the new name."""
    with helpers.psycopg_connect(database) as conn:
        old = conn.execute(
            "INSERT INTO teams (name, slug) VALUES ('Bailey Magnet', 'bailey-magnet') RETURNING id"
        ).fetchone()
    write(project, ROWS)
    assert run(project, "load", "--apply") == 0
    assert helpers.rows(database, "SELECT id, name FROM teams WHERE name IN ('Bailey', 'Bailey Magnet')") == [
        (old[0], "Bailey")
    ]


def test_an_alias_that_is_another_teams_name_is_not_a_rename(project, database):
    """Columbia Lions' alias `Columbia` is the Mississippi school's name: loading twice keeps both teams, and their ids."""
    write(project, ROWS)
    assert run(project, "load", "--apply") == 0
    first = helpers.rows(database, "SELECT id, name FROM teams WHERE name LIKE 'Columbia%' ORDER BY name")
    assert [name for _, name in first] == ["Columbia", "Columbia Lions"]
    assert run(project, "load", "--apply") == 0
    assert helpers.rows(database, "SELECT id, name FROM teams WHERE name LIKE 'Columbia%' ORDER BY name") == first
