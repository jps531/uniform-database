# Uniform Database

A uniform-tracking archive and website for Mississippi State athletics and
the programs around it. Hand-drawn uniform element PNGs are standardized onto
fixed canvases, then composed on demand into combination graphics.

Replaces two legacy sites:
- **hailstateunisdatabase.com** — PHP/MySQL, game-by-game uniform records
- **hailstateunis.com** — Weebly, narrative uniform history

This file is what an agent must know and obey. The reference detail —
naming grammar, invariants, eras and canvases, nesting, composition, the
history of what was tried — is in `docs/reference.md`; read the section a
task touches before changing it.

## Where this is going

**Phase 0 — asset rescue — is done.** MySQL dump taken (seven schemas across
sports, from a Lightsail RDS MySQL 5.7 instance), Weebly prose crawled,
blog-post seed list extracted, all PNG and PSD sources backed up.

**The asset pipeline is done.** Seven sports standardized and verified, 54
composition templates, every era of every viewpoint rendered and checked by
the golden suite with zero defects. The element model — elements, eras,
tokens with scope, form tokens, numbers, players — has held across all seven
sports without structural change.

**Next, in order:**

1. **Postgres schema** (Drizzle), done: `db/schema.ts`, explained in
   `docs/schema.md`. A SUBTRACTIVE variant says `operation: removes` in its
   vocabulary (`Empty Shoulders`). A season with its full schedule derives
   its record from games and never stores one; a season without
   (`schedule_complete` false) stores it by hand. A schema change after
   merge is a NEW migration (`npm run generate -- --name …`), never an
   edit to one already merged. It also rewrites the diagram,
   `docs/schema_diagram.md`: commit both, and never edit that page by hand
   (a new table needs a group in `db/diagram.mjs`).
2. **Import the MySQL dump**, done: every program it has. Raleigh and Taylorsville football
   are done (`scripts/database/hs_games.py`): AHSFHS schedules through 2024 and
   mshsfootball.com's after (`engine.py`; raise `engine_through` for a new season), checked
   against the dump, every difference settled in
   `configs/imports/hs_football.yaml`. Elements and their files load from
   the inventory (`scripts/database/elements.py`), and what Raleigh and
   Taylorsville wore in each game from the dump's uniform rows, mapped to
   elements in `configs/imports/hs_uniforms.yaml`
   (`scripts/database/hs_uniforms.py`). Southern Miss football's games, and
   Mississippi State's from 1936, are done the same way from
   CollegeFootballData (`scripts/database/cfb_games.py`,
   `configs/imports/cfb_football.yaml`), Mississippi State's checked
   against Wikipedia's season pages (`cfb_wikipedia.py`), and Southern Miss's
   and Mississippi State's uniforms through `hs_uniforms.py --config
   configs/imports/cfb_uniforms.yaml`, with held rows, number rules
   (game, combination, jersey, seasons, program; each may name a player) and
   bowl and season patches. Their opponents' helmets come from the dump's
   opponent images, matched to Marks in `configs/imports/opponent_helmets.yaml`
   (`scripts/database/opponent_helmets.py`); the junior colleges' opponents are
   listed game by game in `juco_opponent_helmets.yaml` (`--config`, no --dump;
   Jones, MGCCC, EMCC and Northwest done). Mississippi State men's
   basketball's games are done from its media guide (through 2009-10) and
   CollegeBasketballData (`scripts/database/cbb_games.py`,
   `configs/imports/cbb_basketball.yaml`), and its uniforms through
   `hs_uniforms.py --config configs/imports/cbb_uniforms.yaml`. Women's
   basketball's games are done the same way from its media guides and,
   for the season after them, Wikipedia (`cbb_games.py --config
   configs/imports/cbb_womens_basketball.yaml`), and its uniforms through
   `hs_uniforms.py --config configs/imports/cbb_womens_uniforms.yaml`.
   Mississippi State baseball's games are done from its record book and,
   for 2026, Wikipedia (`scripts/database/baseball_games.py`,
   `configs/imports/baseball.yaml`): full schedules from 2011, only the
   recorded postseason before; Southern Miss baseball's, which the dump
   lacks, are in the same config from its own record book and Wikipedia
   (2023 on in full, the postseason of 2019, 2021 and 2022); Mississippi
   State softball's, from its record book and 2026 game notes, in
   `configs/imports/softball.yaml` (2015 on in full, the SEC and NCAA
   tournaments from 2012; no --dump needed), and its soccer's, from its
   record book and 2026 match notes, in `configs/imports/soccer.yaml` (2018 on
   in full; no --dump needed), and its volleyball's, from its season
   statistics, in `configs/imports/volleyball.yaml` (2021 on in full; no
   --dump needed); Jones football's (2010 on in full; no --dump needed) are
   from its site's schedule pages (`sidearm.py`), in
   `configs/imports/juco_football.yaml`, with Northwest's (from its own pages), MGCCC's
   and EMCC's (listed game by game), all 2011 on; Mississippi College's, 2013 to 2024, from its
   schedule pages, in `configs/imports/mississippi_college_football.yaml` (no --dump needed); Taylorsville
   baseball's playoff games (2006's final, and 2011 on) are the owner's own
   list (`scripts/database/listed_games.py`, `configs/imports/hs_baseball.yaml`),
   and so are Taylorsville softball's state championship series
   (`--config configs/imports/hs_softball.yaml`); and
   Mississippi State baseball's uniforms through
   `hs_uniforms.py --config configs/imports/baseball_uniforms.yaml`.
   Tournament seeds load from a reviewed config a sport
   (`scripts/database/seeds.py`): baseball's, softball's,
   soccer's, volleyball's and men's and women's basketball's are done
   (`configs/imports/baseball_seeds.yaml`, `softball_seeds.yaml`, `soccer_seeds.yaml`, `volleyball_seeds.yaml`, `mens_basketball_seeds.yaml`,
   `womens_basketball_seeds.yaml`), and Raleigh's and Taylorsville's region
   finishes in the MHSAA playoffs (`hs_football_seeds.yaml`,
   `hs_baseball_seeds.yaml`, `hs_softball_seeds.yaml`).
   Conference history (`scripts/database/conferences.py`,
   `configs/conferences.yaml`, by school year, with each conference's level:
   FBS, Division II, NAIA) covers Division I in all
   seven sports: football and men's basketball from 1936, women's
   basketball from 1992-93, baseball from the 1980 season, the others from
   2002 or 2008; older years are to come. Never enter a season as fact
   without a source: it is `Unknown`, or `unconfirmed` with a reason, and
   both reach the database (`known`, `unconfirmed_reason`). Every college a
   program here has played also needs its conference TODAY (the view
   `current_conferences`), or `discontinued`: the load stops without one. Every July 1 it
   needs checking for the new school year's conference and level changes:
   CONTRIBUTING.md, "Every July 1", has the steps.
   **Programs for the first launch, in order** (each from the owner's
   records): Taylorsville baseball, Mississippi State softball (done), Taylorsville
   softball (done), Mississippi State soccer (done) and volleyball (done), then football for
   Jones, MGCCC, EMCC, Northwest and Mississippi College (all done).
   The dump has nothing for the other programs (softball, soccer,
   volleyball, the rest of football); Southern Miss baseball's uniforms
   come from the owner's own records, listed game by game in
   `configs/imports/usm_baseball_uniforms.yaml` (no --dump needed), and
   Taylorsville baseball's in `hs_baseball_uniforms.yaml`, its softball's in
   `hs_softball_uniforms.yaml`, Mississippi State softball's in
   `softball_uniforms.yaml`, and its soccer's, keepers' kits included, in
   `soccer_uniforms.yaml`, and its volleyball's, liberos' jerseys included,
   in `volleyball_uniforms.yaml`, and Jones, MGCCC, EMCC and Northwest football's in
   `juco_uniforms.yaml`, and Mississippi College football's in
   `mississippi_college_uniforms.yaml`. Their
   game-by-game appearances are the "worn together" data the golden
   planner currently guesses at from filenames. Once imported, `golden/pairings.yaml` should go away and the
   suite should draw its examples from real games.
3. **Upload assets to Cloudflare R2**, with keys decided by the schema.
4. **Next.js front end** joining database and showcase views.
5. **Migrate and retire** both legacy sites, folding in the crawled Weebly
   prose and the blog seed list.

Later: **matchup graphics** from the Marks trees (helmets for 258 football
programs, hats for 41 baseball programs). These need their own templates and
a place in the golden suite.

## Stack

Python for the asset pipeline (`scripts/`), YAML for all pipeline config.
Dependencies via uv (`pyproject.toml`, `uv.lock`): `uv sync`, then
`uv run scripts/…`. ruff lints and formats; every function has a docstring.
pytest unit tests in `tests/test_<script>.py` hold every script at 95%+
line-and-branch coverage (`tests/coverage_gate.py`); they draw synthetic
artwork against the real configs and never touch the real tree.
`tests/test_configs.py` checks invariants across the config files.
CONTRIBUTING.md has the checks CI runs and what must change together.
Site: Next.js, Node, Postgres with Drizzle, Cloudflare R2 for images. The
schema is `db/` (npm; `npm ci` there): edit `db/schema.ts`, regenerate the
migration and the diagram with `npm run generate`, and commit all three (CI
fails a stale one).
Assets live in iCloud Drive.

**Git holds code and config, plus `golden/fixture/`.** The artwork lives
under `assets/` — the trees `{Sport}/`, `Marks/`, `Venues/` and staging
`temp/` — which is gitignored, as are the golden suite's renders.
`golden/fixture/` is a COPY, at the same paths relative to `assets/`
(`assets/Marks/…` is `golden/fixture/Marks/…`), of just the artwork the
golden suite uses; `golden_fixture.py` builds it from a full run. A
checkout without the iCloud folder — a cloud session, say — can run
`golden_ci.py` on the fixture, but not the pipeline or a full golden run. Say so rather than guessing at results. Never track the real
tree in `assets/`: a checkout or reset would overwrite or delete artwork.
`assets/inventory.tsv` is the committed listing of every artwork file —
regenerate it with `inventory.py` and commit it with any artwork change.
CI audits it against the configs (`audit.py`), so a config change is
checked against every real file.

## Layout

```
Uniform Database/
├── README.md                 orientation and how-to for people
├── CONTRIBUTING.md           PR rules, tools, what must change together
├── CLAUDE.md                 this file: rules for agents
├── LICENSE                   source-available; all rights reserved
├── pyproject.toml, uv.lock   dependencies and ruff config
├── docs/reference.md         the pipeline reference (moved out of this file)
├── docs/golden_suite.md      the golden suite, and the fixture/CI workflow
├── docs/schema.md            the database tables and the decisions behind them
├── docs/schema_diagram.md    the tables drawn (Mermaid); generated by db/diagram.mjs
├── db/                       the Postgres schema (Drizzle) and its migrations
├── configs/
│   canvas_definitions.yaml   canvases, era profiles, assignments
│   view_templates.yaml       composition layouts (54), and the one that
│                             shows each piece by itself (`pieces`)
│   slots_global.yaml         slots, viewpoints, 31 colorways
│   slots_hailstateunis.yaml  what a combination picks from, per sport
│   teams.yaml                every team folder name, its old spellings,
│                             and its former names over seasons
│   venues.yaml               every stadium: city, years open, and its names
│                             over time
│   conferences.yaml          college conferences, their names over time, and
│                             each school's by sport and school year
│   sources.yaml              every source drawn from or checked against,
│                             for the site's citations
│   attributes.yaml           what pieces can be filtered by, and the approved
│                             values; labels/ has each piece's reviewed labels
│   tags.yaml                 every tag a game can have, its rule if automatic,
│                             and the games tagged by hand
│   modifiers_{name}.yaml     token vocabularies, chained by `extends`
├── scripts/                  see "Commands" below
│   pipeline/                 standardize, compose, graphics, derive_crops;
│                             common.py, the helpers every script shares
│   migration/                bringing artwork in: fix_dpi, nest_elements,
│                             migrate_marks; recanvas, classify, offsize;
│                             inventory, audit, rename_team, migrate_logos,
│                             engine_names
│   golden/                   golden_plan, golden_run, golden_fixture, golden_ci
│   publish/                  publish: artwork to the R2 image bucket, and
│                             the export the playoff engine reads;
│                             pictures: the finished uniform pictures
│   database/                 imports into Postgres: elements, attributes (and
│                             previews, to label them from), drawings, hs_games,
│                             hs_uniforms, cfb_games, cfb_wikipedia,
│                             opponent_helmets, cbb_games, baseball_games, listed_games, seeds,
│                             conferences, tags, worn, with
│                             game_checks (every game passes it), pg (shared), legacy_dump (the MySQL dump),
│                             ahsfhs, engine, cfbd, cbbd, media_guide, sidearm and wikipedia
├── tests/                    pytest: test_<script>.py, test_configs.py,
│                             conftest.py, coverage_gate.py
├── data/worn.yaml            generated: every look worn, by worn.py
├── golden/                   golden suite: manifest, plan, pairings, run/,
│                             fixture/ (tracked copy of the artwork it uses)
└── assets/                   the artwork root; not in git
    ├── {Sport}/{Team}/{Slot} {Viewpoint}/{Element}/{file}.png
    ├── Marks/Football/{Team}/Helmets {Left|Right}/…   native scale, 258 teams
    ├── Marks/Baseball/{Team}/Hats Front/…             on canvas, 41 teams
    ├── Marks/Logos/{Team}/Logos {Standard|Inverse}/…  school logos, 1000x1000
    ├── Graphics/Egg Bowl/{year}[ {First|Second} Half].png  hand-made matchups
    ├── Venues/{Sport}/{Team}/{Fields|Courts} {Full|Cropped}/…
    └── temp/                 staging; cleared after nesting
```

Artwork paths in this file and in `docs/` are relative to `assets/`
unless they say otherwise: `Football/…` is `assets/Football/…`.

Logos (`Marks/Logos/`) and graphics (`Graphics/`) are not uniform
elements: no profile, no eras, never padded. Their canvases and name rules
are the `logos` and `graphics` sections of `canvas_definitions.yaml`
(`docs/reference.md`, "Logos and graphics").

Team folder names are keys shared with the playoff engine: every one is
listed in `configs/teams.yaml`, and `audit.py` fails one that isn't. A
Mississippi high school is marked `mshs: true` and takes the engine's name
exactly; `engine_names.py` checks that in CI (`docs/reference.md`, "Team
names", has the rules).

Sport sits ABOVE team because canvases are scoped per sport: one
`football_jersey` serves every football program. Sport directory names are
slugged — apostrophes dropped, spaces to underscores — so `Men's Basketball`
is `mens_basketball` everywhere in config.

Vocabularies: football, baseball, basketball, soccer, volleyball and courts
each `extends: shared`; softball `extends: baseball`; `mens_basketball` and
`womens_basketball` each `extends: basketball`. Every sport slug needs a
file. Add every new colorway to `slots_global.yaml` too
(`docs/reference.md`, "Naming grammar").

Teams with full uniform data: football — Mississippi State, EMCC, Jones,
MGCCC, Mississippi College, Northwest, Ole Miss, Raleigh, Southern Miss,
Taylorsville; baseball — Mississippi State, Southern Miss, Taylorsville;
softball — Mississippi State, Taylorsville; men's and women's basketball,
soccer, volleyball — Mississippi State.

## Safety rules — these have cost artwork

- **Know what is authored and what is generated.** `Football/*/Helmets
  Left|Right` are generated from native-scale `Marks/Football/…`, and each
  `Venues/…/… Cropped` from its `… Full`; everything else is authored.
  Generated directories carry a `.generated` marker; `pad` refuses to write
  into a directory of PNGs without one. Edit the source, never the
  generated copy. Detail: `docs/reference.md`, "Provenance".
- **A marker is provenance, not a switch.** Never add one to an authored
  tree, and never `--force` a pad into one (`--force` writes a marker).
  Pad into a `… STD` sibling for authored trees; pad directly into
  `.generated` trees (helmets from Marks).
- **NEVER re-pad standardized output.** `pad` re-applies an era's scale, or
  matches nothing and writes nothing; this destroyed 44 elements once.
  `standardize.py pad` is for authored source only; `recanvas.py` moves
  standardized files to a new canvas; `classify.py` tells you which a file
  is. Detail: `docs/reference.md`, "Never re-pad standardized output".
- **Never track the real artwork tree, `assets/`, in git** (see Stack).
- **Numbers are opaque strings.** `03` ≠ `3`, `00` ≠ `0`. Never `int()` them.
- **No generic fallback.** Every element names its own artwork; a fallback
  branch masks a real gap. Don't reintroduce one.
- **The filename is a key**: element identity is the FOLDER, variants are
  the FILES, and no token appears at both levels. Era comes from content
  size, never from the year. Detail: `docs/reference.md`, "Naming grammar"
  and "Invariants".
- **Don't re-derive what was reversed** — corner-anchored helmets, baked hat
  scale, canvas headroom, a `role` axis, generic artwork:
  `docs/reference.md`, "Tried and reversed".

## Canvases in one paragraph

Profiles are keyed `{sport}-{slot}-{viewpoint}`; eras match on content size
within `tolerance` (5px, below the closest 8px pairs: jersey back D 1414 vs
E 1406, jersey front D 2039 vs N1 2031; where windows overlap, the closest
era wins, in every script, through `common.match_era`). A `fills: pad` canvas is
the widest post-scale content plus 1px each side, and exactly the tallest
content high (top-centre anchoring needs no vertical margin); the
exceptions are `football_helmet_profile` (no margin) and
`football_helmet_face` (678: 5px left and 6px right, wider than needed by
decision). `fills: fill` canvases equal their
content. Detail: `docs/reference.md`, "Eras, canvases and profiles".

## Golden suite

Every template, every era, from real elements. **Run it after ANY change to
a template, canvas or profile.**

```
uv run scripts/golden/golden_plan.py     # → golden/PLAN.md + manifest.yaml
uv run scripts/golden/golden_run.py      # → golden/run/index.html + REPORT.md
```

`golden_plan.py` OVERWRITES the manifest (with `--sport`, only that sport's
entries and PLAN.md sections); durable knowledge goes in
`golden/pairings.yaml`. `--strict` judges only the examples rendered in
that run. `golden_ci.py` writes its results to `golden/run-ci/` and never
touches `golden/run/`. CI runs the suite on `golden/fixture/`, which must be
refreshed and committed after any re-plan or change to artwork it copies:
`docs/golden_suite.md`, section 3, is the one description of that workflow.

## Commands

Run as `uv run scripts/{folder}/{script}.py …`. Every script prints its
options with `--help` and takes `--root` (default: the nearest directory
above the current one holding `configs/canvas_definitions.yaml`). Relative
artwork paths (SRC, DEST, PATH, `--src`, `--dest`) are read from the
artwork root, `assets/` under the project root, never from the current
directory or the project root; absolute paths work as given. `compose.py
--out` is not artwork and is not read from `assets/`: it is taken from the
current directory, as before (`out/` is gitignored at the root).

```
pipeline/   standardize.py survey PATH [--profile P] [--elements]
            standardize.py pad SRC DEST [--canvas WxH] [--profile P] [--force]
                                        [--dpi 300] [--anchor top-center]
                                        canvas + profile from DEST path
            derive_crops.py [--sport S] [--apply] cropped surfaces from `derived_from`
            compose.py [--sport football] [--view full] [--team "Mississippi State"]
                       --{slot} ELEMENT … [--{slot}2 ELEMENT …]
                       [--element SLOT=NAME] [--number N] [--number2 N]
                       [--with TOKEN] [--with2 TOKEN] [--player S] [--player2 S]
                       [--season YEAR] [--helmet-left] [--out out/composed.png] [--json PATH]
                       [--pictures DIR]    also {fingerprint}/{1600,800,400}.webp
                       [--diff COMPOSITE]
            graphics.py LIST | --worn [--team T] [--sport S] [--season YEAR] [--element E]
                       [--view V] [--out out/graphics] [--jobs N] [--overwrite] [--dry-run]
                                                  many full-size graphics at once, no database:
                                                  a list of your own, or every uniform worn
                                                  (data/worn.yaml)
migration/  fix_dpi.py check PATH                 always first; every file is 300 DPI
            fix_dpi.py set PATH DPI [--apply]     dry run until --apply
            nest_elements.py [--sport football] [--src] [--dest] [--team] [--apply]
            migrate_marks.py --mode flat|nested|flat-noyear [--src] [--dest]
                             [--team] [--slot-dir] [--viewpoint] [--apply]
            recanvas.py SRC DEST [--canvas NAME] [--apply]
            classify.py PATH [--sport S]          provenance and scale state
            offsize.py PATH [--csv FILE]          within tolerance but not exact
            inventory.py [--check] [--full] [--out FILE]  list assets/ to inventory.tsv
            audit.py [--inventory FILE] [--all] [--warnings-as-errors]
                                                  check inventory.tsv against the configs
            rename_team.py OLD NEW [OLD NEW …] [--apply]
                                                  rename Marks/ and Venues/ team folders
            engine_names.py [--regions DIR]       mshs teams against the playoff engine's names
            migrate_logos.py plan [--src temp/Logos] [--out FILE]
            migrate_logos.py apply PLAN [--apply] staged logos to Marks/Logos via a reviewed plan
golden/     golden_plan.py [--rescan] [--sport S]  overwrites golden/manifest.yaml
            golden_run.py [--sport S] [--only ID] [--strict]
            golden_fixture.py [--apply]           sync golden/fixture/ from the last full run
            golden_ci.py [--keep]                 what CI runs: the suite on the fixture
publish/    publish.py [--store DIR] [--inventory FILE] [--apply]
                                                  artwork to R2 (or a local stand-in), and
                                                  archive/export/v1/football.json
            pictures.py [--store DIR] [--inventory FILE] [--database-url URL] [--jobs N] [--apply]
                                                  draw the uniform pictures that are missing (each
                                                  game's, each element's, each patch's), upload them,
                                                  and record in Postgres what shows each
database/   elements.py check|load [--inventory FILE] [--database-url URL] [--apply]
                                                  every element and file of the inventory,
                                                  into Postgres
            attributes.py check|load [--inventory FILE] [--database-url URL] [--apply]
                                                  what pieces can be filtered by, and their
                                                  reviewed labels, after elements.py. No label
                                                  means not looked at, never `none`: don't
                                                  add one a person hasn't approved
            drawings.py load [--inventory FILE] [--database-url URL] [--apply]
                                                  which drawing of each piece every game shows,
                                                  so a search knows which version of a helmet
                                                  it wore; after any change to games, uniforms
                                                  or elements
            previews.py [--sport S] [--team T] [--out out/previews] [--jobs N]
                                                  small pictures of every piece, in zips, to
                                                  label attributes from; no database
            hs_games.py fetch|check|load --dump DIR [--database-url URL] [--apply]
                                                  Raleigh and Taylorsville games: AHSFHS and mshsfootball.com
                                                  against the legacy dump, into Postgres
            cfb_games.py fetch|check|load --dump DIR [--database-url URL] [--apply]
                                                  college games (Southern Miss, Mississippi State): CFBD
                                                  against the legacy dump, into Postgres;
                                                  fetch takes the key from CFBD_API_KEY
            cfb_wikipedia.py fetch|check --dump DIR [--json FILE]
                                                  the import against Wikipedia's season
                                                  pages; the import reads them for venues
            cbb_games.py fetch|check|load --dump DIR [--config FILE] [--database-url URL] [--apply]
                                                  Mississippi State men's basketball: the
                                                  media guide and CollegeBasketballData
                                                  against the legacy dump, into Postgres
                                                  (--config cbb_womens_basketball.yaml:
                                                  women's, from its guides and Wikipedia);
                                                  fetch takes the key from CBBD_API_KEY and
                                                  reads the guide with pdftotext (poppler)
            baseball_games.py fetch|check|load --dump DIR [--config FILE] [--database-url URL] [--apply]
                                                  Mississippi State and Southern Miss baseball: their
                                                  record books (read with pdftotext) and Wikipedia against
                                                  the legacy dump, into Postgres; --config
                                                  softball.yaml, soccer.yaml or volleyball.yaml (no
                                                  --dump) for Mississippi State's softball, soccer
                                                  or volleyball, or juco_football.yaml (no --dump)
                                                  for junior college football, or
                                                  mississippi_college_football.yaml (no --dump)
            listed_games.py check|load [--config FILE] [--database-url URL] [--apply]
                                                  games the owner lists in full in a config
                                                  (Taylorsville baseball's playoffs; --config
                                                  hs_softball.yaml for its softball's state
                                                  championship series), into Postgres
            hs_uniforms.py check|load --dump DIR [--config FILE] [--inventory FILE]
                                     [--database-url URL] [--apply]
                                                  what they wore in each game: the dump's
                                                  uniform rows as combinations of elements;
                                                  --config cfb_uniforms.yaml for Southern Miss
                                                  and Mississippi State football, and
                                                  cbb_uniforms.yaml for men's basketball and
                                                  cbb_womens_uniforms.yaml for women's,
                                                  baseball_uniforms.yaml for baseball, and
                                                  usm_baseball_uniforms.yaml (no --dump) for
                                                  Southern Miss baseball, and
                                                  hs_baseball_uniforms.yaml (no --dump) for
                                                  Taylorsville baseball, and
                                                  softball_uniforms.yaml (no --dump) for
                                                  Mississippi State softball, and
                                                  hs_softball_uniforms.yaml (no --dump) for
                                                  Taylorsville softball, and
                                                  soccer_uniforms.yaml and volleyball_uniforms.yaml
                                                  (no --dump) for Mississippi State soccer and
                                                  volleyball, and juco_uniforms.yaml (no --dump)
                                                  for the junior colleges' football, and
                                                  mississippi_college_uniforms.yaml (no --dump)
            opponent_helmets.py check|load --dump DIR [--config FILE] [--inventory FILE]
                                     [--database-url URL] [--apply]
                                                  each opponent's helmet in every tracked
                                                  game, from the dump's opponent images; --config
                                                  juco_opponent_helmets.yaml (no --dump) for the
                                                  junior colleges'
            seeds.py check|load [--config FILE] [--database-url URL] [--apply]
                                                  both teams' tournament seeds, from a
                                                  sport's reviewed config, onto its games
            tags.py check|load [--database-url URL] [--apply]
                                                  the games' tags, by rule and by hand, from
                                                  configs/tags.yaml; run it last, after any
                                                  change to games
            worn.py [--database-url URL] [--apply]
                                                  data/worn.yaml, every look worn, for graphics.py;
                                                  load every program first, and commit it
            conferences.py check|load [--database-url URL] [--apply]
                                                  each college program's conference by season,
                                                  from configs/conferences.yaml
```

**Every way games get in runs the same checks.** An importer, an API
pull, a moderation screen or a submitted correction: a team must be in
`configs/teams.yaml` and a stadium in `configs/venues.yaml` (right city,
open that year), a difference between sources is settled in a config and
never guessed, and anything odd stops for review. Don't add a path that
skips them: it calls `game_checks.problems` (`scripts/database/game_checks.py`)
with every game it would write, and stops on what that returns. An odd game a
person has confirmed says so in its config entry (`checked: [score]`). The
checks are listed in `docs/schema.md`, "Safeguards for new games".

**Fetched data stays out of git.** AHSFHS and Wikipedia pages and API
responses go in `cache/` (gitignored; CI fails if any is tracked), at
least 10 seconds apart for AHSFHS and 15 for Wikipedia, never fetched twice, except
the season under way (`cbb_games.py` and `hs_games.py fetch`). API keys come from the keychain or
the environment, never a tracked file. The legacy dump stays on the Mac.

`--sport`, `--only`, `--with`, `--with2` and `--element` repeat.

**Shared helpers live in `scripts/pipeline/common.py`**: the root and
`--root`, the artwork root (`assets_root`: build every artwork path from
it, never from the project root), config and `tolerance` (no default: a
config without it exits), sport slugs and sport directories (matched by
slug, never `.title()`), the merged vocabulary (`extends` followed,
colorways merged), era matching (closest within tolerance, ties to the
first listed, `post_scale` for standardized files), content measurement
(EXIF applied; a fully transparent file is None), the PNG walker (hidden judged below its root), `DPI` and
`MARKER`. Use them; never write a local copy. Scripts outside `pipeline/`
import it, and `standardize`/`compose`, by adding the sibling folder to
`sys.path`. Tests get every folder via `pythonpath` in
`pyproject.toml`.

**Publishing** (`docs/reference.md`, "Publishing"): `publish.py` uploads
only files whose sha256 matches the committed inventory, so regenerate,
audit and commit the inventory first. Keys mirror artwork paths, slugged,
plus a hash, so a key never changes content. It runs on the Mac (the art is
only there), dry-runs until `--apply`, and takes R2 credentials from the
environment, never from a tracked file.

`nest_elements`, `recanvas`, `derive_crops`, `migrate_marks`,
`migrate_logos apply`, `golden_fixture` and `fix_dpi set` dry-run until `--apply` and copy rather
than move; `nest_elements` and `migrate_marks` never overwrite an existing
destination file (a different one blocks `--apply`, an identical one is
skipped). `rename_team` also dry-runs until `--apply`, but MOVES (a copy
would leave the old folder for the audit to fail), merging file by file
and refusing any differing file. **`pad` writes immediately**, and exits 1 if any file was not
written (no era, or off the canvas) — so `pad … && rm` can't lose the
unwritten ones — into the destination you name: for
an authored tree pad into a `… STD` sibling, check it, then rename over the
source; a `.generated` tree is padded into directly. Paths beginning
`Marks/` or `Venues/` resolve exactly like sport trees.

Before any scan of the iCloud tree, download evicted files. From the
project root: `find assets -name "*.icloud" -exec brctl download {} \;`
(more in `docs/reference.md`, "Gotchas").

## Where to look

Plain paths, deliberately NOT `@` imports — an `@path` here is loaded into
every session. Read them when the task needs them.

- `docs/reference.md` — provenance, naming grammar, invariants, eras and
  canvases, nesting, composition and ranking, venues, icons, the re-pad
  incident, tried and reversed, gotchas, known gaps
- `docs/golden_suite.md` — the golden suite workflow, fixture and CI
- `docs/schema.md` — the database tables, where each is loaded from, and
  the open questions
- `docs/schema_diagram.md` — every table, its columns and keys, drawn
- `configs/canvas_definitions.yaml` — canvases, profiles, assignments; its
  inline notes explain each canvas's sizing and history
- `configs/view_templates.yaml` — every composition layout
- `configs/modifiers_{name}.yaml` — token vocabularies
