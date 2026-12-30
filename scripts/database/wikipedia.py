"""Wikipedia's college football and basketball season pages: fetched into `cache/`, and read.

A football season page's schedule is a run of `{{CFB schedule entry}}`
templates, one per game: its date, result, side, opponent, site and score.
A basketball page's is a run of `{{CBB schedule entry}}`, the score ours
first, under section rows (`!colspan=9 …| Exhibition`) that say which part
of the season each game is (`cbb_schedule`). Its infobox names the head
coach. The list of games the NCAA ordered vacated
is a table of team seasons.

Pages are fetched as raw wikitext (`index.php?action=raw`), at least
INTERVAL seconds apart, and never twice, except the page of a season under
way (`refresh`): a page that doesn't exist is recorded as a `.missing` file
beside the others. A redirect is followed.
The cache is gitignored; nothing fetched is committed.
"""

from __future__ import annotations

import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

CACHE = Path("cache") / "wikipedia"
URL = "https://en.wikipedia.org/w/index.php?title={title}&action=raw"
AGENT = "uniform-database-import/0.1 (one-off season research)"
INTERVAL = 15
BACKOFF = 120
TRIES = 5
INFOBOXES = ("Infobox college sports team season", "Infobox NCAA team season", "Infobox NCAA football school season")
VACATED = "List of vacated games in NCAA Division I FBS football"
MONTHS = {
    m: i + 1
    for i, m in enumerate(
        ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October")
        + ("November", "December")
    )
}


def page_path(cache: Path, title: str) -> Path:
    """Where a page's wikitext is cached: its title, spaces to underscores, slashes dropped."""
    return cache / (title.replace(" ", "_").replace("/", "") + ".wiki")


def missing_path(cache: Path, title: str) -> Path:
    """The marker that a page doesn't exist, so it isn't asked for again."""
    return page_path(cache, title).with_suffix(".missing")


class RateLimited(Exception):
    """Wikipedia answered 429: wait `wait` seconds and ask again."""

    def __init__(self, wait: int):
        """Hold how long to wait."""
        super().__init__(f"rate limited; retry in {wait}s")
        self.wait = wait


def download(title: str) -> str | None:
    """A page's raw wikitext, or None if Wikipedia has no such page; raises RateLimited on a 429."""
    request = urllib.request.Request(URL.format(title=urllib.parse.quote(title.replace(" ", "_"))))
    request.add_header("User-Agent", AGENT)
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        if e.code == 429:
            after = (e.headers or {}).get("Retry-After", "")
            raise RateLimited(int(after) if after.isdigit() else BACKOFF) from e
        raise


def patiently(get, title: str, sleep, log):
    """`get(title)`, waiting out up to TRIES rate limits; the last one is raised."""
    for attempt in range(TRIES):
        try:
            return get(title)
        except RateLimited as e:
            if attempt == TRIES - 1:
                raise
            log(f"  rate limited; waiting {e.wait}s")
            sleep(e.wait)


PACE = {"asked": False}


def fetch(cache: Path, titles: list, refresh=(), get=download, sleep=time.sleep, log=print) -> int:
    """Fetch every page of `titles` not already cached, or among those to `refresh`, following redirects; returns how many were fetched.

    Every request after the first in this process waits INTERVAL seconds,
    across calls (PACE), so fetching one title at a time keeps the pace.
    """
    cache.mkdir(parents=True, exist_ok=True)
    fetched = 0
    for title in titles:
        again = title in refresh  # and the page it redirects to
        for _ in range(3):
            if not again and (page_path(cache, title).is_file() or missing_path(cache, title).is_file()):
                break
            if PACE["asked"]:
                sleep(INTERVAL)
            PACE["asked"] = True
            text = patiently(get, title, sleep, log)
            fetched += 1
            if text is None and page_path(cache, title).is_file():
                log(f"  no page now, so the cached one is kept: {title}")
                break
            if text is None:
                missing_path(cache, title).write_text("")
                log(f"  no page: {title}")
                break
            page_path(cache, title).write_text(text)
            missing_path(cache, title).unlink(missing_ok=True)
            target = redirect(text)
            if target is None:
                break
            title = target
    return fetched


def redirect(text: str) -> str | None:
    """The target of a `#REDIRECT [[…]]` page, or None for a real page."""
    m = re.match(r"\s*#REDIRECT\s*\[\[([^\]|#]+)", text, re.IGNORECASE)
    return m.group(1).strip() if m else None


def read(cache: Path, title: str) -> str | None:
    """A cached page's wikitext, with redirects followed; None if it doesn't exist or isn't fetched."""
    for _ in range(3):
        path = page_path(cache, title)
        if not path.is_file():
            return None
        text = path.read_text()
        target = redirect(text)
        if target is None:
            return text
        title = target
    return None


def templates(text: str, name: str) -> list:
    """Every `{{name …}}` template in `text` (name matched without case), as a dict of its named parameters."""
    out = []
    pattern = re.compile(r"\{\{\s*" + re.escape(name) + r"\s*\|", re.IGNORECASE)
    for m in pattern.finditer(text):
        depth, i = 0, m.start()
        while i < len(text):
            if text.startswith("{{", i) or text.startswith("[[", i):
                depth += 1
                i += 2
            elif text.startswith("}}", i) or text.startswith("]]", i):
                depth -= 1
                i += 2
                if depth == 0:
                    break
            else:
                i += 1
        out.append(parameters(text[m.end() : i - 2]))
    return out


def parameters(body: str) -> dict:
    """A template body's named parameters, split on the `|` that aren't inside links, templates or tags."""
    parts, depth, start, i = [], 0, 0, 0
    while i < len(body):
        if body.startswith(("{{", "[["), i):
            depth += 1
            i += 2
        elif body.startswith(("}}", "]]"), i):
            depth -= 1
            i += 2
        else:
            if body[i] == "|" and depth == 0:
                parts.append(body[start:i])
                start = i + 1
            i += 1
    parts.append(body[start:])
    out = {}
    for part in parts:
        if "=" in part:
            key, value = part.split("=", 1)
            out[key.strip().lower()] = value.strip()
    return out


def plain(value: str) -> str:
    """Wikitext as plain text: references, comments and tags dropped, links and `cfb`, `cbb` and `cbsb link`s as their text."""
    value = re.sub(r"<ref[^>]*/>|<ref[^>]*>.*?</ref>|<!--.*?-->", "", value, flags=re.DOTALL)
    value = re.sub(r"\{\{\s*c(?:f|b|bs)b link\s*\|[^{}]*?title\s*=\s*([^|}]+)[^{}]*\}\}", r"\1", value, flags=re.I)
    value = re.sub(r"\{\{\s*c(?:f|b|bs)b link\s*\|[^{}]*?team\s*=\s*([^|}]+)[^{}]*\}\}", r"\1", value, flags=re.I)
    value = re.sub(r"\{\{\s*(?:tooltip|abbr|nowrap)\s*\|([^|{}]*)[^{}]*\}\}", r"\1", value, flags=re.IGNORECASE)
    value = re.sub(r"\{\{[^{}]*\}\}", "", value)
    value = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", value)
    value = re.sub(r"<[^>]+>", "", value)
    return re.sub(r"\s+", " ", value).replace("&nbsp;", " ").strip()


def link(value: str) -> str | None:
    """The first wiki link's target: `[[Davis Wade Stadium|Scott Field]]` is `Davis Wade Stadium`."""
    m = re.search(r"\[\[([^\]|#]+)", value)
    return m.group(1).strip() if m else None


SECTION = re.compile(r"^!\s*colspan[^\n]*$", re.MULTILINE)
CBB_ENTRY = re.compile(r"\{\{\s*CBB schedule entry\s*\|", re.IGNORECASE)


def overtimes(entry: dict) -> int:
    """A schedule entry's overtimes, from its `overtime`: 1 for `OT`, 2 for `2OT`, 0 with none marked."""
    m = re.match(r"(\d*)\s*OT", plain(entry.get("overtime", "")), re.IGNORECASE)
    return int(m.group(1) or 1) if m else 0


def cbb_schedule(text: str) -> list:
    """A basketball season page's games, in page order, as dicts of what each `{{CBB schedule entry}}` says.

    Each game: date (None where the entry gives no full date), side
    (`home`, `away` or `neutral`), opponent, points_for and points_against
    (ours first; None for a game not yet played), overtimes (0 with none
    marked), conference_game (not `nonconf`), section (the section row
    above it: `Exhibition`, `SEC regular season`, …), game (its event's
    name), stadium and city.
    """
    sections = [(m.start(), section_name(m.group(0))) for m in SECTION.finditer(text)]
    out = []
    for at, e in zip((m.start() for m in CBB_ENTRY.finditer(text)), templates(text, "CBB schedule entry")):
        ours, theirs, _ = score(e.get("score", ""))
        out.append(
            {
                "date": full_date(e.get("date", "")),
                "side": "neutral" if e.get("neutral") else "away" if e.get("away") else "home",
                "opponent": plain(e.get("opponent", "")),
                "points_for": ours,
                "points_against": theirs,
                "overtimes": overtimes(e),
                "conference_game": not e.get("nonconf"),
                "section": next((name for start, name in reversed(sections) if start < at), None),
                "game": plain(e.get("gamename", "")) or None,
                "stadium": plain(e.get("site_stadium", "")) or None,
                "city": plain(e.get("site_cityst", "")) or None,
            }
        )
    return out


BSB_ROW = re.compile(r"^\|-[^\n]*\n\|\s*(?!-)(.+)$", re.MULTILINE)
BSB_SECTION = re.compile(r"^!\s*colspan\s*=\s*\"?(\d+)\"?[^\n]*$", re.MULTILINE)


def bsb_schedule(text: str, year: int) -> list:
    """A baseball season page's game log, in page order, as dicts of what each row says.

    Each row of the `Schedule and results` tables is a game: date, side
    (`home`, `away` or `neutral`: `at`, `vs.` or neither before the
    opponent), opponent (seed, ranking, doubleheader mark and small print
    dropped), game_of_day (1 or 2 for `(DH-1)` or `(DH-2)`), points_for and
    points_against (ours first; None for a game not played), innings (the
    superscript after the score; None for nine), conference_game (an SEC
    record given, not `–`), postseason (after the `Postseason` row),
    section (the heading row above it within its table, None after a blank
    one: `Amegy Bank College Baseball Series`, `SEC Tournament`), stadium,
    city, and status: what the row says instead of a score (`moved to
    February 14, impending weather`), None for a game played.
    """
    start = text.find("==Schedule and results==")
    if start < 0:
        return []
    end = re.search(r"^==[^=]", text[start + 2 :], re.MULTILINE)
    body = text[start : start + 2 + end.start()] if end else text[start:]
    marks = [(m.start(), bsb_section(m.group(0)), int(m.group(1))) for m in BSB_SECTION.finditer(body)]
    out = []
    for m in BSB_ROW.finditer(body):
        cells = [c.strip() for c in m.group(1).split("||")]
        when = calendar_date(cells[0], year)
        if when is None or len(cells) < 5:
            continue
        before = [(name, span) for at, name, span in marks if at < m.start()]
        tables = [name for name, span in before if span > 2]
        postseason = any(name.startswith("Postseason") for name, span in before if span == 2)
        double = re.search(r"\(DH-([12])\)", cells[1])
        side, name = bsb_opponent(cells[1])
        innings = re.search(r"<sup>\s*(\d+)\s*</sup>", cells[4])
        ours, theirs, _ = score(re.sub(r"<sup>.*?</sup>|^\s*colspan\s*=\s*\d+\s*\|", "", cells[4]))
        said = " ".join(re.sub(r"^\s*colspan\s*=\s*\d+\s*\|", "", c) for c in cells[4:6])
        said = plain(said.replace("'''", ""))
        stadium, _, city = plain(cells[3]).partition("•")
        out.append(
            {
                "date": when,
                "side": side,
                "opponent": name,
                "game_of_day": int(double.group(1)) if double else None,
                "points_for": ours,
                "points_against": theirs,
                "innings": int(innings.group(1)) if innings else None,
                "conference_game": not postseason and len(cells) > 11 and plain(cells[11]) not in ("", "–", "-"),
                "postseason": postseason,
                "section": (tables[-1] or None) if tables else None,
                "stadium": stadium.strip() or None,
                "city": city.strip() or None,
                "status": None if ours is not None else said or None,
            }
        )
    return out


def bsb_rows(text: str) -> list:
    """A `game log` table's rows in page order, each a list of lines: what stands between two `|-` lines."""
    start = text.find("baseball game log")
    if start < 0:
        return []
    end = re.search(r"^==[^=]", text[start:], re.MULTILINE)
    body = text[start : start + end.start()] if end else text[start:]
    return [chunk.split("\n")[1:] for chunk in re.split(r"^\|-", body, flags=re.MULTILINE)]


def bsb_log(text: str, year: int) -> list:
    """A baseball season page's `game log`, the layout Southern Miss's 2026 page has, as `bsb_schedule` returns one.

    A row's cells are date, TV, opponent, rank, stadium, score, win, loss,
    save, attendance, overall record and conference record, some on a line
    of their own; a cell spanning two rows (one attendance for a
    doubleheader) is missing from the second. The last cell is a record in
    a conference game, `—` in any other. The city is in small print after a
    stadium's first mention. The rows after the `Postseason` one are the
    postseason's.
    """
    out, postseason, section = [], False, None
    for lines in bsb_rows(text):
        cells = []
        for line in lines:
            if line.startswith("!"):
                span = BSB_SECTION.match(line)
                if span and int(span[1]) == 2:
                    postseason = section_name(line).startswith("Postseason")
                elif span:
                    section = re.sub(r"\s*:.*$", "", bsb_section(line)) or None
            elif line.startswith("|") and not line.startswith(("|}", "{|")):
                cells += [c.strip() for c in line[1:].split("||")]
        when = calendar_date(cells[0], year) if cells else None
        if when is None or len(cells) < 6:
            continue
        side, name = bsb_opponent(cells[2].replace("*", ""))
        innings = re.search(r"<sup>\s*(\d+)\s*</sup>", cells[5])
        result = re.sub(r"<sup>.*?</sup>|^\s*colspan\s*=\s*\"?\d+\"?\s*\|", "", cells[5])
        ours, theirs, _ = score(result)
        city = re.search(r"<small>(.*?)</small>", cells[4])
        out.append(
            {
                "date": when,
                "side": side,
                "opponent": name,
                "game_of_day": None,
                "points_for": ours,
                "points_against": theirs,
                "innings": int(innings.group(1)) if innings else None,
                "conference_game": not postseason and bool(re.fullmatch(r"\d+[–-]\d+", plain(cells[-1]))),
                "postseason": postseason,
                "section": section,
                "stadium": plain(re.sub(r"<small>.*?</small>", "", cells[4])) or None,
                "city": (plain(city.group(1)) or None) if city else None,
                "status": None if ours is not None else plain(result.replace("'''", "")) or None,
            }
        )
    return out


def bsb_opponent(cell: str) -> tuple:
    """(side, opponent) from a baseball opponent cell: `at` away, `vs.` neutral, else home; seed, ranking and small print dropped."""
    name, side = plain(re.sub(r"<small>.*?</small>", "", cell)), "home"
    if re.match(r"vs\.?\s|vs\.", name):
        side, name = "neutral", re.sub(r"^vs\.?\s*", "", name)
    elif name.startswith("at "):
        side, name = "away", name[3:].strip()
    return side, re.sub(r"^(?:\(\d+\)\s*)?(?:(?:No\.|#)\s*\d+\s*)?", "", name).strip()


def bsb_section(row: str) -> str:
    """A section row's name, its count in parentheses dropped: `{{CollegePrimaryColorLink|…|SEC Tournament}} (1–1)` is `SEC Tournament`."""
    row = re.sub(r"\{\{\s*(?:College\w*ColorLink|Coloredlink)\s*\|[^{}]*\|([^{}|]*)\}\}", r"\1", row)
    return re.sub(r"\s*\([\d–-]+\)\s*$", "", section_name(row))


def calendar_date(text: str, year: int) -> date | None:
    """`March 14` (a reference after it ignored) in `year`; None without a month and day."""
    m = re.search(r"(" + "|".join(MONTHS) + r")\s+(\d{1,2})", plain(text))
    return date(year, MONTHS[m.group(1)], int(m.group(2))) if m else None


def section_name(row: str) -> str:
    """A section row's text: what follows its last `|` outside links and templates, as plain text.

    A one-argument template there is its argument: `{{white|SEC tournament}}`.
    """
    depth, last, i = 0, 0, 0
    while i < len(row):
        if row.startswith(("{{", "[["), i):
            depth, i = depth + 1, i + 2
        elif row.startswith(("}}", "]]"), i):
            depth, i = depth - 1, i + 2
        else:
            if row[i] == "|" and depth == 0:
                last = i + 1
            i += 1
    return plain(re.sub(r"\{\{\s*[\w ]+\|([^{}|=]*)\}\}", r"\1", row[last:]))


def full_date(text: str) -> date | None:
    """`November 3, 2026` or `12/03/2016` as a date; None without a month, day and year."""
    m = re.search(r"(" + "|".join(MONTHS) + r")\s+(\d{1,2}),?\s+(\d{4})", plain(text))
    if m:
        return date(int(m.group(3)), MONTHS[m.group(1)], int(m.group(2)))
    m = re.search(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b", plain(text))
    return date(int(m.group(3)), int(m.group(1)), int(m.group(2))) if m else None


def game_date(text: str, year: int) -> date | None:
    """`September 26` in a season that began in `year`; a January or February date is in the next year."""
    m = re.search(r"(" + "|".join(MONTHS) + r")\s+(\d{1,2})", plain(text))
    if not m:
        return None
    month = MONTHS[m.group(1)]
    return date(year + 1 if month <= 2 else year, month, int(m.group(2)))


def score(text: str) -> tuple:
    """(our points, theirs, the rest of the cell): `25–36 (Alabama forfeit)` is (25, 36, "(Alabama forfeit)")."""
    text = plain(text)
    m = re.search(r"(\d+)\s*[–—-]\s*(\d+)", text)
    if not m:
        return None, None, text
    return int(m.group(1)), int(m.group(2)), (text[: m.start()] + text[m.end() :]).strip()


def schedule(text: str, year: int) -> list:
    """A season page's games, in page order, as dicts of what the schedule entry says.

    A stadium linked once on the page keeps its link where the page names
    it again unlinked (`Scott Field` after `[[Davis Wade Stadium|Scott Field]]`).
    """
    out, links = [], {}
    for e in templates(text, "CFB schedule entry"):
        ours, theirs, rest = score(e.get("score", ""))
        side = "neutral" if e.get("neutral") else "away" if e.get("away") else "home"
        stadium, target = plain(e.get("site_stadium", "")) or None, link(e.get("site_stadium", ""))
        if target:
            links.setdefault(stadium, target)
        out.append(
            {
                "date": game_date(e.get("date", ""), year),
                "result": (e.get("w/l") or "").strip().lower() or None,
                "side": side,
                "opponent": plain(e.get("opponent", "")),
                "stadium": stadium,
                "stadium_link": target,
                "city": plain(e.get("site_cityst", "")) or None,
                "points_for": ours,
                "points_against": theirs,
                "score_note": rest or None,
                "overtimes": overtimes(e),
                "game": plain(e.get("gamename", "")) or None,
                "nonconference": bool(e.get("nonconf")),
            }
        )
    for g in out:
        g["stadium_link"] = g["stadium_link"] or links.get(g["stadium"])
    return out


def head_coach(text: str) -> str | None:
    """The season infobox's head coach, as plain text."""
    boxes = [b for name in INFOBOXES for b in templates(text, name)]
    for box in boxes:
        if box.get("head_coach"):
            return plain(box["head_coach"]) or None
    return None


def vacated(text: str) -> list:
    """The vacated-games list's rows: {school, coach, year, season_page, actual, adjusted, games}."""
    table = text[text.find("==Vacated games==") :]
    table = table[: table.find("|}")]
    rows, school, coach = [], None, None
    for raw in table.split("\n|-")[1:]:
        cells = [c.strip() for c in re.split(r"\|\|", raw.strip().lstrip("|").strip())]
        cells = [re.sub(r"^rowspan=\d+\|", "", c) for c in cells if c]
        if not cells or cells[0].startswith("!"):
            continue
        if len(cells) == 6:
            school, coach = plain(cells[0]), plain(cells[1])
            cells = cells[2:]
        elif len(cells) == 5:
            coach = plain(cells[0])
            cells = cells[1:]
        season, actual, adjusted, games = cells
        rows.append(
            {
                "school": school,
                "coach": coach,
                "year": int(plain(season)),
                "season_page": link(season),
                "actual": plain(actual),
                "adjusted": plain(adjusted),
                "games": plain(games),
            }
        )
    return rows
