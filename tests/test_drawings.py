"""Tests for scripts/database/drawings.py: which drawing each game shows, and the labels found through it.

They need a Postgres server, as the load tests do (the `database` fixture),
and use test_pictures.py's three games: the first with a libero in maroon.
"""

import shutil

import attributes
import drawings
import pytest
import yaml
from helpers import assets_of
from test_pictures import path, reload, season, sql  # noqa: F401

SHOWN = """
SELECT d.appearance_id, d.keeper, d.viewpoint::text, substring(f.path from '[^/]*$')
FROM appearance_drawings d JOIN element_files f ON f.id = d.file_id WHERE d.viewpoint = 'back' ORDER BY 1, 2
"""
USUAL = [
    (1, False, "back", "2024 White 12.png"),
    (1, True, "back", "2024 Maroon 9.png"),
    (2, False, "back", "2024 White 12.png"),
    (3, False, "back", "2024 White 12.png"),
]
FILTER = "SELECT DISTINCT appearance_id, value FROM appearance_attributes WHERE attribute = 'patch_name' ORDER BY 1, 2"


def run(root, url, *more):
    """Run the script on a project."""
    return drawings.main(["load", "--root", str(root), "--database-url", url, *more])


def test_every_game_and_kit_has_its_drawings(season, database, capsys):  # noqa: F811
    """The number's drawing, the libero's own, or the file chosen for the day; a dry run writes nothing, and a rerun changes nothing."""
    assert run(season, database) == 0
    assert "Dry run" in capsys.readouterr().out and sql(database, SHOWN) == []
    run(season, database, "--apply")
    assert "3 games show a drawing.\n  drawings: 8\n  new: 8\n  gone: 0\nWritten." in capsys.readouterr().out
    assert sql(database, SHOWN) == USUAL
    sql(
        database,
        "INSERT INTO appearance_files (appearance_id, slot, viewpoint, file_id) "
        "SELECT 3, 'jersey', 'back', id FROM element_files WHERE path LIKE '%Back/%White 3.png'",
    )
    run(season, database, "--apply")
    assert "new: 1\n  gone: 1\n" in capsys.readouterr().out
    assert sql(database, SHOWN) == [*USUAL[:3], (3, False, "back", "2024 White 3.png")]
    run(season, database, "--apply")
    assert "new: 0\n  gone: 0\n" in capsys.readouterr().out


def test_a_label_of_one_version_is_true_of_the_games_that_show_it(season, database, capsys):  # noqa: F811
    """The A and B drawings differ: each game has its own label, and none until its drawing is known."""
    for old, new in (("3", "A"), ("12", "B")):
        for view in ("Front", "Back"):
            path(assets_of(season), f"2024 White/2024 White {old}", view).rename(
                path(assets_of(season), f"2024 White/2024 White {new}", view)
            )
    reload(season, database)
    folder = season / attributes.LABELS
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir()
    labels = {"patch": [{"name": "NCAA", "versions": ["A"]}, {"name": "SEC", "versions": ["B"]}]}
    slots = {"Mississippi State": {"jersey": {"2024 White": labels}}}
    (folder / "volleyball.yaml").write_text(yaml.safe_dump({"volleyball": slots}))
    assert attributes.main(["load", "--apply", "--root", str(season), "--database-url", database]) == 0
    assert sql(database, FILTER) == []
    sql(
        database,
        "INSERT INTO appearance_files (appearance_id, slot, viewpoint, file_id) "
        "SELECT 3, 'jersey', lower(split_part(split_part(path, 'Jerseys ', 2), '/', 1))::viewpoint, id "
        "FROM element_files WHERE path LIKE '%White B.png'",
    )
    run(season, database, "--apply")
    assert "no drawing" not in capsys.readouterr().out
    assert sql(database, FILTER) == [(1, "NCAA"), (2, "NCAA"), (3, "SEC")]


def test_a_game_with_no_drawing_is_counted(season, database, monkeypatch, capsys):  # noqa: F811
    """Its labels that differ by version can't be known."""
    test_a_label_of_one_version_is_true_of_the_games_that_show_it(season, database, capsys)
    monkeypatch.setattr(drawings, "shown", lambda *_: {})
    run(season, database)
    assert "3 wore a piece whose labels differ by version, with no drawing to say which." in capsys.readouterr().out


def test_a_drawing_the_database_lacks_stops_it(season, database):  # noqa: F811
    """Its elements are older than the inventory."""
    sql(database, "UPDATE element_files SET path = path || '.old'")
    with pytest.raises(SystemExit, match="is not in the database: run scripts/database/elements.py"):
        run(season, database, "--apply")
