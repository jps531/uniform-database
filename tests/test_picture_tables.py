"""The picture tables of db/schema.ts: which picture each game, combination and element shows.

They need a Postgres server, as the load tests do (the `database` fixture):
TEST_DATABASE_URL names it, and without it they skip. Every database here is
a small one made of plain rows; nothing is drawn.
"""

import psycopg
import pytest

SETUP = """
INSERT INTO sports (slug, directory, label) VALUES ('soccer', 'Soccer', 'Soccer');
INSERT INTO teams (name, slug, level) VALUES ('Mississippi State', 'mississippi_state', 'college');
INSERT INTO programs (team_id, sport) VALUES (1, 'soccer');
INSERT INTO seasons (program_id, year_start, label) VALUES (1, 2024, '2024');
INSERT INTO elements (program_id, slot, name, colorway) VALUES (1, 'jersey', '2024 White', 'white');
INSERT INTO element_files (element_id, tree, viewpoint, path, sha256, width, height)
  VALUES (1, 'uniform', 'front', 'front', '0', 1, 1), (1, 'uniform', 'front', 'patch', '1', 1, 1);
INSERT INTO combinations (program_id) VALUES (1), (1), (1), (1);
"""
PICTURE = (
    "INSERT INTO pictures (program_id, view, fingerprint, width, height, image_prefix) VALUES (1, %s, %s, 9, 9, %s)"
)


@pytest.fixture
def cur(database):
    """A cursor on a database with one program, four combinations (3 and 4 are keepers' kits) and three games."""
    with psycopg.connect(database, autocommit=True) as conn, conn.cursor() as cur:
        cur.execute(SETUP)
        for day in (1, 2, 3):
            cur.execute(
                "INSERT INTO games (sport, played_on, status, source) VALUES ('soccer', %s, 'final', 'test')",
                (f"2024-09-0{day}",),
            )
            cur.execute(
                "INSERT INTO appearances (game_id, team_id, side, season_id, combination_id) VALUES (%s, 1, 'home', 1, 1)",
                (day,),
            )
        yield cur


def picture(cur, n, view="full"):
    """Add picture `n` of a view."""
    cur.execute(PICTURE, (view, f"{n:016x}", f"archive/{view}/{n}/"))


def show(cur, appearance, n, view="full", combo=1, other=None, keeper=False):
    """Link an appearance to picture `n`, drawn for a combination (and `other`, a keeper's, in a view of both)."""
    cur.execute(
        "INSERT INTO appearance_pictures (appearance_id, keeper, view, combination_id, with_combination_id, picture_id) "
        "VALUES (%s, %s, %s, %s, %s, %s)",
        (appearance, keeper, view, combo, other, n),
    )


def games(cur):
    """Every row of game_pictures, in order."""
    return cur.execute("SELECT * FROM game_pictures ORDER BY appearance_id, keeper, view").fetchall()


def test_a_game_shows_its_own_picture_or_the_usual_one(cur):
    """The usual look is the most worn, the earliest on a tie; a game not drawn yet shows it, marked as not its own."""
    picture(cur, 1), picture(cur, 2)
    show(cur, 3, 1), show(cur, 2, 2)
    usual = "SELECT picture_id, games FROM combination_pictures"
    assert cur.execute(usual).fetchall() == [(2, 1)]
    assert games(cur) == [(1, False, "full", 2, False), (2, False, "full", 2, True), (3, False, "full", 1, True)]
    show(cur, 1, 1)
    assert cur.execute(usual).fetchall() == [(1, 2)]


def test_a_corrected_game_drops_the_picture_of_the_old_combination(cur):
    """A game moved to another combination shows that one's usual picture, or nothing if it has none, never the old one."""
    picture(cur, 1), picture(cur, 2)
    show(cur, 1, 1), show(cur, 2, 1)
    cur.execute("UPDATE appearances SET combination_id = 2 WHERE id > 1")
    assert games(cur) == [(1, False, "full", 1, True)]
    show(cur, 3, 2, combo=2)
    assert games(cur)[1:] == [(2, False, "full", 2, False), (3, False, "full", 2, True)]
    assert cur.execute("SELECT combination_id, games FROM combination_pictures ORDER BY 1").fetchall() == [
        (1, 1),
        (2, 1),
    ]


def test_a_keepers_kit_has_its_own_pictures_and_shared_ones(cur):
    """The keeper's kit alone is its combination's; a view of both kits needs both to match."""
    cur.execute("INSERT INTO appearance_keepers (appearance_id, combination_id) VALUES (1, 3), (2, 3), (3, 4)")
    picture(cur, 1), picture(cur, 2), picture(cur, 3, "combo")
    show(cur, 1, 1), show(cur, 1, 2, combo=3, keeper=True), show(cur, 1, 3, "combo", other=3)
    assert games(cur) == [
        (1, False, "combo", 3, True),
        (1, False, "full", 1, True),
        (1, True, "full", 2, True),
        (2, False, "combo", 3, False),
        (2, False, "full", 1, False),
        (2, True, "full", 2, False),
        (3, False, "full", 1, False),
    ]
    cur.execute("UPDATE appearance_keepers SET combination_id = 4 WHERE appearance_id = 1")
    assert (1, False, "combo", 3, True) not in games(cur)
    assert not [r for r in games(cur) if r[1]]
    with pytest.raises(psycopg.errors.CheckViolation):
        show(cur, 2, 2, combo=3, other=3, keeper=True)


def test_a_link_goes_with_its_game_or_element_and_a_picture_in_use_stays(cur):
    """Deleting a combination, a game or a drawing deletes only its links; a picture can't be deleted while one is left."""
    picture(cur, 1), picture(cur, 2)
    show(cur, 1, 1), show(cur, 2, 1), show(cur, 3, 2, combo=2)
    cur.execute("INSERT INTO element_pictures (element_id, file_id, picture_id) VALUES (1, NULL, 1), (1, 2, 2)")
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        cur.execute("DELETE FROM pictures WHERE id = 1")
    cur.execute("DELETE FROM combinations WHERE id = 2")
    cur.execute("DELETE FROM games WHERE id = 1")
    cur.execute("DELETE FROM element_files WHERE id = 2")
    assert cur.execute("SELECT appearance_id FROM appearance_pictures").fetchall() == [(2,)]
    assert cur.execute("SELECT file_id, picture_id FROM element_pictures").fetchall() == [(None, 1)]
    cur.execute("DELETE FROM pictures WHERE id = 2")


def test_the_tables_refuse_what_cannot_be_shown(cur):
    """An element has one standing picture; a link's view is its picture's; a fingerprint and a folder are well formed."""
    picture(cur, 1)
    cur.execute("INSERT INTO element_pictures (element_id, picture_id) VALUES (1, 1)")
    with pytest.raises(psycopg.errors.UniqueViolation):
        cur.execute("INSERT INTO element_pictures (element_id, picture_id) VALUES (1, 1)")
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        show(cur, 1, 1, "condensed")
    for fingerprint, folder in (("ABC", "archive/x/"), ("0" * 16, "archive/x"), ("0" * 16, "/x/")):
        with pytest.raises(psycopg.errors.CheckViolation):
            cur.execute(PICTURE, ("full", fingerprint, folder))
