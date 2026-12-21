"""
A media guide's year-by-year results: fetch the PDF once into a local cache, and read every season's games.

Mississippi State's men's basketball media guide lists every game of every
season, two columns to a page:

    1995-96 • 26-8 • 10-6 SEC • 2ND OVR • 1ST WEST
    HEAD COACH • RICHARD WILLIAMS • 10TH
    …
    DATE OPPONENT                              RANK W/L    SCORE MARGIN       RECORD
    12/16 at Southern Miss                      [15]  W     72-69 • OT +3            5-1
    FAR WEST CLASSIC • PORTLAND, OREGON
    12/29 vs. Oregon State                      [17]  W     76-62    +14             7-1
    01/03 at LSU [SEC]                          [17]  W     77-64    +13       9-1 • 1-0
    SEC TOURNAMENT • QUARTERFINALS • NEW ORLEANS, LOUISIANA
    03/08 vs. Auburn                            [25]  W     69-58    +11        20-7

`at` is a road game, `vs.` a neutral site and neither a home game; `[SEC]`
a conference game; a bracketed number a ranking (ours in the RANK column,
the opponent's before its name); `[V]` after the result a win since
vacated. The score is the winner's first. A line in capitals between games
is a heading for the game after it: an event, its round and where it was
played. `pdftotext -layout` (poppler: `brew install poppler` on the Mac)
reads each column on its own, the left half of the page and then the right.

`parse` returns each season with its games, and a problem for any season
whose games don't add up to the record its header gives, so a line the
pattern missed can't pass unnoticed.

CACHE. The PDF goes in the cache folder the caller names (cbb_games.py:
cache/guides/), gitignored, under its own file name, and is fetched once.
"""

import re
import subprocess
import urllib.request
from datetime import date
from pathlib import Path

HEADER = re.compile(r"^(\d{4})-(\d{2,4}) • (\d+)-(\d+)")
GAME = re.compile(
    r"^(\d\d)/(\d\d)\s+(.*?)\s+(W|L)(\s*\[V\])?\s+(\d+)-(\d+)(?:\s*•\s*(\d*)OT)?(?:\s+[+-]?\d+)?"
    r"\s+(\d+-\d+)(?:\s*•\s*\d+-\d+)?\s*$"
)
RANK = re.compile(r"\s*\[\d+\]\s*")
POSTSEASON = ("SEC TOURNAMENT", "NCAA", "NIT")
PAGE_WIDTH, PAGE_HEIGHT = 612, 792


def pdf_path(cache: Path, url: str) -> Path:
    """Where the PDF at `url` is cached: `{cache}/{file name}`."""
    return cache / url.rsplit("/", 1)[-1].split("?", 1)[0]


def fetch(cache: Path, url: str, opener=urllib.request.urlopen, log=print) -> bool:
    """Fetch the PDF unless it is cached; returns whether it was fetched."""
    path = pdf_path(cache, url)
    if path.is_file() and path.stat().st_size:
        return False
    with opener(urllib.request.Request(url, headers={"User-Agent": "uniform-database"}), timeout=120) as response:
        body = response.read()
    if not body.startswith(b"%PDF"):
        raise SystemExit(f"{url} is not a PDF.")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(body)
    log(f"Fetched {url} ({len(body):,} bytes).")
    return True


def text(pdf: Path, first: int, last: int, run=subprocess.run) -> str:
    """Pages `first` to `last` as text, each page's left column and then its right."""
    out = []
    half = PAGE_WIDTH // 2
    for page in range(first, last + 1):
        for x in (0, half):
            args = ["pdftotext", "-layout", "-f", str(page), "-l", str(page), "-x", str(x), "-y", "0"]
            args += ["-W", str(half), "-H", str(PAGE_HEIGHT), str(pdf), "-"]
            out.append(run(args, capture_output=True, text=True, check=True).stdout)
    return "".join(out)


def clean(line: str) -> str:
    """A line with soft hyphens (which split words across the PDF's text runs) and tabs gone, stripped."""
    return line.replace("\xad ", "").replace("\xad", "").replace("\t", " ").strip()


def heading(line: str) -> bool:
    """Whether a line between games is a heading: all capitals, with a bullet, and not the page's running head."""
    return (
        "•" in line
        and not re.search(r"[a-z]", line)
        and not line.startswith(("DATE", "HEAD COACH", "STATE"))
        and "MEN’S BASKETBA" not in line
        and "MEN'S BASKETBA" not in line
    )


def game(m: re.Match, start: int, heading_line: str | None) -> dict:
    """One game line, read: the date in its season, the side, the opponent and the scores."""
    month, day = int(m[1]), int(m[2])
    opponent, side, neutral = m[3], "home", False
    if opponent.startswith("at "):
        opponent, side = opponent[3:], "away"
    elif opponent.startswith("vs. ") or opponent.startswith("vs."):
        opponent, side, neutral = opponent[3:].lstrip(". "), "away", True
    conference = "[SEC]" in opponent
    opponent = RANK.sub(" ", opponent.replace("[SEC]", "")).strip()
    city = re.search(r"\[([^\]]+)\]", opponent)
    opponent = re.sub(r"\s*\[[^\]]+\]", "", opponent).strip()
    high, low = int(m[6]), int(m[7])
    won = m[4] == "W"
    return {
        "date": date(start if month >= 8 else start + 1, month, day),
        "side": side,
        "neutral": neutral,
        "opponent": opponent,
        "city": city[1] if city else None,
        "points_for": high if won else low,
        "points_against": low if won else high,
        "overtimes": 0 if m[8] is None else int(m[8] or 1),
        "conference_game": conference,
        "vacated": bool(m[5]),
        "heading": heading_line,
        "postseason": bool(heading_line and heading_line.startswith(POSTSEASON)),
    }


def parse(pages: str) -> tuple:
    """({start year: {"label", "record", "games"}}, [problems]) from the year-by-year pages' text.

    A season's key is the year it began (1995 for 1995-96); its record is
    the header's wins and losses on the field, which its games must add up
    to.
    """
    seasons, current, pending = {}, None, None
    for raw in pages.split("\n"):
        line = clean(raw)
        header = HEADER.match(line)
        if header:
            start = int(header[1])
            current = seasons[start] = {
                "label": f"{start}-{header[2][-2:]}",
                "record": (int(header[3]), int(header[4])),
                "games": [],
            }
            pending = None
            continue
        if current is None:
            continue
        m = GAME.match(line)
        if m:
            current["games"].append(game(m, start_of(seasons, current), pending))
            pending = None
        elif current["games"] and heading(line):
            pending = line
    problems = []
    for start, s in sorted(seasons.items()):
        wins = sum(1 for g in s["games"] if g["points_for"] > g["points_against"])
        if (wins, len(s["games"]) - wins) != s["record"]:
            problems.append(
                f"Media guide {s['label']}: its games give {wins}-{len(s['games']) - wins}, "
                f"its header {s['record'][0]}-{s['record'][1]}; a game line wasn't read."
            )
    return seasons, problems


def start_of(seasons: dict, season: dict) -> int:
    """The start year of `season`, one of `seasons`."""
    return next(y for y, s in seasons.items() if s is season)
