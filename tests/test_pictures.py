"""Tests for scripts/publish/pictures.py: what is drawn, uploaded and recorded, and what a second run leaves alone.

Whole runs need a Postgres server, as the load tests do (the `database`
fixture). They draw Mississippi State volleyball, whose jersey is the whole
uniform, with a libero's beside it, into a local folder standing in for the
bucket.
"""

import datetime as dt

import compose
import elements
import inventory
import pictures
import pytest
from audit import read_inventory
from common import sport_slug
from helpers import REPO, art, assets_of
from pg import connect
from PIL import Image
from publish import LocalStore

TODAY = dt.date(2026, 12, 28)
SIZE = (200, 240)
DRAWN = ["2024 White/2024 White 3", "2024 White/2024 White 12", "2024 Maroon/2024 Maroon 9"]
GAMES = """
INSERT INTO seasons (program_id, year_start, label) SELECT id, 2024, '2024' FROM programs;
INSERT INTO combinations (program_id) SELECT id FROM programs, generate_series(1, 2);
INSERT INTO combination_elements SELECT CASE name WHEN '2024 White' THEN 1 ELSE 2 END, slot, id FROM elements;
INSERT INTO games (sport, played_on, status, source)
  SELECT 'volleyball', '2024-09-01'::date + n, 'final', 'test' FROM generate_series(1, 3) n;
INSERT INTO appearances (game_id, team_id, side, season_id, combination_id)
  SELECT g.id, p.team_id, 'home', 1, 1 FROM games g, programs p;
INSERT INTO number_rules (program_id, number, player) SELECT id, '12', 'Ann Gore Jr.' FROM programs;
INSERT INTO appearance_keepers (appearance_id, combination_id, number) VALUES (1, 2, '9');
"""


def path(assets, name, view="Front"):
    """A Mississippi State volleyball jersey's file, from `{element}/{file}`."""
    return assets / "Volleyball" / "Mississippi State" / f"Jerseys {view}" / f"{name}.png"


def draw(assets, *names, seed=0):
    """Draw these jerseys, front and back, a patch of noise on each so that every file differs."""
    for i, name in enumerate(names):
        for j, view in enumerate(("Front", "Back")):
            art(path(assets, name, view), SIZE, (60, 60), seed=seed + 10 * i + j)


def reload(project, url):
    """Write the inventory of the project's artwork and load it into the database."""
    rows, _, _, _ = inventory.build(project, assets_of(project), set(), use_cache=False)
    (assets_of(project) / "inventory.tsv").write_text(inventory.render(rows))
    if url:
        assert elements.main(["load", "--apply", "--root", str(project), "--database-url", url]) == 0


@pytest.fixture
def season(project, database):
    """A project and a database with three games in the white jersey, #12, the first with a libero in maroon #9."""
    draw(assets_of(project), *DRAWN)
    reload(project, database)
    with connect(database) as conn:
        for statement in GAMES.strip().split(";\n"):
            conn.execute(statement)
    return project


@pytest.fixture
def go(season, database, tmp_path, capsys, monkeypatch):
    """A runner of whole runs into tmp_path/bucket on a given day: (what it printed, the counts). It draws a dot for each picture."""
    monkeypatch.setattr(compose, "draw", lambda plan: Image.new("RGBA", (8, 8)))

    def run(apply=True, day=TODAY, jobs=1):
        """Run once."""
        capsys.readouterr()
        store = LocalStore(tmp_path / "bucket")
        counts = pictures.run(
            season, store, assets_of(season) / "inventory.tsv", lambda: connect(database), apply, day, jobs
        )
        return capsys.readouterr().out, counts

    return run


def shown(url):
    """Every picture an appearance shows: (appearance, keeper, view, fingerprint)."""
    with connect(url) as conn:
        return conn.execute(
            "SELECT s.appearance_id, s.keeper, s.view, p.fingerprint FROM game_pictures s JOIN pictures p ON p.id = s.picture_id "
            "ORDER BY 1, 2, 3"
        ).fetchall()


def sql(url, statement):
    """Run one statement and return its rows, if any."""
    with connect(url) as conn:
        cur = conn.execute(statement)
        return cur.fetchall() if cur.description else None


def test_surname():
    """The last word, without a suffix."""
    assert [pictures.surname(p) for p in ("Frank Gore Jr.", "Robert Woodard II", "Cher", None)] == [
        "Gore",
        "Woodard",
        "Cher",
        None,
    ]


def test_a_dry_run_draws_and_writes_nothing(go, database, tmp_path):
    """It says what it would do."""
    out, counts = go(apply=False)
    assert "3 games need 3 pictures; 2 elements by themselves and 0 patches" in out
    assert "3 to draw, 0 already there." in out and "Dry run" in out
    assert counts["to draw"] == 3 and counts["games linked"] == 5
    assert not (tmp_path / "bucket").exists() and sql(database, "SELECT * FROM pictures") == []


def test_a_run_draws_uploads_and_records_then_has_nothing_to_do(go, database, tmp_path):
    """Games alike share a picture; the libero has one alone and one with the team; a second run does nothing."""
    out, counts = go()
    assert "Drew and uploaded 3 of 3 pictures." in out and out.endswith("Done.\n")
    rows = shown(database)
    assert [r[:3] for r in rows] == [
        (1, False, "volleyball-combo"),
        (1, False, "volleyball-jersey"),
        (1, True, "volleyball-jersey"),
        (2, False, "volleyball-jersey"),
        (3, False, "volleyball-jersey"),
    ]
    assert rows[1][3] == rows[3][3] == rows[4][3] != rows[2][3]
    folders = [r[0] for r in sql(database, "SELECT image_prefix FROM pictures")]
    # the white jersey's games and its element share one picture, as do the libero's and the maroon's
    assert len(folders) == 3 and counts["elements linked"] == 2
    assert all((tmp_path / "bucket" / f / n).is_file() for f in folders for n in ("1600.webp", "800.webp", "400.webp"))
    assert f"archive/composed/volleyball/mississippi_state/volleyball-jersey/{rows[1][3]}/" in folders
    out, counts = go()
    assert "0 to draw" in out and not {k: v for k, v in counts.items() if v}


def test_a_redrawn_file_replaces_its_pictures_and_the_old_ones_go_after_90_days(go, season, database, tmp_path):
    """Only its pictures are drawn; the old one stays 90 days unless it is needed again."""
    go()
    before = shown(database)
    draw(assets_of(season), DRAWN[1], seed=500)
    reload(season, database)
    out, counts = go()
    assert "2 to draw" in out and counts["pictures unused, waiting"] == 2
    assert {r[3] for r in shown(database)} & {r[3] for r in before} == {before[2][3]}
    old = [r[0] for r in sql(database, "SELECT image_prefix FROM pictures WHERE unused_since IS NOT NULL")]
    assert go(day=TODAY + dt.timedelta(days=89))[1]["pictures deleted"] == 0
    assert go(day=TODAY + dt.timedelta(days=90))[1]["pictures deleted"] == 2
    assert not [f for f in old if any((tmp_path / "bucket" / f).glob("*"))]
    assert "0 to draw" in go(day=TODAY + dt.timedelta(days=91))[0]


def test_a_picture_needed_again_is_kept(go, database):
    """A picture whose game takes another number and then has its own back is no longer unused."""
    go()
    before = shown(database)
    sql(database, "UPDATE number_rules SET number = '3'")
    out, counts = go()
    assert "2 to draw" in out
    assert counts["pictures unused, waiting"] == 2
    sql(database, "UPDATE number_rules SET number = '12'")
    counts = go()[1]
    assert shown(database) == before
    assert sql(
        database, f"SELECT count(*) FROM pictures WHERE fingerprint = '{before[1][3]}' AND unused_since IS NULL"
    ) == [(1,)]


def test_a_number_not_drawn_is_listed_and_shows_the_usual_picture(go, database):
    """No #7 is drawn: the game is named, and stands on its combination's usual picture."""
    go()
    sql(database, "INSERT INTO number_rules (program_id, appearance_id, number) SELECT id, 3, '7' FROM programs")
    out, _ = go()
    assert "can't be drawn, 1 game: Mississippi State volleyball volleyball-jersey: jersey/front: " in out
    assert sql(database, "SELECT own FROM game_pictures WHERE appearance_id = 3") == [(False,)]


def test_a_patch_is_drawn_by_itself_and_a_chosen_file_and_token_are_used(go, season, database):
    """An element's patched front gets its own picture; a game that wore it shows it."""
    art(path(assets_of(season), "2024 White/2024 White 12 NCAA"), SIZE, (60, 60), seed=77)
    reload(season, database)
    assert "1 patches and variations" in go()[0]
    fronts = "SELECT p.view, p.width FROM element_pictures e JOIN pictures p ON p.id = e.picture_id WHERE e.file_id IS NOT NULL"
    assert sql(database, fronts) == [("front", 200)]
    usual = shown(database)[-1][3]
    sql(
        database,
        "INSERT INTO appearance_files (appearance_id, slot, viewpoint, file_id) "
        "SELECT 3, 'jersey', 'front', id FROM element_files WHERE path LIKE '%NCAA%'",
    )
    sql(
        database,
        "INSERT INTO appearance_tokens (appearance_id, slot, token_id) SELECT 2, 'jersey', id FROM tokens WHERE token = 'NCAA'",
    )
    go()
    one, two = (r[3] for r in shown(database)[-2:])
    assert one == two != usual


def test_a_stopped_run_carries_on(go, database, monkeypatch):
    """What was uploaded before a failure isn't drawn again, and the database is untouched until all of it is there."""
    real, calls = compose.draw, []

    def failing(plan):
        """Fail on the third picture."""
        calls.append(plan)
        if len(calls) == 3:
            raise OSError("disk full")
        return real(plan)

    monkeypatch.setattr(compose, "draw", failing)
    with pytest.raises(OSError, match="disk full"):
        go()
    assert sql(database, "SELECT * FROM pictures") == []
    out, _ = go()
    assert "already there" in out and " 0 already" not in out and len(shown(database)) == 5


def test_a_game_changed_while_drawing_waits_for_the_next_run(go, database, monkeypatch):
    """The needs are worked out again after the drawing; one that appeared meanwhile is counted, not recorded."""
    real = pictures.upload

    def slow(*args):
        """Change every game's number once the pictures are uploaded."""
        real(*args)
        sql(database, "UPDATE number_rules SET number = '3'")

    monkeypatch.setattr(pictures, "upload", slow)
    out, counts = go()
    assert "run again for" in out and counts["to draw"] > 0
    monkeypatch.setattr(pictures, "upload", real)
    assert go()[0].endswith("Done.\n")


def test_artwork_that_is_missing_changed_or_not_loaded_stops_the_run(go, season, database):
    """Nothing is drawn from a file that isn't the inventory's, nor for a database loaded from another inventory."""
    f = path(assets_of(season), DRAWN[1])
    art(f, SIZE, (60, 60), seed=99)
    with pytest.raises(SystemExit, match="can't be used: 1"):
        go()
    f.unlink()
    go(apply=False)
    for n in DRAWN:
        path(assets_of(season), n).unlink(missing_ok=True)
    with pytest.raises(SystemExit, match="can't be used: 2"):
        go()
    reload(season, None)
    with pytest.raises(SystemExit, match="run scripts/database/elements.py load"):
        go()


def test_main(season, database, tmp_path, capsys, monkeypatch):
    """The command line: --store, and R2's settings without it."""
    base = ["--root", str(season), "--database-url", database]
    assert pictures.main([*base, "--store", str(tmp_path / "b"), "--jobs", "2", "--apply"]) == 0
    assert "Done." in capsys.readouterr().out
    pictured = [Image.open(f) for f in (tmp_path / "b").rglob("1600.webp")]
    assert len(pictured) == 3 and all(max(im.size) == 1600 and im.getbbox() for im in pictured)
    monkeypatch.delenv("R2_BUCKET", raising=False)
    with pytest.raises(SystemExit, match="R2_BUCKET"):
        pictures.main(base)


def test_every_element_has_a_history_picture(tmp_path):
    """Every uniform element of the committed inventory can be shown by itself: this is what CI checks for new artwork."""
    planner = pictures.Planner(REPO, read_inventory(REPO / "assets" / "inventory.tsv"), tmp_path)
    slots = {word: slot for slot, word in planner.composer("football").slots.items()}
    bad = set()
    for sport, team, folder, element in {tuple(p.split("/")[:4]) for p in planner.rows}:
        c = planner.composer(sport_slug(sport))
        if c.piece(team, slots[folder.rsplit(" ", 1)[0]], element) is None:
            bad.add(f"{sport}/{team}/{folder}/{element}")
    assert not bad
