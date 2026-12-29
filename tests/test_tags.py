"""Tests for tags.py: reading the tags config, each rule on small schedules, and writing the tags to Postgres.

The load test needs a Postgres server (TEST_DATABASE_URL; see
conftest.database) and skips without one.
"""

from datetime import date

import helpers
import pytest
import tags
import yaml
from publish import slug

STATE, USM, OLE_MISS, LSU = "Mississippi State", "Southern Miss", "Ole Miss", "LSU"
TODAY = date(2026, 12, 28)
ENDS = {"football": "12-15", "baseball": "06-01", "mens_basketball": "03-20"}


def tag(label: str, **more) -> dict:
    """A tag's config entry."""
    return {"label": label, "group": "Season", "description": f"{label}.", **more}


def config(given: dict, games=(), remove=(), began=()) -> dict:
    """A tags config of the tags given, as load_config returns it."""
    return {
        "groups": ["Events", "Season"],
        "regular_season_ends": ENDS,
        "tags": given,
        "games": list(games),
        "remove": list(remove),
        "coaches_began": dict(began),
    }


@pytest.fixture
def site(project):
    """A function that writes a tags config, and returns the project."""

    def write(*args, coaches=(), **kwargs):
        """Write the config, `coaches` its `coaches_began` entries."""
        cfg = {**config(*args, **kwargs), "coaches_began": list(coaches)}
        (project / tags.CONFIG).write_text(yaml.safe_dump(cfg, sort_keys=False))
        return project

    return write


def schedule(*rows, team=STATE, sport="football", year=2019, **same) -> list:
    """Games as read_games gives them, one a row: (day, opponent, site, {what differs})."""
    out = []
    for n, (day, opponent, where, *more) in enumerate(rows):
        g = {
            "appearance": f"{team} {sport} {day} {n}",
            "game": n,
            "sport": sport,
            "team": team,
            "opponent": opponent,
            "season": (team, sport, year),
            "year": year,
            "complete": True,
            "played_on": date.fromisoformat(day),
            "game_of_day": None,
            "site": where,
            "conference": False,
            "event": None,
            "status": "final",
            "played": True,
            "coach": 1,
        }
        out.append(tags.Game(**{**g, **same, **(more[0] if more else {})}))
    return out


def days(rule: dict, games: list, today: date = TODAY, problems=None, began=()) -> list:
    """What a rule tags, as [(day, game of the day)]."""
    found = tags.tagged(rule, games, config({}, began=began), today, [] if problems is None else problems)
    return sorted((str(g.played_on), g.game_of_day or 0) for g in found)


# ------------------------------------------------------------------ config


def test_config_problems_are_listed_together(site, capsys):
    """Unknown groups, sports, teams, rules, tags and dates, and a removal without a reason, are all listed."""
    line = {"tag": "hc", "team": STATE, "sport": "football", "dates": [date(2019, 11, 23)]}
    root = site(
        {
            "hc": tag("Homecoming", sports=["football"]),
            "Bad Key": tag("Homecoming", group="Nope"),
            "odd": {"label": "Odd", "group": "Season"},
            "rule": tag("Rule", rule={"pick": "second"}, sports=["golf"], teams=["Nowhere Tech"]),
        },
        games=[
            line,
            line,
            {**line, "dates": ["soon"]},
            {**line, "dates": []},
            {**line, "tag": "x", "team": "Nowhere Tech", "sport": "golf"},
            {**line, "sport": "baseball"},
        ],
        remove=[line],
    )
    path = root / tags.CONFIG
    cfg = yaml.safe_load(path.read_text())
    cfg["regular_season_ends"] = {**ENDS, "football": "13-45", "baseball": 6}
    path.write_text(yaml.safe_dump(cfg, sort_keys=False))
    assert tags.main(["check", "--root", str(root)]) == 1
    keys = ", ".join(sorted(tags.KEYS))
    assert capsys.readouterr().out.splitlines() == [
        "17 problem(s) to settle in configs/tags.yaml:",
        "  regular_season_ends: football's '13-45' is not a month and day.",
        "  regular_season_ends: baseball's 6 is not a month and day.",
        "  Bad Key: a key is lower-case words joined by `_`.",
        "  Bad Key: the group 'Nope' is not one of `groups`.",
        f"  odd: give a label, a group and a description, and only {keys}.",
        "  rule: {'pick': 'second'} is not a rule tags.py knows.",
        "  rule: 'golf' is not a sport.",
        "  rule: 'Nowhere Tech' is not in configs/teams.yaml.",
        "  Two tags are labeled 'Homecoming'.",
        "  games: hc, Mississippi State football: 2019-11-23 is listed twice.",
        "  games: hc, Mississippi State football: 'soon' is not a date.",
        "  games: hc, Mississippi State football: give a tag, a team, a sport and its dates.",
        "  games: x, Nowhere Tech golf: no such tag.",
        "  games: x, Nowhere Tech golf: the team is not in configs/teams.yaml.",
        "  games: x, Nowhere Tech golf: no such sport.",
        "  games: hc, Mississippi State baseball: the tag isn't for that team or sport.",
        "  remove: hc, Mississippi State football: say why, in `reason`.",
    ]


def test_events(site, capsys):
    """An event is a tag and its games in one, described by its group unless it says; its games are checked as any others are."""
    maui = {
        "label": "Maui Invitational",
        "group": "Events",
        "games": {STATE: {"mens_basketball": [date(2012, 11, 19)]}},
    }
    bell = {**maui, "label": "Bell", "description": "A bell.", "games": {USM: {"football": [date(2019, 10, 5)]}}}
    root = site(HOMECOMING)
    path = root / tags.CONFIG
    base = {**yaml.safe_load(path.read_text()), "event_descriptions": {"Events": "An event."}}

    def write(**events):
        """Write the config with these events."""
        path.write_text(yaml.safe_dump({**base, "events": events}, sort_keys=False))

    write(maui=maui, bell=bell)
    cfg = tags.load_config(root)
    assert cfg["games"] == [
        ("maui", STATE, "mens_basketball", date(2012, 11, 19), None),
        ("bell", USM, "football", date(2019, 10, 5), None),
    ]
    assert [cfg["tags"][k]["description"] for k in ("maui", "bell")] == ["An event.", "A bell."]

    write(
        hc=maui,
        a={**maui, "games": [1]},
        b={**maui, "dates": 1},
        c={**maui, "games": {STATE: []}},
        d={**bell, "games": {}},
    )
    assert tags.main(["check", "--root", str(root)]) == 1
    how = "give an event a label, a group and its games, by team and sport."
    assert capsys.readouterr().out.splitlines()[1:] == [
        "  hc: is both a tag and an event.",
        f"  a: {how}",
        f"  b: {how}",
        f"  c: {how}",
        f"  d: {how}",
    ]


@pytest.mark.parametrize(
    ("rule", "ok"),
    [
        ({"pick": "first", "site": "home", "conference": True}, True),
        ({"pick": "first", "site": "neutral"}, False),
        ({"holiday": {"date": "02-29"}}, True),
        ({"holiday": {"date": "02-30"}}, False),
        ({"holiday": {"easter": -2}}, True),
        ({"holiday": {"easter": 0, "from": "1900"}}, False),
        ({"holiday": {"month": 11, "weekday": "Thursday", "nth": 4, "plus": 1, "from": 1942}}, True),
        ({"holiday": {"month": 11, "weekday": "Thu", "nth": 4}}, False),
        ({"holiday": {"month": 11, "weekday": "Thursday", "nth": 5}}, False),
        ({"holiday": "Easter"}, False),
        ({"matchup": [STATE, OLE_MISS]}, True),
        ({"matchup": [STATE, STATE]}, False),
        ({"coach": "first"}, True),
        ({"same_day": "away"}, False),
        ({"same_day": "any", "coach": "first"}, False),
        ({"weather": "snow"}, False),
        ({}, False),
        ("first", False),
    ],
)
def test_rules_known(rule, ok):
    """A rule is one the script knows, written the way it reads it."""
    assert tags.rule_ok(rule, dict.fromkeys((STATE, OLE_MISS))) is ok


# ------------------------------------------------------------------- rules


def test_holidays():
    """Easter, a date, an nth weekday, a month's last, a day after, and the years before a holiday began."""
    assert [tags.easter(y) for y in (1943, 1961, 2008, 2019, 2024, 2038)] == [
        date(1943, 4, 25),
        date(1961, 4, 2),
        date(2008, 3, 23),
        date(2019, 4, 21),
        date(2024, 3, 31),
        date(2038, 4, 25),
    ]
    assert tags.holiday({"easter": -2}, 2019) == date(2019, 4, 19)
    assert tags.holiday({"date": "02-29"}, 2020) == date(2020, 2, 29)
    assert tags.holiday({"date": "02-29"}, 2021) is None
    assert tags.holiday({"date": "06-19", "from": 2021}, 2019) is None
    thanksgiving = {"month": 11, "weekday": "Thursday", "nth": 4}
    assert tags.holiday(thanksgiving, 2019) == date(2019, 11, 28)
    assert tags.holiday({**thanksgiving, "plus": 1}, 2018) == date(2018, 11, 23)
    assert tags.holiday({"month": 5, "weekday": "Monday", "nth": -1}, 2001) == date(2001, 5, 28)
    assert tags.holiday({"month": 12, "weekday": "Tuesday", "nth": -1}, 2024) == date(2024, 12, 31)


def test_first_and_last():
    """Openers and finales by site and conference; a neutral site is neither, a bowl is no finale."""
    games = schedule(
        ("2019-08-31", "Louisiana", "neutral"),
        ("2019-09-07", USM, "home"),
        ("2019-09-21", "Kentucky", "home", {"conference": True}),
        ("2019-09-28", "Auburn", "away", {"conference": True}),
        ("2019-11-28", OLE_MISS, "home", {"conference": True}),
        ("2019-12-30", "Louisville Cardinals", "neutral", {"event": "Music City Bowl"}),
    )
    assert days({"pick": "first"}, games) == [("2019-08-31", 0)]
    assert days({"pick": "first", "site": "home"}, games) == [("2019-09-07", 0)]
    assert days({"pick": "first", "site": "away"}, games) == [("2019-09-28", 0)]
    assert days({"pick": "first", "conference": True}, games) == [("2019-09-21", 0)]
    assert days({"pick": "last"}, games) == [("2019-11-28", 0)]
    assert days({"pick": "last", "site": "away"}, games) == [("2019-09-28", 0)]
    assert days({"pick": "last"}, games, date(2019, 12, 15)) == []  # the regular season isn't over
    assert days({"pick": "last"}, games[-1:]) == days({"pick": "first"}, games[-1:]) == []
    assert days({"pick": "first"}, [g._replace(complete=False) for g in games]) == []


def test_a_basketball_season_ends_the_year_after():
    """The 2026-27 season's finale waits for March 2027."""
    games = schedule(("2026-11-04", LSU, "home"), ("2027-03-06", LSU, "away"), sport="mens_basketball", year=2026)
    assert days({"pick": "last"}, games) == []
    assert days({"pick": "last"}, games, date(2027, 3, 21)) == [("2027-03-06", 0)]


def test_doubleheaders():
    """The first game is the opener, the second the finale; with no order given, it is a problem."""
    one, two = {"game_of_day": 1}, {"game_of_day": 2}
    games = schedule(("2025-02-14", "Manhattan", "home", two), ("2025-02-14", "Manhattan", "home", one))
    assert days({"pick": "first"}, games) == [("2025-02-14", 1)]
    assert days({"pick": "last"}, games) == [("2025-02-14", 2)]
    problems = []
    days({"pick": "first"}, [g._replace(game_of_day=None) for g in games], problems=problems)
    assert problems == [
        "Mississippi State football, 2025-02-14: two games with no game_of_day, so which came first isn't known."
    ]


@pytest.mark.parametrize(
    ("rows", "count"),
    [
        # Friday to Sunday; Monday's new opponent is a new game, and Tuesday's another.
        ([("2024-02-16", LSU, "home"), ("2024-02-18", LSU, "home"), ("2024-02-19", USM, "home")], 2),
        # Monday finishes the series.
        ([("2021-03-13", LSU, "away"), ("2021-03-14", LSU, "away"), ("2021-03-15", LSU, "away")], 3),
        # Monday finishes a tournament at a neutral site.
        ([("2021-02-20", "Texas", "neutral"), ("2021-02-21", "TCU", "neutral"), ("2021-02-22", LSU, "neutral")], 3),
        # A Tuesday opener comes before the weekend.
        ([("2024-02-13", USM, "home"), ("2024-02-16", LSU, "home"), ("2024-02-17", LSU, "home")], 2),
    ],
)
def test_weekends(rows, count):
    """The first weekend runs through Sunday, and Monday if that finishes it."""
    games = schedule(*rows, sport="baseball", year=int(rows[0][0][:4]))
    assert len(days({"pick": "weekend"}, games)) == count


def test_matchups_and_same_days():
    """A rivalry by its two teams; a day shared by two sports, and at home in both; a doubleheader isn't one."""
    football = schedule(("2019-11-23", "Abilene Christian", "home"), ("2019-11-28", OLE_MISS, "home"))
    basketball = schedule(
        ("2019-11-23", "Tulane", "neutral"), ("2019-11-28", LSU, "home"), sport="mens_basketball"
    ) + schedule(("2019-12-01", LSU, "home"), ("2019-12-01", LSU, "home"), sport="mens_basketball")
    other = schedule(("2019-11-23", LSU, "home"), team=USM, sport="baseball")
    games = football + basketball + other
    assert days({"matchup": [OLE_MISS, STATE]}, games) == [("2019-11-28", 0)]
    assert days({"same_day": "any"}, games) == [("2019-11-23", 0)] * 2 + [("2019-11-28", 0)] * 2
    assert days({"same_day": "home"}, games) == [("2019-11-28", 0)] * 2


def test_coaches():
    """A first game counts when the year before is known, or a coach took over; never the first coach we have."""
    games = [
        *schedule(("2010-09-04", LSU, "home"), year=2010, coach=1),
        *schedule(("2011-09-03", LSU, "home"), ("2011-12-30", LSU, "neutral", {"coach": 3}), year=2011, coach=2),
        *schedule(("2012-09-01", LSU, "home"), year=2012, coach=3),
        *schedule(("2014-09-01", LSU, "home"), year=2014, coach=4),  # 2013 isn't known
        *schedule(("2015-09-01", LSU, "home"), year=2015, coach=5, complete=False),
        *schedule(("2016-09-01", LSU, "home"), year=2016, coach=None),
        *schedule(("2017-09-01", LSU, "home"), year=2017, coach=6),  # nor who coached in 2016
    ]
    assert days({"coach": "first"}, games) == [("2011-09-03", 0), ("2011-12-30", 0)]


def test_coaches_a_person_looked_up():
    """A first season given settles it: tagged in a full season, not in an earlier one's or a part one's, and never guessed."""
    games = [
        *schedule(("1993-09-03", LSU, "home"), ("1993-09-10", LSU, "home"), year=1993, coach="Boyles"),
        *schedule(("1998-09-04", LSU, "home"), year=1998, coach="White", complete=False),
        *schedule(("2007-09-07", LSU, "home"), year=2007, coach="Merchant"),
        *schedule(("2008-09-07", LSU, "home"), year=2008, coach="Anderson"),
    ]
    first = {"Boyles": 1993, "White": 1998, "Merchant": 1990, "Anderson": 2010}
    began = {(STATE, "football", coach): year for coach, year in first.items()}
    problems = []
    assert days({"coach": "first"}, games, problems=problems, began=began) == [("1993-09-03", 0)]
    assert problems == ["Anderson, Mississippi State football: has a 2008 game, and began in 2010."]
    cfg = config({}, began={**began, (USM, "football", "Bower"): 1990})
    assert tags.assign(cfg, games, TODAY) == ({}, ["Bower (Southern Miss football)"])


def test_coaches_began_problems(site, capsys):
    """A coach listed twice, a year that isn't one, and an unknown team are listed."""
    line = {"team": STATE, "sport": "football", "coach": "Sasse", "first": 1935}
    root = site({}, coaches=[line, line, {**line, "coach": "A", "first": "1935"}, {**line, "team": "Nowhere Tech"}])
    assert tags.main(["check", "--root", str(root)]) == 1
    assert capsys.readouterr().out.splitlines()[1:] == [
        "  coaches_began: Sasse, Mississippi State football: listed twice.",
        "  coaches_began: A, Mississippi State football: give a team, a sport, a coach and the first season.",
        "  coaches_began: Sasse, Nowhere Tech football: no such team or sport.",
    ]


# ------------------------------------------------------------- hand tagging

HOMECOMING = {"hc": tag("Homecoming", sports=["football"], once_a_season=True)}
OPENER = {"opener": tag("Season Opener", rule={"pick": "first"}, sports=["football"])}


def test_games_that_cannot_open():
    """A cancelled, scheduled or never-played game takes no automatic tag; a suspended one does."""
    games = schedule(
        ("2019-08-24", LSU, "home", {"status": "cancelled"}),
        ("2019-08-25", LSU, "home", {"status": "scheduled"}),
        ("2019-08-31", LSU, "home", {"played": False}),
        ("2019-09-07", USM, "home", {"status": "suspended"}),
    )
    games += schedule(("2019-02-15", LSU, "home"), sport="baseball")
    assert tags.assign(config(OPENER), games, TODAY) == ({("opener", games[3].appearance): "rule"}, [])


def test_by_hand():
    """A hand tag and a removal win over the rules; one game of a doubleheader can be picked; a program not loaded is said."""
    games = schedule(
        ("2019-09-07", USM, "home"),
        ("2019-11-23", LSU, "home", {"game_of_day": 1}),
        ("2019-11-23", LSU, "home", {"game_of_day": 2}),
    )
    first, last = date(2019, 9, 7), date(2019, 11, 23)
    cfg = config(
        HOMECOMING | OPENER,
        games=[
            ("hc", STATE, "football", last, 2),
            ("opener", STATE, "football", last, 1),
            ("hc", "Raleigh", "football", last, None),
        ],
        remove=[("opener", STATE, "football", first, None)],
    )
    assert tags.assign(cfg, games, TODAY) == (
        {("hc", games[2].appearance): "manual", ("opener", games[1].appearance): "manual"},
        ["Raleigh football"],
    )


def test_a_date_after_the_last_game_loaded():
    """A date in a season not imported yet is passed over and said, not a problem; one between games still is a problem."""
    games = schedule(("2024-10-25", USM, "home"))
    line = ("hc", STATE, "football")
    later = config(HOMECOMING, games=[(*line, date(2024, 10, 25), None), (*line, date(2025, 10, 10), None)])
    assert tags.assign(later, games, TODAY) == (
        {("hc", games[0].appearance): "manual"},
        ["Homecoming, Mississippi State football, 2025-10-10 (after the last game loaded)"],
    )


def test_hand_tags_that_dont_fit():
    """A date with no game, a second homecoming, and a removal of a tag that isn't there, stop the load."""
    games = schedule(("2019-09-07", USM, "home"), ("2019-11-23", LSU, "home"))
    line = ("hc", STATE, "football")
    with pytest.raises(tags.Problems) as e:
        tags.assign(
            config(
                HOMECOMING | OPENER,
                games=[
                    (*line, date(2019, 9, 7), None),
                    (*line, date(2019, 11, 23), None),
                    (*line, date(2019, 10, 5), None),
                ],
                remove=[("opener", STATE, "football", date(2019, 11, 23), None)],
            ),
            games,
            TODAY,
        )
    assert e.value.lines == [
        "Homecoming, Mississippi State football, 2019-10-05: no such game.",
        "Homecoming, Mississippi State football: 2 games in 2019.",
        "Season Opener, Mississippi State football, 2019-11-23: doesn't have the tag to remove.",
    ]


# ---------------------------------------------------------------- Postgres

TAGGED = """
SELECT g.played_on::text, g.sport, t.slug, x.source::text FROM appearance_tags x JOIN tags t ON t.id = x.tag_id
JOIN appearances a ON a.id = x.appearance_id JOIN games g ON g.id = a.game_id ORDER BY 1, 2, 3
"""
SHARED = """
SELECT g.sport, h.sport, s.both_home FROM same_day_appearances s JOIN appearances a ON a.id = s.appearance_id
JOIN games g ON g.id = a.game_id JOIN appearances b ON b.id = s.other_appearance_id JOIN games h ON h.id = b.game_id
ORDER BY 1, 2
"""


def fill(database: str) -> None:
    """Two football seasons of Mississippi State's, each with one coach and one game, and a basketball game the second's day."""
    with helpers.psycopg_connect(database) as conn:

        def add(table: str, returning: str = "id", **row):
            """Insert a row, and return its id."""
            columns, values = ", ".join(row), ", ".join(["%s"] * len(row))
            sql = f"INSERT INTO {table} ({columns}) VALUES ({values}) RETURNING {returning}"
            return conn.execute(sql, tuple(row.values())).fetchone()[0]

        teams = {t: add("teams", name=t, slug=slug(t), level="college") for t in (STATE, LSU)}
        coaches = [add("coaches", slug=s, name=s) for s in ("croom", "mullen")]
        for sport, played in {
            "football": [("2018-09-01", 0), ("2019-11-28", 1)],
            "mens_basketball": [("2019-11-28", 0)],
        }.items():
            add("sports", "slug", slug=sport, directory=sport, label=sport)
            program = add("programs", team_id=teams[STATE], sport=sport)
            for day, coach in played:
                year = int(day[:4])
                season = add("seasons", program_id=program, year_start=year, label=str(year), schedule_complete=True)
                add("season_coaches", "season_id", season_id=season, coach_id=coaches[coach])
                game = add("games", sport=sport, played_on=day, source="test")
                add("appearances", game_id=game, team_id=teams[STATE], side="home", season_id=season)
                add("appearances", game_id=game, team_id=teams[LSU], side="away")


def test_load(site, database, capsys):
    """A dry run writes nothing; a load writes the config's tags alone; the opponent gets none; a rerun drops a tag taken out."""
    fill(database)
    given = {
        **OPENER,
        "debut": tag("Coach's First Game", rule={"coach": "first"}),
        "turkey": tag("Thanksgiving Day", rule={"holiday": {"month": 11, "weekday": "Thursday", "nth": 4}}),
        "both": tag("Multi-Sport Day", rule={"same_day": "home"}),
        "hc": tag("Homecoming", group="Events", high_school="Homecoming Night"),
    }
    by_hand = [
        {"tag": "hc", "team": t, "sport": "football", "dates": [date(2018, 9, 1)]} for t in (STATE, "Taylorsville")
    ]
    argv = ["load", "--root", str(site(given, games=by_hand))]
    assert tags.main(argv, today=TODAY) == 0
    out = capsys.readouterr().out
    assert "5 tags, 4 of them automatic; 2 date(s) tagged by hand, 0 removed." in out
    assert "Passed over, as the games aren't loaded: Taylorsville football." in out and "Dry run" in out
    assert helpers.rows(database, TAGGED) == []

    assert tags.main([*argv, "--apply"]) == 0
    assert "Written." in capsys.readouterr().out
    assert helpers.rows(database, TAGGED) == [
        ("2018-09-01", "football", "hc", "manual"),
        ("2018-09-01", "football", "opener", "rule"),
        ("2019-11-28", "football", "both", "rule"),
        ("2019-11-28", "football", "debut", "rule"),
        ("2019-11-28", "football", "opener", "rule"),
        ("2019-11-28", "football", "turkey", "rule"),
        ("2019-11-28", "mens_basketball", "both", "rule"),
        ("2019-11-28", "mens_basketball", "turkey", "rule"),
    ]
    assert helpers.rows(database, "SELECT slug, high_school_label, position FROM tags ORDER BY position")[:2] == [
        ("hc", "Homecoming Night", 1),
        ("opener", None, 2),
    ]
    assert helpers.rows(database, SHARED) == [
        ("football", "mens_basketball", True),
        ("mens_basketball", "football", True),
    ]

    with helpers.psycopg_connect(database) as conn:  # where the football game was isn't known
        conn.execute("UPDATE games SET neutral_site = NULL WHERE sport = 'football' AND played_on = '2019-11-28'")
    assert tags.main([*argv, "--apply"]) == 0
    assert [row[2] for row in helpers.rows(database, TAGGED)] == ["hc", "opener", "debut", "opener", "turkey", "turkey"]
    assert [row[2] for row in helpers.rows(database, SHARED)] == [False, False]

    site({"hc": given["hc"]}, games=by_hand[:1])
    assert tags.main([*argv, "--apply"]) == 0
    assert helpers.rows(database, TAGGED) == [("2018-09-01", "football", "hc", "manual")]
    assert helpers.rows(database, "SELECT slug FROM tags") == [("hc",)]

    site({"hc": given["hc"]}, games=[{**by_hand[0], "dates": [date(2018, 9, 2)]}])
    capsys.readouterr()
    assert tags.main([*argv, "--apply"]) == 1
    assert "Homecoming, Mississippi State football, 2018-09-02: no such game." in capsys.readouterr().out
    assert len(helpers.rows(database, TAGGED)) == 1


def test_check(site, capsys):
    """check reads the config and stops there."""
    assert tags.main(["check", "--root", str(site(OPENER))]) == 0
    assert capsys.readouterr().out == "1 tags, 1 of them automatic; 0 date(s) tagged by hand, 0 removed.\n"
