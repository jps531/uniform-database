# Uniform Database

A uniform-tracking archive for Mississippi State athletics and the programs
around it, and the website that will publish it. Hand-drawn uniform pieces
(helmets, jerseys, pants, hats, shorts) are standardized onto fixed canvases,
then composed on demand into full-uniform graphics.

It will replace two legacy sites: **hailstateunisdatabase.com** (game-by-game
uniform records, PHP/MySQL) and **hailstateunis.com** (narrative uniform
history, Weebly).

## Status

| Stage | State |
|---|---|
| Rescue the legacy sites (MySQL dump, Weebly prose, PNG/PSD sources) | done |
| Asset pipeline: 7 sports standardized, 54 composition templates, golden suite clean | done |
| Postgres schema (Drizzle) | done: [docs/schema.md](docs/schema.md) |
| Import the MySQL game-by-game data | under way: Raleigh and Taylorsville football first |
| Upload assets to Cloudflare R2 | planned |
| Next.js site | planned |
| Migrate and retire both legacy sites | planned |

Sports: football, baseball, softball, men's and women's basketball, soccer,
volleyball. Mississippi State has data in all of them; nine other football
programs and a few baseball and softball programs are tracked too. Helmet
marks for 258 football programs and hat marks for 41 baseball programs are
kept separately, for matchup graphics later.

## What's in the repository

Code and configuration, plus one copy of artwork for testing. The working
copy lives in iCloud Drive, with the artwork inside it in `assets/`, which
git ignores. The exception is `golden/fixture/`, a copy of just the artwork
the golden suite uses, so CI can run it.

| Path | What it is |
|---|---|
| `assets/` | The artwork, not tracked: see below |
| `db/` | The Postgres schema (Drizzle) and its migrations: [docs/schema.md](docs/schema.md), drawn in [docs/schema_diagram.md](docs/schema_diagram.md) |
| `configs/` | Everything the pipeline knows, as YAML: canvases and era profiles, the 54 view templates, slots and colorways, and each sport's token vocabulary |
| `scripts/` | The Python asset pipeline, in four folders: `pipeline/` (standardize, crop, compose, and `common.py`, the helpers they all share), `migration/` (bringing new artwork and marks in, and checking it), `golden/` (the golden suite), `publish/` (uploading artwork to the image bucket), `database/` (loading elements, and importing games and what was worn in them, into Postgres) |
| `golden/` | The golden suite's approved plan (`manifest.yaml`, `PLAN.md`), known pairings, and `fixture/`: a copy of the artwork the suite needs, so CI can run it. Renders go to `golden/run/`, which isn't tracked |
| `tests/` | Unit tests for every script (pytest), on synthetic artwork |
| `docs/` | [reference.md](docs/reference.md), the full pipeline reference: naming grammar, invariants, eras and canvases, composition, and the mistakes not to repeat. [golden_suite.md](docs/golden_suite.md), the golden suite and its CI |
| `pyproject.toml`, `uv.lock` | Dependencies, managed with uv, and the ruff config |
| `CLAUDE.md` | The rules AI agents working here must follow, and the full command list. It points into `docs/reference.md` for detail |

Not tracked, but expected in `assets/` when you run anything:
`{Sport}/{Team}/…` (uniform elements), `Marks/` (opponent helmets and hats),
`Venues/` (fields and courts) and `temp/` (staging). Artwork paths given to
a script, like the ones below, are read from `assets/`, wherever you run it
from: `"Football/Mississippi State/Helmets Left"` means
`assets/Football/Mississippi State/Helmets Left`.

## Setup

Install [uv](https://docs.astral.sh/uv/). Then, once, from the project
folder (the one holding `configs/` and `assets/`):

```
uv sync          # Python 3.13 (required) and every dependency, into .venv
```

Run every command below from that same folder. Every script prints its full
options with `--help`, and CLAUDE.md's "Commands" section lists every script
and option.

## Compose a graphic

`compose.py` builds one graphic from a **sport**, a **view** and one
**element per slot**. An element is the name of its folder:
`{first year worn} {colorway} [{design}]`, e.g. `2025 Black` or
`2012 White Egg Bowl`.

```
uv run scripts/pipeline/compose.py --sport football --view full \
    --team "Mississippi State" \
    --helmet "2025 Black" --jersey "2025 Black" --pants "2025 Black" \
    --number 0 \
    --out out/2025-black.png
```

The output goes to `--out`, or `out/composed.png` by default. `--team`
defaults to Mississippi State, `--sport` to `football` and `--view` to
`full`.

**Views.** These are all 54 templates in `configs/view_templates.yaml`.
Pass the sport as written here (`mens_basketball`, not `Men's Basketball`):

| `--sport` | `--view` | slots it takes |
|---|---|---|
| `football` | `full`, `condensed`, `jersey-full`, `pants-full`, `helmets-2`, `helmets-3`, `helmets-4`, `jersey-icon`, `pants-icon`, `icons-horizontal`, `icons-vertical` | `--helmet`, `--jersey`, `--pants` |
| `baseball` | `baseball-full`, `baseball-condensed`, `baseball-tall`, `diamond-jersey`, each also `…-tq`; `diamond-hat`, `diamond-pants` | `--hat`, `--jersey`, `--pants` |
| `softball` | `softball-full`, `softball-condensed`, `softball-tall`, `diamond-jersey`, `diamond-pants` | `--jersey`, `--pants` |
| `mens_basketball` | `mbk-full`, `mbk-condensed`, `mbk-tall`, `mbk-tall-condensed`, `mbk-jersey`, `mbk-shorts` | `--jersey`, `--shorts` |
| `womens_basketball` | the same, `wbk-…` | `--jersey`, `--shorts` |
| `soccer` | `soccer-full`, `soccer-condensed`, `soccer-jersey`, each also `…-ls`; `soccer-shorts`; combos `soccer-combo`, `soccer-combo-ls`, `soccer-condensed-combo` | `--jersey`, `--shorts` (+ `2` forms) |
| `volleyball` | `volleyball-jersey`; combos `volleyball-combo`, `volleyball-condensed-combo-{ss\|ls}-{ss\|ls}` | `--jersey` (+ `--jersey2`) |

A view uses only the slots it needs. A single-piece view like `helmets-3`
takes just `--helmet`.

**Pick the view that matches the element's cut.** `-tq` views are for
three-quarter-sleeve baseball jerseys (softball has no three-quarter cut),
`-ls` for long-sleeve
soccer kits, and the volleyball condensed combos name each kit's sleeve
(`ss`/`ls`). The wrong cut clips without an error, so check the output.

**Combos** show two uniforms. The second one takes the `2` form of each
flag. In soccer the second uniform is always the keeper:

```
uv run scripts/pipeline/compose.py --sport soccer --view soccer-combo \
    --jersey "2026 White" --shorts "2026 White" --number 4 \
    --jersey2 "2026 Blue Keeper" --shorts2 "2026 Blue" --number2 0
```

**Choosing among an element's files.** When an element has more than one
file, `compose.py` picks the plainest file with the requested number.
These flags change the pick:

| Flag | Does |
|---|---|
| `--number 03` | the jersey number. It's a string: `03` and `3` are different files. |
| `--with TOKEN` | require a patch, variation or form, e.g. `--with Grad`, `--with Classic`. Repeatable. |
| `--player SURNAME` | pick between files sharing a number (baseball's `18 Girodo` and `18 Heck`) |
| `--season YEAR` | football: a high school's helmet takes the shell its season calls for (Classic through 2008, Speed through 2018, then Speedflex), or the nearest one drawn. Without it, Speedflex. |
| `--with2`, `--player2` | the same, for the second uniform in a combo |
| `--element SLOT=NAME` | any slot without its own flag, e.g. `--element sock="2019 White"` |
| `--helmet-left` | football: add the left-helmet inset, for helmets whose two sides differ |
| `--json PATH` | also write which file filled each placement, and anything missing or clipped |
| `--pictures DIR` | also save the web pictures, as `DIR/{fingerprint}/{1600,800,400}.webp` |
| `--diff PATH` | compare the result against a hand-made composite |

## Generate helmet Left and Right views from Marks

The football side helmets in `assets/Football/{Team}/Helmets Left|Right` are
**generated**. Their source is the native-scale artwork in
`assets/Marks/Football/{Team}/Helmets Left|Right`. `standardize.py pad` rebuilds
them: it crops each mark, applies its era's scale and pads it onto the
helmet canvas.

One team:

```
uv run scripts/pipeline/standardize.py pad "Marks/Football/Mississippi State/Helmets Left"  "Football/Mississippi State/Helmets Left"
uv run scripts/pipeline/standardize.py pad "Marks/Football/Mississippi State/Helmets Right" "Football/Mississippi State/Helmets Right"
```

Every team with uniform data. Marks for teams without a `Football/` folder
are skipped, because they have no uniforms catalogued. Run it from the
project folder; the script's own paths are read from `assets/`:

```
for d in assets/Marks/Football/*/; do
  team=$(basename "$d")
  [ -d "assets/Football/$team" ] || continue
  for side in Left Right; do
    uv run scripts/pipeline/standardize.py pad "Marks/Football/$team/Helmets $side" "Football/$team/Helmets $side"
  done
done
```

Things to know:

- **`pad` writes immediately.** There's no dry run. That's acceptable here
  because the destination is generated and can always be rebuilt from Marks.
  Pad directly into `.generated` trees like these; for an authored tree, pad
  into a `… STD` sibling and check it before replacing the source.
- **Edit the Marks file, never the generated one.** The destination folders
  carry a `.generated` marker, which is why `pad` may overwrite them. It
  refuses an unmarked destination, and `--force` would permanently mark an
  authored folder as rebuildable, so don't use it here.
- **`pad` adds and replaces files but never deletes.** If you rename or
  remove a mark, delete the old generated file by hand.
- **Never point `pad` at standardized output.** Run it on `Marks/` only,
  never with a `Football/` folder as the *source*. It refuses files whose
  content already matches a scaled era, but don't rely on that. A re-pad
  once destroyed 44 elements.
- Run the golden suite afterwards (below).

## Generate the cropped venue views

`assets/Venues/{Sport}/{Team}/Fields Cropped` and `Courts Cropped` are
**generated** from the matching `… Full` folder. Each crop box is configured
per sport in `configs/canvas_definitions.yaml` (`derived_from`).
`derive_crops.py` does a dry run until you pass `--apply`:

```
uv run scripts/pipeline/derive_crops.py                          # dry run, every sport
uv run scripts/pipeline/derive_crops.py --apply                  # write
uv run scripts/pipeline/derive_crops.py --sport football --apply # one sport: football, baseball or basketball
```

It reads only the `… Full` folders, writes the `… Cropped` ones with a
`.generated` marker, and refuses to write if any source is off its canvas.
Basketball is one venue for both programs (`Venues/Basketball`), so its
sport is `basketball`. Edit the Full artwork, never the cropped copy.

## Check everything still composes: the golden suite

```
uv run scripts/golden/golden_plan.py      # plan: golden/PLAN.md, golden/manifest.yaml
uv run scripts/golden/golden_run.py       # render and check: open golden/run/index.html
```

Run it after any change to a template, canvas or era profile, and after
regenerating helmets or crops. The plan caches each element's measurements
in `golden/inventory.json`, so after artwork changes plan with
`uv run scripts/golden/golden_plan.py --rescan`. It renders every template at every era from
real elements and lists every defect in `golden/run/REPORT.md`.
[docs/golden_suite.md](docs/golden_suite.md) explains the plan, what it
checks, and how to fix a bad pairing.

**CI runs it too**, on `golden/fixture/`, a copy of exactly the artwork the
suite uses; refresh and commit that copy after any re-plan or artwork change,
as [docs/golden_suite.md, section 3](docs/golden_suite.md#3-ci--goldenfixture-and-golden_cipy)
describes.

Every script has unit tests in `tests/` (`uv run pytest -n auto`).
[CONTRIBUTING.md](CONTRIBUTING.md) has the checks CI runs, the tools, and
what must change together.

## Inventory

`assets/inventory.tsv` lists every file in `assets/` (path, size, hash,
image size, DPI, content box and era), and is the one file in `assets/`
that git tracks. After any artwork change, regenerate it and commit it:

```
uv run scripts/migration/inventory.py            # rewrite assets/inventory.tsv
uv run scripts/migration/inventory.py --check    # exit 1 if it is out of date
```

**Audit.** `audit.py` checks the inventory against the current configs —
eras, canvases, DPI, provenance, naming, numbering — without opening any
artwork, so CI runs it on every pull request. Errors fail; warnings (icon
gaps, edge loss, stale eras) are listed. `--all` prints every finding.

```
uv run scripts/migration/audit.py
```

**Logos and graphics.** School logos live in
`assets/Marks/Logos/{Team}/Logos {Standard|Inverse}/`, and hand-made
graphics such as the Egg Bowl matchups in `assets/Graphics/{Set}/`
([docs/reference.md, "Logos and graphics"](docs/reference.md#logos-and-graphics)).
To bring in new logos from a staging folder:

```
uv run scripts/migration/migrate_logos.py plan --src temp/Logos   # writes logos_plan.tsv: review and edit it
uv run scripts/migration/migrate_logos.py apply logos_plan.tsv    # dry run; add --apply to copy
uv run scripts/migration/fix_dpi.py set Marks/Logos 300 --apply
```

**Team names.** Every team folder must be listed in `configs/teams.yaml`
([docs/reference.md, "Team names"](docs/reference.md#team-names) has the
rules). A Mississippi high school is marked `mshs: true` and must use the
playoff engine's name; CI checks it with
`uv run scripts/migration/engine_names.py`, which clones the engine's
region files. To rename one, add the old name to the team's `aliases`, then:

```
uv run scripts/migration/rename_team.py "OLD" "NEW"            # dry run
uv run scripts/migration/rename_team.py "OLD" "NEW" --apply    # move the folders
uv run scripts/migration/inventory.py                          # and commit the inventory
```

## Publish images

`publish.py` uploads artwork to the image bucket (Cloudflare R2) and writes
the export the playoff engine reads. For now it publishes the football
helmet marks and logos of the Mississippi high schools, and the stadiums
the two sites share (`key` in `configs/venues.yaml`). Run it on the Mac,
after the inventory is regenerated, audited and committed: it refuses any
file that differs from the inventory.

```
uv run scripts/publish/publish.py --store out/bucket            # dry run against a local stand-in
uv run scripts/publish/publish.py --store out/bucket --apply    # write the stand-in, to look at
uv run scripts/publish/publish.py                               # dry run against R2
uv run scripts/publish/publish.py --apply                       # publish
```

With `--apply` it prints a line every 50 files uploaded, and after the
last, then `Published.` once the export is written. Stopped partway, it
can simply be run again: files already in the bucket are skipped.

Publishing to R2 needs `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`,
`R2_SECRET_ACCESS_KEY` and `R2_BUCKET` in the environment. Keep the key in
the keychain or an untracked file, never in the repository.
[docs/reference.md, "Publishing"](docs/reference.md#publishing) has the
key layout, sizes, the export and the 90-day sweep.

## Make many graphics at once

`graphics.py` makes full-size graphics, each what `compose.py` makes, with no
database. Give it a list of your own, for uniforms worn or never worn:

```yaml
# graphics.yaml
team: Mississippi State
sport: football
combinations:
  - {helmet: 2025 Black, jersey: 2025 Black, pants: 2025 Black, number: 0}
  - name: What if                              # the file's name
    helmet: 2025 Black
    jersey: 2012 Maroon
    pants: 2025 Black
    number: {helmet: 1, jersey: 15}            # one number, or one a piece
    view: [full, condensed]
```

```
uv run scripts/pipeline/graphics.py graphics.yaml
```

Or have it draw every uniform worn in our records:

```
uv run scripts/pipeline/graphics.py --worn --dry-run                      # only list them
uv run scripts/pipeline/graphics.py --worn --team "Mississippi State" --sport football
uv run scripts/pipeline/graphics.py --worn --season 2014 --view condensed
uv run scripts/pipeline/graphics.py --worn --element "2012 Maroon" --view all
```

They go in `out/graphics/{Sport}/{Team}/`, named for the seasons worn and
what is in them; `--out` names another folder. One already there is left
alone, unless `--overwrite`. What can't be drawn is listed with why, and the
rest is drawn. `--help` has everything an entry can say.

`--worn` reads `data/worn.yaml`, which is generated: after games or uniforms
change, load every program and run `scripts/database/worn.py --apply`.

## Draw the uniform pictures

`pictures.py` draws every uniform worn in a recorded game, and every hat,
helmet, jersey, pants and shorts by itself, uploads the pictures to the
image bucket, and records in the database what shows each. Run it on the
Mac after loading games or uniforms, or after changing artwork (inventory
committed, `elements.py` loaded). It draws only what has changed.

```
uv run scripts/publish/pictures.py --store out/bucket            # dry run: how many are out of date
uv run scripts/publish/pictures.py --store out/bucket --apply    # draw into a local stand-in, to look at
uv run scripts/publish/pictures.py                               # dry run against R2
uv run scripts/publish/pictures.py --apply                       # draw, upload and record
```

It takes the same R2 settings as `publish.py`, and the database from
`DATABASE_URL`. Stopped partway, run it again and it carries on. A dry run
needs no artwork. Give a stand-in bucket its own scratch database: the
database records what is in the bucket it was run with.

## Load elements

`elements.py` loads every element and artwork file in the committed
inventory into Postgres, with each sport's tokens. It reads only
`assets/inventory.tsv`, so it runs anywhere; regenerate and commit the
inventory first after an artwork change.

```
uv run scripts/database/elements.py check            # parse every name; writes nothing
uv run scripts/database/elements.py load             # dry run against DATABASE_URL
uv run scripts/database/elements.py load --apply     # write
```

## Load attributes

`attributes.py` loads what pieces can be filtered by on the site: the
approved list in `configs/attributes.yaml` (stripe colors, number font,
facemask color…) and the reviewed labels in `configs/labels/`. Run it after
`elements.py`. A new attribute, or a new value of one, is a line in
`configs/attributes.yaml`.

```
uv run scripts/database/attributes.py check            # check both, and count what is labeled
uv run scripts/database/attributes.py load             # dry run against DATABASE_URL
uv run scripts/database/attributes.py load --apply     # write
```

## Record which drawing each game shows

A helmet can have several backs, as its stickers changed. `drawings.py`
works out which one every game shows, as its picture does, so a search for a
sticker finds only the games that wore it. Run it after loading games,
uniforms or elements.

```
uv run scripts/database/drawings.py load             # dry run against DATABASE_URL
uv run scripts/database/drawings.py load --apply     # write
```

## Make previews to label from

`previews.py` makes a small picture of every piece, from each side, with each
variation and in each form (a Classic and a Speedflex helmet, say), so its
attributes can be labeled without the full artwork. It needs the artwork and
no database, and changes neither the artwork nor the inventory.

```
uv run scripts/database/previews.py                      # every piece, into out/previews/
uv run scripts/database/previews.py --sport baseball     # one sport
```

It writes zip files by sport, none over 25 MB. A drawing still in iCloud
stops it: download it first. One changed since the inventory is left out and
listed: regenerate the inventory and run it again.

## Import games

`hs_games.py` imports Raleigh's and Taylorsville's football games: every
season the old database has, through 2024, with its full schedule from
AHSFHS (ahsfhs.org), and 2025 on from mshsfootball.com, checked game by game
against the old database. For a new season, raise `engine_through` in the
config, then fetch, check and load. Each
difference is settled in `configs/imports/hs_football.yaml`; one that isn't
stops the import and is listed. The old database's dump files stay on the
Mac and are passed with `--dump`.

```
uv run scripts/database/hs_games.py fetch --dump DIR            # AHSFHS pages and mshsfootball.com seasons into cache/
uv run scripts/database/hs_games.py check --dump DIR            # match, settle, report
uv run scripts/database/hs_games.py load --dump DIR             # dry run against DATABASE_URL
uv run scripts/database/hs_games.py load --dump DIR --apply     # write
```

`cfb_games.py` does the same for college football, from
CollegeFootballData (CFBD) instead of AHSFHS: Southern Miss, every season
the old database has a uniform for, and Mississippi State from 1936, settled in
`configs/imports/cfb_football.yaml`. `fetch` needs a CFBD API key in
`CFBD_API_KEY`; take it from the keychain, never a file.

```
export CFBD_API_KEY=…                                           # from the keychain
uv run scripts/database/cfb_games.py fetch --dump DIR           # CFBD responses into cache/, once each
uv run scripts/database/cfb_games.py check --dump DIR           # match, settle, report
uv run scripts/database/cfb_games.py load --dump DIR --apply    # write (without --apply: dry run)
```

`cbb_games.py` does the same for Mississippi State men's basketball: every
season the old database has, through 2009-10 from the 2026-27 media guide's
year-by-year results and from 2010-11 on from CollegeBasketballData (CBBD),
settled in `configs/imports/cbb_basketball.yaml`. `fetch` downloads the
guide once and needs a CBBD key in `CBBD_API_KEY`; reading the guide needs
`pdftotext` (`brew install poppler`). With `--config
configs/imports/cbb_womens_basketball.yaml` it imports women's basketball:
every season through 2025-26 from the women's media guides, and 2026-27
from its Wikipedia season page (CBBD has no women's games).

```
export CBBD_API_KEY=…                                           # from the keychain
uv run scripts/database/cbb_games.py fetch --dump DIR           # the guide and CBBD responses into cache/
uv run scripts/database/cbb_games.py check --dump DIR           # match, settle, report
uv run scripts/database/cbb_games.py load --dump DIR --apply    # write (without --apply: dry run)
```

`baseball_games.py` imports Mississippi State baseball: full schedules from
2011 on, and before that the postseason games the old database has. Seasons
through 2025 come from the 2026 record book and 2026 from its Wikipedia
season page, settled in `configs/imports/baseball.yaml`. It needs no key;
reading the record book needs `pdftotext`.

```
uv run scripts/database/baseball_games.py fetch --dump DIR         # the record book and Wikipedia into cache/
uv run scripts/database/baseball_games.py check --dump DIR         # match, settle, report
uv run scripts/database/baseball_games.py load --dump DIR --apply  # write (without --apply: dry run)
```

With `--config configs/imports/softball.yaml` it imports Mississippi State
softball: every game from 2015 on, and the SEC and NCAA tournaments from
2012, all from State's own record book and game notes. The old database has
no softball, so it needs no `--dump`. `--config configs/imports/soccer.yaml`
imports its soccer the same way, every match from 2018 on, and `--config
configs/imports/volleyball.yaml` its volleyball, every match from 2021 on.
`--config configs/imports/juco_football.yaml` imports junior college
football: Jones from 2010 on and Northwest from 2011, from their own schedule
pages, and MGCCC and EMCC from 2011, listed game by game in the config.
`--config configs/imports/mississippi_college_football.yaml` imports
Mississippi College football, 2013 to 2024, from its schedule pages.

`cfb_wikipedia.py` checks the import against Wikipedia's season pages
(Mississippi State, 1936 to 2026): results and rulings, dates, sides,
venues and coaches. The import takes venues from the same cached pages
where CFBD has none, so fetch them before `cfb_games.py check`.

```
uv run scripts/database/cfb_wikipedia.py fetch --dump DIR      # season pages into cache/wikipedia/, once each
uv run scripts/database/cfb_wikipedia.py check --dump DIR      # what still differs
```

Fetched pages and responses stay in `cache/`, which git ignores:
[docs/schema.md, "Fetched data"](docs/schema.md#fetched-data).

`hs_uniforms.py` then records what Raleigh and Taylorsville wore in each
of those games. The old database gives each game a helmet, jersey and
pants row; `configs/imports/hs_uniforms.yaml` maps each row to the element
(or, where the old site used one picture for a piece later redrawn, the
elements) it stands for. Run it after `elements.py load` and
`hs_games.py load`. `--config configs/imports/cfb_uniforms.yaml` does the
same for Southern Miss, after `cfb_games.py load`, with its bowl and
season patches.

```
uv run scripts/database/hs_uniforms.py check --dump DIR            # map every game; writes nothing
uv run scripts/database/hs_uniforms.py load --dump DIR             # dry run against DATABASE_URL
uv run scripts/database/hs_uniforms.py load --dump DIR --apply     # write
uv run scripts/database/hs_uniforms.py load --dump DIR --apply --config configs/imports/cfb_uniforms.yaml
```

`opponent_helmets.py` then gives each of those programs' opponents the
helmet they wore: the old database's opponent image for each game, matched
in `configs/imports/opponent_helmets.yaml` to the team's drawn helmet in
Marks (and its number). Run it after the uniform imports, with every
dump in the `--dump` folder.

```
uv run scripts/database/opponent_helmets.py check --dump DIR           # match every game; writes nothing
uv run scripts/database/opponent_helmets.py load --dump DIR --apply    # write
uv run scripts/database/opponent_helmets.py load --config configs/imports/juco_opponent_helmets.yaml --apply    # the junior colleges', listed game by game
```

`listed_games.py` imports a program whose games the owner lists in full, with
no other source to match: Taylorsville baseball's playoff games, in
`configs/imports/hs_baseball.yaml`, and its softball's state championship
series, with `--config configs/imports/hs_softball.yaml`.

```
uv run scripts/database/listed_games.py check                   # writes nothing
uv run scripts/database/listed_games.py load --apply            # write (without --apply: dry run)
```

`seeds.py` records each team's seeds in its tournament games, from a
reviewed list for the sport (`configs/imports/baseball_seeds.yaml`,
`mens_basketball_seeds.yaml`, `womens_basketball_seeds.yaml`,
`hs_football_seeds.yaml` and the rest named `…_seeds.yaml`). Run it after that sport's games; it needs no dump.

```
uv run scripts/database/seeds.py check --config configs/imports/baseball_seeds.yaml           # writes nothing
uv run scripts/database/seeds.py load --config configs/imports/baseball_seeds.yaml --apply    # write
```

`tags.py` tags the games: Season Opener, Easter and the like by rule, and
Homecoming and other events from a list. Both are in `configs/tags.yaml`,
whose top says how to tag a game or add a tag. Run it last, after every
program's games, and again after any change to them.

```
uv run scripts/database/tags.py check           # writes nothing
uv run scripts/database/tags.py load --apply    # write (without --apply: dry run)
```

`conferences.py` loads each college program's conference by season from
`configs/conferences.yaml`, which gives it by school year. When a school
moves, edit its entry there: end the old span and start the new one. A season
no source gives is `Unknown`, or `unconfirmed` with a reason, and the database
keeps that. Run it after the games, so it can check their conference games; it
needs no dump.

```
uv run scripts/database/conferences.py check           # writes nothing
uv run scripts/database/conferences.py load --apply    # write
```

## Before you change artwork

Two rules that have cost artwork when broken
([docs/reference.md](docs/reference.md) explains both):

- **Never re-pad standardized output.** `standardize.py pad` is for authored
  source only; use `recanvas.py` to move standardized files to a new canvas.
- **Generated trees are marked.** `assets/Football/*/Helmets Left|Right` and
  every `assets/Venues/…/… Cropped` folder are rebuilt from a source, and carry a
  `.generated` file. Everything else is authored. Never add a marker to an
  authored folder.

## License

Copyright © 2012–2026 Paul Sullivan. All rights reserved.

The code is public so anyone can read it and see how the archive is built,
but it's source-available, not open source: using, copying or hosting it
needs the author's written permission. The uniform artwork is the author's
original work too: the copies in `golden/fixture/` are there only for the
tests, and nothing here grants any rights to them. See [LICENSE](LICENSE).
