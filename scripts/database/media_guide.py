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

COLUMNS. Mississippi State's women's basketball media guide lists its
seasons in up to three columns a page, placed differently on each page:

    2016-17 (34-5, 13-3)
    FINAL FOUR
    HEAD COACH: Vic Schaefer
    DATE      OPPONENT             MSU/OPP   RESULTS
    11/11     (1) vs. Villanova        10/- W 108-62
    11/20     Texas                    10/8 W     79-68
    2/23      at Kentucky *            3/22 L 75-78 (OT)
    SEC TOURNAMENT (GREENVILLE, S.C.)
    3/3       (6) vs. LSU 7             6/- W     78-61

`at` is a road game, `vs.` a neutral site and neither a home game; `*` a
conference game; `n/m` the two teams' rankings (`-22/-` a typo of `22/-`); a number in parentheses
before the opponent a footnote (where it was played) and one after it a
tournament seed. The score is Mississippi State's first, so the result is
read from it: a W or L that disagrees with the score is the guide's typo
(2022-23 at LSU, `W 59-74`) and a note. A line in capitals after the DATE
line, which may wrap onto the next, is a heading for the game after it,
and for each game after that one that carries the same footnote; a
postseason heading (SEC Tournament, NCAA, WNIT, WBIT), which only the
season's last games follow, for every game until the next heading. `columns` reads each word's place
(`pdftotext -bbox`) and starts a column at each `DATE OPPONENT` line, so
each season's lines come out whole and in order. `parse_columns` returns
what `parse` does.

CACHE. The PDF goes in the cache folder the caller names (cbb_games.py:
cache/guides/), gitignored, under its own file name, and is fetched once.
"""

import html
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
WORD = re.compile(r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="[\d.]+" yMax="[\d.]+">(.*?)</word>')
COLUMN_HEADER = re.compile(r"^(\d{4})-(\d{2,4}) \((\d+)-(\d+)")
COLUMN_GAME = re.compile(
    r"^(\d{1,2})/(\d{1,2})\s+(?:\((\d+)\)\s*)?(.*?)\s+(?:-?(?:\d+|-|RV)/(?:\d+|-|RV)\s+)?(W|L)\s*"
    r"(?:\((\d*?)\s*[O0]T\)\s*)?(\d+)-(\d+)(?:\s*\((\d*?)\s*[O0]T\))?\s*$"
)
COLUMN_POSTSEASON = ("SEC TOURNAMENT", "NCAA", "WNIT", "WBIT", "WOMEN’S BASKETBALL INVITATIONAL")
SLACK = 12  # points a column's words may sit left of its DATE line
LINE = 3  # points within which words are on one line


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


def words(pdf: Path, page: int, run=subprocess.run) -> list:
    """Every word on a page as (x, y, text), from `pdftotext -bbox`."""
    args = ["pdftotext", "-bbox", "-f", str(page), "-l", str(page), str(pdf), "-"]
    out = run(args, capture_output=True, text=True, check=True).stdout
    return [(float(x), float(y), html.unescape(t)) for x, y, t in WORD.findall(out)]


def columns(page: list) -> list:
    """A page's words as lines, column by column: a column starts at each `DATE OPPONENT` line's x."""
    starts = sorted(
        {round(x) for (x, _, t), (_, _, after) in zip(page, page[1:]) if t == "DATE" and after.startswith("OPPONENT")}
    ) or [0]
    starts[0] = 0
    by_column = {}
    for word in page:
        column = max(s for s in starts if s <= word[0] + SLACK)
        by_column.setdefault(column, []).append(word)
    lines = []
    for column in sorted(by_column):
        rows = []
        for x, y, t in sorted(by_column[column], key=lambda w: (w[1], w[0])):
            if rows and abs(rows[-1][0] - y) < LINE:
                rows[-1][1].append((x, t))
            else:
                rows.append([y, [(x, t)]])
        lines += [" ".join(t for _, t in sorted(row)) for _, row in rows]
    return lines


def column_text(pdf: Path, first: int, last: int, run=subprocess.run) -> str:
    """Pages `first` to `last` as text, column by column (`columns`)."""
    return "\n".join("\n".join(columns(words(pdf, page, run))) for page in range(first, last + 1))


def column_heading(line: str) -> bool:
    """Whether a line after a season's DATE line is a heading: capitals, and not the page's running head."""
    return (
        bool(re.search(r"[A-Z]{3}", line))
        and not re.search(r"[a-z]", line)
        and not re.match(r"^(\d|\*|DATE)", line)
        and not line.startswith("MISSISSIPPI STATE WOMEN")
        and "RECORD BOOK" not in line
        and "SCHEDULE HISTORY" not in line
    )


def wraps(line: str) -> bool:
    """Whether a heading goes on to the next line: a parenthesis left open, or a word broken with a hyphen."""
    return line.count("(") > line.count(")") or line.endswith("-")


def column_game(m: re.Match, start: int, heading_line: str | None) -> dict:
    """One game line of the columned guide, read: the date in its season, the side, the opponent and the scores."""
    month, day = int(m[1]), int(m[2])
    opponent, side, neutral = m[4].strip(), "home", False
    if opponent.startswith("at "):
        opponent, side = opponent[3:], "away"
    elif re.match(r"vs\.?\s", opponent) or opponent.startswith("vs."):
        opponent, side, neutral = re.sub(r"^vs\.?\s*", "", opponent), "away", True
    conference = "*" in opponent
    opponent = opponent.replace("*", "").replace("\u2019", "'").strip()
    if heading_line:
        opponent = re.sub(r"\s+\d{1,2}$", "", opponent)
    ours, theirs = int(m[7]), int(m[8])
    overtime = m[6] if m[6] is not None else m[9]
    return {
        "date": date(start if month >= 8 else start + 1, month, day),
        "side": side,
        "neutral": neutral,
        "opponent": opponent,
        "city": None,
        "points_for": ours,
        "points_against": theirs,
        "overtimes": 0 if overtime is None else int(overtime or 1),
        "conference_game": conference,
        "vacated": False,
        "heading": heading_line,
        "postseason": bool(heading_line and heading_line.startswith(COLUMN_POSTSEASON)),
        "letter": m[5],
    }


def parse_columns(pages: str) -> tuple:
    """({start year: {"label", "record", "games", "notes"}}, [problems]) from the columned guide's text.

    As `parse` returns, with each season's notes: a game whose W or L
    disagrees with its score.
    """
    seasons, current, start, dated = {}, None, None, False
    heading_line, marker, wrapping = None, False, False
    for raw in pages.split("\n"):
        line = clean(raw)
        header = COLUMN_HEADER.match(line)
        if header:
            start = int(header[1])
            current = seasons[start] = {
                "label": f"{start}-{header[2][-2:]}",
                "record": (int(header[3]), int(header[4])),
                "games": [],
                "notes": [],
            }
            dated, heading_line, marker, wrapping = False, None, False, False
            continue
        if current is None:
            continue
        if line.startswith("DATE") and "OPPONENT" in line:
            dated = True
            continue
        m = COLUMN_GAME.match(line)
        if m and dated:
            if heading_line and marker is False:
                marker = m[3]
            elif heading_line and (marker is None or m[3] != marker) and not heading_line.startswith(COLUMN_POSTSEASON):
                heading_line, marker = None, False
            g = column_game(m, start, heading_line)
            if (g["letter"] == "W") != (g["points_for"] > g["points_against"]):
                current["notes"].append(
                    f"Media guide {current['label']}: {g['date']} {g['opponent']} reads {g['letter']} "
                    f"{g['points_for']}-{g['points_against']}; the score decides."
                )
            current["games"].append(g)
            wrapping = False
        elif dated and wrapping:
            joined = heading_line[:-1] if heading_line.endswith("-") else f"{heading_line} "
            heading_line = joined + line
            wrapping = wraps(heading_line)
        elif dated and column_heading(line):
            heading_line, marker = line, False
            wrapping = wraps(line)
    problems = []
    for s in sorted(seasons.values(), key=lambda s: s["label"]):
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
