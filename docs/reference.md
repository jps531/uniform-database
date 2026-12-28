# Pipeline reference

How the asset pipeline models, names, sizes and composes uniform artwork,
and the mistakes not to repeat. [README.md](../README.md) is orientation and
how-to; [CONTRIBUTING.md](../CONTRIBUTING.md) has the PR rules;
[CLAUDE.md](../CLAUDE.md) is the short list of rules AI agents must follow,
and points here for the detail. The golden suite has its own document,
[golden_suite.md](golden_suite.md).

Contents:

- [Pipeline reference](#pipeline-reference)
  - [Provenance — authored vs generated](#provenance--authored-vs-generated)
  - [Naming grammar](#naming-grammar)
  - [Invariants](#invariants)
  - [Eras, canvases and profiles](#eras-canvases-and-profiles)
  - [Nesting](#nesting)
  - [Composition](#composition)
  - [Venues](#venues)
  - [Icons](#icons)
  - [Never re-pad standardized output](#never-re-pad-standardized-output)
  - [Tried and reversed — don't re-derive](#tried-and-reversed--dont-re-derive)
  - [Publishing](#publishing)
  - [Gotchas](#gotchas)
  - [Known gaps](#known-gaps)

## Provenance — authored vs generated

Getting this wrong loses artwork. Every artwork path in this file is
relative to the artwork root, `assets/` in the project root: `Football/…`
is `assets/Football/…`. Scripts read relative artwork paths from there too.

| Tree | Status |
|---|---|
| `Marks/Football/*/Helmets Left\|Right` | authored, NATIVE scale — the source |
| `Football/*/Helmets Left\|Right` | **generated** from Marks |
| `Venues/*/*/… Cropped` | **generated** from `… Full` by derive_crops.py |
| everything else | authored, standardized in place |

Generated directories carry a `.generated` marker recording their source.
`pad`, `recanvas` and `derive_crops` all refuse to write into a directory
holding PNGs without one, and write one when they write files; `recanvas`
also refuses a destination equal to its source.

    find assets -name .generated | sort   # from the project root: 2 per
                                          # football team (Left, Right), plus
                                          # each Venues "… Cropped"

- **A marker is provenance, not a switch.** Never add one to an authored
  tree. `--force` writes one — so forcing a pad into an authored tree
  permanently mislabels it as rebuildable. To add files to an authored tree,
  pad into a `… STD` sibling, delete its marker, copy the contents across.
  A generated tree (helmets from Marks) is padded into directly.
- **A Marks tree that feeds a generated tree stays native; a terminal one is
  standardized.** Football helmet marks are rescaled on the way into
  `Football/` and must stay at native size (2238x1904 for a Speedflex).
  Baseball hat marks are consumed directly, so they sit on canvas.
- **Hat marks are for teams you do NOT track.** If a team with marks gains
  uniform data, move its hats into `Baseball/`, don't copy — a team in
  `Marks/` but not in a sport tree signals "uniforms not catalogued."

## Naming grammar

```
Element folder : {first_year_worn} {colorway} [{design modifier}]
File           : {element} [{form}] [{sequence}] [{number}] [{patch…}] [{surname}]
```

**The filename is a KEY, not a description.** It must be unique, stable and
parseable; the database carries the descriptive fields.

Token kinds, in `modifiers_{sport}.yaml`:

| kind / scope | Level | Examples |
|---|---|---|
| `scope: design` | folder | `Egg Bowl`, `Pinstripes`, `Keeper`, `85s` |
| `scope: patch` | file | bowl patches, `NCAA`, `Grad`, `SEC75` |
| `scope: variation` | file | `Teal Belt`, `Empty Shoulders` |
| `kind: finish` | folder | `Matte` |
| form: `shell` / `cut` / `style` | file | `Speedflex`; `Vest`; `Classic`/`Modern` hats |
| `kind: sequence` | either | `A`, `B` — bare disambiguators, no meaning |

- **`token` vs `label`.** Token is the exact filename string, label the
  display name (`SBC` / "Sun Belt Conference"). Colorways match on either
  the key or the label (`Powder` / "Powder Blue").
- **`default: true`** on a form token makes it win unasked: Speedflex for
  football helmets, Modern for baseball hats.
- **`operation: removes`** on a patch or variation marks it SUBTRACTIVE:
  it takes something away from the design rather than adding it.
  `Empty Shoulders` is the 2015 Mississippi State jerseys before shoulder
  numbers were sewn on. Left out, a patch or variation adds. Only patches
  and variations take it (`tests/test_configs.py` checks).
- **`shell_rules`** (football) say which shell a helmet shows for a
  season, by level. High school (an `mshs` team in `teams.yaml`): Classic
  through 2008, Speed 2009–2018, Speedflex from 2019. A design not drawn in
  that shell shows the nearest shell it has, in the order the shells are
  declared, the earlier on a tie. College levels will get their own
  rules; until then, and whenever no season is given, the `default` shell
  wins. The playoff engine applies the same rule.
- **Vocabularies extend one another.** `modifiers_shared.yaml` holds tokens
  used by more than one sport — conference, postseason, commemorative and
  university marks. They're shared because they're institutional, not
  because sports resemble each other. Football, baseball, basketball,
  soccer, volleyball and courts each `extends: shared`. Softball
  `extends: baseball`, and `mens_basketball` and `womens_basketball` each
  `extends: basketball`, so they reach shared through it. A token redefined
  in a sport's file wins; `colorways` MERGE down the chain (baseball's own
  list adds to shared's, so it still knows `purple`). Courts have their own
  vocabulary. Every sport slug needs a file — softball's and both
  basketballs' hold only the `extends` and `tokens: {}` — and a missing
  file or an `extends` loop stops every script that reads it, naming the
  file. One loader, `common.load_vocabulary`, serves them all.
- **Add every new colorway to `slots_global.yaml` too.** It drifted seven
  colorways behind the sport files once; cross-sport colour search depends on
  the global list. `tests/test_configs.py` now checks it.

## Team names

`configs/teams.yaml` lists every team folder name, in every tree: sport
trees, `Marks/` and `Venues/`. The folder name is the team's key, here and
in the playoff engine's `schools` table, so it is spelled one way
everywhere. `audit.py` fails any team folder not listed, and says when it
is an old spelling (`aliases`) of a listed team.

- **A Mississippi high school takes the playoff engine's name exactly**:
  `Madison St. Joseph`, `D'Iberville`, `Bay`. The engine is the source for
  them. `mshs: true` marks one in the registry, and `engine: false` one
  the engine doesn't have yet: private (MAIS) schools such as
  `Madison-Ridgeland Academy` and `Jackson Prep`, and closed ones such as
  `Bailey`. An out-of-state
  high school (`Madison LA`) is not `mshs`. `engine_names.py` checks both
  against the engine's region files, and CI runs it: an `mshs` name the
  engine lacks, an `engine: false` name it now has, or an unmarked name it
  uses all fail.
- **Any other team whose name an engine high school uses adds its
  mascot**: `Louisville Cardinals` beside the high school `Louisville`,
  `Columbia Lions`, `Houston Cougars`, `East Central Warriors`. The high
  school keeps the plain name.
- **Everyone else keeps the name already used by `Marks/Football`**
  (`Appalachian State`, `Miami`, `SE Louisiana`, `ULM`); a team with no
  helmets keeps the name its first artwork came in under.
- **`St.` with a period**, never `St` or `Saint`; `Saint Louis`, as the
  university writes it, is the one exception.
- **The folder name is a key, not what the site shows.** Where the site
  should show something else, `display` gives it (`Hawaiʻi` for Hawaii,
  `Pittsburgh` for Pitt, `Texas A&M - CC` for Corpus Christi); a former
  name still wins for its seasons.

To rename: add the old name to the team's `aliases`, then run
`scripts/migration/rename_team.py OLD NEW` (dry run first). It moves every
`Marks/{Sport}/{OLD}` and `Venues/{Sport}/{OLD}`, merging into an existing
folder file by file. It refuses a team with uniform data: that rename also
touches the golden suite, so do it by hand. The database loaders
(`scripts/database/`) then rename the team's row in place, keeping its
games and elements, because the old name is its alias (an alias that is
another team's name, like Columbia Lions' `Columbia`, is never taken for an
old name). `tests/test_configs.py` checks
the registry itself: unique names, the `St.` rule, unambiguous aliases and
former names, and former names that never overlap.

A school's real earlier name is a **former name**, not an alias:
`former_names` gives it with the seasons it covers (Memphis: Memphis State
through 1993; Louisiana: Southwestern Louisiana through 1998, then
Louisiana-Lafayette 1999-2016), and the database shows it for games in
those seasons (`team_names` and the view `appearance_names`;
`docs/schema.md`). The folder keeps the current name. An alias is only
another way of writing the same name: a short form, a spelling, a
disambiguation (`Miami (FL)`, `Howard (AL)`).

## Logos and graphics

Neither is a uniform element: no profile, no eras, never padded, and the
era, anchor, provenance and numbering checks never see them. Each has a
canvas in `canvas_definitions.yaml` and a section at its end saying what a
name may be; `audit.py` checks the canvas, DPI and names.

**Logos** follow the helmet marks:

```
Marks/Logos/{Team}/Logos {Standard|Inverse}/{element}/{element}.png
element = [{first year}] {program} {role} [{sequence}]
```

- **One logo, two views.** Standard, and Inverse for dark backgrounds,
  which often drops the white keyline on purpose. The same logo keeps the
  same element name in both views, like a helmet's left and right.
- **Program** is `Athletics` (the school-wide mark) or a sport's directory
  name (`Baseball`, `Men's Basketball`). **Role** is `Primary`,
  `Secondary` or `Tertiary`, the playoff engine's three logo slots.
  **Sequence** (`A`, `B`) tells apart logos sharing year, program and role.
- **The year is optional** until known, and adding one later is the one
  rename a logo gets.
- **Not in the name:** level (FBS, HS, …: it changes, as Jacksonville
  State's did), retirement (a year span in the database, so a name never
  changes when a logo retires) and the keyline.
- **Canvas `logo`, 1000x1000, `fills: free`:** only the size is checked.
  Logos keep their margins and placement as drawn, off-centre ones too.

New logos arrive through `migrate_logos.py`: `plan` writes a TSV guessing
each file's team, program, role, view and sequence from its staging
folders (an `Alternate` folder is Secondary, `Inverse` the Inverse view,
`Archive` noted for the database); edit it, then `apply` copies.

**Graphics** are hand-made pieces in named sets, one canvas per set:
`Graphics/Egg Bowl/{year}.png`, one per game since 1969, with `1986` and
`1988` split into `First Half` and `Second Half`. They may be composed one
day; for now each is authored whole. A new set needs a canvas and an entry
under `graphics`.

## Invariants

**Element identity is the FOLDER; variants are the FILES.**

**Scope is structural.** Folder-level tokens are designs, file-level ones are
patches or variations. No token appears at both levels within one sport's
vocabulary (`tests/test_configs.py` checks it; Southern Miss's `Eagle` bumper
became `EagleHead` because `Eagle` is also a design). The artwork is held
to it too: `audit.py` fails an element folder that names a form (a shell,
cut or style), so `2004 Navy Speedflex/` is `2004 Navy/`, with the shell
only in the file name. It also fails a word in a file name, after the
element, that is not a token of the sport's vocabulary (courts: of
`modifiers_courts.yaml`), a number or a sequence letter, which catches
misspellings like `Speedlfex`. Jerseys are excepted, since their file names
may end in a player's surname (`2025 Black 1 Jones`), so a misspelled token
on a jersey still reads as a surname.

**Era is a property of the element, never the year.** Derive it from content
size. Two designs debuted a season early; 1947 Maroon looks leather-era by
year but is plastic by size, and the file is right.

**Numbers are opaque strings.** `03` ≠ `3`, `00` ≠ `0`. Never `int()` them.

**Numbers are per-viewpoint.** Resolution: the numbered file, else the
unnumbered one, else fail — never a file with a different number. With no
number requested, an unnumbered file comes first. This needs one invariant: within each full
discriminator set `(element, viewpoint, form, sequence)`, files are ALL
numbered or ALL unnumbered. Check at that granularity — at
`(element, viewpoint)` alone it over-reports badly.

**Full discriminator set:**
`(element, viewpoint, form, sequence, number, player)`.

**No generic fallback.** Every element names its own artwork. Generic pants
were replaced by explicit duplicates because a fallback branch can mask a
real gap. Don't reintroduce one.

**A disambiguator appears only where a name would otherwise be ambiguous.**
`Classic`/`Modern` appear on 2 of 54 hats. Don't "fix" this by adding the
token everywhere; the cut is already identified by content size. **Soccer
keepers are the deliberate exception:** every long-sleeve keeper carries
`Long Sleeve` (2018 Green, 2019 Blue and 2022 Green Long Sleeve Keeper),
naming the cut for people. Content size still decides the canvas, so the
token is never what makes a keeper long-sleeved.

**`viewpoints` ≠ `symmetric`.** One is what artwork exists; the other is
whether the left view adds information.

**Viewpoints may hold different file counts for one element.** Not a defect.

## Eras, canvases and profiles

Profiles live in `configs/canvas_definitions.yaml`, keyed
`{sport}-{slot}-{viewpoint}`. The sport is required — without it, baseball's
1777px jerseys were matched against football's eras and everything came back
unmatched.

- **Eras match on CONTENT size**, within a 5px tolerance. The closest
  distinct pairs are 8px apart (football jersey back D 1414 vs E 1406 wide;
  jersey front D 2039 vs N1 2031 tall), so keep tolerance below that. At 5
  their windows still overlap by a few pixels; a size there takes the
  CLOSEST era. (Helmet back E2, 674 wide and 7px from E, was the closest
  pair until it proved to be era E plus stray pixels outside the outline;
  cleaned, all six files measure as E and the era was removed.)
- **Eras are shared across teams and manufacturers.** Football jerseys carry
  A–E (Adidas), N1–N3 (Nike), UA1 (Under Armour) — parallel tracks, not a
  sequence. Women's basketball shorts and volleyball's cuts are parallel too.
- **An era may set `canvas:`** to override the slot canvas — used where one
  cut is far larger than the rest (baseball three-quarter sleeves, soccer and
  volleyball long sleeves).
- **An era may set `scale:`**, baked into the standardized file. Only the
  football helmet PROFILE eras (left and right) carry one, because their
  source lives in `Marks/` at native size. These are the only DESTRUCTIVE eras
  to re-pad.
- **Football jersey and helmet-face era A were rebased** to their stored size
  (1604x1862 and 636x716, scale 1). They used to be authored larger and
  reduced by 21.5/24 and 716/935; the reduction is now permanent, so new era
  A work is drawn at the size it ships at. Pre-scale originals no longer
  match any era — re-padding one fails loudly rather than mis-scaling.
- **Declare each era explicitly** rather than widening tolerance.
- **Softball's profiles are copies of baseball's**, not references: the key
  carries the sport. Change a size in one, change it in the other.
- **Restyling artwork moves its content bbox.** Re-measure the profile after
  any stroke or outline change.

**Canvas size.** A `fills: pad` canvas is the largest post-scale content of
every era assigned to it, plus 1px each side horizontally, and exactly the
tallest content vertically (artwork sits on the top edge, so the anchored
axis needs no margin): width = widest + 2, height = tallest. Measured from
the config, every padded canvas follows that except two:

- `football_helmet_profile` is exactly its content, 940x854, with no margin
  at all (940 wide from era F, 854 tall from era D).
- `football_helmet_face` is 678 wide against 667 of content (era E back),
  5px left and 6px right — wider than the rule's 669 because it was sized
  for the removed 674px era E2. It stays 678 by decision: resizing would
  re-place every helmet front and back for nothing visible.

Padding puts every era at one placement and bakes in scale — it is NOT
headroom. A file that would fall outside its canvas is skipped by `pad`,
which prints the smallest canvas that would fit it. `fills: fill` canvases
— football pants and sleeves, icons, fields and courts — have canvas =
content and absorb no drift; fix drift at source there. Baseball and
softball pants are padded.

**Anchors are top-centre everywhere.** Resizing a canvas therefore never moves
artwork — except in views whose own canvas size was derived from element
extents (the cropped football views), which must be recomputed.

## Nesting

`nest_elements.py --sport {sport}` derives the element folder as the filename
minus everything that isn't design:

- **Stripped:** patch and variation tokens; form tokens; the number, wherever
  it sits (`2015 White 85s 19 Grad`); a sequence letter right after a
  stripped token or the number.
- **Kept:** everything else. Keeping is the DEFAULT, so a token of an
  unexpected kind stays in the name rather than vanishing.
- A letter after a number is a variant (`34 A`); after the colorway it's a
  design (`2014 White A` and `B` are different helmets).
- **Surname** is a parsed field: a trailing capitalised word outside the
  design vocabulary (`18 Girodo`). Eyeball the extracted surnames after any
  parse.
- Match the vocabulary by LONGEST MATCH first: `Flying M` and `M over S` end
  in a capital, `DWS100` in digits. Tokens of one length go alphabetically,
  so a dry run prints the same way every time.

## Composition

`compose.py` takes one optional flag per slot (`--helmet`, `--jersey`,
`--hat`…) plus a `2` form for combo views (`--jersey2`, `--number2`); the
template decides which it needs. `--with TOKEN` requires a token,
`--player SURNAME` picks between same-number files, `--season YEAR` applies
the team's shell rule, `--json` writes a structured result, `--pictures`
saves the web pictures.

**Candidate ranking:** requested number → every `--with` token → requested
player → FEWEST unrequested tokens → `default` form → filename. With
`--season`, the rule's shell (or the nearest one the element has) counts as
requested, unless `--with` names a shell. Ranking on
number alone once picked `… Grad NCAA.png` over the plain file because a space
sorts before a period.

**Recipes.** Other scripts import `compose.py`. A `Composer` plans a view of
one or two `Kit`s, `draw()` pastes it and `save_pictures()` saves it as WebP
with 1600, 800 and 400 pixel longest sides. A plan's recipe is all that
decides the finished picture: the canvas, each file's sha256 with its
position, scale and rotation, the sizes saved, and `VERSION`. Its
`fingerprint()` names the picture, so games that look alike share one and a
changed drawing or layout makes a new one. Raise `VERSION` when a change to
the drawing code makes the same recipe come out differently; a test compares
a small drawing with `tests/data/composer_v{VERSION}.webp`.

**Which views fit.** `Composer.views()` lists a combination's views: those
that show every slot of each uniform, in its jersey's sleeve cut. The rules
are `compose.constraints()`, which the golden planner uses too.

**One element by itself.** A history page shows each element once, and
`Composer.piece()` picks that picture. `pieces` in `view_templates.yaml`
lists each slot's views in order, and the first that fits the sleeve cut and
has every drawing it needs is used. `helmets-2` (both sides), `jersey-icon`
and `pants-icon` are the stand-ins for elements with few drawings. The number
is one drawn in every view: a drawing without a patch or variation first
(graduation and conference patches are fine: `piece_patches` in the same
file), then the number worn in the most games, then the lowest drawn. Its
views show the same conference's patch where they can. A helmet's shell is
the one its first season calls for.

**Templates** (`view_templates.yaml`, 54): football 11, baseball 10, softball 5,
men's and women's basketball 6 each, soccer 10, volleyball 6.

- Placements are `x` = horizontal centre, `y` = top. `uniform: 2` marks the
  second kit in a combo, deliberately smaller as an inset; in soccer it is
  always the keeper.
- Cut variants (`-tq`, baseball only; `-ls`, soccer) exist because those
  eras sit on different canvases. Folded templates (`volleyball-jersey`,
  `volleyball-combo`, `soccer-condensed-combo`) accept any cut.
- **Choosing the wrong cut variant clips silently**, so take a combination's
  views from `Composer.views()`, which goes by the jersey's era: a
  long-sleeve keeper needs `soccer-combo-ls`.
- z-order: shorts under jersey except in condensed views; shorts front over
  back; the uniform-2 inset above uniform 1.

## Venues

Fields and courts are NOT uniform elements. They stay out of combinations
because `field` and `court` appear in `directory_slots` (path parsing) but
NOT in `slots_hailstateunis.yaml` (what a combination picks from). That
separation is the whole mechanism — don't "fix" it.

`Venues/Basketball` is ungendered: both programs share Humphrey Coliseum.
Crop geometry is per sport and measured, never inherited: football's is
centred, baseball's and basketball's trim from the bottom only.

## Icons

Separately drawn 750x750 squares, authored, not derivable from views. One per
element, plus extras only where a number or bowl patch is visible at that
size. Resolution drops shell, number and bowl patch and KEEPS design
modifiers — `2012 White Egg Bowl` is a different element from `2012 White`.
Icons can exist with no matching element and vice versa.

## Never re-pad standardized output

`pad` resolves an era from content size and applies its scale. Run on output
whose correction is already baked in, it applies the scale twice — or
matches no era and silently writes nothing.

**This destroyed 36 jersey and 8 helmet elements** (football era A, recovered
from iCloud's 30-day window). A re-pad measured 1604x1862 against a profile
then listing 1790x2078, wrote nothing, and `rm -rf` of the source did the rest. The
old guard only compared canvas size, and the same pass had changed the
canvas. It now refuses any file whose content matches what an era's scale
PRODUCES, and skips any file already sitting on the slot canvas or on any
era's own `canvas:`, whatever order the files come in. `fills: fill`
canvases are exempt from that canvas check: source cropped to its content
already IS the canvas there, and the post-correction check still catches
scaled output. Fully transparent files count as neither source nor output,
and a pad that writes nothing leaves no destination and no marker.

| Tool | Use on |
|---|---|
| `standardize.py pad` | authored source only |
| `recanvas.py` | standardized files → a new canvas, scale untouched. Slot canvas only, top-centre: a cut with its own era `canvas:` is reported as too big, not placed |
| `classify.py` | anything you're unsure of: RAW / OLD-STD / NEW-STD, SCALED. On a `fills: fill` canvas it says FILL: canvas size can't tell source from output there. It reads a viewpoint folder as `pad` does, so a `… STD` sibling classifies too |

A standardized tree can't be surveyed for era coverage either — survey the
source, then verify output by checking each file equals its canvas.

## Tried and reversed — don't re-derive

- **Corner-anchored helmet profiles.** Kept shells aligned across eras, but
  nobody overlays eras, and a facemask-less leather helmet showed 265px of
  empty space. Content balance beats shell alignment.
- **Baking the hat scale to fix stroke weight.** Hats compose at 19% and their
  outline rendered ~1px against the jersey's 6px. Baking the scale shrinks
  the outline too, so the rendered stroke is identical and only resolution is
  lost. The fix was an artwork change: thicken the source stroke by 1/scale.
  Master scale and stroke weight are separate problems.
- **Canvas headroom.** ~7–12% margins cost football_jersey 21% of its area.
  Replaced by the 1px rule.
- **A `role` axis** (soccer field/keeper, volleyball libero). Keepers are
  distinct designs (`Keeper` token); a libero wears an existing jersey. Roles
  exist at the appearance level, not the asset level.
- **Generic fallback artwork.** See Invariants. The one-off
  `expand_generics.py` that replaced it was applied and then deleted; it's in
  git history if ever needed.

## Publishing

`scripts/publish/publish.py` puts artwork in the image bucket (Cloudflare
R2), one bucket shared with the playoff engine (mshsfootball.com), served
at `https://images.unisdatabase.com/{key}`. unisdatabase.com is the
site's top-level domain and holds anything shared; team and league
domains (HailStateUnis.com, ToTheTopUnis.com, mshsunis.com, msfbunis.com)
will route to pages of the site. The
`archive/` prefix is written only from here; the engine writes only under
`engine/`. Each site has its own key.

- **What, for now:** `Marks/Football/{Team}/Helmets Left|Right` and
  `Marks/Logos/{Team}` of every `mshs` team. The rest of the archive follows
  once the schema exists.
- **Only audited artwork.** The committed inventory picks the files, and a
  file whose sha256 differs from its row (the first 16 hex), or is missing,
  stops the run before anything is written.
- **Keys mirror artwork paths.** Every segment slugged (lowercase;
  apostrophes, periods and anything but letters, digits and spaces
  dropped; spaces to underscores), `.png` dropped, then the first 8 hex of
  the sha256 and the size:
  `archive/marks/football/raleigh/helmets_left/2004_maroon/2004_maroon_speed/{hash}/512.webp`.
  `St. Andrew's` is `st_andrews`, `Texas A&M` `texas_am`, `Co-Lin` `colin`;
  two paths slugging alike stop the run.
- **Sizes:** `original.png` as drawn; `512.webp` lossless (the engine draws
  share images from it); `320`, `192`, `160` and `96` `.webp` lossy at
  quality 90. Each number is the longest side; nothing is enlarged.
  Images are cached as immutable: a redrawn file gets a new hash, so a new
  key.
- **The export,** `archive/export/v1/football.json`, cached for five
  minutes: `teams`; `helmet_designs`, each with year, colorway, finish,
  sequence and modifier parsed from its element name and a `shells` list
  of `{shell, number, left, right}`; and `logos`, one per treatment, with
  program and role as codes. Each file is `{prefix, file, hash}`. An entry
  keeps its `updated_at` until it changes. Consumers never parse a key.
- **The stadiums,** `archive/export/v1/venues.json`: every venue of
  `configs/venues.yaml` with a `key`, the ones the playoff engine shares
  (the MHSAA title games' four stadiums). Each has its `key`, `name` to
  show, `city`, `state`, `latitude`, `longitude`, `opened`, `closed`,
  `former_names` (`{name, first, last}`, ISO dates, null where open-ended)
  and `updated_at`. This repository owns those facts; the engine owns
  which stadium hosts which game, its high schools' own fields, and its
  moderators' corrections. A reader links by `key`, never by name: it
  outlives a rename, and a published key can't be dropped.
- **The sweep:** an image no export in `archive/export/v1/` points to is
  deleted 90 days after it was first found unreferenced;
  `archive/state/unreferenced.json` records when. `archive/composed/` is
  left alone: `pictures.py` clears its own.

### Uniform pictures

`scripts/publish/pictures.py` draws the finished pictures of uniforms with
`compose.py`, uploads them beside the artwork, and records in Postgres what
shows each (`docs/schema.md`, "Pictures"). It is one command, and each run
does only what has changed since the last.

- **What:** each tracked team's uniform in each game, in every layout that
  fits it; each element by itself; and each patch or variation, as the one
  drawing that shows it. Games that look alike share a picture.
- **Where:**
  `archive/composed/{sport}/{team}/{view}/{fingerprint}/{1600,800,400}.webp`.
  One folder serves games and history pages, since the same picture can be
  both. A drawing by itself has its viewpoint as its view (`front`).
- **Which drawings** go in each is worked out from the committed inventory
  and the database, which must agree, so a dry run needs no artwork. A
  drawing about to be used must be here and match the inventory.
- **A run stopped partway** is simply run again. The database is written
  last, so the site never points at a picture that isn't there.
- **What can't be drawn** (a number no file has) is listed by game count, and
  the game shows its combination's usual picture.
- **A picture nothing shows** is deleted 90 days after it was found.

## Gotchas

- iCloud evicts files to `.name.png.icloud`. From the project root, run
  `find assets -name "*.icloud" -exec brctl download {} \;` before any
  scan.
- Finder "rotate" writes an EXIF tag rather than rotating pixels. Every
  script opens artwork through `common.open_rgba`, which applies
  `exif_transpose`, but on a SQUARE image a wrong orientation is invisible
  to every size check — 37 pants icons composed sideways once.
- Hidden files are skipped by one rule (`common.pngs`): any dot-file or
  dot-folder below the folder being walked, so AppleDouble `._*.png` files
  never count as artwork, and a checkout under a dot-folder isn't hidden.
- DPI has arrived as 300, 150, 144, 72 and untagged. Photoshop places by
  physical size, so mixed DPI makes transform percentages meaningless.
- Jersey backs can't distinguish Nike early (1414x2042) from Adidas D
  (1414x2039) — inside tolerance, ~17 files carry the wrong label. Harmless
  (both scale 1.0). If manufacturer matters, it needs a filename token.
- "Shares a canvas" and "shares dimensions" are different claims — football
  jersey fronts and backs differed by 19px in eras B and C.
- `offsize.py` says "exact" only when it checked at least one file. A path
  matching no profile is listed under `!! skipped`. It used to build profile
  keys without the sport, miss every lookup and still report "exact". Files
  standardized in place sit on their padded canvas (the slot's, or an
  era's own) and are skipped, so run it on authored or raw source.
- Inside overlapping tolerance windows (e.g. jersey back D/E, 1409–1411px
  wide — see `canvas_definitions.yaml`), every script picks the CLOSEST era (smallest
  |dw| + |dh|, ties to the first listed): one matcher, `common.match_era`,
  serves `pad`, `survey`, `offsize`, `migrate_marks`, `classify` and the
  golden suite. `pad`, `offsize` and `migrate_marks` used to take the first
  listed, so a size between two eras could read differently in different
  scripts. Tolerance comes only
  from the config; a config without `tolerance` exits.
- Exporting from Numbers: CSV cells keep their displayed decimal places, so
  set them before exporting or scales round to integers.

## Known gaps

The current list of every gap below is `uv run scripts/migration/audit.py`
(warnings; `--all` for every file), not counts kept here.

Near-misses: files a few px off their profile — within tolerance, so they
standardize fine; some are the Nike/Adidas jersey-back overlap above.
`offsize.py` measures authored source (see Gotchas).

Squared edges, accepted: until the fix, `pad` pasted each file with itself
as the mask, which squared the alpha of every anti-aliased pixel (128 -> 64).
Every tree standardized in place before then keeps those edges; its
unsquared originals exist only in the Phase 0 backups. Generated helmets
are rebuilt from native Marks, so re-padding them restores theirs.

Coverage, not correctness, all accepted: Southern Miss jerseys and pants
drawn only as icons (`icons` warnings, icon with no element); Ole Miss and
Southern Miss helmets drawn only as generated Left/Right views, with no
authored front or back (`views` warnings); and Ole Miss `1979 Navy`, one of
those helmets, which also has no icon.

The Southern Miss bumper token was renamed `Eagle` → `EagleHead` in config;
its artwork files are renamed by hand, outside the repository.
