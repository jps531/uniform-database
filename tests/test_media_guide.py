"""Tests for media_guide.py: fetching a guide once, reading its columns, and parsing its year-by-year results."""

import subprocess
from datetime import date

import media_guide
import pytest
from test_ahsfhs import Response

PAGES = """\
           PAGE 345                2026-27 MISSISSIPPI STATE MEN\u2019S BASKETBALL
1995-96 \u2022 3-2 \u2022 1-0 SEC \u2022 2ND OVR \u2022 1ST WEST
HEAD COACH \u2022 RICHARD WILLIAMS \u2022 10TH
NCAA TOURNAMENT \u2022 FINAL FOUR
DATE OPPONENT                              RANK W/L    SCORE MARGIN       RECORD
11/25 Southeastern Louisiana                 [9]  W\t\t  121-78    +43           1-0
12/16 at Southern Miss                      [15]  W\t\t 72-69 \u2022 OT +3            2-0
FAR WEST CLASSIC \u2022 PORTLAND, OREGON
12/29 vs. Oregon State [Portland, OR]       [17]  W\t\t   76-62    +14             3-0
 STATE\t\t\t\t\t                    OVR \u2022 SEC
01/09 [2] Kentucky [SEC]                    [12]\t\t L    74-56    -18      3-1 \u2022 0-1
NCAA TOURNAMENT \u2022 SEM\xad IFINALS \u2022 EAST RUTHERFORD, NEW JERSEY
03/30 vs. [15] Syracuse                     [19]\t\t L    77-69 \u2022 2OT   -8        3-2

1999-2000 \u2022 1-0 \u2022 0-0 SEC
11/20 Alabama A&M                                 W [V]   80-60    +20           1-0
2009-10 \u2022 2-0
01/05 vs.LSU                                     W        70-60    +10           1-0
"""


def test_parse_reads_every_line():
    """Headers, sides, opponents, rankings, scores, overtimes, vacated marks and headings are read."""
    seasons, problems = media_guide.parse(PAGES)
    assert sorted(seasons) == [1995, 1999, 2009]
    assert problems == ["Media guide 2009-10: its games give 1-0, its header 2-0; a game line wasn't read."]
    season = seasons[1995]
    assert (season["label"], season["record"]) == ("1995-96", (3, 2))
    rows = [(g["date"], g["side"], g["neutral"], g["opponent"], g["points_for"], g["points_against"], g["overtimes"])
            for g in season["games"]]  # fmt: skip
    assert rows == [
        (date(1995, 11, 25), "home", False, "Southeastern Louisiana", 121, 78, 0),
        (date(1995, 12, 16), "away", False, "Southern Miss", 72, 69, 1),
        (date(1995, 12, 29), "away", True, "Oregon State", 76, 62, 0),
        (date(1996, 1, 9), "home", False, "Kentucky", 56, 74, 0),
        (date(1996, 3, 30), "away", True, "Syracuse", 69, 77, 2),
    ]
    first, _, far_west, kentucky, syracuse = season["games"]
    assert (first["heading"], first["conference_game"], first["postseason"]) == (None, False, False)
    assert (far_west["heading"], far_west["city"], far_west["postseason"]) == (
        "FAR WEST CLASSIC \u2022 PORTLAND, OREGON", "Portland, OR", False,
    )  # fmt: skip
    assert (kentucky["heading"], kentucky["conference_game"]) == (None, True)
    assert syracuse["heading"] == "NCAA TOURNAMENT \u2022 SEMIFINALS \u2022 EAST RUTHERFORD, NEW JERSEY"
    assert syracuse["postseason"] is True
    (aamu,) = seasons[1999]["games"]
    assert (seasons[1999]["label"], aamu["vacated"], aamu["date"]) == ("1999-00", True, date(1999, 11, 20))
    assert seasons[2009]["games"][0]["opponent"] == "LSU"


def test_text_reads_each_column(tmp_path):
    """Each page is read as its left half and then its right, by pdftotext -layout."""
    calls = []

    def run(args, **kw):
        """Record the call; answer with its crop."""
        calls.append(args)
        return subprocess.CompletedProcess(args, 0, stdout=f"p{args[3]}x{args[7]}\n")

    assert media_guide.text(tmp_path / "g.pdf", 3, 4, run=run) == "p3x0\np3x306\np4x0\np4x306\n"
    assert calls[0] == ["pdftotext", "-layout", "-f", "3", "-l", "3", "-x", "0", "-y", "0", "-W", "306", "-H", "792",
                        str(tmp_path / "g.pdf"), "-"]  # fmt: skip


def test_fetch_once_and_only_a_pdf(tmp_path):
    """The PDF is fetched unless cached, under its own name; something else stops the run."""
    url = "https://static.example.com/pdf/Guide.pdf?x=1"
    assert media_guide.pdf_path(tmp_path, url) == tmp_path / "Guide.pdf"
    logs = []
    assert media_guide.fetch(tmp_path, url, opener=lambda r, timeout: Response(b"%PDF-1.7 ..."), log=logs.append)
    assert (tmp_path / "Guide.pdf").read_bytes() == b"%PDF-1.7 ..." and len(logs) == 1
    assert not media_guide.fetch(tmp_path, url, opener=None)
    with pytest.raises(SystemExit, match="not a PDF"):
        media_guide.fetch(tmp_path, "https://x/Other.pdf", opener=lambda r, timeout: Response(b"<html>"))
    assert not (tmp_path / "Other.pdf").exists()


COLUMNS = """\
MISSISSIPPI STATE WOMEN\u2019S BASKETBALL
2016-17 (9-3, 2-1)
NATIONAL FINALIST
HEAD COACH: Vic Schaefer
DATE OPPONENT MSU/OPP\t\tRESULTS
11/11 (1) vs. Villanova 10/- W 108-62
2/2 not a game before its heading
MAINE TIPOFF TOURNAMENT (BANGOR,
MAINE)
11/12 (1) at Maine 10/- W 87-43
11/13 (2) vs Tulane -22/- W 66-49
11/20 Texas 10/8 W 79-68
12/3 at Iowa State * 6/- W (OT) 85-81
12/9 Kentucky * L 75-78 (2 OT)
12/10 at LSU * -/5 W 59-74
2025-26 MISSISSIPPI STATE WOMEN\u2019S BASKETBALL RECORD BOOK
RAINBOW WAHINE SHOWDOWN (HONOLULU, HA-
WAII)
12/11 (3) Saint Peter\u2019s 7/- W 66-41 (20T)
SEC TOURNAMENT (GREENVILLE, S.C.)
3/3 (6) vs. LSU 7 6/- W 78-61
3/4 vs. South Carolina 1 6/5 L 49-59
* - SEC Game
1 - Cross Insurance Center in Bangor, Maine
2018-19 (1-0, 0-0)
DATE OPPONENT MSU/OPP RESULTS
11/9 Grambling -/- W 70-50
"""


def test_parse_columns_reads_every_line():
    """Sides, footnotes, seeds, rankings, overtimes, conference marks, wrapped headings and the W/L typo are read."""
    seasons, problems = media_guide.parse_columns("2/1 Nobody W 1-0\n" + COLUMNS)
    assert sorted(seasons) == [2016, 2018]
    assert problems == ["Media guide 2016-17: its games give 7-3, its header 9-3; a game line wasn't read."]
    season = seasons[2016]
    rows = [(g["date"], g["side"], g["neutral"], g["opponent"], g["points_for"], g["points_against"], g["overtimes"],
             g["conference_game"]) for g in season["games"]]  # fmt: skip
    assert rows == [
        (date(2016, 11, 11), "away", True, "Villanova", 108, 62, 0, False),
        (date(2016, 11, 12), "away", False, "Maine", 87, 43, 0, False),
        (date(2016, 11, 13), "away", True, "Tulane", 66, 49, 0, False),
        (date(2016, 11, 20), "home", False, "Texas", 79, 68, 0, False),
        (date(2016, 12, 3), "away", False, "Iowa State", 85, 81, 1, True),
        (date(2016, 12, 9), "home", False, "Kentucky", 75, 78, 2, True),
        (date(2016, 12, 10), "away", False, "LSU", 59, 74, 0, True),
        (date(2016, 12, 11), "home", False, "Saint Peter's", 66, 41, 2, False),
        (date(2017, 3, 3), "away", True, "LSU", 78, 61, 0, False),
        (date(2017, 3, 4), "away", True, "South Carolina", 49, 59, 0, False),
    ]
    headings = [g["heading"] for g in season["games"]]
    assert headings == [None, "MAINE TIPOFF TOURNAMENT (BANGOR, MAINE)", None, None, None, None, None,
                        "RAINBOW WAHINE SHOWDOWN (HONOLULU, HAWAII)", *["SEC TOURNAMENT (GREENVILLE, S.C.)"] * 2]  # fmt: skip
    assert [g["postseason"] for g in season["games"]] == [False] * 8 + [True] * 2
    assert season["notes"] == ["Media guide 2016-17: 2016-12-10 LSU reads W 59-74; the score decides."]
    assert (season["label"], season["record"]) == ("2016-17", (9, 3))
    assert seasons[2018]["games"][0]["opponent"] == "Grambling"


def test_columns_split_a_page_at_each_date_line(tmp_path):
    """Words become lines column by column, a column starting at each DATE OPPONENT line's x."""
    page = [
        (40, 10, "2016-17"), (300, 10, "2017-18"),
        (36, 20, "DATE"), (60, 20, "OPPONENT"), (296, 20, "DATE"), (320, 20, "OPPONENT"),
        (40, 31, "11/11"), (70, 30, "Villanova"), (310, 30, "11/10"), (340, 31, "Virginia"),
    ]  # fmt: skip
    assert media_guide.columns(page) == [
        "2016-17", "DATE OPPONENT", "11/11 Villanova", "2017-18", "DATE OPPONENT", "11/10 Virginia",
    ]  # fmt: skip
    assert media_guide.columns([(5, 5, "alone")]) == ["alone"]
    bbox = '<word xMin="36.5" yMin="20.0" xMax="50" yMax="30">A&amp;M</word>\n'

    def run(args, **kw):
        """Answer pdftotext -bbox with one word per page."""
        return subprocess.CompletedProcess(args, 0, stdout=bbox)

    assert media_guide.words(tmp_path / "g.pdf", 1, run=run) == [(36.5, 20.0, "A&M")]
    assert media_guide.column_text(tmp_path / "g.pdf", 1, 2, run=run) == "A&M\nA&M"


RECORD_BOOK = """\
Mississippi State Baseball
1958 1-0-1
3/39 at LSU * 3-7 W --
-- TULANE 2-2 T (7)
2013 5-1 (2-0 SEC)
SEC Tournament Champions
Head Coach: John Cohen | Interim Head Coach: X
2 /20 #4 RHODE ISLAND 9-0 W 9
3/2 LIPSCOMB - 1 4-3 W
3/2 LIPSCOMB-2 12-4 W 7
Played in Pearl, Miss.
3/5 vs. Southern Miss. 10-9 L 9
5/1* at Alabama * 8-5 W 9
86
SEC Tournament (Hoover, Ala.)
5/22 ST. JOHN\u2019S * 2-1 W (17)
"""


def test_parse_record_book_reads_every_line():
    """Seasons with ties, odd dates, doubleheaders, headings and innings; a wrong letter is a note, a wrong record a problem."""
    seasons, problems = media_guide.parse_record_book(RECORD_BOOK)
    assert problems == ["Record book 1958: its games give 0-1-1, its header 1-0-1; a game line wasn't read.",
                        "Record book 2013: its games give 6-0-0, its header 5-1-0; a game line wasn't read."]  # fmt: skip
    old = seasons[1958]
    assert (old["conference_record"], old["coach"], [g["date"] for g in old["games"]]) == (None, None, [None, None])
    assert [g["innings"] for g in old["games"]] == [None, 7]
    s = seasons[2013]
    assert (s["record"], s["conference_record"]) == ((5, 1, 0), (2, 0, 0))
    assert s["coach"] == "John Cohen | Interim Head Coach: X" and len(s["notes"]) == 1 and "10-9 L" in s["notes"][0]
    rhode, one, two, usm, bama, johns = s["games"]
    assert (str(rhode["date"]), rhode["opponent"], rhode["heading"]) == ("2013-02-20", "RHODE ISLAND", None)
    assert (one["game_of_day"], one["innings"], two["game_of_day"], two["opponent"]) == (1, None, 2, "LIPSCOMB")
    assert (usm["neutral"], usm["heading"], usm["postseason"]) == (True, "Played in Pearl, Miss.", False)
    assert (bama["side"], bama["conference_game"], bama["heading"]) == ("away", True, None)
    assert (johns["opponent"], johns["innings"], johns["side"], johns["postseason"]) == ("ST. JOHN'S", 17, "home", True)


def test_date_columns_split_a_page_where_dates_line_up(tmp_path):
    """Three or more dates that line up begin a column; stray dates and pages without dates don't."""
    page = [(10, 5, "2013"), (300, 5, "2014"), (200, 40, "1/1")]
    for i in range(3):
        page += [(40, 10 * i + 10, f"3/{i + 1}"), (70, 10 * i + 10, "LSU"), (310, 10 * i + 10, f"4/{i + 1}")]
    assert media_guide.date_columns(page) == [
        "2013", "3/1 LSU", "3/2 LSU", "3/3 LSU", "1/1", "2014", "4/1", "4/2", "4/3",
    ]  # fmt: skip
    assert media_guide.date_columns([(5, 5, "alone")]) == ["alone"]
    bbox = '<word xMin="36.5" yMin="20.0" xMax="50" yMax="30">LSU</word>\n'
    run = lambda args, **kw: subprocess.CompletedProcess(args, 0, stdout=bbox)  # noqa: E731
    assert media_guide.record_book_text(tmp_path / "g.pdf", 1, 2, run=run) == "LSU\nLSU"


YEARLY = """\
9 2026 Example
2023
Record: 3-1; Home: 1-1; Away: 1-0; Neutral:
1-0; Sun Belt Conference: 1-0 (Second; SBC
Tournament Champs)
Coach Scott Berry; 14th year
Date Opponent\tSite Streak Score
2-17 LIBERTY\tUSM-PTP W1 3-0
2-27 vs. Nicholls State\tBiloxi, Miss. L1 5-6 (10)
3-17 *Texas State\tSan Marcos, Texas W1 4-2
Sun Belt\tConference Tournament
Riverfront Stadium,\tMontgomery, Ala.
5-24 Troy\tMontgomery, Ala. L2 7-1
2024
no record here
Date Opponent\tSite
2-17 LIBERTY\tUSM-PTP W1 3-0
2025
Record: 2-0
Coach Christian Ostrander, 2nd year
Date Opponent
2-17 ST. JOHN\u2019S\tUSM-PTP 3-0
"""


def test_parse_yearly_reads_every_line():
    """Sites give the sides, a heading the postseason; a wrong letter is a note, a wrong record a problem."""
    seasons, problems = media_guide.parse_yearly(YEARLY)
    assert sorted(seasons) == [2023, 2025]
    assert problems == ["Record book 2025: its games give 1-0-0, its header 2-0-0; a game line wasn't read."]
    s = seasons[2023]
    assert (s["record"], s["conference_record"], s["coach"]) == ((3, 1, 0), (1, 0, 0), "Scott Berry")
    liberty, nicholls, texas, troy = s["games"]
    assert (str(liberty["date"]), liberty["side"], liberty["opponent"], liberty["innings"]) == (
        "2023-02-17", "home", "LIBERTY", None,
    )  # fmt: skip
    assert (nicholls["neutral"], nicholls["opponent"], nicholls["innings"]) == (True, "Nicholls State", 10)
    assert (texas["side"], texas["conference_game"], texas["opponent"]) == ("away", True, "Texas State")
    assert (troy["postseason"], troy["conference_game"], troy["heading"]) == (
        True,
        False,
        "Sun Belt Conference Tournament",
    )
    assert len(s["notes"]) == 1 and "5-24 Troy" in s["notes"][0]
    assert seasons[2025]["games"][0]["opponent"] == "ST. JOHN'S" and seasons[2025]["conference_record"] is None


def test_yearly_lines_split_columns_at_each_record(tmp_path):
    """A column starts at each `Record:`, a tab where its site begins; a page with none gives nothing."""
    page = [
        (36, 5, "Record:"), (60, 5, "1-0"), (220, 5, "Record:"), (404, 5, "All-Time"),
        (36, 20, "2-17"), (60, 21, "TROY"), (119, 20, "USM-PTP"), (201, 20, "3-0"), (220, 20, "2-18"), (404, 20, "Big"),
    ]  # fmt: skip
    assert media_guide.yearly_lines(page) == [
        "Record: 1-0",
        "2-17 TROY\tUSM-PTP 3-0",
        "Record:",
        "2-18",
        "All-Time",
        "Big",
    ]
    assert media_guide.yearly_lines([(36, 5, "x")]) == []
    bbox = '<word xMin="36" yMin="20.0" xMax="50" yMax="30">Record:</word>\n'
    run = lambda args, **kw: subprocess.CompletedProcess(args, 0, stdout=bbox)  # noqa: E731
    assert media_guide.yearly_text(tmp_path / "g.pdf", 1, 2, run=run) == "Record:\nRecord:"


ANNUAL = """\
RECORD BOOK | PROGRAM HISTORY
2020 3-1
Home: 2-0 | Away: 0-1 | Neutral: 1-0
Head Coach: Samantha Ricketts
DATE OPPONENT MSU RANK RESULT
Feb. 7 ! vs. #7/8 Duke 24/25 W, 3-1 (8)
Feb. 7 ! vs. U.S. Olympic Team (Exh.) --/RV L, 0-4
Feb. 12 SAMFORD-1 --/RV W, 16-2 (5)
Feb. 12 SAMFORD-2 --/RV W, 2-1
April 9 No. 15/16 at South Alabama --/-- L. 2-3
! - NFCA Leadoff Classic (Clearwater, Fla.)
2021 2-1 (1-0 SEC)
NCAA REGIONAL
Home: 1-0 | Away: 0-1 | Neutral: 1-0
Head Coach: Samantha Ricketts
Mar. 8 * No. 5/5 FLORIDA RV/RV W, 1-0
May 13 @ vs. Missouri* --/RV L, 0-9 (6)
May 21 ^ vs. Boston University RV/RV W, 3-1
July 1 $ TROY --/-- W, 2-0
@ - SEC Tournament (Tuscaloosa, Ala.)
^ - NCAA Stillwater Regional (Stillwater, Okla.)
* - Southeastern Conference Game
"""


def test_parse_annual_reads_every_line():
    """Marks are read from the key under the games, an exhibition is left out, and the score follows the result."""
    seasons, problems = media_guide.parse_annual(ANNUAL)
    assert problems == [
        "Record book 2021: the mark '$' of None isn't explained.",
        "Record book 2021: its games give 3-1-0, its header 2-1-0; a game line wasn't read.",
    ]
    short, full = seasons[2020], seasons[2021]
    assert (short["record"], short["conference_record"], short["coach"]) == ((3, 1, 0), None, "Samantha Ricketts")
    duke, first, second, alabama = short["games"]
    assert (str(duke["date"]), duke["opponent"], duke["neutral"], duke["innings"]) == ("2020-02-07", "Duke", True, 8)
    assert (duke["heading"], duke["postseason"]) == ("NFCA Leadoff Classic (Clearwater, Fla.)", False)
    assert [(g["opponent"], g["side"], g["game_of_day"]) for g in (first, second)] == [
        ("SAMFORD", "home", 1),
        ("SAMFORD", "home", 2),
    ]
    assert (alabama["side"], alabama["opponent"], alabama["points_for"], alabama["points_against"]) == (
        "away", "South Alabama", 2, 3,
    )  # fmt: skip
    assert len(short["notes"]) == 1 and "was an exhibition" in short["notes"][0]
    florida, missouri, boston, _ = full["games"]
    assert (florida["conference_game"], florida["opponent"], full["conference_record"]) == (True, "FLORIDA", (1, 0, 0))
    assert (missouri["opponent"], missouri["postseason"], boston["postseason"]) == ("Missouri", True, True)
    assert full["notes"] == [
        "Record book 2021: its games are 2-0, 0-0, 1-1 at home, away and neutral, its header 1-0, 0-1, 1-0."
    ]


RESULTS = """\
RESULTS
Date Opponent Score Inns Overall SEC Pitcher of record
1 Feb 06, 2026 vs Wichita State W 5-2 (8) 1-0-0 0-0-0 P. Goold (W 2-0)
Mar 10, 2026 SOUTHEAST MISSOURI-1 W 9-0 5 2-0-0 0-0-0 L. Ammon (W 7-0)
* Apr 04, 2025 at #5 Florida L 4-5 7 2-1-0 0-1-0 P. Goold (L 13-6)
2 May 15, 2026 vs Saint Mary's (CA) W 3-2 7 3-1-0 0-1-0 A. Faircloth (W 14-7)
1 = Getterman Classic (Waco, Texas)
2 = NCAA Eugene Regional (Eugene, Ore.)
"""


def test_parse_results_reads_one_season():
    """The season is the first game's year, whatever a later row says, and its record is the last row's."""
    seasons, problems = media_guide.parse_results("1 = a key before any game\n" + RESULTS)
    assert problems == [] and list(seasons) == [2026]
    s = seasons[2026]
    assert (s["record"], s["conference_record"], s["coach"]) == ((3, 1, 0), (0, 1, 0), None)
    wichita, missouri, florida, marys = s["games"]
    assert (wichita["innings"], wichita["heading"]) == (8, "Getterman Classic (Waco, Texas)")
    assert (missouri["opponent"], missouri["game_of_day"], missouri["side"]) == ("SOUTHEAST MISSOURI", 1, "home")
    assert (str(florida["date"]), florida["conference_game"], florida["side"]) == ("2026-04-04", True, "away")
    assert (marys["opponent"], marys["postseason"]) == ("Saint Mary's (CA)", True)


def test_softball_text_comes_by_column_and_by_line(tmp_path):
    """The record book's columns start at each `DATE OPPONENT` line; the notes' lines are single-spaced."""
    bbox = "".join(
        f'<word xMin="{x}" yMin="{y}" xMax="0" yMax="0">{t}</word>\n'
        for x, y, t in ((36, 5, "2014"), (300, 5, "2015"), (36, 9, "DATE\t"), (60, 9, "OPPONENT"), (80, 9, "\t"),
                        (300, 9, "DATE"), (330, 9, "OPPONENT"))
    )  # fmt: skip
    run = lambda args, **kw: subprocess.CompletedProcess(args, 0, stdout=bbox)  # noqa: E731
    assert media_guide.annual_text(tmp_path / "g.pdf", 1, 1, run=run) == "2014\nDATE OPPONENT\n2015\nDATE OPPONENT"
    run = lambda args, **kw: subprocess.CompletedProcess(args, 0, stdout="  a   b\n c ")  # noqa: E731
    assert media_guide.results_text(tmp_path / "g.pdf", 1, 1, run=run) == "a b\nc"


SOCCER = """\
Aug. 1 at Nowhere -- W, 1-0
2018 1-1-0 (0-0-0 SEC)
Home: 1-1-0 | Away: 0-0-0 | Neutral: 0-0-0
Head Coach: Tom Anagnost
Aug. 16 SOUTHERN MISS -- W, 3-0
Nov. 9 ! LIPSCOMB -- L, 0-1 (2OT)
! - NCAA Tournament First Round (Starkville, Miss.)
2020 (COVID-19)^ 1-0-3 (1-0-2 SEC)
SEC TOURNAMENT
Home: 2-0-1 | Away: 0-0-1 | Neutral: 0-0-1
Head Coach: James Armstrong
DATE OPPONENT MSU RANK RESULT
Sept. 18 * at Auburn -- T, 1-1 (2OT)
Oct. 4 * No. 1 ARKANSAS 7 W, 1-0 (OT)
Oct. 31 @ vs. No. 24 Alabama 18 T, 1-1 (2OT
MSU Adv., 2-0 PKs)
Feb. 28 LOUISIANA -- T, 0-0 (20T)
@ - SEC Tournament (Orange Beach, Ala.)
* - Southeastern Conference Match
"""


def test_parse_soccer_reads_every_line():
    """Overtimes, a shootout on the next line, a spring match in the next year, and what the headers don't match."""
    seasons, problems = media_guide.parse_soccer("MSU Adv., 9-0 PKs\n" + SOCCER)
    assert problems == [] and list(seasons) == [2018, 2020]
    first, covid = seasons[2018], seasons[2020]
    assert (first["record"], first["conference_record"], first["coach"]) == ((1, 1, 0), (0, 0, 0), "Tom Anagnost")
    assert first["notes"] == [] and first["games"][1]["postseason"] and first["games"][1]["overtimes"] == 2
    auburn, arkansas, alabama, louisiana = covid["games"]
    assert (auburn["side"], auburn["conference_game"], auburn["overtimes"], auburn["shootout"]) == (
        "away",
        True,
        2,
        None,
    )
    assert (arkansas["opponent"], arkansas["side"], arkansas["overtimes"]) == ("ARKANSAS", "home", 1)
    assert (alabama["neutral"], alabama["shootout"], alabama["heading"]) == (
        True, (2, 0), "SEC Tournament (Orange Beach, Ala.)",
    )  # fmt: skip
    assert (str(louisiana["date"]), louisiana["overtimes"], louisiana["innings"]) == ("2021-02-28", 2, None)
    assert covid["notes"] == [
        "Record book 2020: its games are (1, 0, 1, 0, 0, 1, 0, 0, 1) at home, away and neutral, "
        "its header (2, 0, 1, 0, 0, 1, 0, 0, 1).",
        "2020: its matches marked as SEC ones are (1, 0, 1), its record (1, 0, 2).",
    ]


def test_parse_soccer_results_reads_the_last_season():
    """The record is the last row's, a star a conference match and `vs` a neutral one, the SEC Tournament's."""
    text = """\
    Date Opponent Score Overall Conf Att. Goals Scored
    08/21/2025 Jacksonville St. W 3-0 1-0-0 0-0-0 685 Main, Zoe
    Schoefberger, Naila
    * 09/18/2025 at Texas L 0-3 1-1-0 0-1-0 687 -
    11/02/2025 vs Oklahoma W 1-0 2-1-0 0-1-0 1045 Borman, Tatum
    """
    seasons, problems = media_guide.parse_soccer_results(text)
    assert problems == [] and list(seasons) == [2025] and seasons[2025]["notes"] == []
    assert (seasons[2025]["record"], seasons[2025]["conference_record"]) == ((2, 1, 0), (0, 1, 0))
    jacksonville, texas, oklahoma = seasons[2025]["games"]
    assert (jacksonville["side"], jacksonville["postseason"], jacksonville["points_for"]) == ("home", False, 3)
    assert (texas["side"], texas["conference_game"], texas["points_against"]) == ("away", True, 3)
    assert (oklahoma["neutral"], oklahoma["postseason"]) == (True, True)


VOLLEYBALL = """\
Overall Conference Home Away Neutral
1 - 1 1-1 1-0 0-1 0-0
Date Opponent Score Score-by-set Att.
Kills 662 732 * 11/01/2026 LSU W 3-2 25-21,25-20,20-25,22-25,15-10 1067
* 10/02/2026 at Texas L 0-3 16-25,21-25,19-25 4088
Overall Conference Home Away Neutral
1 - 0 0-0 0-0 0-0 1-0
Attack Pct .258 .175 08/28/2026 vs Georgia St. W 3-0 25-20,25-21,25-22 68
"""


def test_parse_volleyball_adds_up_its_pages():
    """A conference page and the rest make one season, in order, with its record; a match is read beside other text."""
    seasons, problems = media_guide.parse_volleyball(VOLLEYBALL)
    assert problems == [] and list(seasons) == [2026] and seasons[2026]["notes"] == []
    assert (seasons[2026]["record"], seasons[2026]["conference_record"]) == ((2, 1, 0), (1, 1, 0))
    georgia, texas, lsu = seasons[2026]["games"]
    assert (georgia["opponent"], georgia["neutral"], georgia["conference_game"]) == ("Georgia St.", True, False)
    assert (texas["side"], texas["points_for"], texas["points_against"]) == ("away", 0, 3)
    assert (lsu["side"], lsu["conference_game"], lsu["points_against"], lsu["innings"]) == ("home", True, 2, None)
    assert (lsu["heading"], lsu["postseason"]) == (None, False)


def test_parse_volleyball_lists_what_does_not_add_up():
    """Sets that don't give the score, a result that doesn't, and matches that don't give the record are problems."""
    for old, new in (("W 3-2", "W 3-1"), ("L 0-3", "W 0-3")):
        problems = media_guide.parse_volleyball(VOLLEYBALL.replace(old, new))[1]
        assert len(problems) == 1 and "but its sets are" in problems[0]
    [problem] = media_guide.parse_volleyball(VOLLEYBALL.replace("vs Georgia", "Georgia"))[1]
    assert problem.startswith("Statistics 2026: its matches give [2, 1, 1, 1, 2, 0, 0, 1, 0, 0]")
    assert media_guide.parse_volleyball("nothing here") == ({}, [])


def test_parse_soccer_schedule_reads_a_column_beside_other_text():
    """Each match is read from the end of its line, and its number explained by the line under that number."""
    text = """\
    MISSISSIPPI STATE (2-1-2, 0-0-1 SEC) AT #6/3 NOTRE DAME (11-2-6, 8-1-1 ACC) 2026 SCHEDULE & RECORD
    HEAD COACH AUGUST (2-1-0)
    Career Record: 165-83-44 (15th Year) 5 #21/16 MEMPHIS (Exh.)
    12 SOUTH ALABAMA SEC Network+ W, 3-0
    6 Goals, 33 Shots, .182 SH% 16 at UAB ESPN+ L, 1-2
    20 ARKANSAS STATE SEC Network+ CANCELED
    18 at #21/24 Auburn * SEC Network+ T, 0-0
    NOVEMBER (1-0-1)
    8 vs. Texas 1 SEC Network T, 0-0 (2OT)
    LAST TIME OUT Elim. on PKs, 4-5
    the first 10 minutes 20 SAMFORD 2 ESPN+ W, 2-0
    history. 1
    SEC Tournament (Pensacola, Fla.)
    Alabama. 2
    NCAA Tournament (Starkville, Miss.)
    """
    seasons, problems = media_guide.parse_soccer_schedule(text)
    assert problems == [] and seasons[2026]["notes"] == [] and seasons[2026]["coach"] is None
    south, uab, auburn, texas, samford = seasons[2026]["games"]
    assert (str(south["date"]), south["opponent"], south["side"]) == ("2026-08-12", "SOUTH ALABAMA", "home")
    assert (uab["opponent"], uab["side"], uab["points_for"]) == ("UAB", "away", 1)
    assert (auburn["opponent"], auburn["conference_game"], auburn["postseason"]) == ("Auburn", True, False)
    assert (str(texas["date"]), texas["neutral"], texas["overtimes"], texas["shootout"]) == (
        "2026-11-08",
        True,
        2,
        (4, 5),
    )
    assert (samford["heading"], samford["postseason"]) == ("NCAA Tournament (Starkville, Miss.)", True)
    assert media_guide.parse_soccer_schedule("nothing here") == ({}, [])
