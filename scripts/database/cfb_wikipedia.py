#!/usr/bin/env python3
"""
Cross-check imported college football games against Wikipedia's season pages.

    uv run scripts/database/cfb_wikipedia.py fetch --dump DIR          # season pages into cache/wikipedia/
    uv run scripts/database/cfb_wikipedia.py check --dump DIR          # compare; writes nothing
    uv run scripts/database/cfb_wikipedia.py check --dump DIR --json F # and the differences as JSON, for review

WHAT. For each program in configs/imports/cfb_football.yaml with a
`wikipedia` title pattern (`{year} Mississippi State Bulldogs football
team`, and older names after it), every imported season is compared with its
Wikipedia season page: games on one and not the other, dates, scores on the
field, results (Wikipedia's W/L is the official one, so a result the score
doesn't give is a forfeit or vacated result to look at), sides and neutral
sites, venues, and the head coach. Games are what cfb_games.py builds, with
every config decision applied, so a difference listed here is one the
import doesn't yet settle.

VACATED. Wikipedia's list of games the NCAA ordered vacated in FBS names
team seasons, not games. It is incomplete, so it only points at seasons to
look at: each imported game against a listed team in a listed season, won
by that team on the field and not yet ruled, is listed with what the list
says.

Wikipedia is a cross-reference, never a source the import reads: what the
review settles goes into the import config. Pages are cached in
cache/wikipedia/, gitignored, fetched once each (wikipedia.py).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline"))

import cfb_games  # noqa: E402
import cfbd  # noqa: E402
import common  # noqa: E402
import wikipedia  # noqa: E402
from hs_games import Problems, name_index, resolve, result  # noqa: E402

# Wikipedia's W/L: `v` a result vacated, `f` one forfeited (a loss, officially).
RESULTS = {"w": "win", "l": "loss", "t": "tie", "v": "vacated", "f": "loss"}


def titles(program: dict, year: int) -> list:
    """The page titles to try for a program's season, in order."""
    return [t.format(year=year) for t in program.get("wikipedia") or []]


def season_page(cache: Path, program: dict, year: int) -> tuple:
    """(title, wikitext) of the first cached page for the season; (None, None) if none is."""
    for title in titles(program, year):
        text = wikipedia.read(cache, title)
        if text is not None:
            return title, text
    return None, None


def fetch(cfg: dict, cache: Path, years: dict, get=wikipedia.download, sleep=wikipedia.time.sleep, log=print) -> int:
    """Fetch each season's page (trying the next title only when one is missing) and the vacated list."""
    n = wikipedia.fetch(cache, [wikipedia.VACATED], get=get, sleep=sleep, log=log)
    for program in cfg["programs"]:
        for year in years.get(program["team"], []):
            for title in titles(program, year):
                n += wikipedia.fetch(cache, [title], get=get, sleep=sleep, log=log)
                if wikipedia.read(cache, title) is not None:
                    break
    return n


def ours(game: dict, team: str) -> dict:
    """An imported game as `team` saw it: opponent, side, scores and results."""
    home = game["home"] == team
    return {
        "opponent": game["away"] if home else game["home"],
        "side": "neutral" if game["neutral"] else ("home" if home else "away"),
        "points_for": game["home_score"] if home else game["away_score"],
        "points_against": game["away_score"] if home else game["home_score"],
        "result": result(game, team),
        "venue": game["venue"],
    }


def name(index: dict, opponent: str) -> str | None:
    """A Wikipedia opponent as a teams.yaml name: a ranking (`No. 7 Alabama`) dropped, en dashes as hyphens."""
    opponent = re.sub(r"^No\.\s*\d+\s+", "", opponent).replace("–", "-")
    return resolve(index, opponent)


def pair(games: list, wiki: list, index: dict) -> tuple:
    """Match Wikipedia's entries to imported games by opponent, the same date first, else within a week."""
    left, pairs, unmatched = list(games), [], []
    for w in wiki:
        team = name(index, w["opponent"])
        same = [g for g in left if g["us"]["opponent"] == team]
        exact = [g for g in same if g["date"] == w["date"]]
        near = sorted(
            (g for g in same if w["date"] and abs((g["date"] - w["date"]).days) <= 7),
            key=lambda g: abs((g["date"] - w["date"]).days),
        )
        found = (exact or near or [None])[0]
        if found is None:
            unmatched.append(w)
        else:
            left.remove(found)
            pairs.append((found, w))
    return pairs, unmatched, left


def same_name(a: str | None, b: str | None) -> bool:
    """Two names alike once dashes are hyphens and case is ignored."""
    return a is not None and b is not None and a.replace("–", "-").lower() == b.replace("–", "-").lower()


def venue_differs(venue: str | None, w: dict, names: dict) -> bool:
    """True when Wikipedia names a stadium and ours is not it: by its shown name, its link, or a config name for either."""
    if not w["stadium"]:
        return False
    if venue is None:
        return True
    seen = [w["stadium"], w["stadium_link"], names.get(w["stadium_link"]), names.get(w["stadium"])]
    return not any(same_name(venue, n) for n in seen)


def compare(root: Path, dump: Path, cache: Path) -> dict:
    """Every difference, by kind: {"seasons", "games", "coaches", "missing_pages", "unknown", "vacated"}."""
    cfg = cfb_games.load_config(root)
    index = name_index(common.load_teams(root))
    built = cfb_games.build(root, dump, root / cfbd.CACHE)
    out = {"games": [], "coaches": [], "missing_pages": [], "unknown": [], "seasons": 0}
    for program in cfg["programs"]:
        if not program.get("wikipedia"):
            continue
        team = program["team"]
        names = {**index, **{k: resolve(index, v) for k, v in (program.get("wikipedia_names") or {}).items()}}
        for season in [s for s in built["seasons"] if s["team"] == team]:
            year = season["year"]
            title, text = season_page(cache, program, year)
            if text is None:
                out["missing_pages"].append(f"{team} {year}")
                continue
            out["seasons"] += 1
            coach = wikipedia.head_coach(text)
            if coach != season["coach"]:
                out["coaches"].append({"team": team, "year": year, "ours": season["coach"], "wikipedia": coach})
            games = [{**g, "us": ours(g, team)} for g in built["games"] if (team, year) in g["seasons"]]
            wiki = wikipedia.schedule(text, year)
            for w in wiki:
                if name(names, w["opponent"]) is None:
                    out["unknown"].append(f"{title}: opponent {w['opponent']!r} is not in configs/teams.yaml.")
            pairs, only_wiki, only_ours = pair(games, wiki, names)
            for w in only_wiki:
                out["games"].append(row(team, year, None, w, ["only on Wikipedia"]))
            for g in only_ours:
                out["games"].append(row(team, year, g, None, ["not on Wikipedia"]))
            for g, w in pairs:
                kinds = differences(g, w, cfg.get("wikipedia_venues") or {})
                if kinds:
                    out["games"].append(row(team, year, g, w, kinds))
    out["vacated"] = vacated(cache, built["games"], index, cfg)
    return out


def differences(g: dict, w: dict, venues: dict | None = None) -> list:
    """What differs between an imported game and its Wikipedia entry.

    `side` is a real disagreement; `designated` is a neutral-site game that
    Wikipedia gives as a home or away game at the same venue (the Jackson
    games, as a home game).
    """
    us, kinds = g["us"], []
    if w["date"] != g["date"]:
        kinds.append("date")
    if w["points_for"] is not None and (w["points_for"], w["points_against"]) != (
        us["points_for"],
        us["points_against"],
    ):
        kinds.append("score")
    if w["result"] in RESULTS and RESULTS[w["result"]] != us["result"]:
        kinds.append("result")
    venues = venues or {}
    if w["side"] != us["side"]:
        same_place = us["venue"] is not None and not venue_differs(us["venue"], w, venues)
        kinds.append("designated" if us["side"] == "neutral" and same_place else "side")
    if venue_differs(us["venue"], w, venues):
        kinds.append("venue" if us["venue"] else "no venue")
    if w["score_note"]:
        kinds.append("note")
    return kinds


def row(team: str, year: int, g: dict | None, w: dict | None, kinds: list) -> dict:
    """One difference, as plain values for the report and the review form."""
    us = g["us"] if g else {}
    return {
        "team": team,
        "season": year,
        "kinds": kinds,
        "date": str(g["date"]) if g else None,
        "opponent": us.get("opponent") or (w or {}).get("opponent"),
        "ours": {**us, "neutral": g["neutral"], "event": g["event"]} if g else None,
        "wikipedia": {k: (str(v) if isinstance(v, date) else v) for k, v in w.items()} if w else None,
    }


def vacated(cache: Path, games: list, index: dict, cfg: dict) -> list:
    """Imported games against a team in a season the vacated list names, won by it on the field and not yet ruled."""
    text = wikipedia.read(cache, wikipedia.VACATED)
    if text is None:
        return []
    tracked = {p["team"] for p in cfg["programs"]}
    out = []
    for v in wikipedia.vacated(text):
        school = resolve(index, v["school"])
        for g in games:
            if school not in (g["home"], g["away"]) or school in tracked:
                continue
            season_start, season_end = date(v["year"], 8, 1), date(v["year"] + 1, 2, 28)
            if not season_start <= g["date"] <= season_end or school in g["official"]:
                continue
            if result(g, school, official=False) != "win":
                continue
            out.append(
                {
                    "date": str(g["date"]),
                    "school": school,
                    "season": v["year"],
                    "opponent": g["away"] if g["home"] == school else g["home"],
                    "score": f"{g['home']} {g['home_score']}, {g['away']} {g['away_score']}",
                    "all_wins": v["adjusted"].startswith("0"),
                    "list": f"{v['actual']} to {v['adjusted']}: {v['games']}",
                    "season_page": v["season_page"],
                    "confirmed": True if v["adjusted"].startswith("0") else marked(cache, v, g, school),
                }
            )
    return out


def marked(cache: Path, v: dict, game: dict, school: str) -> bool | None:
    """Whether the vacating team's own season page marks this game vacated (`w/l = v`); None if it isn't cached."""
    text = wikipedia.read(cache, v["season_page"] or "")
    if text is None:
        return None
    entries = [e for e in wikipedia.schedule(text, v["year"]) if e["date"] == game["date"]]
    return bool(entries) and entries[0]["result"] == "v"


def report(diff: dict, log=print) -> None:
    """Print the differences, counted by kind, then each one."""
    log(f"{diff['seasons']} season page(s) compared; {len(diff['missing_pages'])} season(s) with no page cached.")
    counts = {}
    for d in diff["games"]:
        for k in d["kinds"]:
            counts[k] = counts.get(k, 0) + 1
    log("  games differing: " + (", ".join(f"{k} {n}" for k, n in sorted(counts.items())) or "none"))
    log(f"  head coaches differing: {len(diff['coaches'])}; vacated-list games to look at: {len(diff['vacated'])}")
    for line in diff["unknown"] + [f"no page: {s}" for s in diff["missing_pages"]]:
        log(f"  {line}")
    for d in diff["games"]:
        if d["kinds"] != ["no venue"]:
            log(f"  {d['team']} {d['date'] or d['wikipedia']['date']} vs. {d['opponent']}: {', '.join(d['kinds'])}")


def main(argv=None) -> int:
    """Parse arguments and run fetch or check; returns the exit status."""
    parser = argparse.ArgumentParser(
        description=__doc__.split("\n\n")[1], formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("command", choices=("fetch", "check"))
    parser.add_argument("--dump", required=True, help="the folder of legacy mysqldump files")
    parser.add_argument("--json", help="for check: also write the differences to this file")
    common.add_root_arg(parser)
    args = parser.parse_args(argv)
    root = common.root_from(args)
    dump = Path(args.dump).expanduser()
    cache = root / wikipedia.CACHE
    try:
        if args.command == "fetch":
            built = cfb_games.build(root, dump, root / cfbd.CACHE)
            years = {}
            for s in built["seasons"]:
                years.setdefault(s["team"], []).append(s["year"])
            cfg = cfb_games.load_config(root)
            n = fetch(cfg, cache, years)
            index = name_index(common.load_teams(root))
            pages = [v["season_page"] for v in vacated(cache, built["games"], index, cfg) if v["confirmed"] is None]
            n += wikipedia.fetch(cache, pages)
            print(f"Fetched {n} page(s); the rest were already cached in {wikipedia.CACHE.as_posix()}/.")
            return 0
        diff = compare(root, dump, cache)
    except Problems as e:
        print(f"{len(e.lines)} problem(s) in the import; run cfb_games.py check first:")
        for line in e.lines:
            print(f"  {line}")
        return 1
    report(diff)
    if args.json:
        Path(args.json).write_text(json.dumps(diff, indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
