"""Tests for scripts/migration/migrate_logos.py: guessing a plan from staging folders, and applying it."""

import csv

import migrate_logos
import pytest
from helpers import main, override_configs

REGISTRY = {
    "teams": {
        "Ole Miss": None,
        "Columbia": {"aliases": ["Colubmia"]},
        "Columbia Lions": {"aliases": ["Columbia"]},
        "Texas A&M": {"aliases": ["Texas AM"]},
        "Jacksonville State": None,
        "Mississippi College": None,
    }
}


@pytest.fixture
def staged(project, assets):
    """A project with the small registry and a staging folder laid out like temp/Logos."""
    override_configs(project, {"teams.yaml": REGISTRY})
    files = {
        "FBS/Ole Miss.png": b"om",
        "FBS/Inverse/Ole Miss.png": b"om-inv",
        "FBS/Inverse/Ole Miss 2.png": b"om2-inv",
        "FBS/Baseball/Ole Miss M.png": b"m",
        "FBS/Baseball/Inverse/Ole Miss M.png": b"m-inv",
        "FBS/Baseball/Ole Miss UM.png": b"um",
        "FCS/Columbia.png": b"lions",
        "HS/Columbia.png": b"wildcats",
        "FBS/Texas AM.png": b"tamu",
        "FBS/Jacksonville State.png": b"jsu",
        "FCS/Jacksonville State.png": b"jsu",
        "D-II/Alternate/Mississippi College Mascot.png": b"mascot",
        "D-II/Archive/Mississippi College MC.png": b"mc",
        "D-II/Mississippi College.png": b"mc-now",
        "FBS/Nobody.png": b"?",
        "FBS/.hidden.png": b"x",
        "top.png": b"t",
    }
    for rel, data in files.items():
        p = assets / "temp/Logos" / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
    return project


def plan_rows(path) -> dict:
    """The plan at `path`, keyed by source file relative to temp/Logos."""
    with path.open(newline="") as fh:
        return {r["source"].removeprefix("temp/Logos/"): r for r in csv.DictReader(fh, delimiter="\t")}


def write_rows(path, rows) -> None:
    """Write plan rows back after a test edits them."""
    with path.open("w", newline="") as fh:
        w = csv.DictWriter(fh, migrate_logos.COLUMNS, delimiter="\t", lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def test_plan_guesses(staged, monkeypatch):
    """The plan maps names and aliases, reads program, role, view and archive from folders, and pairs sequences."""
    out = main(monkeypatch, migrate_logos, "plan")
    assert "Wrote 16 rows" in out
    assert "no registry team for temp/Logos/FBS/Nobody.png" in out
    rows = plan_rows(staged / "logos_plan.tsv")
    d = {k: r["dest"].removeprefix("Marks/Logos/") for k, r in rows.items()}
    assert d["FBS/Ole Miss.png"] == "Ole Miss/Logos Standard/Athletics Primary A/Athletics Primary A.png"
    assert d["FBS/Inverse/Ole Miss.png"] == "Ole Miss/Logos Inverse/Athletics Primary A/Athletics Primary A.png"
    assert d["FBS/Inverse/Ole Miss 2.png"] == "Ole Miss/Logos Inverse/Athletics Primary B/Athletics Primary B.png"
    assert (
        d["FBS/Baseball/Inverse/Ole Miss M.png"] == "Ole Miss/Logos Inverse/Baseball Primary A/Baseball Primary A.png"
    )
    assert d["FBS/Baseball/Ole Miss UM.png"] == "Ole Miss/Logos Standard/Baseball Primary B/Baseball Primary B.png"
    assert d["FCS/Columbia.png"].startswith("Columbia Lions/")
    assert d["HS/Columbia.png"].startswith("Columbia/")
    assert d["FBS/Texas AM.png"].startswith("Texas A&M/")
    assert d["D-II/Alternate/Mississippi College Mascot.png"] == (
        "Mississippi College/Logos Standard/Athletics Secondary/Athletics Secondary.png"
    )
    assert d["D-II/Mississippi College.png"].endswith("Athletics Primary A.png")
    assert d["D-II/Archive/Mississippi College MC.png"].endswith("Athletics Primary B.png")
    assert rows["D-II/Archive/Mississippi College MC.png"]["archived"] == "yes"
    assert rows["FBS/Baseball/Ole Miss M.png"]["variant"] == "M"
    assert rows["top.png"]["level"] == ""
    assert rows["FBS/Nobody.png"]["team"] == "?? Nobody"
    assert "FBS/.hidden.png" not in rows


def test_apply(staged, assets, monkeypatch):
    """Dry run first; --apply copies each destination once, then a re-run finds them all there."""
    main(monkeypatch, migrate_logos, "plan")
    plan = staged / "logos_plan.tsv"
    rows = [r for r in plan_rows(plan).values() if not r["team"].startswith("??")]
    rows[0]["year"] = "2009"
    write_rows(plan, rows)
    dry = main(monkeypatch, migrate_logos, "apply", "logos_plan.tsv")
    assert "14 rows: 13 files to copy for 6 teams, 0 already there." in dry
    assert not (assets / "Marks/Logos").exists()
    main(monkeypatch, migrate_logos, "apply", "logos_plan.tsv", "--apply")
    jsu = assets / "Marks/Logos/Jacksonville State/Logos Standard/Athletics Primary/Athletics Primary.png"
    assert jsu.read_bytes() == b"jsu"
    assert len([p for p in (assets / "Marks/Logos").rglob("*.png")]) == 13
    assert any(p.name.startswith("2009 ") for p in (assets / "Marks/Logos").rglob("*.png"))
    assert (assets / "temp/Logos/FBS/Ole Miss.png").exists(), "copies, never moves"
    again = main(monkeypatch, migrate_logos, "apply", "logos_plan.tsv")
    assert "0 files to copy for 0 teams, 13 already there." in again


def test_apply_refuses_bad_plans(staged, assets, monkeypatch, capsys):
    """Bad values, a missing source and two different files for one destination are each reported; nothing is copied."""
    main(monkeypatch, migrate_logos, "plan")
    plan = staged / "logos_plan.tsv"
    rows = list(plan_rows(plan).values())
    by = {r["source"].removeprefix("temp/Logos/"): r for r in rows}
    by["FBS/Ole Miss.png"].update(program="Hockey", role="Captain", view="Dark", sequence="a", year="09")
    by["FBS/Inverse/Ole Miss 2.png"]["sequence"] = "A"
    by["FBS/Texas AM.png"]["source"] = "temp/Logos/FBS/Gone.png"
    write_rows(plan, rows)
    with pytest.raises(SystemExit, match="9 problems: fix the plan"):
        main(monkeypatch, migrate_logos, "apply", "logos_plan.tsv", "--apply")
    assert not (assets / "Marks/Logos").exists()
    out = capsys.readouterr().out
    for text in (
        "team '?? Nobody' is not in configs/teams.yaml",
        "program 'Hockey' is not one of",
        "role 'Captain' is not one of Primary, Secondary, Tertiary",
        "view 'Dark' is not one of Standard, Inverse",
        "sequence 'a' is not one capital letter",
        "year '09' is not four digits",
        "(temp/Logos/FBS/Gone.png): no such file",
        "Marks/Logos/Ole Miss/Logos Inverse/Athletics Primary A/Athletics Primary A.png is also",
    ):
        assert text in out, text


def test_apply_blocks_a_different_existing_file(staged, assets, monkeypatch):
    """A destination already holding a different file blocks the whole run."""
    main(monkeypatch, migrate_logos, "plan")
    plan = staged / "logos_plan.tsv"
    write_rows(plan, [r for r in plan_rows(plan).values() if not r["team"].startswith("??")])
    target = assets / "Marks/Logos/Texas A&M/Logos Standard/Athletics Primary/Athletics Primary.png"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"other")
    with pytest.raises(SystemExit, match="1 destinations hold other files: nothing copied"):
        main(monkeypatch, migrate_logos, "apply", "logos_plan.tsv", "--apply")
    assert not (assets / "Marks/Logos/Ole Miss").exists()


def test_missing_inputs(staged, tmp_path, monkeypatch):
    """No staging folder, no plan, and a file that is not a plan each exit with a message."""
    with pytest.raises(SystemExit, match="No folder"):
        main(monkeypatch, migrate_logos, "plan", "--src", "temp/Nowhere")
    with pytest.raises(SystemExit, match="No plan at"):
        main(monkeypatch, migrate_logos, "apply", "missing.tsv")
    (staged / "junk.tsv").write_text("a\tb\n")
    with pytest.raises(SystemExit, match="is not a plan"):
        main(monkeypatch, migrate_logos, "apply", "junk.tsv")


def test_match_team():
    """Longest prefix wins; a name that is also an alias goes to the alias's owner unless it is a high school."""
    teams = {"Arkansas": {"aliases": []}, "Arkansas State": {"aliases": ["Arkanas State"]}}
    assert migrate_logos.match_team("Arkansas State", teams, hs=False) == ("Arkansas State", "")
    assert migrate_logos.match_team("Arkanas State 2", teams, hs=False) == ("Arkansas State", "2")
    assert migrate_logos.match_team("Arkansasville", teams, hs=False) == (None, "Arkansasville")
