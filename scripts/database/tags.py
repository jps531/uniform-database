#!/usr/bin/env python3
"""
Tag the games in Postgres: Season Opener, Easter and the rest by rule, Homecoming and the like from a list.

    uv run scripts/database/tags.py check             # the config alone; writes nothing
    uv run scripts/database/tags.py load              # dry run: every tag, and how many games get it
    uv run scripts/database/tags.py load --apply      # write

WHAT. configs/tags.yaml has every tag, its rule if it has one, and the games
tagged by hand. An entry under `events` is a tag and its games in one:
`games: {team: {sport: [dates]}}`. A tag is on a team's game (`appearance_tags`), for the teams
whose games we track; an opponent gets none.

RULES. A rule sees only games that were played (or begun: a suspended one),
so a cancelled game is never an opener.

    { pick: first|last|weekend, site: home|away, conference: true }
        One season's first or last game, or its first weekend, among those at
        that site or in the conference. Only in a season with its full
        schedule: the first game we have of any other may not be its first.
        A neutral site is neither home nor away. In a doubleheader the first
        game is the opener, the second the finale. The postseason (a game
        with an `event`) is left out of all three, and `last` waits until the
        day in `regular_season_ends` has passed. `weekend` runs from the first game
        through Sunday, and Monday if it is against a team played that
        weekend, or at a neutral site as Sunday's was; a first game on a
        Monday, Tuesday or Wednesday comes before the weekend.
        A site not known is neither home nor away, as a neutral one is.
    { holiday: {date: MM-DD} | {month, weekday, nth} | {easter: days after} }
        By date. `nth: -1` is the month's last, `plus` a number of days
        after, `from` the first year.
    { matchup: [team, team] }
    { coach: first }
        A coach's first game with the team. Only when the season before is in
        the database too, under someone else, or the coach took over during
        the season: the first coach we have of a team may have begun before
        our records. `coaches_began` in the config gives the first season of
        those a person has looked up, which settles it.
    { same_day: any|home }
        The school played another sport that day; `home`, both at home.

CHECKS. Every tag, team and sport named must exist, and a rule be one of the
above. The load stops on a hand-tagged date with no game, a second game with
a `once_a_season` tag, a removal of a tag the game doesn't have, a coach with
a game before the season `coaches_began` gives, and a season
whose first or last game can't be told because two on one day have no
`game_of_day`. A team with no games loaded in the sport is passed over, and
said, as are a date after the last game loaded of a team (a season not yet
imported) and a coach in `coaches_began` with no game loaded.

LOAD. One transaction, after every game is loaded: run it again after any
change to the games. The tags are then exactly the config's. Without --apply
it is rolled back after the counts are printed. The database is DATABASE_URL,
or --database-url.
"""

import argparse
import re
import sys
from collections import Counter, defaultdict, namedtuple
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))

import common  # noqa: E402
from pg import Problems, connect, database_url  # noqa: E402

CONFIG = Path("configs/tags.yaml")
EVENT_KEYS = {"label", "group", "description", "games"}
KEYS = {"label", "high_school", "group", "description", "rule", "sports", "teams", "once_a_season"}
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
MONTH_DAY = re.compile(r"\d\d-\d\d")

Game = namedtuple(
    "Game",
    "appearance game sport team opponent season year complete played_on game_of_day site conference event status "
    "played coach",
)


# ------------------------------------------------------------------ config


def month_day(said) -> bool:
    """Whether `said` is a month and day, `02-14`, that exists (in a leap year)."""
    if not isinstance(said, str) or not MONTH_DAY.fullmatch(said):
        return False
    try:
        date.fromisoformat(f"2000-{said}")
    except ValueError:
        return False
    return True


def holiday_ok(h) -> bool:
    """Whether a holiday is written in one of the ways `holiday` reads."""
    if not isinstance(h, dict) or type(h.get("from", 1)) is not int:
        return False
    keys = set(h) - {"from"}
    if keys == {"date"}:
        return month_day(h["date"])
    if keys == {"easter"}:
        return type(h["easter"]) is int
    return (
        keys - {"plus"} == {"month", "weekday", "nth"}
        and h["month"] in range(1, 13)
        and h["weekday"] in WEEKDAYS
        and h["nth"] in (-1, 1, 2, 3, 4)
        and type(h.get("plus", 0)) is int
    )


def rule_ok(rule, teams: dict) -> bool:
    """Whether a tag's rule is one of those in the module docstring."""
    if not isinstance(rule, dict) or not rule:
        return False
    if "pick" in rule:
        return (
            set(rule) <= {"pick", "site", "conference"}
            and rule["pick"] in ("first", "last", "weekend")
            and rule.get("site", "home") in ("home", "away")
            and rule.get("conference", True) is True
        )
    if len(rule) > 1:
        return False
    [(kind, value)] = rule.items()
    return {
        "holiday": lambda: holiday_ok(value),
        "matchup": lambda: isinstance(value, list) and len(set(value)) == 2 and set(value) <= set(teams),
        "coach": lambda: value == "first",
        "same_day": lambda: value in ("any", "home"),
    }.get(kind, lambda: False)()


def listed(cfg: dict, key: str, sports: list, teams: dict, problems: list) -> list:
    """The `games` or `remove` entries as [(tag, team, sport, date, game_of_day), …], what is wrong added to `problems`."""
    out = []
    allowed = {"tag", "team", "sport", "dates", "game_of_day", "reason"}
    for entry in cfg.get(key) or []:
        tag, team, sport, dates = (entry.get(k) for k in ("tag", "team", "sport", "dates"))
        name = f"{key}: {tag}, {team} {sport}"
        if not set(entry) <= allowed or not isinstance(dates, list) or not dates:
            problems.append(f"{name}: give a tag, a team, a sport and its dates.")
            continue
        t = cfg["tags"].get(tag)
        if t is None:
            problems.append(f"{name}: no such tag.")
        if team not in teams:
            problems.append(f"{name}: the team is not in configs/teams.yaml.")
        if sport not in sports:
            problems.append(f"{name}: no such sport.")
        if t and (sport not in t.get("sports", [sport]) or team not in t.get("teams", [team])):
            problems.append(f"{name}: the tag isn't for that team or sport.")
        if key == "remove" and not entry.get("reason"):
            problems.append(f"{name}: say why, in `reason`.")
        for day in dates:
            where = (tag, team, sport, day, entry.get("game_of_day"))
            if not isinstance(day, date):
                problems.append(f"{name}: {day!r} is not a date.")
            elif where in out:
                problems.append(f"{name}: {day} is listed twice.")
            out.append(where)
    return out


def with_events(cfg: dict, problems: list) -> dict:
    """The config with each of its `events` made a tag, and a `games` entry for each team and sport it lists."""
    tags, games = dict(cfg["tags"]), list(cfg.get("games") or [])
    for key, e in (cfg.get("events") or {}).items():
        if key in tags:
            problems.append(f"{key}: is both a tag and an event.")
        teams = e.get("games")
        named = isinstance(teams, dict) and teams and all(isinstance(t, dict) for t in teams.values())
        if not set(e) <= EVENT_KEYS or not named:
            problems.append(f"{key}: give an event a label, a group and its games, by team and sport.")
            continue
        default = (cfg.get("event_descriptions") or {}).get(e.get("group"))
        tags[key] = {"label": e.get("label"), "group": e.get("group"), "description": e.get("description", default)}
        games += [
            {"tag": key, "team": team, "sport": sport, "dates": dates}
            for team, sports in teams.items()
            for sport, dates in sports.items()
        ]
    return {**cfg, "tags": tags, "games": games}


def beginnings(cfg: dict, sports: list, teams: dict, problems: list) -> dict:
    """`coaches_began` as {(team, sport, coach): first season}, what is wrong added to `problems`."""
    out = {}
    for entry in cfg.get("coaches_began") or []:
        team, sport, coach, first = (entry.get(k) for k in ("team", "sport", "coach", "first"))
        name = f"coaches_began: {coach}, {team} {sport}"
        if set(entry) != {"team", "sport", "coach", "first"} or type(first) is not int:
            problems.append(f"{name}: give a team, a sport, a coach and the first season.")
        if team not in teams or sport not in sports:
            problems.append(f"{name}: no such team or sport.")
        if (team, sport, coach) in out:
            problems.append(f"{name}: listed twice.")
        out[(team, sport, coach)] = first
    return out


def load_config(root: Path, path: Path = CONFIG) -> dict:
    """The config, checked, with `games` and `remove` as lists of (tag, team, sport, date, game_of_day), and `coaches_began` by coach.

    Raises Problems, listing everything wrong together.
    """
    problems = []
    cfg = with_events(common.load_yaml(root / path), problems)
    teams = common.load_teams(root)
    sports = sorted(cfg["regular_season_ends"])
    problems += [
        f"regular_season_ends: {sport}'s {day!r} is not a month and day."
        for sport, day in cfg["regular_season_ends"].items()
        if not month_day(day)
    ]
    for key, t in cfg["tags"].items():
        if not re.fullmatch(r"[a-z0-9_]+", str(key)):
            problems.append(f"{key}: a key is lower-case words joined by `_`.")
        if not set(t) <= KEYS or not all(isinstance(t.get(k), str) for k in ("label", "description")):
            problems.append(f"{key}: give a label, a group and a description, and only {', '.join(sorted(KEYS))}.")
        if t.get("group") not in cfg["groups"]:
            problems.append(f"{key}: the group {t.get('group')!r} is not one of `groups`.")
        if "rule" in t and not rule_ok(t["rule"], teams):
            problems.append(f"{key}: {t['rule']} is not a rule tags.py knows.")
        problems += [f"{key}: {s!r} is not a sport." for s in t.get("sports", []) if s not in sports]
        problems += [f"{key}: {s!r} is not in configs/teams.yaml." for s in t.get("teams", []) if s not in teams]
    labels = Counter(t.get("label") for t in cfg["tags"].values())
    problems += [f"Two tags are labeled {label!r}." for label, n in labels.items() if n > 1]
    out = {**cfg, **{key: listed(cfg, key, sports, teams, problems) for key in ("games", "remove")}}
    out["coaches_began"] = beginnings(cfg, sports, teams, problems)
    if problems:
        raise Problems(problems)
    return out


# ------------------------------------------------------------------- rules


def easter(year: int) -> date:
    """Easter Sunday, by the anonymous Gregorian method."""
    a, (b, c) = year % 19, divmod(year, 100)
    d, e = divmod(b, 4)
    g = (8 * b + 13) // 25
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    weekday = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 19 * weekday) // 433
    month = (h + weekday - 7 * m + 90) // 25
    return date(year, month, (h + weekday - 7 * m + 33 * month + 19) % 32)


def holiday(h: dict, year: int):
    """The day a holiday fell on in `year`, or None if it didn't (before `from`, or February 29)."""
    if year < h.get("from", 0):
        return None
    if "easter" in h:
        return easter(year) + timedelta(days=h["easter"])
    if "date" in h:
        try:
            return date.fromisoformat(f"{year}-{h['date']}")
        except ValueError:
            return None
    weekday = WEEKDAYS.index(h["weekday"])
    if h["nth"] == -1:
        last = date(year + h["month"] // 12, h["month"] % 12 + 1, 1) - timedelta(days=1)
        day = last - timedelta(days=(last.weekday() - weekday) % 7)
    else:
        first = date(year, h["month"], 1)
        day = first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (h["nth"] - 1))
    return day + timedelta(days=h.get("plus", 0))


def order(game: Game) -> tuple:
    """What a team's games are sorted by: the day, then the game of the day."""
    return game.played_on, game.game_of_day or 0


def weekend(games: list) -> list:
    """The games of the first weekend, of a season's sorted `games`: see the module docstring."""
    start = games[0].played_on
    if start.weekday() < 3:
        start += timedelta(days=3 - start.weekday())
    sunday = start + timedelta(days=6 - start.weekday())
    found = [g for g in games if start <= g.played_on <= sunday]
    met = {g.opponent for g in found}
    neutral = any(g.site == "neutral" and g.played_on == sunday for g in found)
    return found + [
        g
        for g in games
        if g.played_on == sunday + timedelta(days=1) and (g.opponent in met or (neutral and g.site == "neutral"))
    ]


def over(game: Game, ends: dict, today: date) -> bool:
    """Whether the regular season `game` is in has ended: its sport's day in `ends`, in the season's last calendar year."""
    year = game.year + (game.sport in ("mens_basketball", "womens_basketball"))
    return today > date.fromisoformat(f"{year}-{ends[game.sport]}")


def picked(rule: dict, games: list, ends: dict, today: date, problems: list) -> list:
    """The games a `pick` rule tags. An order that can't be told is a problem."""
    seasons = defaultdict(list)
    for g in games:
        if (
            g.complete
            and g.event is None
            and rule.get("site", g.site) == g.site
            and (g.conference or not rule.get("conference"))
        ):
            seasons[g.season].append(g)
    out = []
    for season in seasons.values():
        season.sort(key=order)
        if rule["pick"] == "weekend":
            out += weekend(season)
            continue
        if rule["pick"] == "last":
            season.reverse()
            if not over(season[0], ends, today):
                continue
        if len(season) > 1 and order(season[0]) == order(season[1]):
            g = season[0]
            problems.append(
                f"{g.team} {g.sport}, {g.played_on}: two games with no game_of_day, so which came first isn't known."
            )
        out.append(season[0])
    return out


def debuts(games: list, began: dict, problems: list) -> list:
    """Each coach's first game with a team, where `began` or the records show it was the first."""
    programs = defaultdict(list)
    for g in games:
        programs[(g.team, g.sport)].append(g)
    out = []
    for played in programs.values():
        staff = defaultdict(set)
        for g in played:
            staff[g.year].add(g.coach)
        met = set()
        for g in sorted(played, key=order):
            if g.coach is None or g.coach in met:
                continue
            met.add(g.coach)
            if first := began.get((g.team, g.sport, g.coach)):
                if g.year < first:
                    problems.append(f"{g.coach}, {g.team} {g.sport}: has a {g.year} game, and began in {first}.")
                if g.complete and g.year == first:
                    out.append(g)
                continue
            before = staff.get(g.year - 1)
            took_over = any(x.year == g.year and x.coach != g.coach and order(x) < order(g) for x in played)
            if g.complete and None not in staff[g.year] and (before and None not in before or took_over):
                out.append(g)
    return out


def shared_days(which: str, games: list) -> list:
    """The games on a day the school played in more than one sport, or with `home` those at home when two were."""
    days = defaultdict(list)
    for g in games:
        if which == "any" or g.site == "home":
            days[(g.team, g.played_on)].append(g)
    return [g for day in days.values() if len({g.sport for g in day}) > 1 for g in day]


def tagged(rule: dict, games: list, cfg: dict, today: date, problems: list) -> list:
    """The games of `games`, all of them played, that a rule tags."""
    if "pick" in rule:
        return picked(rule, games, cfg["regular_season_ends"], today, problems)
    if "holiday" in rule:
        return [g for g in games if g.played_on == holiday(rule["holiday"], g.played_on.year)]
    if "matchup" in rule:
        return [g for g in games if {g.team, g.opponent} == set(rule["matchup"])]
    if "coach" in rule:
        return debuts(games, cfg["coaches_began"], problems)
    return shared_days(rule["same_day"], games)


def assign(cfg: dict, games: list, today: date) -> tuple:
    """Every tag on every game, {(tag, appearance): source}, and the programs, later dates and coaches listed but not loaded.

    `games` are every tracked team's. Raises Problems for a listed game that
    doesn't fit, or an order that can't be told.
    """
    problems, out = [], {}
    played = [g for g in games if g.status != "cancelled" and g.status != "scheduled" and g.played]
    for key, t in cfg["tags"].items():
        if "rule" in t:
            for g in tagged(t["rule"], played, cfg, today, problems):
                if g.sport in t.get("sports", [g.sport]) and g.team in t.get("teams", [g.team]):
                    out[(key, g.appearance)] = "rule"

    by_day, last = defaultdict(list), {}
    for g in games:
        by_day[(g.team, g.sport, g.played_on)].append(g)
        last[(g.team, g.sport)] = max(g.played_on, last.get((g.team, g.sport), g.played_on))
    coached = {(g.team, g.sport, g.coach) for g in games}
    absent = {f"{coach} ({team} {sport})" for team, sport, coach in set(cfg["coaches_began"]) - coached}
    for source in ("games", "remove"):
        for tag, team, sport, day, number in cfg[source]:
            name = f"{cfg['tags'][tag]['label']}, {team} {sport}, {day}"
            if (team, sport) not in last:
                absent.add(f"{team} {sport}")
                continue
            if day > last[(team, sport)]:
                absent.add(f"{name} (after the last game loaded)")
                continue
            found = [g for g in by_day[(team, sport, day)] if number in (None, g.game_of_day)]
            if not found:
                problems.append(f"{name}: no such game.")
            for g in found:
                if source == "games":
                    out[(tag, g.appearance)] = "manual"
                elif out.pop((tag, g.appearance), None) is None:
                    problems.append(f"{name}: doesn't have the tag to remove.")

    seasons = {g.appearance: (g.team, g.sport, g.year) for g in games}
    count = Counter((tag, seasons[a]) for tag, a in out if cfg["tags"][tag].get("once_a_season"))
    problems += [
        f"{cfg['tags'][tag]['label']}, {team} {sport}: {n} games in {year}."
        for (tag, (team, sport, year)), n in count.items()
        if n > 1
    ]
    if problems:
        raise Problems(sorted(set(problems)))
    return out, sorted(absent)


# -------------------------------------------------------------------- load


def read_games(cur) -> list:
    """Every tracked team's games: those of an appearance with a season. A game names its coach only when the season had more than one."""
    cur.execute(
        "SELECT a.id, g.id, g.sport, t.name, o.name, s.id, s.year_start, s.schedule_complete, g.played_on, "
        "g.game_of_day, CASE WHEN g.neutral_site THEN 'neutral' WHEN g.neutral_site IS NULL THEN 'unknown' "
        "ELSE a.side::text END, g.conference_game, g.event, "
        "g.status::text, g.played, c.name FROM appearances a "
        "JOIN games g ON g.id = a.game_id JOIN teams t ON t.id = a.team_id JOIN seasons s ON s.id = a.season_id "
        "LEFT JOIN season_coaches sc ON sc.season_id = a.season_id AND sc.ordinal = COALESCE(a.coach_ordinal, "
        "(SELECT max(x.ordinal) FROM season_coaches x WHERE x.season_id = a.season_id HAVING count(*) = 1)) "
        "LEFT JOIN coaches c ON c.id = sc.coach_id "
        "LEFT JOIN appearances b ON b.game_id = a.game_id AND b.id <> a.id LEFT JOIN teams o ON o.id = b.team_id "
        "ORDER BY g.played_on, g.game_of_day NULLS FIRST, a.id"
    )
    return [Game(*row) for row in cur.fetchall()]


def load(conn, cfg: dict, today: date) -> dict:
    """Write the config's tags in the caller's transaction; returns {"tags": {label: games}, "absent": programs, later dates and coaches not loaded}."""
    with conn.cursor() as cur:
        given, absent = assign(cfg, read_games(cur), today)
        cur.execute("DELETE FROM appearance_tags")
        cur.execute("DELETE FROM tags WHERE slug <> ALL(%s)", (list(cfg["tags"]),))
        ids = {}
        ordered = sorted(cfg["tags"].items(), key=lambda kv: cfg["groups"].index(kv[1]["group"]))
        for position, (key, t) in enumerate(ordered, 1):
            cur.execute(
                "INSERT INTO tags (slug, label, high_school_label, group_name, description, position) "
                "VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT (slug) DO UPDATE SET label = EXCLUDED.label, "
                "high_school_label = EXCLUDED.high_school_label, group_name = EXCLUDED.group_name, "
                "description = EXCLUDED.description, position = EXCLUDED.position RETURNING id",
                (key, t["label"], t.get("high_school"), t["group"], t["description"], position),
            )
            ids[key] = cur.fetchone()[0]
        cur.executemany(
            "INSERT INTO appearance_tags (appearance_id, tag_id, source) VALUES (%s, %s, %s)",
            [(appearance, ids[tag], source) for (tag, appearance), source in sorted(given.items())],
        )
    count = Counter(tag for tag, _ in given)
    return {"tags": {t["label"]: count[key] for key, t in ordered}, "absent": absent}


# -------------------------------------------------------------------- main


def main(argv=None, connector=connect, today=None) -> int:
    """Parse arguments and run check or load; returns the exit status."""
    parser = argparse.ArgumentParser(
        description=__doc__.split("\n\n")[1], formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("command", choices=("check", "load"))
    parser.add_argument("--database-url", help="for load: the database (default: DATABASE_URL)")
    parser.add_argument("--apply", action="store_true", help="for load: commit, rather than roll back")
    common.add_root_arg(parser)
    args = parser.parse_args(argv)
    try:
        cfg = load_config(common.root_from(args))
    except Problems as e:
        print(f"{len(e.lines)} problem(s) to settle in {CONFIG}:")
        for line in e.lines:
            print(f"  {line}")
        return 1
    automatic = sum("rule" in t for t in cfg["tags"].values())
    print(
        f"{len(cfg['tags'])} tags, {automatic} of them automatic; {len(cfg['games'])} date(s) tagged by hand, {len(cfg['remove'])} removed."
    )
    if args.command == "check":
        return 0
    with connector(database_url(args)) as conn:
        try:
            done = load(conn, cfg, today or date.today())
        except Problems as e:
            conn.rollback()
            print(f"{len(e.lines)} problem(s); nothing written:")
            for line in e.lines:
                print(f"  {line}")
            return 1
        for label, n in done["tags"].items():
            print(f"  {label}: {n}")
        if done["absent"]:
            print(f"Passed over, as the games aren't loaded: {', '.join(done['absent'])}.")
        if args.apply:
            conn.commit()
            print("Written.")
        else:
            conn.rollback()
            print("Dry run: nothing written. Add --apply to write.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
