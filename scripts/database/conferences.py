#!/usr/bin/env python3
"""
Every college program's conference by season, from the reviewed list in configs/conferences.yaml, into Postgres.

    uv run scripts/database/conferences.py check           # the config alone; writes nothing
    uv run scripts/database/conferences.py load            # dry run
    uv run scripts/database/conferences.py load --apply    # write

WHAT. The config gives each conference's names over time, and each school's
conference by school year: one list for `all` its sports, and a list of its
own for a sport that differs. Its header has the format. A school year is
the year it began (2022 for 2022-23); a program's memberships are written in
the sport's own seasons (`seasons.year_start`), so a SPRING sport's are a
year later: baseball's 2023 season is in the school year 2022-23.

CHECKS. Every school must be a college in configs/teams.yaml, every
conference listed, and every span in order and clear of the others, so a
team has one conference a season. A year a sport is recorded must have a
conference, `Independent` or `Unknown`; one with none stops the import. A
season no source gives, worked out from others, is `unconfirmed` with its
reason, and both are stored with the row. After the rows are written, every game the database counts as
a conference game must be between two teams in one conference that season;
one with a team whose conference isn't recorded, or is unknown, is counted
as not checked.

LOAD. One transaction: the conferences and college memberships become the
config's, so a rerun replaces them. A high school's region is left alone.
Without --apply it is rolled back after the counts are printed. The database
is DATABASE_URL, or --database-url.
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))

import common  # noqa: E402
from hs_games import name_index, resolve  # noqa: E402
from pg import SPRING, Problems, Programs, connect, database_url, one, write_sport, write_teams  # noqa: E402

CONFIG = Path("configs/conferences.yaml")
SPORTS = {  # slug: artwork directory
    "football": "Football",
    "mens_basketball": "Men's Basketball",
    "womens_basketball": "Women's Basketball",
    "baseball": "Baseball",
    "softball": "Softball",
    "soccer": "Soccer",
    "volleyball": "Volleyball",
}
INDEPENDENT = "Independent"
UNKNOWN = "Unknown"  # a season known to be missing: its conference, or whether it had a team, hasn't been found
CONFERENCE_KEYS = {"short", "display", "former_names"}
NAME_KEYS = {"name", "short", "last"}


# ------------------------------------------------------------------ config


def is_year(value) -> bool:
    """Whether `value` is a year: a whole number of four digits, and not a string."""
    return type(value) is int and 1800 <= value <= 2999


def read_conferences(listed: dict, problems: list) -> dict:
    """The conferences as {name: {"display", "short", "former_names": [{"name", "short", "first", "last"}, …]}}."""
    out = {}
    for name, entry in listed.items():
        entry = entry or {}
        former, first = [], None
        if name in (INDEPENDENT, UNKNOWN) or not set(entry) <= CONFERENCE_KEYS:
            problems.append(
                f"{name}: a conference has {', '.join(sorted(CONFERENCE_KEYS))}, and isn't {INDEPENDENT} or {UNKNOWN}."
            )
            continue
        for f in entry.get("former_names") or []:
            last = f.get("last")
            if not f.get("name") or not is_year(last) or not set(f) <= NAME_KEYS or (first and last < first):
                problems.append(f"{name}: a former name has a name and the last school year it had it, oldest first.")
                break
            former.append({"name": f["name"], "short": f.get("short"), "first": first, "last": last})
            first = last + 1
        out[name] = {"display": entry.get("display"), "short": entry.get("short"), "former_names": former}
    return out


def read_spans(where: str, spans, problems: list, conferences: dict | None = None) -> list:
    """`spans` as [(first, last or None, (conference, division)), …]; a problem for each that is malformed or overlaps.

    With no `conferences`, they are the years a sport is recorded, and have
    neither: a year alone is the first of a span still open.
    """
    if conferences is None and is_year(spans):
        spans = [{"first": spans}]
    if not isinstance(spans, list):
        problems.append(f"{where}: {spans!r} is not a list of spans.")
        return []
    allowed = {"first", "last"} | (set() if conferences is None else {"conference", "division"})
    out = []
    for s in spans:
        first, last, conference = s.get("first"), s.get("last"), s.get("conference")
        if not is_year(first) or not (last is None or is_year(last) and first <= last) or not set(s) <= allowed:
            problems.append(f"{where}: {s} needs a `first` school year, and any `last` no earlier.")
            continue
        if conferences is not None and conference not in (INDEPENDENT, UNKNOWN) and conference not in conferences:
            problems.append(f"{where}: {conference!r} is not one of `conferences`.")
            continue
        if conference in (INDEPENDENT, UNKNOWN) and s.get("division"):
            problems.append(f"{where}: {conference} has no division ({first}).")
        if out and (out[-1][1] is None or first <= out[-1][1]):
            problems.append(f"{where}: the span from {first} overlaps the one before it, or is out of order.")
        out.append((first, last, (conference, s.get("division"))))
    return out


def read_unconfirmed(where: str, spans, problems: list, reasons: dict) -> list:
    """`spans` as [(first, last or None, why), …], `why` being the text of its `reason`, a key of `reasons`."""
    out = []
    for s in spans if isinstance(spans, list) else [spans]:
        if not isinstance(s, dict) or s.get("reason") not in reasons:
            problems.append(f"{where}: {s!r} needs a `reason`, one of {', '.join(reasons)}.")
            continue
        years = read_spans(where, [{k: v for k, v in s.items() if k != "reason"}], problems)
        out += [(first, last, reasons[s["reason"]]) for first, last, _ in years]
    return out


def covering(spans: list, year: int):
    """What the span of `spans` holding `year` gives, or None."""
    return next((given for first, last, given in spans if first <= year and (last is None or year <= last)), None)


def memberships(recorded: list, everyone: list, own: list, unconfirmed: list) -> tuple:
    """One sport's ([(first, last or None, conference, division, why unconfirmed), …], [gap, …]) over its `recorded` spans.

    Years are school years. A sport's `own` span wins over `everyone`'s for
    the years it covers, and the first `unconfirmed` span holding a year
    gives why, or an empty string where the year is confirmed after all. The year after the last one any span names stands for all to
    come.
    """
    named = (recorded, everyone, own, unconfirmed)
    ahead = max(y for spans in named for first, last, _ in spans for y in (first, last or first)) + 1
    rows, gaps = [], []
    for start, stop, _ in recorded:
        run = None
        for year in range(start, (ahead if stop is None else stop) + 1):
            given = covering(own, year) or covering(everyone, year)
            if given is not None:
                given = (*given, None if given[0] == UNKNOWN else covering(unconfirmed, year) or None)
            if run and run[2] == given:
                run[1] = year
            else:
                run = [year, year, given]
                (gaps if given is None else rows).append(run)
    rows = [(a, None if b == ahead else b, *given) for a, b, given in rows]
    return rows, [f"from {a}" if b == ahead else str(a) if a == b else f"{a} to {b}" for a, b, _ in gaps]


def load_config(root: Path) -> dict:
    """The config as {"conferences": {…}, "programs": {(team, sport): [(first, last, conference, division, why), …]}}.

    Years are school years, `why` is why the conference is unconfirmed, or
    None, and an independent's conference is INDEPENDENT, a missing one's
    UNKNOWN.
    Raises Problems, listing everything wrong together.
    """
    cfg = common.load_yaml(root / CONFIG)
    teams = common.load_teams(root)
    index = name_index(teams, college=True)
    problems, programs = [], {}
    conferences = read_conferences(cfg.get("conferences") or {}, problems)
    unconfirmed = cfg.get("unconfirmed") or {}
    reasons = unconfirmed.get("reasons") or {}
    if not set(unconfirmed) <= {"reasons", "seasons"} or not all(isinstance(r, str) and r for r in reasons.values()):
        problems.append("unconfirmed: has `reasons`, each a key and its text, and `seasons`.")
    everywhere = {}
    for sport, spans in (unconfirmed.get("seasons") or {}).items():
        everywhere[sport] = read_unconfirmed(f"unconfirmed, {sport}", spans, problems, reasons)
        if sport not in SPORTS:
            problems.append(f"unconfirmed: {sport} is not one of {', '.join(SPORTS)}.")
    seen = set()
    for said, entry in (cfg.get("schools") or {}).items():
        team = resolve(index, said)
        if team is None or teams[team]["mshs"]:
            problems.append(f"{said}: is not a college in configs/teams.yaml.")
            continue
        if team in seen:
            problems.append(f"{said}: {team} is listed twice.")
        seen.add(team)
        recorded = entry.get("sports") or {}
        doubted, sure = entry.get("unconfirmed") or {}, entry.get("confirmed") or {}
        named = (set(entry) - {"all", "sports", "unconfirmed", "confirmed"}) | set(doubted) | set(sure)
        if not recorded or not set(recorded) <= set(SPORTS) or not named <= set(recorded):
            problems.append(
                f"{said}: `sports` lists each sport recorded, of {', '.join(SPORTS)}, and any with its own spans."
            )
            continue
        before = len(problems)
        everyone = read_spans(f"{said}, all", entry.get("all") or [], problems, conferences)
        for sport, years in recorded.items():
            years = read_spans(f"{said}, sports, {sport}", years, problems)
            own = read_spans(f"{said}, {sport}", entry.get(sport) or [], problems, conferences)
            why = read_unconfirmed(f"{said}, unconfirmed, {sport}", doubted.get(sport) or [], problems, reasons)
            sourced = read_spans(f"{said}, confirmed, {sport}", sure.get(sport) or [], problems)
            if len(problems) > before:  # its spans are wrong, so any gap in them may be too
                continue
            rows, gaps = memberships(
                years, everyone, own, why + [(a, b, "") for a, b, _ in sourced] + everywhere.get(sport, [])
            )
            programs[(team, sport)] = rows
            problems += [f"{team}, {sport}: no conference {gap}; give one, {INDEPENDENT} or {UNKNOWN}." for gap in gaps]
            given = [(first, last, conference) for first, last, conference, *_ in rows]
            problems += [
                f"{team}, {sport}: {year} is unconfirmed, but has no conference to confirm."
                for first, last, _ in why
                for year in range(first, (last or first) + 1)
                if covering(given, year) in (None, UNKNOWN)
            ]
            problems += [
                f"{team}, {sport}: {year} is confirmed, but `unconfirmed` has no such season."
                for first, last, _ in sourced
                for year in range(first, (last or first) + 1)
                if covering(everywhere.get(sport, []), year) is None
            ]
    if problems:
        raise Problems(problems)
    return {"conferences": conferences, "programs": programs}


def report(cfg: dict, log=print) -> None:
    """Print how much the config covers, by sport, and how many schools have a season unknown or unconfirmed."""
    log(f"{len(cfg['conferences'])} conferences; {len({t for t, _ in cfg['programs']})} schools.")
    for sport in SPORTS:
        if programs := [rows for (_, s), rows in cfg["programs"].items() if s == sport]:
            unknown = sum(any(r[2] == UNKNOWN for r in rows) for rows in programs)
            unconfirmed = sum(any(r[4] for r in rows) for rows in programs)
            log(f"  {sport}: {len(programs)}, {unknown} with a season unknown and {unconfirmed} with one unconfirmed")


# ------------------------------------------------------------------ load

COLLEGE = "SELECT p.id FROM programs p JOIN teams t ON t.id = p.team_id WHERE NOT t.mshs"

CONFERENCE_GAMES = """
SELECT g.sport, g.played_on::text, a.name, b.name, COALESCE(x.known AND y.known, false),
  COALESCE(x.name, '?'), COALESCE(y.name, '?'), x.conference_id = y.conference_id
FROM games g
JOIN appearances h ON h.game_id = g.id AND h.side = 'home' JOIN teams a ON a.id = h.team_id
JOIN appearances w ON w.game_id = g.id AND w.side = 'away' JOIN teams b ON b.id = w.team_id
JOIN seasons s ON s.id = COALESCE(h.season_id, w.season_id)
LEFT JOIN program_conferences x ON x.team_id = a.id AND x.sport = g.sport
  AND s.year_start BETWEEN x.year_start AND COALESCE(x.year_end, s.year_start)
LEFT JOIN program_conferences y ON y.team_id = b.id AND y.sport = g.sport
  AND s.year_start BETWEEN y.year_start AND COALESCE(y.year_end, s.year_start)
WHERE g.conference_game AND NOT a.mshs AND NOT b.mshs
ORDER BY 2, 1, 3
"""


def write_conferences(cur, conferences: dict) -> dict:
    """The conferences and their former names; returns {name: id}, with None for INDEPENDENT and UNKNOWN."""
    ids = {INDEPENDENT: None, UNKNOWN: None}
    for name, c in conferences.items():
        ids[name] = one(
            cur,
            "INSERT INTO conferences (name, display_name, short_name) VALUES (%s, %s, %s) ON CONFLICT (name) DO UPDATE "
            "SET display_name = EXCLUDED.display_name, short_name = EXCLUDED.short_name RETURNING id",
            (name, c["display"], c["short"]),
        )
        cur.execute("DELETE FROM conference_names WHERE conference_id = %s", (ids[name],))
        for f in c["former_names"]:
            cur.execute(
                "INSERT INTO conference_names (conference_id, name, short_name, first_year, last_year) "
                "VALUES (%s, %s, %s, %s, %s)",
                (ids[name], f["name"], f["short"], f["first"], f["last"]),
            )
    return ids


def load(conn, root: Path, cfg: dict) -> dict:
    """Write the config in the caller's transaction and check the database's conference games against it; returns counts.

    Raises Problems for a conference game between teams of two conferences.
    """
    with conn.cursor() as cur:
        for sport, directory in SPORTS.items():
            write_sport(cur, sport, directory)
        programs = Programs(cur, write_teams(cur, root))
        cur.execute(f"DELETE FROM conference_memberships WHERE program_id IN ({COLLEGE})")
        cur.execute(
            "DELETE FROM conferences WHERE id NOT IN (SELECT conference_id FROM conference_memberships WHERE conference_id IS NOT NULL)"
        )
        ids = write_conferences(cur, cfg["conferences"])
        written = unknown = unconfirmed = 0
        for (team, sport), rows in cfg["programs"].items():
            later = int(sport in SPRING)
            for first, last, conference, division, why in rows:
                cur.execute(
                    "INSERT INTO conference_memberships "
                    "(program_id, conference_id, year_start, year_end, division, known, unconfirmed_reason) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                    (
                        programs.id(team, sport),
                        ids[conference],
                        first + later,
                        last and last + later,
                        division,
                        conference != UNKNOWN,
                        why,
                    ),
                )
                written += 1
                unknown += conference == UNKNOWN
                unconfirmed += why is not None
        cur.execute(CONFERENCE_GAMES)
        games = cur.fetchall()
    problems = [
        f"{day} {sport}: {home} ({x}) and {away} ({y}) is counted as a conference game."
        for sport, day, home, away, known, x, y, same in games
        if known and not same
    ]
    if problems:
        raise Problems(problems)
    checked = sum(1 for g in games if g[4])
    return {
        "conferences": len(cfg["conferences"]),
        "programs": len(cfg["programs"]),
        "memberships": written,
        "of them unknown": unknown,
        "of them unconfirmed": unconfirmed,
        "conference games checked": checked,
        "conference games not checked": len(games) - checked,
    }


# ------------------------------------------------------------------ main


def main(argv=None, connector=connect) -> int:
    """Parse arguments and run check or load; returns the exit status."""
    parser = argparse.ArgumentParser(
        description=__doc__.split("\n\n")[1], formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("command", choices=("check", "load"))
    parser.add_argument("--database-url", help="for load: the database (default: DATABASE_URL)")
    parser.add_argument("--apply", action="store_true", help="for load: commit, rather than roll back")
    common.add_root_arg(parser)
    args = parser.parse_args(argv)
    root = common.root_from(args)
    try:
        cfg = load_config(root)
    except Problems as e:
        print(f"{len(e.lines)} problem(s) to settle in {CONFIG.as_posix()}:")
        for line in e.lines:
            print(f"  {line}")
        return 1
    report(cfg)
    if args.command == "check":
        return 0
    with connector(database_url(args)) as conn:
        try:
            counts = load(conn, root, cfg)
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
        else:
            conn.rollback()
            print("Dry run: nothing written. Add --apply to write.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
