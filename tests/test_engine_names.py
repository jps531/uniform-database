"""Tests for scripts/migration/engine_names.py: reading region files, every disagreement, and cloning a local repo."""

import subprocess

import engine_names
import pytest
from helpers import main, override_configs

REGISTRY = {
    "teams": {
        "Raleigh": {"mshs": True},
        "MRA": {"mshs": True, "engine": False},
        "Louisville": None,
        "Louisville Cardinals": {"aliases": ["Louisville"]},
        "Alabama": None,
    }
}
CSV = "school,class,region,note\nRaleigh,3,6,\nLouisville,4,3,\n  ,1,1,blank\n"


def regions(path, text: str = CSV, name: str = "2025-27.csv"):
    """A region folder at `path` holding one CSV of `text`; returns the folder."""
    path.mkdir(parents=True, exist_ok=True)
    (path / name).write_text(text, encoding="utf-8")
    return path


@pytest.fixture
def teams(project):
    """The project with the small registry above in place of the real one."""
    override_configs(project, {"teams.yaml": REGISTRY})
    return project


def test_engine_schools(tmp_path):
    """Every CSV's school column, stripped, blanks dropped."""
    d = regions(tmp_path / "r")
    regions(d, "school\nTaylorsville\n", "2023-25.csv")
    assert engine_names.engine_schools(d) == {"Raleigh", "Louisville", "Taylorsville"}


def test_engine_schools_refuses(tmp_path):
    """No CSVs, or a CSV without a school column, exits."""
    with pytest.raises(SystemExit, match="No region CSVs"):
        engine_names.engine_schools(tmp_path)
    with pytest.raises(SystemExit, match="no `school` column"):
        engine_names.engine_schools(regions(tmp_path / "r", "name\nRaleigh\n"))


def test_problems():
    """Each disagreement is reported once, sorted; agreeing teams are not."""
    t = {
        "Raleigh": {"mshs": True, "engine": True},
        "Gone": {"mshs": True, "engine": True},
        "MRA": {"mshs": True, "engine": False},
        "Joined": {"mshs": True, "engine": False},
        "Louisville": {"mshs": False, "engine": True},
        "Alabama": {"mshs": False, "engine": True},
    }
    found = engine_names.problems(t, {"Raleigh", "Joined", "Louisville"})
    assert [line.split(":")[0] for line in found] == ["Gone", "Joined", "Louisville"]
    assert "drop engine: false" in found[1] and "add the mascot" in found[2]


def test_main_local(teams, tmp_path, monkeypatch):
    """With --regions, a registry that agrees passes and prints the counts."""
    d = regions(tmp_path / "r", "school\nRaleigh\n")
    out = main(monkeypatch, engine_names, "--regions", str(d))
    assert "2 Mississippi high schools in the registry, 1 schools" in out


def test_main_fails(teams, tmp_path, monkeypatch, capsys):
    """A disagreement is printed and exits 1."""
    with pytest.raises(SystemExit, match="1 problems"):
        main(monkeypatch, engine_names, "--regions", str(regions(tmp_path / "r")))
    assert "Louisville: the engine has a school" in capsys.readouterr().out


def test_main_clones(teams, tmp_path, monkeypatch):
    """Without --regions, the region files come from a shallow, sparse clone of --repo."""
    repo = tmp_path / "engine"
    regions(repo / engine_names.REGIONS, "school\nRaleigh\n")
    (repo / "README.md").write_text("not needed\n")
    git = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run([*git, "add", "."], check=True)
    subprocess.run([*git, "commit", "-q", "-m", "regions"], check=True)
    out = main(monkeypatch, engine_names, "--repo", repo.as_uri())
    assert "1 schools in the engine's region files" in out
