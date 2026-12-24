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

RECORD BOOK. Mississippi State's baseball record book lists its seasons in
up to three columns a page, a season by calendar year:

    2022 26-30 (9-21 SEC)
    Head Coach: Chris Lemonis
    2/18 #24 LONG BEACH STATE 0-3 L 9
    3/13 PRINCETON - 1 3-2 W 9
    Played in Pearl, Miss.
    3/2 vs. Southern Miss. 1-7 L 9
    3/5 at Tulane 10-11 L (10)
    SEC Tournament (Hoover, Ala.)
    5/22 vs. #16 LSU 6-5 W (17)

A home game's opponent is in capitals, `at` is a road game and `vs.` a
neutral site; `*` a conference game; `#n` the opponent's ranking; `- 1`
or `-1` after the opponent the first game of a doubleheader. The score is
Mississippi State's first, then the result (W, L or T) and the innings
played, in parentheses or not; `--` for an unknown date or innings. A
header's record may carry ties (`16-14-1`). A line with a place in
parentheses (`Frisco Classic (Frisco, Texas)`) or beginning `Played in`
or `Played at` is a heading for the neutral-site games right after it; a
postseason heading (SEC Tournament or Playoffs, NCAA, College World
Series) for every game until the next heading. `record_book_text` finds
each column where its game lines' dates line up, so each season comes out
whole and in order; `parse_record_book` returns the seasons as `parse`
does, keyed by year, with each season's head coach line.

YEARLY RESULTS. Southern Miss's baseball record book lists its seasons in
two or three columns a page, a season by calendar year:

    2023
    Record: 46-20; Home: 27-7; Away: 12-10; Neutral:
    7-3; Sun Belt Conference: 22-8 (Second; SBC
    Tournament Champs)
    Coach Scott Berry; 14th year
    Date Opponent   Site               Streak Score
    2-17 LIBERTY    USM-PTP            W1       3-0
    3-17 *Texas State  San Marcos, Texas  W4    4-2
    3-25 vs. Nicholls State  Biloxi, Miss.  L1 5-8 (10)
         Sun Belt Conference Tournament
         Riverfront Stadium, Montgomery, Ala.

`*` is a conference game, the streak's letter the result, the score
Southern Miss's first and the innings in parentheses when they weren't
nine. A game at `USM-PTP` (Pete Taylor Park) is a home game, a `vs.` a
neutral site and any other a road game: before 2024 the book doesn't mark
neutral sites, nor at tournaments, so the import's config does.
`yearly_text` starts a column at each `Record:` and marks where the site
begins with a tab; `parse_yearly` returns what `parse_record_book` does.

ANNUAL RESULTS. Mississippi State's softball record book lists three
seasons side by side on a page, a season by calendar year:

    2014  39-21 (9-14 SEC)
    NCAA REGIONAL
    Home: 21-8 | Away: 9-9 | Neutral: 9-4
    Head Coach: Vann Stuedeman
    DATE      OPPONENT                    MSU RANK     RESULT
    Feb. 7    ! vs. #13/10 Texas Tech     24/25        W, 3-1 (8)
    Mar. 8    * at No. 1/1 Florida        22/22        L, 0-8 (5)
    ! - Kajikawa Classic (Tempe, Ariz.)
    @ - SEC Tournament (Columbia, S.C.)

A home game's opponent is in capitals, `at` is a road game and `vs.` a
neutral site, though the book also prints `vs.` for some games on the
other team's own field; `*` is a conference game, and any other mark
before the opponent is explained under the season's games: the event, or
where it was played. `n/m` before the opponent or after it is the two
polls' rankings. The score is the winner's first, so the result says
whose it is, and the innings are in parentheses when they weren't seven.
An exhibition (`(Exh.)`) doesn't count in the record and is left out, with
a note. `annual_text` starts a column at each `DATE OPPONENT` line;
`parse_annual` returns what `parse_record_book` does, and notes a season
whose home, away and neutral games don't add up to its header's.

RESULTS. A season too recent for the record book is in the game notes, a
game to a line under `RESULTS`:

    1 Feb 06, 2026   vs Wichita State   W   5-2  (8)   3-0-0   0-0-0
    * Mar 20, 2026   at #15 Georgia     L   3-6   7   28-5-0   1-3-0

The number or `*` before the date is explained below the games, as above;
the records after the innings, overall and in conference, are as of that
game, so the last one is the season's so far. The score is Mississippi
State's first. A season's year is its first game's: the 2026 notes date one
game 2025. `parse_results` returns that one season.

VOLLEYBALL. Mississippi State's volleyball statistics, one PDF a season (or
a section of its match notes), list every match with its sets:

    *   09/23/2021       at Florida      L     2-3    17-25,11-25,25-16,25-18,13-15    1945
        09/03/2021       vs McNeese      W     3-0                25-12,25-22,25-18     311

`at` is a road match, `vs` a neutral site and neither a home one; `*` is a
conference match. The score is Mississippi State's sets first, and each
set's points add up to it. A page is of all matches, or of conference
ones and then the others, each under its record: `Overall`, conference,
home, away and neutral. `parse_volleyball` returns the season as
`parse_record_book` does, keyed by the fall's year.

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
RECORD_HEADER = re.compile(r"^(\d{4}) (\d+)-(\d+)(?:-(\d+))?(?: \((\d+)-(\d+)(?:-(\d+))? [A-Z]+\))?\s*$")
RECORD_GAME = re.compile(
    r"^(?:(\d{1,2})\s?/(\d{1,2})\*?|--)\s+(.*?)\s+(\d+)-(\d+)\s+([WLT])(?:\s+\(?(\d+|--)(?: 1/2)?\)?)?\s*$"
)
RECORD_DATE = re.compile(r"^\d{1,2}/\d{1,2}\*?$")
RECORD_POSTSEASON = ("SEC Tournament", "SEC West Tournament", "SEC Playoff", "NCAA", "College World Series")
YEARLY_GAME = re.compile(r"^(\d{1,2})-(\d{1,2}) ([^\t]+)\t(.+?)\s+(?:([WLT])\s?\d+\s+)?(\d+)-(\d+)(?:\s?\((\d+)\))?$")
YEARLY_POSTSEASON = ("Conference USA Tournament", "Sun Belt Conference Tournament", "NCAA")
YEARLY_COLUMNS = ("Record:", "All-Time")  # the words a column begins with, seasons and the last page's side table
YEARLY_HOME = "USM-PTP"
SITE = 80  # points from a column's left edge to its Site heading, less a little
ANNUAL_HEADER = re.compile(r"^(\d{4}) (\d+)-(\d+)(?:-(\d+))?(?: \((\d+)-(\d+)(?:-(\d+))? SEC\))?$")
ANNUAL_SITES = re.compile(r"^Home: (\d+)-(\d+)\D* \| Away: (\d+)-(\d+)\D* \| Neutral: (\d+)-(\d+)")
ANNUAL_GAME = re.compile(
    r"^([A-Z][a-z]+)\.? (\d{1,2}) ([^\w\s]*) ?(\S.*?)(?: \S+/\S+)? ([WLT])[,.] ?(\d+)-(\d+)(?: ?\((\d+)\))?$"
)
ANNUAL_KEY = re.compile(r"^([^\w\s]) - (.+)$")
ANNUAL_POSTSEASON = ("SEC Tournament", "NCAA", "Women's College World Series")
RESULTS_GAME = re.compile(
    r"^(?:([\d*]) )?([A-Z][a-z]{2}) (\d{1,2}), (\d{4}) (.+?) ([WLT]) (\d+)-(\d+) \(?(\d+)\)? (\d+)-(\d+)-(\d+) (\d+)-(\d+)-(\d+) "
)
RESULTS_KEY = re.compile(r"^(\d) = (.+)$")
RANKED = re.compile(r"^(?:No\. ?|#)\S+ ")
# The soccer record book's annual results, its table of the season before it, and the schedule in a season's notes.
SOCCER_HEADER = re.compile(r"^(\d{4}) (?:\(\S+\)\^? )?(\d+)-(\d+)-(\d+)(?: \((\d+)-(\d+)-(\d+) SEC\))?$")
SOCCER_SITES = re.compile(r"^Home: (\d+)-(\d+)-(\d+) \| Away: (\d+)-(\d+)-(\d+) \| Neutral: (\d+)-(\d+)-(\d+)$")
SOCCER_GAME = re.compile(
    r"^([A-Z][a-z]+)\.? (\d{1,2}) ([^\w\s]*) ?(\S.*?) (?:--|\d+) ([WLT]), (\d+)-(\d+)(?: \((2?0?O?T)\)?)?$"
)
SOCCER_KEY = re.compile(r"^([^\w\s]+) - (.+)$")
SOCCER_RESULT = re.compile(r"^(?:(\*) )?(\d\d)/(\d\d)/(\d{4}) (.+?) ([WLT]) (\d+)-(\d+) (\d+-\d+-\d+) (\d+-\d+-\d+) ")
# A volleyball season's statistics: the record under `Overall Conference Home Away Neutral`, and a match.
VOLLEYBALL_RECORD = re.compile(r"^" + r" ".join([r"(\d+) ?- ?(\d+)"] * 5) + "$")
VOLLEYBALL_GAME = re.compile(
    r"(?:^| )(?:(\*) )?(\d\d)/(\d\d)/(\d{4}) (.+?) ([WL]) (\d)-(\d) (\d+-\d+(?:,\d+-\d+)*)(?: |$)"
)
SHOOTOUT = re.compile(r"(Adv\.|Elim\.) ?(?:on PKs)?, (\d+)-(\d+)")
NOTES_RECORD = re.compile(r"MISSISSIPPI STATE \((\d+)-(\d+)-(\d+), (\d+)-(\d+)-(\d+) SEC\)")
NOTES_YEAR = re.compile(r"(\d{4}) SCHEDULE & RECORD")
NOTES_MONTH = re.compile(r"\b(AUGUST|SEPTEMBER|OCTOBER|NOVEMBER) \(\d")
NOTES_GAME = re.compile(
    r"(?:^| )(\d{1,2}) ((?:at |vs\. )?(?:#\S+ )?[A-Z][^\d,*]*?) ?(\*)? ?(\d)? (?:SEC Network\+?|ESPN\S*) "
    r"([WLT]), (\d+)-(\d+)(?: \((2?OT)\))?$"
)
NOTES_KEY = re.compile(r"((?:SEC|NCAA) Tournament \([^)]*\))")
SOCCER_MONTHS = {m: n for n, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
MONTHS = ("jan", "feb", "mar", "apr", "may", "jun")
GAP = 60  # points within which one column's dates line up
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
    return lines_by_column(page, starts)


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


def date_columns(page: list) -> list:
    """A page's words as lines, column by column: a column starts where three or more game dates line up."""
    xs = sorted(x for x, _, t in page if RECORD_DATE.match(t))
    groups = []
    for x in xs:
        if groups and x - groups[-1][-1] < GAP:
            groups[-1].append(x)
        else:
            groups.append([x])
    starts = sorted(g[0] for g in groups if len(g) >= 3) or [0]
    starts[0] = 0
    return lines_by_column(page, starts)


def lines_by_column(page: list, starts: list) -> list:
    """A page's words as lines, in the columns that begin at `starts` (the first at 0), each read top to bottom."""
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


def record_book_text(pdf: Path, first: int, last: int, run=subprocess.run) -> str:
    """Pages `first` to `last` of the baseball record book as text, column by column (`date_columns`)."""
    return "\n".join("\n".join(date_columns(words(pdf, page, run))) for page in range(first, last + 1))


def record_heading(line: str) -> bool:
    """Whether a line between games is a heading: a place in parentheses, `Played in` or `Played at`, or a postseason event; no title won."""
    if re.search(r"\bChampions?$", line):
        return False
    return line.startswith(("Played in", "Played at", *RECORD_POSTSEASON)) or bool(re.search(r"\(.+\)$", line))


def record_game(m: re.Match, year: int, heading_line: str | None) -> dict:
    """One game line of the record book, read: the date, side, opponent, scores, innings and doubleheader game."""
    opponent, side, neutral = m[3].strip(), "home", False
    if opponent.startswith("at "):
        opponent, side = opponent[3:], "away"
    elif opponent.startswith("vs."):
        opponent, side, neutral = opponent[3:].strip(), "away", True
    conference = "*" in opponent
    opponent = re.sub(r"^#\d+\s+", "", opponent.replace("*", "").replace("\u2019", "'").strip())
    double = re.search(r"\s*-\s*([12])$", opponent)
    if double:
        opponent = opponent[: double.start()]
    return {
        "date": day(year, m[1], m[2]),
        "side": side,
        "neutral": neutral,
        "opponent": opponent.strip(),
        "points_for": int(m[4]),
        "points_against": int(m[5]),
        "letter": m[6],
        "innings": int(m[7]) if m[7] and m[7] != "--" else None,
        "game_of_day": int(double[1]) if double else None,
        "conference_game": conference,
        "heading": heading_line,
        "postseason": bool(heading_line and heading_line.startswith(RECORD_POSTSEASON)),
    }


def day(year: int, month: str | None, dom: str | None) -> date | None:
    """The date `month/dom` in `year`; None for `--` or a date that doesn't exist (1958's `3/39`)."""
    try:
        return date(year, int(month), int(dom))
    except (TypeError, ValueError):
        return None


def parse_record_book(pages: str) -> tuple:
    """({year: {"label", "record", "conference_record", "coach", "games", "notes"}}, [problems]) from the record book's text.

    Each record is (wins, losses, ties), the header's, which the games must
    add up to; `conference_record` is None where the header gives none.
    A game whose W, L or T disagrees with its score is a note: the score
    decides.
    """
    seasons, current, heading_line = {}, None, None
    for raw in pages.split("\n"):
        line = clean(raw).replace("\u2019", "'")
        header = RECORD_HEADER.match(line)
        if header:
            year = int(header[1])
            current = seasons[year] = {
                "label": str(year),
                "record": tuple(int(n or 0) for n in header.group(2, 3, 4)),
                "conference_record": tuple(int(n or 0) for n in header.group(5, 6, 7)) if header[5] else None,
                "coach": None,
                "games": [],
                "notes": [],
            }
            heading_line = None
            continue
        if current is None:
            continue
        if line.startswith("Head Coach:"):
            current["coach"] = line.split(":", 1)[1].strip()
            continue
        m = RECORD_GAME.match(line)
        if m:
            if heading_line and not heading_line.startswith(RECORD_POSTSEASON) and not m[3].startswith("vs."):
                heading_line = None
            g = record_game(m, year, heading_line)
            us, them = g["points_for"], g["points_against"]
            if g.pop("letter") != ("W" if us > them else "L" if us < them else "T"):
                current["notes"].append(f"Record book {year}: {m[0]} disagrees with its score; the score decides.")
            current["games"].append(g)
        elif record_heading(line):
            heading_line = line
    return seasons, record_problems(seasons)


def record_problems(seasons: dict) -> list:
    """A problem for each season whose games don't add up to its header's record."""
    problems = []
    for year, s in sorted(seasons.items()):
        wins = sum(1 for g in s["games"] if g["points_for"] > g["points_against"])
        losses = sum(1 for g in s["games"] if g["points_for"] < g["points_against"])
        found = (wins, losses, len(s["games"]) - wins - losses)
        if found != s["record"]:
            problems.append(
                f"Record book {year}: its games give {'-'.join(map(str, found))}, "
                f"its header {'-'.join(map(str, s['record']))}; a game line wasn't read."
            )
    return problems


def yearly_lines(page: list) -> list:
    """A yearly-results page's words as lines, column by column, a tab before each line's first word in the Site column."""
    starts = []
    for x in sorted(x for x, _, t in page if t in YEARLY_COLUMNS):
        if not starts or x - starts[-1] > GAP:
            starts.append(x)
    lines = []
    for i, left in enumerate(starts):
        right = starts[i + 1] if i + 1 < len(starts) else PAGE_WIDTH
        rows = []
        for x, y, t in sorted((w for w in page if left - 1 <= w[0] < right - 1), key=lambda w: (w[1], w[0])):
            if rows and abs(rows[-1][0] - y) < LINE:
                rows[-1][1].append((x, t))
            else:
                rows.append([y, [(x, t)]])
        for _, row in rows:
            row.sort()
            before = " ".join(t for x, t in row if x < left + SITE)
            after = " ".join(t for x, t in row if x >= left + SITE)
            lines.append(f"{before}\t{after}" if before and after else before or after)
    return lines


def yearly_text(pdf: Path, first: int, last: int, run=subprocess.run) -> str:
    """Pages `first` to `last` of a yearly-results record book as text, column by column (`yearly_lines`)."""
    return "\n".join("\n".join(yearly_lines(words(pdf, page, run))) for page in range(first, last + 1))


def yearly_game(m: re.Match, year: int, heading_line: str | None) -> dict:
    """One game line of the yearly results, read as `record_game` reads one."""
    opponent, home = m[3].strip(), m[4].startswith(YEARLY_HOME)
    neutral = opponent.replace("*", "").startswith("vs.")
    return {
        "date": day(year, m[1], m[2]),
        "side": "home" if home else "away",
        "neutral": neutral,
        "opponent": re.sub(r"^vs\.\s*", "", opponent.replace("*", "")).strip(),
        "points_for": int(m[6]),
        "points_against": int(m[7]),
        "letter": m[5],
        "innings": int(m[8]) if m[8] else None,
        "game_of_day": None,
        "conference_game": "*" in opponent and heading_line is None,
        "heading": heading_line,
        "postseason": heading_line is not None,
    }


def parse_yearly(pages: str) -> tuple:
    """The seasons and problems of a yearly-results record book's text, as `parse_record_book` returns them."""
    seasons, current, heading_line, header = {}, None, None, None
    for raw in pages.split("\n"):
        line = raw.replace("\u2019", "'").strip()
        if re.fullmatch(r"(?:19|20)\d\d", line):
            current, heading_line, header = None, None, ""
            year = int(line)
            continue
        plain = line.replace("\t", " ")
        if header is not None:
            if not plain.startswith("Date Opponent"):
                header += " " + plain
                continue
            record = re.search(r"Record: (\d+)-(\d+)(?:-(\d+))?", header)
            league = re.search(r"(?:Conference USA|Sun Belt Conference): (\d+)-(\d+)(?:-(\d+))?", header)
            coach = re.search(r"Coach ([^;,]+)[;,]", header)
            header = None
            if record:
                current = seasons[year] = {
                    "label": str(year),
                    "record": tuple(int(n or 0) for n in record.groups()),
                    "conference_record": tuple(int(n or 0) for n in league.groups()) if league else None,
                    "coach": coach[1].strip() if coach else None,
                    "games": [],
                    "notes": [],
                }
            continue
        if current is None:
            continue
        m = YEARLY_GAME.match(line)
        if m:
            g = yearly_game(m, year, heading_line)
            us, them = g["points_for"], g["points_against"]
            letter = g.pop("letter")
            if letter and letter != ("W" if us > them else "L" if us < them else "T"):
                current["notes"].append(f"Record book {year}: {plain} disagrees with its score; the score decides.")
            current["games"].append(g)
        elif plain.startswith(YEARLY_POSTSEASON):
            heading_line = plain
    return seasons, record_problems(seasons)


def annual_text(pdf: Path, first: int, last: int, run=subprocess.run) -> str:
    """Pages `first` to `last` of the softball record book as text, column by column, a column at each `DATE OPPONENT` line."""
    out = []
    for number in range(first, last + 1):
        page = [(x, y, t.strip()) for x, y, t in words(pdf, number, run) if t.strip()]
        out += columns(page)
    return "\n".join(out)


def side_of(opponent: str) -> tuple:
    """(the opponent without its `at` or `vs.` and ranking, the side, whether the site is neutral) of a game's opponent."""
    m = re.match(r"^(at|vs\.?) ?(.+)$", RANKED.sub("", opponent))
    side = "home" if m is None else "away"
    return RANKED.sub("", m[2] if m else RANKED.sub("", opponent)).strip(), side, bool(m and m[1] != "at")


def month_day(year: int, month: str, dom: str) -> date | None:
    """The date of a month's name, short or whole, and a day; None where there is no such date before July."""
    short = month[:3].lower()
    return day(year, MONTHS.index(short) + 1 if short in MONTHS else None, dom)


def softball_game(when: date | None, mark: str, opponent: str, score: tuple, innings: str | None) -> dict:
    """One softball game line, read: `score` is (ours, theirs), and `mark` is kept for `explain` to read."""
    name, side, neutral = side_of(opponent)
    conference = "*" in mark or name.endswith("*")
    name = name.rstrip("* ")
    double = re.search(r"-([12])$", name)
    return {
        "date": when,
        "side": side,
        "neutral": neutral,
        "opponent": name[: double.start()] if double else name,
        "points_for": score[0],
        "points_against": score[1],
        "innings": int(innings) if innings else None,
        "game_of_day": int(double[1]) if double else None,
        "conference_game": conference,
        "mark": mark.replace("*", ""),
    }


def explain(season: dict, keys: dict, problems: list) -> None:
    """Give each game its mark's meaning as its `heading`, and whether that is a postseason event."""
    for g in season["games"]:
        mark = g.pop("mark")
        if mark and mark not in keys:
            problems.append(f"Record book {season['label']}: the mark {mark!r} of {g['date']} isn't explained.")
        g["heading"] = keys.get(mark)
        g["postseason"] = bool(g["heading"] and g["heading"].startswith(ANNUAL_POSTSEASON))


def parse_annual(pages: str) -> tuple:
    """({year: season}, [problems]) from the softball record book's annual results, as `parse_record_book` returns them."""
    seasons, keys, sites, problems, current = {}, {}, {}, [], None
    for raw in pages.split("\n"):
        line = clean(raw).replace("\u2019", "'")
        header, site = ANNUAL_HEADER.match(line), ANNUAL_SITES.match(line)
        if header:
            year = int(header[1])
            current = seasons[year] = {
                "label": str(year),
                "record": tuple(int(n or 0) for n in header.group(2, 3, 4)),
                "conference_record": tuple(int(n or 0) for n in header.group(5, 6, 7)) if header[5] else None,
                "coach": None,
                "games": [],
                "notes": [],
            }
            keys[year] = {}
            continue
        if current is None:
            continue
        m, key = ANNUAL_GAME.match(line), ANNUAL_KEY.match(line)
        if site:
            sites[year] = tuple(int(n) for n in site.groups())
        elif line.startswith("Head Coach:"):
            current["coach"] = line.split(":", 1)[1].strip()
        elif m and "(Exh.)" in m[4]:
            current["notes"].append(f"Record book {year}: {m[0]} was an exhibition; not loaded.")
        elif m:
            score = (int(m[6]), int(m[7]))
            score = (min(score), max(score)) if m[5] == "L" else (max(score), min(score))
            current["games"].append(softball_game(month_day(year, m[1], m[2]), m[3], m[4], score, m[8]))
        elif key:
            keys[year][key[1]] = key[2]
    for year, season in seasons.items():
        explain(season, keys[year], problems)
        found = tuple(
            sum(1 for g in season["games"] if at(g) == place and (g["points_for"] > g["points_against"]) == won)
            for place in ("home", "away", "neutral")
            for won in (True, False)
        )
        if year in sites and found != sites[year]:
            season["notes"].append(
                f"Record book {year}: its games are {by_site(found)} at home, away and neutral, its header {by_site(sites[year])}."
            )
    return seasons, problems + record_problems(seasons)


def soccer_day(year: int, month: str, dom: str) -> date | None:
    """The date of a month's name and a day in the soccer season that began in `year`; a spring one is the next year's."""
    number = SOCCER_MONTHS.get(month[:3].lower())
    return day(year + (number is not None and number < 7), number, dom)


def soccer_game(when: date | None, mark: str, opponent: str, score: tuple, overtime: str | None) -> dict:
    """One soccer match line, read as `softball_game` does, with its overtimes (`OT`, or `2OT`, once misprinted `20T`)."""
    periods = None if not overtime else 2 if overtime.startswith("2") else 1
    return {**softball_game(when, mark, opponent, score, None), "overtimes": periods, "shootout": None}


def shootout(m: re.Match) -> tuple:
    """(ours, theirs), the penalty kicks of a SHOOTOUT line: the team that advanced made more."""
    kicks = sorted((int(m[2]), int(m[3])))
    return tuple(kicks if m[1].startswith("Elim") else kicks[::-1])


def soccer_season(year: int, record: tuple, conference: tuple | None) -> dict:
    """A soccer season with no matches yet, as the parsers fill it."""
    record, conference = (tuple(int(n) for n in r) if r else None for r in (record, conference))
    return {
        "label": str(year), "record": record, "conference_record": conference, "coach": None, "games": [], "notes": [],
    }  # fmt: skip


def parse_soccer(pages: str) -> tuple:
    """({year: season}, [problems]) from the soccer record book's annual results, as `parse_record_book` returns them."""
    seasons, keys, sites, current = {}, {}, {}, None
    for raw in pages.split("\n"):
        line = clean(raw).replace("\u2019", "'")
        if header := SOCCER_HEADER.match(line):
            year = int(header[1])
            current = seasons[year] = soccer_season(year, header.group(2, 3, 4), header.group(5, 6, 7))
            keys[year] = {}
        elif current is None:
            continue
        elif site := SOCCER_SITES.match(line):
            sites[year] = tuple(int(n) for n in site.groups())
        elif line.startswith("Head Coach:"):
            current["coach"] = line.split(":", 1)[1].strip()
        elif m := SOCCER_GAME.match(line):
            when = soccer_day(year, m[1], m[2])
            current["games"].append(soccer_game(when, m[3], m[4], (int(m[6]), int(m[7])), m[8]))
        elif (kicks := SHOOTOUT.search(line)) and current["games"]:
            current["games"][-1]["shootout"] = shootout(kicks)
        elif key := SOCCER_KEY.match(line):
            keys[year][key[1]] = key[2]
    problems = []
    for year, season in seasons.items():
        explain(season, keys[year], problems)
        found = tuple(
            sum(1 for g in season["games"] if at(g) == place and outcome(g) == letter)
            for place in ("home", "away", "neutral")
            for letter in "WLT"
        )
        if year in sites and found != sites[year]:
            season["notes"].append(
                f"Record book {year}: its games are {found} at home, away and neutral, its header {sites[year]}."
            )
    return soccer_checked(seasons, problems)


def parse_soccer_results(pages: str) -> tuple:
    """({year: season}, [problems]) from the record book's results of the season before it, as `parse_record_book` returns them."""
    seasons, season = {}, None
    for raw in pages.split("\n"):
        m = SOCCER_RESULT.match(clean(raw))
        if not m:
            continue
        year = int(m[4]) - (int(m[2]) < 7)
        if season is None:
            season = seasons[year] = soccer_season(year, None, None)
        season["record"], season["conference_record"] = (tuple(int(n) for n in m[k].split("-")) for k in (9, 10))
        when = day(int(m[4]), m[2], m[3])
        g = soccer_game(when, m[1] or "", m[5], (int(m[7]), int(m[8])), None)
        # Only its SEC Tournament matches are at a neutral site.
        season["games"].append({**g, "mark": "neutral" if g["neutral"] else ""})
    for season in seasons.values():
        explain(season, {"neutral": "SEC Tournament"}, [])
    return soccer_checked(seasons, [])


def parse_soccer_schedule(pages: str) -> tuple:
    """({year: season}, [problems]) from the schedule and record on the first page of a season's match notes.

    It is a column beside other text, so a match is read from the end of its
    line; a home opponent has no `vs.`, and a tournament match a number that
    a line below explains.
    """
    lines = [clean(raw).replace("\u2019", "'") for raw in pages.split("\n")]
    title = next((m for line in lines if (m := NOTES_RECORD.search(line))), None)
    label = next((m for line in lines if (m := NOTES_YEAR.search(line))), None)
    if title is None or label is None:
        return {}, []
    year, month = int(label[1]), ""
    season, keys, number, problems = soccer_season(year, title.group(1, 2, 3), title.group(4, 5, 6)), {}, None, []
    for line in lines:
        if m := NOTES_MONTH.search(line):
            month = m[1]
        if m := NOTES_GAME.search(line):
            when = soccer_day(year, month, m[1])
            mark = "*" if m[3] else m[4] or ""
            season["games"].append(soccer_game(when, mark, m[2], (int(m[6]), int(m[7])), m[8]))
        elif (kicks := SHOOTOUT.search(line)) and season["games"]:
            season["games"][-1]["shootout"] = shootout(kicks)
        elif key := NOTES_KEY.search(line):
            keys[number] = key[1]
        if m := re.search(r"(?:^| )(\d)$", line):
            number = m[1]
    explain(season, keys, problems)
    return soccer_checked({year: season}, problems)


def soccer_checked(seasons: dict, problems: list) -> tuple:
    """The soccer parsers' result: `seasons`, and `problems` with any season that doesn't add up; a note on its SEC matches."""
    for year, s in seasons.items():
        league = [outcome(g) for g in s["games"] if g["conference_game"]]
        found = tuple(league.count(letter) for letter in "WLT")
        if found != s["conference_record"]:
            s["notes"].append(
                f"{year}: its matches marked as SEC ones are {found}, its record {s['conference_record']}."
            )
    return seasons, problems + record_problems(seasons)


def parse_volleyball(pages: str) -> tuple:
    """({year: season}, [problems]) from a volleyball season's statistics, as `parse_record_book` returns them.

    A match whose sets don't add up to its score, or its result, is a
    problem, and so is a season whose matches don't give its record,
    overall, in conference, and at home, away and at neutral sites.
    """
    seasons, problems, records = {}, [], []
    for raw in pages.split("\n"):
        line = clean(raw)
        if record := VOLLEYBALL_RECORD.match(line):
            records.append([int(n) for n in record.groups()])
        m = VOLLEYBALL_GAME.search(line)
        if not m:
            continue
        year = int(m[4])
        season = seasons.setdefault(
            year,
            {"label": str(year), "record": None, "conference_record": None, "coach": None, "games": [], "notes": []},
        )
        score = (int(m[7]), int(m[8]))
        sets = [tuple(int(n) for n in s.split("-")) for s in m[9].split(",")]
        won = sum(ours > theirs for ours, theirs in sets)
        if (won, len(sets) - won) != score or (m[6] == "W") != (score[0] > score[1]):
            problems.append(f"Statistics {year}: {m[2]}/{m[3]} is {m[6]} {m[7]}-{m[8]}, but its sets are {m[9]}.")
        g = softball_game(day(year, m[2], m[3]), m[1] or "", m[5], score, None)
        season["games"].append({**g, "mark": ""})
    for year, season in seasons.items():
        explain(season, {}, problems)
        season["games"].sort(key=lambda g: g["date"])
        groups = [season["games"], [g for g in season["games"] if g["conference_game"]]]
        groups += [[g for g in season["games"] if at(g) == place] for place in ("home", "away", "neutral")]
        found = [n for games in groups for n in (len([g for g in games if outcome(g) == w]) for w in "WL")]
        stated = [sum(column) for column in zip(*records)]
        if found != stated:
            problems.append(
                f"Statistics {year}: its matches give {found} (won, lost: all, conference, home, away, neutral), its records {stated}."
            )
        season["record"], season["conference_record"] = (*found[:2], 0), (*found[2:4], 0)
    return seasons, problems


def outcome(g: dict) -> str:
    """W, L or T, by the score."""
    us, them = g["points_for"], g["points_against"]
    return "W" if us > them else "L" if us < them else "T"


def at(g: dict) -> str:
    """Where a game was for our team: home, away or neutral."""
    return "neutral" if g["neutral"] else g["side"]


def by_site(record: tuple) -> str:
    """Six numbers, wins and losses at home, away and neutral, as `17-1, 1-0, 7-2`."""
    return ", ".join(f"{record[i]}-{record[i + 1]}" for i in (0, 2, 4))


def results_text(pdf: Path, first: int, last: int, run=subprocess.run) -> str:
    """Pages `first` to `last` of a season's game notes as text, each line across the page, single-spaced."""
    args = ["pdftotext", "-layout", "-f", str(first), "-l", str(last), str(pdf), "-"]
    out = run(args, capture_output=True, text=True, check=True).stdout
    return "\n".join(" ".join(line.split()) for line in out.split("\n"))


def parse_results(pages: str) -> tuple:
    """({year: season}, [problems]) from the results in a season's game notes, as `parse_record_book` returns them."""
    seasons, keys, problems, season = {}, {}, [], None
    for raw in pages.split("\n"):
        line = clean(raw).replace("\u2019", "'")
        m, key = RESULTS_GAME.match(line + " "), RESULTS_KEY.match(line)
        if m:
            if season is None:
                season = seasons[int(m[4])] = {"label": m[4], "coach": None, "games": [], "notes": []}
            season["record"] = tuple(int(n) for n in m.group(10, 11, 12))
            season["conference_record"] = tuple(int(n) for n in m.group(13, 14, 15))
            when = month_day(int(season["label"]), m[2], m[3])
            season["games"].append(softball_game(when, m[1] or "", m[5], (int(m[7]), int(m[8])), m[9]))
        elif key and season:
            keys[key[1]] = key[2]
    for season in seasons.values():
        explain(season, keys, problems)
    return seasons, problems + record_problems(seasons)
