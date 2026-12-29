#!/usr/bin/env python3
"""
What every import into Postgres shares: the database URL, a connection, one-value queries, and the sport, team and program rows.

The imports (hs_games.py, elements.py) each write in one transaction they
are handed, and commit only with --apply. psycopg is imported only when a
connection is made, so a script's checks run without it.
"""

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "publish"))

import common  # noqa: E402
from publish import slug  # noqa: E402

# What a load that can change a uniform picture says once it is written.
PICTURES = (
    "Uniform pictures may be out of date: scripts/publish/pictures.py says how many, and draws them with --apply.\n"
    "data/worn.yaml may be too: scripts/database/worn.py says, once every program is loaded.\n"
    "So may which version of a helmet each game wore: run scripts/database/drawings.py load --apply."
)
SPRING = ("baseball", "softball")  # a season's year is the one its school year ends in


class Problems(Exception):
    """Everything that stops an import, listed together rather than one at a time."""

    def __init__(self, lines: list):
        """Keep the list of problems."""
        super().__init__(f"{len(lines)} problem(s)")
        self.lines = lines


def database_url(args: argparse.Namespace) -> str:
    """--database-url, else DATABASE_URL; exits if neither is set."""
    url = args.database_url or os.environ.get("DATABASE_URL")
    if not url:
        sys.exit("Set DATABASE_URL, or pass --database-url.")
    return url


def connect(url: str):
    """A psycopg connection to `url` (psycopg imported here, so checks run without it)."""
    import psycopg

    return psycopg.connect(url)


def one(cur, sql: str, params: tuple):
    """The first column of the first row a query returns, or None."""
    cur.execute(sql, params)
    row = cur.fetchone()
    return row[0] if row else None


def write_sport(cur, sport: str, directory: str) -> None:
    """The sport's row, keyed by slug, with its artwork directory as its label and whether it is a SPRING one; an existing row keeps its names."""
    cur.execute(
        "INSERT INTO sports (slug, directory, label, spring) VALUES (%s, %s, %s, %s) "
        "ON CONFLICT (slug) DO UPDATE SET spring = EXCLUDED.spring",
        (sport, directory, directory, sport in SPRING),
    )


def write_teams(cur, root: Path) -> dict:
    """Every team in configs/teams.yaml, with its aliases and former names: {name: id}. A Mississippi high school is level high_school.

    The aliases and former names written are exactly the registry's: one
    removed from it is removed here.

    A team stored under one of its aliases, its name before a rename, is
    renamed in place, so its programs, games and elements stay its own. An
    alias that is another team's name (Columbia Lions' `Columbia`) is never
    taken for an old name: that row is the other team.
    """
    ids = {}
    teams = common.load_teams(root)
    for name, t in teams.items():
        if old := [a for a in t["aliases"] if a not in teams]:
            cur.execute(
                "UPDATE teams SET name = %s WHERE name = ANY(%s) AND NOT EXISTS (SELECT 1 FROM teams WHERE name = %s)",
                (name, old, name),
            )
        ids[name] = one(
            cur,
            "INSERT INTO teams (name, slug, level, mshs, in_engine, display_name) VALUES (%s, %s, %s, %s, %s, %s) "
            "ON CONFLICT (name) DO UPDATE SET slug = EXCLUDED.slug, level = COALESCE(teams.level, EXCLUDED.level), "
            "mshs = EXCLUDED.mshs, in_engine = EXCLUDED.in_engine, display_name = EXCLUDED.display_name RETURNING id",
            (
                name,
                slug(name),
                "high_school" if t["mshs"] else None,
                t["mshs"],
                t["engine"] or not t["mshs"],
                t.get("display"),
            ),  # fmt: skip
        )
        cur.execute("DELETE FROM team_aliases WHERE team_id = %s AND alias <> ALL(%s)", (ids[name], t["aliases"]))
        for alias in t["aliases"]:
            cur.execute(
                "INSERT INTO team_aliases (team_id, alias) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                (ids[name], alias),
            )
        cur.execute("DELETE FROM team_names WHERE team_id = %s", (ids[name],))
        for f in t.get("former_names", []):
            cur.execute(
                "INSERT INTO team_names (team_id, name, first_season, last_season) VALUES (%s, %s, %s, %s)",
                (ids[name], f["name"], f["first"], f["last"]),
            )
    return ids


def write_venue_names(cur, venues: dict) -> None:
    """The former names of every registry venue the database has, and one row per place.

    `venues` is common.load_venues's. A row stored under a name that is
    another venue's earlier one is that venue: its games move to the
    current name's row, or the row is renamed where there is none. A name
    ending in a place in parentheses is shown without it.
    """
    for old, name in common.venue_index(venues).items():
        if old == name:
            continue
        old_id = one(cur, "SELECT id FROM venues WHERE name = %s", (old,))
        current = one(cur, "SELECT id FROM venues WHERE name = %s", (name,))
        if old_id is None:
            continue
        if current is None:
            cur.execute("UPDATE venues SET name = %s WHERE id = %s", (name, old_id))
        else:
            cur.execute("UPDATE games SET venue_id = %s WHERE venue_id = %s", (current, old_id))
            cur.execute("DELETE FROM venues WHERE id = %s", (old_id,))
    cur.execute(r"UPDATE venues SET display_name = substring(name FROM '^(.*) \([^)]*\)$')")
    cur.execute("DELETE FROM venue_names")
    for name, entry in venues.items():
        for f in entry["former_names"]:
            cur.execute(
                "INSERT INTO venue_names (venue_id, name, first_date, last_date) "
                "SELECT id, %s, %s, %s FROM venues WHERE name = %s",
                (f["name"], f["first"], f["last"], name),
            )


class Programs:
    """Program ids by (team, sport), each made the first time it is asked for."""

    def __init__(self, cur, team_ids: dict):
        """Keep the cursor and the team ids to make programs with."""
        self.cur, self.team_ids, self.ids = cur, team_ids, {}

    def id(self, team: str, sport: str) -> int:
        """The id of `team`'s program in `sport`, made if missing."""
        if (team, sport) not in self.ids:
            self.cur.execute(
                "INSERT INTO programs (team_id, sport) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                (self.team_ids[team], sport),
            )
            self.ids[(team, sport)] = one(
                self.cur,
                "SELECT id FROM programs WHERE team_id = %s AND sport = %s",
                (self.team_ids[team], sport),
            )
        return self.ids[(team, sport)]
