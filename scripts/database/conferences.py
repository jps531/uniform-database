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

LEVELS. The config also gives each conference's level in each sport, by
school year: the NCAA's University and College Divisions from 1956-57, its
numbered divisions from 1973-74, football's two subdivisions from 1978, NAIA
or junior college. `level_names` has what each is called and was. A team's is its conference's, or the `independents` one,
unless the school's own entry says otherwise. A year before 1956-57 with
none given is before there were levels.

CHECKS. Every school must be a college in configs/teams.yaml, every
conference listed, and every span in order and clear of the others, so a
team has one conference a season. A year a sport is recorded must have a
conference, `Independent` or `Unknown`; one with none stops the import. A
season no source gives, worked out from others, is `unconfirmed` with its
reason, and both are stored with the row. A level must have existed that year
in that sport, and a season with none, not even `Unknown`, stops the import. After the rows are written, every game the database counts as
a conference game must be between two teams in one conference that season;
one with a team whose conference isn't recorded, or is unknown, is counted
as not checked.

TODAY. A program a school no longer has is `discontinued`, with its last
school year. Every college team in a game against one of these programs must
have a conference this school year, be independent or `Unknown`, or be
discontinued: the load stops on one that has none of them (the view
`current_conferences`). The school year turns over on July 1.

LOAD. One transaction: the conferences and college memberships become the
config's, so a rerun replaces them. A high school's region is left alone.
Without --apply it is rolled back after the counts are printed. The database
is DATABASE_URL, or --database-url.
"""

import argparse
import sys
from datetime import date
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
CONFERENCE_KEYS = {"short", "display", "former_names", "levels"}
NAME_KEYS = {"name", "short", "last"}
FIRST_LEVELS = 1956  # the first school year the NCAA had divisions
BEFORE_LEVELS = "none"
LEVELS = {  # a level as the config names it: (the database's name, its first and last school years, the same in football)
    "University Division": ("university_division", (1956, 1972), (1956, 1972)),
    "College Division": ("college_division", (1956, 1972), (1956, 1972)),
    "Division I": ("division_1", (1973, None), (1973, 1977)),
    "FBS": ("fbs", None, (1978, None)),
    "FCS": ("fcs", None, (1978, None)),
    "Division II": ("division_2", (1973, None), (1973, None)),
    "Division III": ("division_3", (1973, None), (1973, None)),
    "NAIA": ("naia", (1937, None), (1956, None)),
    "Junior College": ("juco", (1937, None), (1937, None)),
}


# ------------------------------------------------------------------ config


def is_year(value) -> bool:
    """Whether `value` is a year: a whole number of four digits, and not a string."""
    return type(value) is int and 1800 <= value <= 2999


def read_conferences(listed: dict, histories: dict, problems: list) -> dict:
    """The conferences as {name: {"display", "short", "former_names": [{"name", "short", "first", "last"}, …], "levels"}}."""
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
        out[name] = {
            "display": entry.get("display"),
            "short": entry.get("short"),
            "former_names": former,
            "levels": levels_by_sport(name, entry.get("levels"), histories, problems),
        }
    return out


def read_level_names(listed: dict, problems: list) -> list:
    """`level_names` as [(level, name, short, first or None, last or None), …], each level's oldest first.

    The years are a sport's own seasons. Every level needs a name, and a
    former name the last season it had it.
    """
    out = []
    if set(listed) != set(LEVELS):
        problems.append(f"level_names: names each of {', '.join(LEVELS)}, and nothing else.")
    for level, entry in listed.items():
        entry = entry or {}
        former, first = entry.get("former_names") or [], None
        if not entry.get("name") or not set(entry) <= {"name", "short", "former_names"}:
            problems.append(f"level_names, {level}: has a name, and any `short` and `former_names`.")
            continue
        for f in former:
            last = f.get("last")
            if not f.get("name") or not is_year(last) or not set(f) <= NAME_KEYS or (first and last < first):
                problems.append(f"level_names, {level}: a former name has a name and its last season, oldest first.")
                break
            out.append((level, f["name"], f.get("short"), first, last))
            first = last + 1
        out.append((level, entry["name"], entry.get("short"), first, None))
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


def school_year(day: date) -> int:
    """The school year `day` is in, by the year it began: July 1 starts one."""
    return day.year - (day.month < 7)


def read_discontinued(said: str, given, programs: dict, problems: list) -> dict:
    """`given`, {sport: the last school year it had a team, or None}, once each is right for its recorded `programs` rows."""
    out = {}
    for sport, last in (given or {}).items():
        rows = programs.get(sport)
        if not rows:
            problems.append(f"{said}, discontinued, {sport}: isn't one of its `sports`.")
        elif not (last is None or is_year(last)):
            problems.append(f"{said}, discontinued, {sport}: {last!r} isn't its last school year, or ~ where unknown.")
        elif rows[-1][1] is None or (last is not None and rows[-1][1] > last):
            problems.append(f"{said}, discontinued, {sport}: it is recorded after its last school year.")
        else:
            out[sport] = last
    return out


def unsettled(cfg: dict, programs, year: int) -> list:
    """Those of `programs`, (team, sport), with nothing to say where they are in school year `year`, sorted."""
    return sorted(
        key
        for key in set(programs)
        if key not in cfg["discontinued"]
        and covering([(first, last, conference) for first, last, conference, *_ in cfg["programs"].get(key, [])], year)
        is None
    )


def covering(spans: list, year: int):
    """What the span of `spans` holding `year` gives, or None."""
    return next((given for first, last, given in spans if first <= year and (last is None or year <= last)), None)


def within(year: int, span: tuple) -> bool:
    """Whether `year` is in `span`, (first, last or None)."""
    return span[0] <= year and (span[1] is None or year <= span[1])


def read_levels(where: str, sport: str, given, histories: dict, problems: list) -> list:
    """One sport's levels as [(first, last or None, level), …], the level as the database names it, or None if unknown.

    `given` is a level, for every year it existed; the name of one of the
    `histories`; or spans, each with its `level`.
    """
    known = f"{', '.join(LEVELS)} or {UNKNOWN}"
    if isinstance(given, str) and given in LEVELS:
        era = LEVELS[given][2 if sport == "football" else 1]
        if era is None:
            problems.append(f"{where}: {given} is football's alone.")
            return []
        given = [{"level": given, "first": era[0], **({"last": era[1]} if era[1] else {})}]
    elif isinstance(given, str):
        given = histories.get(given, given)
    if not isinstance(given, list) or not all(isinstance(s, dict) for s in given):
        problems.append(f"{where}: {given!r} is not a level, one of `levels`, or a list of spans.")
        return []
    out = []
    for s in given:
        level = s.get("level")
        if level != UNKNOWN and level not in LEVELS:
            problems.append(f"{where}: {level!r} is not {known}.")
            continue
        spans = read_spans(where, [{k: v for k, v in s.items() if k != "level"}], problems)
        for first, last, _ in spans:
            if out and (out[-1][1] is None or first <= out[-1][1]):
                problems.append(f"{where}: the level from {first} overlaps the one before it, or is out of order.")
            if level != UNKNOWN:
                era = LEVELS[level][2 if sport == "football" else 1]
                if era is None or not within(first, era) or (era[1] and (last is None or last > era[1])):
                    problems.append(f"{where}: there was no {level} in all of {first} to {last or 'now'}.")
            out.append((first, last, (None if level == UNKNOWN else LEVELS[level][0],)))
    return out


def levels_by_sport(where: str, given, histories: dict, problems: list) -> dict:
    """A conference's `levels`, or the independents', as {sport: [(first, last or None, (level,)), …]}.

    A sport's own win over `all`'s, which are every sport's but football's.
    """
    given = given or {}
    if not isinstance(given, dict) or not set(given) <= {"all", *SPORTS}:
        problems.append(f"{where}: `levels` are by sport, or for `all` but football.")
        return {}
    said = {sport: given.get(sport, None if sport == "football" else given.get("all")) for sport in SPORTS}
    return {
        sport: read_levels(f"{where}, levels, {sport}", sport, value, histories, problems)
        for sport, value in said.items()
        if value is not None
    }


def runs(years: dict) -> list:
    """{year: value} as [(first, last, value), …], a run ending where the value changes or a year is missing."""
    out = []
    for year, value in sorted(years.items()):
        if out and out[-1][1] == year - 1 and out[-1][2] == value:
            out[-1][1] = year
        else:
            out.append([year, year, value])
    return [tuple(run) for run in out]


def resolve_levels(programs: dict, conferences: dict, independents: dict, own: dict, problems: list) -> tuple:
    """Every program's level, and every conference's, over the seasons `programs` records.

    Returns ({(team, sport): [(first, last or None, level), …]}, {(conference,
    sport): the same}). A program's is its `own` for the years that gives,
    else its conference's or the independents'; one whose conference is
    unknown has none but its own. A season with no level is a problem, listed
    once for each conference.
    """
    ahead = 1 + max(
        (
            year
            for spans in (
                *programs.values(),
                *own.values(),
                *independents.values(),
                *(spans for c in conferences.values() for spans in c["levels"].values()),
            )
            for first, last, *_ in spans
            for year in (first, last or first)
        ),
        default=0,
    )
    teams, leagues, missing = {}, {}, {}
    for (team, sport), rows in programs.items():
        years = {}
        for first, last, conference, *_ in rows:
            table = independents if conference == INDEPENDENT else conferences.get(conference, {}).get("levels", {})
            for year in range(first, (ahead if last is None else last) + 1):
                before = (BEFORE_LEVELS,) if year < FIRST_LEVELS else None
                given = covering(table.get(sport, []), year) or before
                if conference not in (INDEPENDENT, UNKNOWN):
                    leagues.setdefault((conference, sport), {})[year] = given and given[0]
                mine = covering(own.get((team, sport), []), year) or given
                if mine is None and conference != UNKNOWN:
                    missing.setdefault((conference, sport), {})[year] = True
                years[year] = mine and mine[0]
        teams[(team, sport)] = years
    for (conference, sport), years in sorted(missing.items()):
        gaps = ", ".join(str(a) if a == b else f"{a} to {b}" for a, b, _ in runs(years))
        problems.append(f"{conference}, {sport}: no level in {gaps}; give one, or {UNKNOWN}.")
    for (team, sport), spans in own.items():
        idle = [y for a, b, _ in spans for y in range(a, (b or ahead) + 1) if y not in teams[(team, sport)]]
        if idle:
            problems.append(f"{team}, {sport}: has a level in {idle[0]}, a season it isn't recorded.")
    shown = [
        {key: [(a, None if b == ahead else b, level) for a, b, level in runs(years)] for key, years in table.items()}
        for table in (teams, leagues)
    ]
    return shown[0], shown[1]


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
    """The config: its "conferences", "programs", "discontinued", "program_levels", "conference_levels" and "level_names".

    "programs" is {(team, sport): [(first, last, conference, division, why), …]}, "discontinued" {(team, sport): its
    last school year or None}, and the levels are resolve_levels's.

    Years are school years, `why` is why the conference is unconfirmed, or
    None, and an independent's conference is INDEPENDENT, a missing one's
    UNKNOWN.
    Raises Problems, listing everything wrong together.
    """
    cfg = common.load_yaml(root / CONFIG)
    teams = common.load_teams(root)
    index = name_index(teams, college=True)
    problems, programs, own_levels, discontinued = [], {}, {}, {}
    histories = cfg.get("levels") or {}
    conferences = read_conferences(cfg.get("conferences") or {}, histories, problems)
    level_names = read_level_names(cfg.get("level_names") or {}, problems)
    independents = levels_by_sport("independents", cfg.get("independents"), histories, problems)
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
        levels = entry.get("levels") or {}
        named = set(entry) - {"all", "sports", "unconfirmed", "confirmed", "levels", "discontinued"}
        named |= set(doubted) | set(sure) | set(levels)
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
            if sport in levels:
                own_levels[(team, sport)] = read_levels(
                    f"{said}, levels, {sport}", sport, levels[sport], histories, problems
                )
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
        if len(problems) == before:
            mine = {sport: programs.get((team, sport)) for sport in recorded}
            ended = read_discontinued(said, entry.get("discontinued"), mine, problems)
            discontinued |= {(team, sport): last for sport, last in ended.items()}
    if not problems:  # a wrong span elsewhere would only repeat itself as a season with no level
        by_team, by_conference = resolve_levels(programs, conferences, independents, own_levels, problems)
    if problems:
        raise Problems(problems)
    return {
        "conferences": conferences,
        "programs": programs,
        "discontinued": discontinued,
        "program_levels": by_team,
        "conference_levels": by_conference,
        "level_names": level_names,
    }


def report(cfg: dict, log=print) -> None:
    """Print how much the config covers, by sport, and how many schools have a season unknown or unconfirmed."""
    log(f"{len(cfg['conferences'])} conferences; {len({t for t, _ in cfg['programs']})} schools.")
    for sport in SPORTS:
        if programs := [rows for (_, s), rows in cfg["programs"].items() if s == sport]:
            unknown = sum(any(r[2] == UNKNOWN for r in rows) for rows in programs)
            unconfirmed = sum(any(r[4] for r in rows) for rows in programs)
            no_level = sum(
                any(r[2] is None for r in rows) for (_, s), rows in cfg["program_levels"].items() if s == sport
            )
            log(
                f"  {sport}: {len(programs)}, {unknown} with a season unknown and {unconfirmed} with one unconfirmed; "
                f"{no_level} with a level unknown"
            )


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


# Each college program in a game with a recorded one, and nothing to say where it is today.
UNSETTLED = """
SELECT DISTINCT t.name, g.sport
FROM games g
JOIN appearances a ON a.game_id = g.id JOIN teams t ON t.id = a.team_id AND NOT t.mshs
LEFT JOIN current_conferences c ON c.team_id = t.id AND c.sport = g.sport
WHERE c.status IS DISTINCT FROM 'active' AND c.status IS DISTINCT FROM 'discontinued'
AND EXISTS (SELECT 1 FROM appearances o JOIN programs p ON p.team_id = o.team_id AND p.sport = g.sport
  JOIN conference_memberships m ON m.program_id = p.id WHERE o.game_id = g.id)
ORDER BY 2, 1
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


def write_levels(cur, cfg: dict, programs: Programs, ids: dict) -> int:
    """The colleges' levels and the conferences', by each sport's own seasons; returns how many rows were written."""
    cur.execute(f"DELETE FROM program_levels WHERE program_id IN ({COLLEGE})")
    cur.execute("DELETE FROM conference_levels")
    written = 0
    for (conference, sport), rows in cfg["conference_levels"].items():
        later = int(sport in SPRING)
        for first, last, level in rows:
            cur.execute(
                "INSERT INTO conference_levels (conference_id, sport, year_start, year_end, level) "
                "VALUES (%s, %s, %s, %s, %s)",
                (ids[conference], sport, first + later, last and last + later, level),
            )
            written += 1
    for (team, sport), rows in cfg["program_levels"].items():
        later = int(sport in SPRING)
        for first, last, level in rows:
            cur.execute(
                "INSERT INTO program_levels (program_id, year_start, year_end, level) VALUES (%s, %s, %s, %s)",
                (programs.id(team, sport), first + later, last and last + later, level),
            )
            written += 1
    return written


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
        cur.execute(f"UPDATE programs SET discontinued = false, last_season = NULL WHERE id IN ({COLLEGE})")
        for (team, sport), last in cfg["discontinued"].items():
            cur.execute(
                "UPDATE programs SET discontinued = true, last_season = %s WHERE id = %s",
                (last and last + int(sport in SPRING), programs.id(team, sport)),
            )
        levels = write_levels(cur, cfg, programs, ids)
        cur.execute("DELETE FROM level_names")
        cur.executemany(
            "INSERT INTO level_names (level, name, short_name, first_year, last_year) VALUES (%s, %s, %s, %s, %s)",
            [(LEVELS[level][0], *rest) for level, *rest in cfg["level_names"]],
        )
        cur.execute(CONFERENCE_GAMES)
        games = cur.fetchall()
        cur.execute(UNSETTLED)
        nowhere = [tuple(row) for row in cur.fetchall()]
    stated = {
        key for key, rows in cfg["programs"].items() if any(r[2] == UNKNOWN and r[1] is None for r in rows)
    }  # `Unknown` today, and said to be
    problems = [
        f"{day} {sport}: {home} ({x}) and {away} ({y}) is counted as a conference game."
        for sport, day, home, away, known, x, y, same in games
        if known and not same
    ]
    problems += [
        f"{team}, {sport}: has played, but isn't in a conference this school year; give one, or `discontinued`."
        for team, sport in nowhere
        if (team, sport) not in stated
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
        "discontinued programs": len(cfg["discontinued"]),
        "opponents whose conference today is unknown": len(nowhere),
        "levels": levels,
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
