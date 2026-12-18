"""Tests for legacy_dump.py: reading mysqldump files without a MySQL server."""

import legacy_dump
import pytest

DUMP = """-- MySQL dump 10.13
CREATE TABLE `game` (
  `gameID` int(11) NOT NULL AUTO_INCREMENT,
  `gameday` date DEFAULT NULL,
  `opponentName` varchar(30) DEFAULT NULL,
  `points_for` int(11) DEFAULT NULL,
  `ratio` float DEFAULT NULL,
  PRIMARY KEY (`gameID`),
  KEY `opp` (`opponentName`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
INSERT INTO `game` VALUES (1,'1995-12-02','St. Andrew\\'s',12,0.5),(2,'2020-11-20','A, B (C)',NULL,-1.25);
INSERT INTO `game` VALUES (3,NULL,'Tab\\there\\\\',0,1);
CREATE TABLE `empty` (
  `id` int(11) NOT NULL
) ENGINE=InnoDB;
"""


def write(folder, schema="raleightabledata", text=DUMP):
    """Write one dump file for `schema` into `folder`; return the folder."""
    (folder / f"dump-{schema}-202612171821.sql").write_text(text)
    return folder


def test_reads_rows_by_column(tmp_path):
    """Rows come back as dicts by column, with escapes undone, NULL as None and numbers typed."""
    tables = legacy_dump.read_schema(write(tmp_path), "raleightabledata")
    assert tables["empty"] == []
    assert tables["game"] == [
        {"gameID": 1, "gameday": "1995-12-02", "opponentName": "St. Andrew's", "points_for": 12, "ratio": 0.5},
        {"gameID": 2, "gameday": "2020-11-20", "opponentName": "A, B (C)", "points_for": None, "ratio": -1.25},
        {"gameID": 3, "gameday": None, "opponentName": "Tab\there\\", "points_for": 0, "ratio": 1},
    ]


def test_columns_skip_keys():
    """Only column lines count, not PRIMARY KEY or KEY lines."""
    assert legacy_dump.columns(DUMP)["game"] == ["gameID", "gameday", "opponentName", "points_for", "ratio"]


def test_one_file_per_schema(tmp_path):
    """No file, or two files, for a schema exits with a message."""
    with pytest.raises(SystemExit, match="found 0"):
        legacy_dump.read_schema(tmp_path, "raleightabledata")
    write(tmp_path)
    (tmp_path / "dump-raleightabledata-202501010000.sql").write_text(DUMP)
    with pytest.raises(SystemExit, match="found 2"):
        legacy_dump.read_schema(tmp_path, "raleightabledata")


def test_row_of_the_wrong_width(tmp_path):
    """A row with more or fewer values than columns exits rather than guess."""
    bad = DUMP.replace("(3,NULL,", "(3,NULL);\nINSERT INTO `game` VALUES (4,NULL,")
    assert bad != DUMP
    with pytest.raises(SystemExit, match="2 values for 5 columns"):
        legacy_dump.read_schema(write(tmp_path, text=bad), "raleightabledata")
