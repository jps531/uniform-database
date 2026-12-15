#!/usr/bin/env python3
"""
Check configs/teams.yaml against the playoff engine's school names.

    uv run scripts/migration/engine_names.py                  # fetch the engine's region files from GitHub
    uv run scripts/migration/engine_names.py --regions DIR    # a local copy (backend/data/regions)

The playoff engine (mshsfootball.com, jps531/ms-hs-football-playoff-engine)
keys each school by its name, and a Mississippi high school's team folder
here takes that name exactly (docs/reference.md, "Team names"). Its schools
are the `school` column of every CSV in its backend/data/regions/, one file
per two-season alignment.

In the registry, `mshs: true` marks a Mississippi high school, and
`engine: false` one the engine does not have (yet). Fails, exit 1, on:

  - an `mshs` team the engine does not have, unless it is `engine: false`;
  - an `engine: false` team the engine now has: drop the `engine: false`;
  - a team not marked `mshs` whose name the engine uses: mark it, or, if it
    is another team, add its mascot ("Louisville Cardinals").

Without --regions, makes a shallow, sparse clone of the engine's default
branch into a temporary folder (git and network access needed). CI runs it
on every pull request, so a school the engine renames fails here until the
registry follows it. Read-only: writes nothing here.
"""

import argparse
import csv
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline"))
from common import add_root_arg, load_teams, root_from  # noqa: E402

ENGINE_REPO = "https://github.com/jps531/ms-hs-football-playoff-engine.git"
REGIONS = "backend/data/regions"


def engine_schools(regions: Path) -> set:
    """Every school named in the `school` column of the region CSVs in `regions`; exits if there are none."""
    files = sorted(regions.glob("*.csv"))
    if not files:
        sys.exit(f"No region CSVs in {regions}.")
    schools = set()
    for f in files:
        with f.open(newline="", encoding="utf-8") as fh:
            reader = csv.DictReader(fh)
            if "school" not in (reader.fieldnames or []):
                sys.exit(f"{f} has no `school` column.")
            schools.update(r["school"].strip() for r in reader if r["school"].strip())
    return schools


def fetch_regions(repo: str, dest: Path) -> Path:
    """A shallow, sparse clone of `repo` into `dest`, holding only its region files; returns their folder."""
    run = ["git", "-c", "advice.detachedHead=false"]
    subprocess.run(
        [*run, "clone", "--quiet", "--depth", "1", "--filter=blob:none", "--sparse", repo, str(dest)],
        check=True,
    )
    subprocess.run([*run, "-C", str(dest), "sparse-checkout", "set", REGIONS], check=True)
    return dest / REGIONS


def problems(teams: dict, schools: set) -> list:
    """What disagrees between the registry and the engine's schools, one line each, sorted."""
    out = []
    for name, t in teams.items():
        if t["mshs"] and t["engine"] and name not in schools:
            out.append(f"{name}: marked mshs, but the engine has no school by this name (or mark it engine: false)")
        elif not t["engine"] and name in schools:
            out.append(f"{name}: marked engine: false, but the engine has it now: drop engine: false")
        elif not t["mshs"] and name in schools:
            out.append(
                f"{name}: the engine has a school by this name: mark it mshs: true, or add the mascot if it is another team"
            )
    return sorted(out)


def main():
    """Compare the registry with the engine's schools and exit 1 on any disagreement."""
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--regions", type=Path, help=f"a local copy of the engine's {REGIONS}; default: clone it")
    ap.add_argument("--repo", default=ENGINE_REPO, help="the engine's git URL, when cloning")
    add_root_arg(ap)
    args = ap.parse_args()
    teams = load_teams(root_from(args))
    with tempfile.TemporaryDirectory() as tmp:
        regions = args.regions or fetch_regions(args.repo, Path(tmp) / "engine")
        schools = engine_schools(regions)
    found = problems(teams, schools)
    marked = sum(t["mshs"] for t in teams.values())
    for line in found:
        print(line)
    print(f"{marked} Mississippi high schools in the registry, {len(schools)} schools in the engine's region files.")
    if found:
        sys.exit(f'{len(found)} problems: see docs/reference.md, "Team names".')


if __name__ == "__main__":
    main()
