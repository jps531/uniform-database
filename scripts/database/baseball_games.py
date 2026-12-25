#!/usr/bin/env python3
"""
Import college baseball, softball, soccer, volleyball and junior college football games: the record book's and Wikipedia's schedules, checked against the legacy database.

    uv run scripts/database/baseball_games.py fetch --dump DIR            # the record book and Wikipedia into cache/
    uv run scripts/database/baseball_games.py check --dump DIR            # match, settle, report; writes nothing
    uv run scripts/database/baseball_games.py load --dump DIR             # dry run against the database
    uv run scripts/database/baseball_games.py load --dump DIR --apply     # write

`--config` names another import config: configs/imports/baseball.yaml is
the default. configs/imports/softball.yaml is Mississippi State
softball's; no program in it is in the legacy database, so it needs no
--dump. A config's `sport` sets the regulation innings (nine,
softball's seven, or none for soccer). configs/imports/soccer.yaml is
Mississippi State soccer's, whose matches have overtimes and shootouts
instead; a season is the fall's, with the spring matches of 2020-21.
configs/imports/volleyball.yaml is Mississippi State volleyball's: a
match's score is the sets each team won. configs/imports/juco_football.yaml
is junior college football's (Jones), from each college's own schedule
pages.

WHAT. Every season the legacy database has is imported, keyed and
labelled by its year. From a program's `full_from` on, a season comes
with its full schedule (so `schedule_complete` is true and the record is
derived); before it, the legacy database recorded only some games (the
postseason, for Mississippi State before 2011), so the season keeps just
those games and stores the record book's record, overall and in
conference. Each season gets its head coach.

SCHEDULE PAGES. A program's `schedule` is its athletics site's page for a
season (`url`, with `{year}`, and its sources.yaml `source`), read by
sidearm.py for every season its `guides` don't give. Such a page doesn't say
which games were conference games, so `conference_game` is null, unless the
config has `conference_games: members`: then each game outside an event is one
if both teams were in one conference that season, by configs/conferences.yaml.

A program the legacy database doesn't have (Southern Miss) has no
`schema` and lists its `seasons`; before its `full_from` a season keeps
its postseason games.

SOURCES. Seasons up to a program's `through` come from its record book
(`guides`: the PDF, the pages of its all-time results, its sources.yaml
key; media_guide.parse_record_book, or the `layout` it names: `yearly`,
`annual` for the softball record book, `results` for the results in a
season's game notes, and `soccer`, `soccer_results` and
`soccer_schedule` for soccer's three, and `volleyball` for a volleyball
season's statistics), later ones from the program's
Wikipedia season pages (`wikipedia`, a title with `{year}`;
wikipedia.bsb_schedule or bsb_log; needed only where a season is after
`through`), a game not played there (moved, postponed or
cancelled) being left out with a note. All are cached under cache/,
gitignored.

MATCHING. Each legacy game is matched to a source game of the same
season and opponent: the same date and doubleheader game, else by
cfb_games.py's rule (the same date, else the nearest within a week, else
the same score). A source that names the wrong opponent for a day takes
the legacy game's with an `opponent` decision (`keep: legacy`). A
difference in date, score, side or conference flag, or a legacy
game the source doesn't have, needs a decision in the config (`keep:
legacy` or `keep: source`, with `game: 1` or `2` for one game of a
doubleheader); an unsettled difference, an unused decision or a name
missing from configs/teams.yaml stops the import and is listed. A legacy
game the source lacks that a `missing` decision keeps (`keep: legacy`) is
loaded as the legacy database has it: a suspended or cancelled game,
say, which the record book leaves out.

NAMES. The record book prints a home opponent in capitals (`LONG BEACH
STATE`), so a name is looked up as written, then without regard to case,
then without a trailing period (`Southern Miss.`). The config's `names`
reads a source's name for a team that configs/teams.yaml can't take as an
alias as the teams.yaml name it gives: a misspelling (`LIPCOMB`).

FROM THE SOURCE: the date, the side (`vs.` is a neutral site, with the
opponent as the designated home team), both scores, the innings when they
weren't nine, the doubleheader game, whether it was a conference game,
and from Wikipedia the venue. FROM THE LEGACY DATABASE: the event,
sub-event and round, from its `type` as the config's `types` names them
(`Starkville Regional Opening Game` is the NCAA Tournament's Starkville
Regional, Opening Game); a type it doesn't name stops the import. Its
result gives the status: `CNLD` cancelled, `SUSP` suspended. A postseason
game the legacy database doesn't have needs a `games` entry giving its
`event`, `sub_event` and `round`; an entry can also correct the
`score` or the `innings` (null for nine), give the `scheduled_innings` of a game
scheduled for fewer than nine (its `innings` then given too, whatever
they are), correct the `side` or whether it was a `conference_game`, and give a `venue` or a `note`,
with `game: 1` or `2` for one game of a doubleheader. A game no source
schedules but one team's records have is an `added` entry: its `side`,
`score`, `status` and `source`. A game the record book misdates, or dates by
the day it began when it was suspended and finished on another, is a
`redated` entry: its `date` there and the date it is `to` have. A program
no page or book here gives says `listed: true`, and every game of its is an
`added` entry. Two tracked teams' own accounts of a game
must agree, and a neutral site one source doesn't mark is given by its
`side`. A game at an event never counts in the
conference record.

DOUBLEHEADERS. Two games a team played on one day are games 1 and 2
(`game_of_day`; a third, finished from the day before, is 3), numbered as the legacy database has them, else as the
source does, else in the source's order.

VENUES. Besides a source's own and a `games` entry's, `event_venues` gives
the one site of an event's part over its `seasons`: the College World
Series. `home_venues` gives the stadium of each host's home games, where it
had one in every season imported.

COACHES. A season's head coach is the legacy database's, or the record
book's for a program without one, or the config's
`coaches` where it has one (a list, with `from` dates, for a season with a
change).

LOAD. hs_games.load writes it all, in one transaction, dry-run until
--apply; a rerun updates the same games and keeps what was worn in them.
The database is DATABASE_URL, or --database-url. The dump folder
(`--dump`) is the legacy database's mysqldump files, which stay on the
Mac. Wikipedia pages are fetched as cfb_wikipedia.py fetches them
(wikipedia.py), at least 15 seconds apart.
"""

import argparse
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))

import cbb_games  # noqa: E402
import cfb_games  # noqa: E402
import common  # noqa: E402
import conferences  # noqa: E402
import game_checks  # noqa: E402
import hs_games  # noqa: E402
import legacy_dump  # noqa: E402
import media_guide  # noqa: E402
import sidearm  # noqa: E402
import wikipedia  # noqa: E402
from hs_games import apply_extras, name_index, resolve  # noqa: E402
from pg import SPRING, Problems, connect, database_url  # noqa: E402

CONFIG = Path("configs/imports/baseball.yaml")
GUIDE_CACHE = cbb_games.GUIDE_CACHE
SIDES = {"home": "home", "road": "away", "neutral": "neutral"}
STATUS = {"CNLD": "cancelled", "SUSP": "suspended"}
FIELDS = ("score", "date", "side", "missing", "opponent", "conference")
REGULATION = 9
LAYOUTS = {  # a guide's `layout`: how its pages are read as text, and the text as seasons
    None: ("record_book_text", "parse_record_book"),
    "yearly": ("yearly_text", "parse_yearly"),
    "annual": ("annual_text", "parse_annual"),
    "results": ("results_text", "parse_results"),
    "soccer": ("annual_text", "parse_soccer"),
    "soccer_results": ("results_text", "parse_soccer_results"),
    "soccer_schedule": ("results_text", "parse_soccer_schedule"),
    "volleyball": ("results_text", "parse_volleyball"),
}


# ------------------------------------------------------------------ config


def load_config(root: Path, config: Path = CONFIG) -> dict:
    """The import config (`config`, from the root), with its optional sections defaulted and decisions checked."""
    cfg = common.load_yaml(root / config)
    for d in cfg.get("decisions") or []:
        if d.get("field") not in FIELDS or d.get("keep") not in ("legacy", "source"):
            raise Problems([f"Decision {d}: `field` must be one of {', '.join(FIELDS)}, `keep` legacy or source."])
    for key in ("decisions", "games", "added", "redated", "event_venues"):
        cfg[key] = cfg.get(key) or []
    for key in ("types", "venues", "coaches", "names", "home_venues"):
        cfg[key] = cfg.get(key) or {}
    for kind, entry in cfg["types"].items():
        if entry is not None and set(entry) - {"event", "sub_event", "round", "conference_game"}:
            raise Problems([f"Type {kind!r}: keys must be among conference_game, event, sub_event and round."])
    if cfg.setdefault("conference_games", None) not in (None, "members"):
        raise Problems(["`conference_games` is `members`, or left out."])
    for program in cfg["programs"]:
        needs_page = "schema" in program or any(y > program["through"] for y in program.get("seasons", []))
        if "{year}" not in program.get("wikipedia", "") and (needs_page or "wikipedia" in program):
            raise Problems([f"Program {program['team']}: `wikipedia` needs a title with {{year}}."])
        program["guides"] = program.get("guides") or []
        if "schedule" in program and not {"url", "source"} <= set(program["schedule"]):
            raise Problems([f"Program {program['team']}: its `schedule` needs a `url` and a `source`."])
        for spec in program["guides"]:
            if spec.get("layout") not in LAYOUTS:
                raise Problems(
                    [f"Program {program['team']}: a guide's `layout` {spec['layout']!r} is not one read here."]
                )
        if ("schema" in program) == ("seasons" in program):
            raise Problems([f"Program {program['team']}: give the legacy `schema`, or `seasons` where it has none."])
    return cfg


class Decisions:
    """The config's decisions, looked up by game (and doubleheader game) and field, remembering which were used."""

    def __init__(self, entries: list, index: dict):
        """Index the decisions by (date, the two teams' teams.yaml names, doubleheader game or None, field)."""
        self.entries = {}
        for d in entries:
            teams = (resolve(index, d["team"]) or d["team"], resolve(index, d["opponent"]) or d["opponent"])
            self.entries[(d["date"], frozenset(teams), d.get("game"), d["field"])] = d
        self.used = set()

    def keep(self, team: str, when: date, opponent: str, field: str, game: int | None = None) -> str | None:
        """`legacy` or `source` for this difference, or None when no decision covers it.

        A decision naming no `game` covers either game of a doubleheader.
        """
        for key in ((when, frozenset((team, opponent)), game, field), (when, frozenset((team, opponent)), None, field)):
            if key in self.entries:
                self.used.add(key)
                return self.entries[key]["keep"]
        return None

    def unused(self) -> list:
        """The decisions that matched no difference, described for the problem list."""
        return [
            f"Decision for {d['team']} {d['date']} vs. {d['opponent']} ({d['field']}) matched no difference."
            for k, d in self.entries.items()
            if k not in self.used
        ]


# ------------------------------------------------------------------ names


class Names:
    """Opponent names resolved to teams.yaml names: the config's `names` first, then as written, by case, without a final period."""

    def __init__(self, index: dict, names: dict):
        """Index the teams.yaml names and aliases case-folded, keeping only those that name one team."""
        self.index, self.names = index, {k.casefold(): v for k, v in names.items()}
        folded = {}
        for name, team in index.items():
            folded.setdefault(name.casefold(), set()).add(team)
        self.folded = {k: next(iter(v)) for k, v in folded.items() if len(v) == 1}

    def __call__(self, name: str) -> str | None:
        """The teams.yaml name for `name`, or None."""
        name = self.names.get(name.casefold(), name)
        for candidate in (name, name.rstrip(".")):
            found = resolve(self.index, candidate) or self.folded.get(candidate.casefold())
            if found:
                return found
        return None


# ------------------------------------------------------------------ sources


def record_book(root: Path, program: dict, problems: list, notes: list) -> dict:
    """{year: season} from the program's cached record books, the first listed that has a season giving it.

    Each season names its book's `source`. A book not cached is a
    problem, and gives nothing; so is a season whose games don't add up,
    once the import uses it.
    """
    seasons = {}
    for spec in program["guides"]:
        pdf = media_guide.pdf_path(root / GUIDE_CACHE, spec["url"])
        if not pdf.is_file():
            problems.append(f"No record book {pdf.name} for {program['team']}: run `baseball_games.py fetch` first.")
            continue
        read, parse = (getattr(media_guide, name) for name in LAYOUTS[spec.get("layout")])
        found, bad = parse(read(pdf, *spec["pages"]))
        for year, season in found.items():
            if year not in seasons:
                seasons[year] = {**season, "source": spec["source"], "problems": [b for b in bad if f" {year}:" in b]}
    for year, url in schedule_pages(program).items():
        page = sidearm.page_path(root / sidearm.CACHE, url)
        if year in seasons:
            continue
        if not page.is_file():
            problems.append(f"No schedule page {url} for {program['team']}: run `baseball_games.py fetch` first.")
            continue
        season, bad = sidearm.parse(page.read_text(encoding="utf-8"), year)
        seasons[year] = {**season, "source": program["schedule"]["source"], "problems": bad}
    if program.get("listed"):
        nothing = {"record": None, "conference_record": None, "coach": None, "games": [], "notes": [], "problems": []}
        seasons |= {year: {"label": str(year), "source": None, **nothing} for year in program["seasons"]}
    return seasons


def schedule_pages(program: dict) -> dict:
    """{year: the address of its schedule page} for each season of a program that has a `schedule`."""
    if "schedule" not in program:
        return {}
    return {year: program["schedule"]["url"].format(year=year) for year in program["seasons"]}


def numbered(games: list) -> list:
    """Number the games a team played twice in a day 1 and 2, in order, where the source didn't."""
    by_day = {}
    for g in games:
        by_day.setdefault(g["date"], []).append(g)
    for same in by_day.values():
        if len(same) == 2:
            for n, g in enumerate(same, 1):
                g["game_of_day"] = g["game_of_day"] or n
        elif len(same) == 1:
            same[0]["game_of_day"] = None
    return games


def redate(games: list, entries: list, team: str, names: Names) -> None:
    """Give each source game a `redated` entry names (`date`, `opponent` and, of a doubleheader, `game`) its date `to`.

    An entry is marked used, so one that names no game can be reported.
    """
    for e in entries:
        if names(e["team"]) != team:
            continue
        same = [g for g in games if (g["date"], g["opponent"]) == (e["date"], names(e["opponent"]))]
        if len(same) > 1:
            same = same[e["game"] - 1 : e["game"]] if e.get("game") else []
        for g in same:
            g["redated"], e["used"] = e["to"], True
    for g in games:
        g["date"] = g.pop("redated", g["date"])
    games.sort(key=lambda g: g["date"])


def book_games(
    season: dict, team: str, names: Names, problems: list, regulation: int = REGULATION, redated: tuple = ()
) -> list:
    """One record book season's games, the opponent resolved; each names the book's sources.yaml key as its source.

    A game whose opponent isn't in configs/teams.yaml, or with no date, is
    a problem and is left out. `redated` is the config's.
    """
    out = []
    for g in season["games"]:
        opponent = names(g["opponent"])
        if opponent is None:
            problems.append(
                f"Record book {team} {season['label']}: opponent {g['opponent']!r} is not in configs/teams.yaml."
            )
            continue
        if g["date"] is None:
            problems.append(f"Record book {team} {season['label']}: a game against {opponent} has no date.")
            continue
        out.append(
            {
                **g,
                "opponent": opponent,
                "innings": None if g["innings"] == regulation else g["innings"],
                "venue": None,
                "city": None,
                "state": None,
                "notes": g["heading"],
                "source": season["source"],
            }
        )
    redate(out, redated, team, names)
    return numbered(out)


def wiki_games(
    text: str, year: int, team: str, names: Names, problems: list, notes: list, regulation: int = REGULATION
) -> list:
    """One Wikipedia season page's games, the opponent resolved: a game not played is left out with a note."""
    out = []
    for w in wikipedia.bsb_schedule(text, year) or wikipedia.bsb_log(text, year):
        if w["points_for"] is None:
            notes.append(
                f"{team} {w['date']} vs. {w['opponent']}: not played on Wikipedia ({w['status']}); not loaded."
            )
            continue
        opponent = names(w["opponent"])
        if opponent is None:
            problems.append(f"Wikipedia {team} {w['date']}: opponent {w['opponent']!r} is not in configs/teams.yaml.")
            continue
        city, _, state = (w["city"] or "").rpartition(", ")
        out.append(
            {
                "date": w["date"],
                "side": "home" if w["side"] == "home" else "away",
                "neutral": w["side"] == "neutral",
                "opponent": opponent,
                "game_of_day": w["game_of_day"],
                "points_for": w["points_for"],
                "points_against": w["points_against"],
                "innings": None if w["innings"] == regulation else w["innings"],
                "conference_game": w["conference_game"],
                "postseason": w["postseason"],
                "notes": w["section"],
                "venue": w["stadium"],
                "city": city or None,
                "state": state or None,
                "source": "wikipedia",
            }
        )
    return numbered(out)


# ------------------------------------------------------------------ legacy


def legacy_rows(dump: Path | None, program: dict) -> dict:
    """The program's legacy `season` and `game` rows; for one the legacy database lacks, its `seasons` and no games."""
    if "schema" in program:
        return legacy_dump.read_schema(dump, program["schema"])
    return {"season": [{"yr": year, "head_coach": None} for year in program["seasons"]], "game": []}


def legacy_games(rows: list, year: int, names: Names, types: dict, problems: list, schema: str) -> list:
    """One season's legacy games: the opponent resolved, the location read as a side, the type as an event and round."""
    out = []
    for r in rows:
        if r["yr"] != year:
            continue
        opponent = names(r["opponentName"])
        if opponent is None:
            problems.append(
                f"{schema} game {r['gameID']}: opponent {r['opponentName']!r} is not in configs/teams.yaml."
            )
            continue
        if r["type"] not in types:
            problems.append(f"{schema} game {r['gameID']}: type {r['type']!r} is not one of `types`.")
            continue
        kind = types[r["type"]] or {}
        out.append(
            {
                "id": r["gameID"],
                "schema": schema,
                "name": r["opponentName"],
                "date": date.fromisoformat(r["gameday"]),
                "game_of_day": r["dh"] or None,
                "opponent": opponent,
                "score": (r["points_for"], r["points_against"]),
                "side": SIDES.get(r["location"] or ""),
                "status": STATUS.get(r["result"], "final"),
                "event": kind.get("event"),
                "sub_event": kind.get("sub_event"),
                "round": kind.get("round"),
                "conference_game": kind.get("conference_game"),
            }
        )
    return out


def pair(old: list, web: list) -> tuple:
    """Match legacy games to source games of the same date and opponent, by score (with the doubleheader game, where two games had one score) and then game, then as hs_games.pair does.

    A game suspended or cancelled is matched last, so the row of the day a
    suspended game was finished takes the source's game. Returns
    ([(legacy game, source game), …], [unmatched legacy games]).
    """
    pairs, free = [], list(web)

    def same_score(g: dict, w: dict) -> bool:
        """Whether the two give the same score."""
        return g["score"] == (w["points_for"], w["points_against"])

    def take(games: list, same) -> list:
        """Pair each of `games` with the first free source game of its day `same` accepts; returns the rest."""
        rest = []
        for g in games:
            day = [w for w in free if (w["date"], w["opponent"]) == (g["date"], g["opponent"]) and same(g, w)]
            if day:
                pairs.append((g, day[0]))
                free[:] = [w for w in free if w is not day[0]]
            else:
                rest.append(g)
        return rest

    unmatched = []
    for final in (True, False):
        rest = [g for g in old if (g["status"] == "final") == final]
        rest = take(rest, lambda g, w: same_score(g, w) and g["game_of_day"] == w["game_of_day"])
        rest = take(rest, same_score)
        rest = take(rest, lambda g, w: g["game_of_day"] == w["game_of_day"])
        more, missing = hs_games.pair(rest, free)
        pairs += more
        free = [w for w in free if not any(w is m for _, m in more)]
        unmatched += missing
    return pairs, unmatched


# ------------------------------------------------------------------ building


def team_view(team: str, w: dict, g: dict | None, decisions: Decisions, problems: list) -> dict:
    """One game as `team` played it: the source's, with the legacy event and round, and each difference settled."""
    view = {
        "team": team,
        "opponent": w["opponent"],
        "date": w["date"],
        "game_of_day": w["game_of_day"],
        "side": w["side"],
        "neutral": w["neutral"],
        "score": (w["points_for"], w["points_against"]),
        "forfeit": False,
        "overtimes": w.get("overtimes"),
        "shootout": w.get("shootout"),
        "innings": w["innings"],
        "status": "final",
        "conference_game": w["conference_game"],
        "postseason": w["postseason"],
        "heading": w["notes"],
        "event": None,
        "sub_event": None,
        "round": None,
        "site": None,
        "venue": w["venue"],
        "city": w.get("city"),
        "state": w.get("state"),
        "legacy": [],
        "legacy_game": None,
        "source": w["source"],
    }
    if g is None:
        return view
    view["legacy"] = [(g["schema"], g["id"], g["name"])]
    view["event"], view["sub_event"], view["round"] = g["event"], g["sub_event"], g["round"]
    view["status"], view["legacy_game"] = g["status"], g["game_of_day"]
    found = cfb_games.differences(g, w)
    if g["conference_game"] is not None and g["event"] is None and g["conference_game"] != w["conference_game"]:
        found["conference"] = (g["conference_game"], w["conference_game"])
    for field, (old, new) in found.items():
        keep = decisions.keep(team, g["date"], g["opponent"], field, g["game_of_day"])
        if keep is None:
            where = "Wikipedia" if w["source"] == "wikipedia" else "the record book"
            which = f" (game {g['game_of_day']})" if g["game_of_day"] else ""
            problems.append(
                f"{team} {g['date']}{which} vs. {g['opponent']}: {field} is {old} in the legacy database, "
                f"{new} in {where}."
            )
        elif keep == "legacy" and field == "date":
            view["date"] = old
        elif keep == "legacy" and field == "score":
            view["score"] = old
        elif keep == "legacy" and field == "conference":
            view["conference_game"] = old
        elif keep == "legacy" and old == "neutral":
            view["neutral"] = True
        elif keep == "legacy" and field == "side":
            view["side"], view["neutral"] = old, False
    return view


def legacy_view(team: str, g: dict) -> dict:
    """A legacy game no source has, kept by decision, as `team` played it: as the legacy database has it."""
    return {
        "team": team,
        "opponent": g["opponent"],
        "date": g["date"],
        "game_of_day": g["game_of_day"],
        "side": "away" if g["side"] in (None, "neutral") else g["side"],
        "neutral": g["side"] in (None, "neutral"),
        "score": (None, None) if g["status"] == "cancelled" else g["score"],
        "forfeit": False,
        "overtimes": None,
        "innings": None,
        "status": g["status"],
        "conference_game": g["conference_game"] if g["event"] is None else False,
        "postseason": g["event"] is not None,
        "heading": None,
        "event": g["event"],
        "sub_event": g["sub_event"],
        "round": g["round"],
        "site": None,
        "venue": None,
        "city": None,
        "state": None,
        "legacy": [(g["schema"], g["id"], g["name"])],
        "legacy_game": g["game_of_day"],
        "source": "legacy",
    }


def added_views(entries: list, team: str, year: int, names: Names, problems: list, conference=False) -> list:
    """The config's `added` games of `team` in `year`: played or begun, but in none of its schedules.

    `conference` is each one's `conference_game`: None where the memberships are to say.
    """
    out = []
    for e in entries:
        if names(e["team"]) != team or e["date"].year != year:
            continue
        opponent = names(e["opponent"])
        if opponent is None:
            problems.append(f"Added game {team} {e['date']}: opponent {e['opponent']!r} is not in configs/teams.yaml.")
            continue
        g = {
            "opponent": opponent, "date": e["date"], "game_of_day": e.get("game"), "side": e["side"],
            "score": tuple(e["score"]), "status": e["status"], "conference_game": conference,
            "event": None, "sub_event": None, "round": None, "schema": None, "id": None, "name": None,
        }  # fmt: skip
        out.append({**legacy_view(team, g), "legacy": [], "source": e["source"]})
    return out


def mark_neutral(views: list, entries: list, team: str, names: Names) -> None:
    """Mark the views a `games` entry calls neutral, before the two teams' accounts of a game are compared."""
    neutral = {
        (e["date"], names(e["opponent"]), e.get("game"))
        for e in entries
        if e.get("side") == "neutral" and names(e["team"]) == team
    }
    for v in views:
        if (v["date"], v["opponent"], v["game_of_day"]) in neutral:
            v["neutral"] = True


def number_days(views: list) -> None:
    """Set each view's `game_of_day` once dates are settled: 1 and 2 on a day with two games, None on any other.

    The legacy database's numbers win where both games have them, then the
    source's, then the order given. A day with three, which game_checks
    stops on until a person confirms it, is numbered in the order given.
    """
    by_day = {}
    for v in views:
        by_day.setdefault(v["date"], []).append(v)
    for same in by_day.values():
        legacy, source = [v.pop("legacy_game") for v in same], [v["game_of_day"] for v in same]
        count = list(range(1, len(same) + 1))
        numbers = next((n for n in (legacy, source) if sorted(n, key=str) == count), count)
        for v, n in zip(same, numbers if len(same) > 1 else [None], strict=True):
            v["game_of_day"] = n


def season_views(root, cfg, program, year, legacy, book, names, decisions, out) -> list:
    """Every view of one season's games, from its source and the legacy database; collects problems and notes in `out`."""
    team, schema = program["team"], program.get("schema")
    problems, notes = out["problems"], out["notes"]
    full = year >= program["full_from"]
    regulation, _ = game_checks.INNINGS.get(cfg["sport"], (None, None))
    if year <= program["through"]:
        if year not in book:
            problems.append(f"Record book {team}: no season {year}.")
            return []
        problems += book[year]["problems"]
        notes += book[year]["notes"]
        season, listed = book[year], problems
        if not full and schema is None:
            season = {**season, "games": [g for g in season["games"] if g["postseason"]]}
        elif not full:  # only the legacy games are kept, so a game the book can't place matters only if one matches it
            listed = []
        web = book_games(season, team, names, listed, regulation, cfg["redated"])
        where = "the record book"
    else:
        title = program["wikipedia"].format(year=year)
        text = wikipedia.read(root / wikipedia.CACHE, title)
        if text is None:
            problems.append(f"No Wikipedia page for {team} {year}: run `baseball_games.py fetch` first.")
            return []
        web, where = wiki_games(text, year, team, names, problems, notes, regulation), "Wikipedia"
    old = legacy_games(legacy["game"], year, names, cfg["types"], problems, schema)
    cbb_games.correct_opponents(team, old, web, decisions)
    pairs, unmatched = pair(old, web)
    matched = {id(w): g for g, w in pairs}
    kept = [w for w in web if full or id(w) in matched or (schema is None and w["postseason"])]
    views = [team_view(team, w, matched.get(id(w)), decisions, problems) for w in kept]
    views += added_views(cfg["added"], team, year, names, problems, None if cfg["conference_games"] else False)
    for g in unmatched:
        keep = decisions.keep(team, g["date"], g["opponent"], "missing", g["game_of_day"])
        if keep == "legacy":
            views.append(legacy_view(team, g))
        elif keep == "source":
            out["dropped"].append((g["schema"], g["id"], g["name"]))
        else:
            problems.append(f"{team} {g['date']} vs. {g['opponent']}: in the legacy database, not in {where}.")
    number_days(views)
    mark_neutral(views, cfg["games"], team, names)
    return views


def conference_games(root: Path, sport: str, games) -> None:
    """Mark each game that has no `conference_game`: whether it was outside any event, between two members of one conference."""
    programs = conferences.load_config(root)["programs"]
    for g in games:
        if g["conference_game"] is not None:
            continue
        school_year = g["date"].year - (sport in SPRING)
        given = [
            conferences.covering([(a, b, c) for a, b, c, *_ in programs.get((t, sport), [])], school_year)
            for t in (g["home"], g["away"])
        ]
        shared = given[0] == given[1] and given[0] not in (None, conferences.INDEPENDENT, conferences.UNKNOWN)
        g["conference_game"] = g["event"] is None and shared


def build(root: Path, dump: Path | None, config: Path = CONFIG) -> dict:
    """Everything the load writes, as hs_games.build returns it; raises Problems if anything is unsettled."""
    cfg = load_config(root, config)
    index = name_index(common.load_teams(root), college=True)
    names = Names(index, cfg["names"])
    decisions = Decisions(cfg["decisions"], index)
    out = {"problems": [], "notes": [], "dropped": []}
    problems, notes, seasons, views = out["problems"], out["notes"], [], {}
    coaches = {(t, y): c for t, years in cfg["coaches"].items() for y, c in (years or {}).items()}
    for program in cfg["programs"]:
        team = program["team"]
        legacy = legacy_rows(dump, program)
        book = record_book(root, program, problems, notes)
        for s in sorted(legacy["season"], key=lambda s: s["yr"]):
            year = s["yr"]
            for v in season_views(root, cfg, program, year, legacy, book, names, decisions, out):
                v["season"] = (team, year)
                key = (v["date"], frozenset((team, v["opponent"])), v["game_of_day"])
                views.setdefault(key, []).append(v)
            coach = coaches.pop((team, year), None) or s["head_coach"]
            if "schema" not in program:
                coach = coach or book.get(year, {}).get("coach")
                s = None
                if coach is None:
                    problems.append(f"{team} {year}: no head coach; give one in `coaches`.")
            season = {"team": team, "year": year, "label": str(year), "coach": coach, "legacy": s}
            if year < program["full_from"]:
                season["record"] = recorded(book.get(year), team, year, problems)
            seasons.append(season)
    for first, *rest in views.values():
        for other in rest:  # at a neutral site each source has its own team as the visitor
            if first["neutral"] and other["neutral"]:
                other["side"] = "home" if first["side"] == "away" else "away"
    games = hs_games.merge(views, problems)
    venues = {}
    for g in games.values():
        if g["venue"]:
            venues.setdefault(g["venue"], {"city": g["city"], "state": g["state"]})
    for n in (None, 1, 2, 3):
        same = {(day, teams): g for (day, teams, k), g in games.items() if k == n}
        entries = [e for e in cfg["games"] if e.get("game") == n]
        apply_extras(same, entries, {**venues, **cfg["venues"]}, index, problems)
        cbb_games.events(same, entries, index, problems)
        for e in entries:
            game = same.get((e["date"], frozenset((resolve(index, e["team"]), resolve(index, e["opponent"])))))
            if game is not None:
                game.update({k: e[k] for k in ("innings", "scheduled_innings", "note", "conference_game") if k in e})
    for rule in cfg["event_venues"]:
        first, last = rule["seasons"]
        for g in games.values():
            if g["sub_event"] == rule["sub_event"] and first <= g["date"].year <= (last or g["date"].year):
                g["venue"] = g["venue"] or rule["venue"]
    hosts = {}
    for name, venue in cfg["home_venues"].items():
        if (host := names(name)) is None:
            problems.append(f"Home venue {venue}: {name!r} is not in configs/teams.yaml.")
        hosts[host] = venue
    for g in games.values():
        if not g["neutral"]:
            g["venue"] = g["venue"] or hosts.get(g["home"])
    if cfg["conference_games"]:
        conference_games(root, cfg["sport"], games.values())
    used = {g["home"] for g in games.values() if not g["neutral"]}
    problems += [f"Home venue {v}: {h} has no home game imported." for h, v in hosts.items() if h and h not in used]
    for s in seasons:
        legacy_season = s.pop("legacy")
        if "record" not in s and legacy_season is not None:
            mine = [g for g in games.values() if (s["team"], s["year"]) in g["seasons"] and g["status"] == "final"]
            notes += cfb_games.record_notes(s["team"], legacy_season, mine)
    for name, details in cfg["venues"].items():
        details = dict(details or {})
        if "home_team" in details:
            details["home_team"] = resolve(index, details["home_team"])
            if details["home_team"] is None:
                problems.append(f"Venue {name}: home team is not in configs/teams.yaml.")
        venues[name] = details
    problems += [f"Coach for {t} {y}: no such season is imported." for t, y in coaches]
    problems += decisions.unused()
    problems += [
        f"Redated game {e['team']} {e['date']} vs. {e['opponent']}: no source game matches."
        for e in cfg["redated"]
        if not e.get("used")
    ]
    problems += game_checks.problems(root, cfg["sport"], games.values(), venues)
    if problems:
        raise Problems(problems)
    return {
        "seasons": seasons,
        "games": sorted(games.values(), key=lambda g: (g["date"], g["home"], g.get("game_of_day") or 0)),
        "venues": venues,
        "dropped": sorted(out["dropped"]),
        "notes": notes,
        "source": "the record book or Wikipedia",
    }


def recorded(season: dict | None, team: str, year: int, problems: list) -> dict | None:
    """A season's record as the record book's header gives it, to store; a problem where the book lacks the season."""
    if season is None:
        problems.append(f"Record book {team}: no season {year}, whose record is stored.")
        return None
    wins, losses, ties = season["record"]
    conference = season["conference_record"] or (None, None, None)
    return {
        "wins": wins,
        "losses": losses,
        "ties": ties,
        "conference_wins": conference[0],
        "conference_losses": conference[1],
        "conference_ties": conference[2],
    }


# ------------------------------------------------------------------ main


def wanted_pages(cfg: dict, dump: Path | None) -> list:
    """The Wikipedia title of every legacy season after a program's record books."""
    out = []
    for program in cfg["programs"]:
        legacy = legacy_rows(dump, program)
        out += [program["wikipedia"].format(year=s["yr"]) for s in legacy["season"] if s["yr"] > program["through"]]
    return sorted(out)


def main(argv=None, connector=connect) -> int:
    """Parse arguments and run fetch, check or load; returns the exit status."""
    parser = argparse.ArgumentParser(
        description=__doc__.split("\n\n")[1], formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("command", choices=("fetch", "check", "load"))
    parser.add_argument("--dump", help="the folder of legacy mysqldump files, for a config with a `schema`")
    parser.add_argument("--database-url", help="for load: the database (default: DATABASE_URL)")
    parser.add_argument("--apply", action="store_true", help="for load: commit, rather than roll back")
    parser.add_argument("--config", type=Path, default=CONFIG, help=f"the import config (default: {CONFIG.as_posix()})")
    common.add_root_arg(parser)
    args = parser.parse_args(argv)
    root = common.root_from(args)
    dump = Path(args.dump).expanduser() if args.dump else None
    try:
        cfg = load_config(root, args.config)
        if dump is None and any("schema" in p for p in cfg["programs"]):
            parser.error("--dump is needed: a program in the config is in the legacy database")
        if args.command == "fetch":
            books = sum(media_guide.fetch(root / GUIDE_CACHE, g["url"]) for p in cfg["programs"] for g in p["guides"])
            pages = wikipedia.fetch(root / wikipedia.CACHE, wanted_pages(cfg, dump))
            schedules = [url for p in cfg["programs"] for url in schedule_pages(p).values()]
            pages += sidearm.fetch(root / sidearm.CACHE, schedules)
            print(f"Fetched {books} record book(s) and {pages} web page(s); the rest were already cached.")
            return 0
        result = build(root, dump, args.config)
    except Problems as e:
        print(f"{len(e.lines)} problem(s) to settle in {args.config.as_posix()} or configs/teams.yaml:")
        for line in e.lines:
            print(f"  {line}")
        return 1
    cbb_games.report(result)
    if args.command == "check":
        return 0
    with connector(database_url(args)) as conn:
        try:
            counts = hs_games.load(conn, root, result, cfg["sport"])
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
