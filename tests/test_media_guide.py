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
