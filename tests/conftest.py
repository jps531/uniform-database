"""Shared fixtures: a throwaway project on a copy of the real configs, the real configs themselves, and small configs.

Tests never touch the repository's own tree or the iCloud artwork. Each one
that needs files gets `project`: a temporary directory holding a COPY of the
real configs/ and a link to scripts/, and draws whatever artwork it needs
with `helpers.art()` under that project's artwork root, `assets` (its
assets/ folder). Sizes come from the real configs (`cfg`), so a test
exercises the same canvases, profiles and eras the pipeline does.

Plain helpers (artwork, lookups, config overrides) are in helpers.py; this
file holds fixtures only.
"""

import os
import uuid
from pathlib import Path

import pytest
import yaml
from helpers import REPO, assets_of, make_project, small_configs


@pytest.fixture(scope="session")
def cfg() -> dict:
    """The real configs/canvas_definitions.yaml."""
    return yaml.safe_load((REPO / "configs" / "canvas_definitions.yaml").read_text())


@pytest.fixture(scope="session")
def templates() -> list:
    """The real view templates from configs/view_templates.yaml."""
    return yaml.safe_load((REPO / "configs" / "view_templates.yaml").read_text())["templates"]


@pytest.fixture
def project(tmp_path, monkeypatch) -> Path:
    """A throwaway project root (see helpers.make_project), with the cwd set to it."""
    root = make_project(tmp_path / "project")
    monkeypatch.chdir(root)
    return root


@pytest.fixture
def assets(project) -> Path:
    """The throwaway project's artwork root, assets/ (helpers.assets_of): sport trees, Marks/, Venues/ and temp/ go here."""
    return assets_of(project)


@pytest.fixture
def small(project) -> dict:
    """The test project switched to scaled-down helmet and venue configs (helpers.small_configs); returns the cfg."""
    return small_configs(project)


@pytest.fixture
def database(monkeypatch):
    """A new database on TEST_DATABASE_URL's server with every migration applied; yields its URL and drops it."""
    server = os.environ.get("TEST_DATABASE_URL")
    if not server:
        pytest.skip("TEST_DATABASE_URL is not set")
    import psycopg
    from psycopg.conninfo import conninfo_to_dict, make_conninfo

    name = f"test_{uuid.uuid4().hex[:12]}"
    with psycopg.connect(server, autocommit=True) as admin:
        admin.execute(f'CREATE DATABASE "{name}"')
    url = make_conninfo(**{**conninfo_to_dict(server), "dbname": name})
    journal = yaml.safe_load((REPO / "db" / "migrations" / "meta" / "_journal.json").read_text())
    with psycopg.connect(url, autocommit=True) as conn:
        for entry in journal["entries"]:
            sql = (REPO / "db" / "migrations" / f"{entry['tag']}.sql").read_text()
            for statement in sql.split("--> statement-breakpoint"):
                conn.execute(statement)
    monkeypatch.setenv("DATABASE_URL", url)
    yield url
    with psycopg.connect(server, autocommit=True) as admin:
        admin.execute(f'DROP DATABASE "{name}" WITH (FORCE)')
