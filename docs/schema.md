# The database schema

The site's Postgres database, defined with Drizzle in `db/schema.ts`. Its
migrations are generated into `db/migrations/`. This page explains the
tables and the decisions behind them; the schema file has a comment on
every table and on the columns that need one.

**Status: draft.** Nothing reads or writes the database yet. The legacy
import and the loaders from the configs and inventory come next, in their
own PRs.

## Where the data comes from

The configs and the artwork stay the source of truth. The database is
loaded from them and never edited by hand where they already say something:

| Tables | Loaded from |
|---|---|
| `sports` | the sport directories (`canvas_definitions.yaml`) |
| `teams`, `team_aliases` | `configs/teams.yaml` |
| `tokens` | `configs/modifiers_{sport}.yaml`, with `extends` followed |
| `elements`, `element_files`, `element_file_tokens`, `logos` | `assets/inventory.tsv` |
| `programs`, `seasons`, `season_coaches`, `games`, `appearances`, `combinations`, `articles` | the legacy MySQL database first; after that, the site |
| `legacy_rows` | the legacy MySQL database |

## The tables

**Who and what.**
- `sports`: keyed by slug (`mens_basketball`), with the artwork directory name.
- `teams`: every team in `teams.yaml`, tracked or opponent. `name` is the
  folder name, which is also the key shared with the playoff engine.
- `team_aliases`: other spellings. An alias can be another team's name, so
  it is never unique.
- `programs`: a team in a sport. Seasons, elements and combinations belong
  to one.
- `seasons` and `season_coaches`: a program's season. `year_start` is the
  year it began (2019 for 2019-20), and `label` is how it is shown. Coaches
  are a separate table, in order, so a season can have two. A season with
  its full schedule (`schedule_complete`) holds no record: it is derived
  from its games. One without stores its record, entered by hand.

**Artwork.**
- `elements`: one element FOLDER (`2004 Maroon`) in a program and slot,
  with its first year, colorway, finish, design and sequence. Opponent
  helmets and hats from `Marks/` are elements of the opponent's program.
  `first_year` is null where the folder has none (`Marks/Baseball` hats
  like `Camo`).
- `element_files`: one artwork FILE, keyed by its path, with tree, viewpoint,
  form, sequence, number, surname, era and the inventory hash. `tree` is
  `uniform` for the sport tree and `mark` for native-scale `Marks/`, since
  a helmet has a file in each. Numbers are text and stay text.
- `element_file_tokens`: the patches and variations a file names.
- `tokens`: the vocabulary, one row per sport per token. A patch or
  variation has an `operation`: `adds`, or `removes` where the vocabulary
  says `operation: removes` (`Empty Shoulders`).
- `logos`: `Marks/Logos`, which are not uniform elements but are published
  beside helmets.

**Games.**
- `games`: one row per game, however many tracked teams played in it.
  Raleigh against Taylorsville is one game with two appearances, not two
  games. It has the date, sport, status (final, suspended, cancelled), a
  neutral-site flag and the site's name, the event (`Orange Bowl`, `NCAA
  Starkville Regional`) and its round, a doubleheader number, a forfeit
  flag, and the playoff engine's `game_id`.
- `appearances`: a team in a game, with its side, score and combination.
  Every game has exactly two, one per side.
- `combinations` and `combination_elements`: what a team wore, one element
  per slot, shared by every game it was worn in. A combination can hold a
  single slot: an opponent seen only by its helmet. `file_id` is set when
  one file is meant, such as a number or a shell.
- `articles` and `game_articles`: write-ups linked to games.

**Legacy.**
- `legacy_rows`: every row imported from the old MySQL database, keyed by
  schema, table and old id, with what it became (element, team, combination
  or game). It is the review list for the import, and it lets the import
  run again without duplicating anything.

## Decisions

- **Scores live on appearances, not on the game.** There is no "points for"
  or "points against": each side has its own score, so the game reads the
  same from both teams.
- **The old `location` column splits into three:** the side
  (`appearances.side`), a neutral-site flag, and the event and round. For
  example, `orangeBowl` becomes a neutral-site game with event `Orange Bowl`.
- **The old `type` column** (`SEC Game 2`, `NCAA Round of 64`) becomes the
  event and round.
- **Results are not stored.** They come from the two scores. Legacy `CNLD`
  and `SUSP` become the status `cancelled` and `suspended`.
- **A season's record is derived when its full schedule is in, and stored
  only when it isn't.** `seasons.schedule_complete` says which. A complete
  season's wins, losses and ties, overall and in conference, come from its
  games and can't be stored (a check enforces it). An incomplete one stores
  its record, entered by hand.
- **Which seasons get full schedules.** Every season with at least one
  uniform recorded, and for Mississippi State football every season from
  1936 on. Where only some games have uniform data and the rest are not
  wanted (Mississippi State baseball before 2011, which records only the
  postseason), the season keeps just those games and stores its record.
- **The old database's season records** are checked, not trusted: the
  import compares each with the games and lists the differences. Many old
  seasons hold only some games (1936 football is stored as 7-3, with only
  its Orange Bowl among the games).
- **A forfeit is a final game with `forfeit` set,** scored 12-0, as MHSAA
  counts a forfeit for its playoff tiebreakers. The flag keeps it apart
  from a game that was played. (Taylorsville's three 2020 forfeit wins are
  the first.)
- **A neutral site is named when it is known,** in `site`: Raleigh's and
  Taylorsville's 2022 openers were played at Wayne County.
- **Conference is per season,** not per team, because teams change
  conferences.

## Where it runs

On AWS Lightsail, as its own database (`unisdatabase`, with its own roles)
in the playoff engine's Postgres 17, with a nightly dump copied off the
server. The new site goes on the engine's server too if it fits: the
server has 3.7 GiB of memory and no swap, so the site must be built in
GitHub Actions rather than on the server, run with a memory limit, and the
server needs a swap file. If it still doesn't fit, the site moves to its
own Lightsail server and connects to the database there.

## Open questions

- **Which other tokens remove something.** `Empty Shoulders` is the one
  marked so far.

## Checked

The draft migration was applied to a scratch Postgres 16 and loaded with:

- every team in `teams.yaml`;
- every uniform and `Marks/` file in the inventory: 2,352 elements and
  8,295 files in all 7 sports;
- the legacy Raleigh and Taylorsville seasons and games.

The two schools' 15 games against each other merge into single games.
Both old schemas agree on every score and side, and they also agree on the
5 Mississippi State–Southern Miss games recorded in both.

## Changing the schema

Edit `db/schema.ts`, then regenerate the migration from `db/`:

```
npm ci
npm run typecheck
npm run generate
```

Commit the schema and the migration together. CI regenerates the migration
and fails if it differs from the committed one.
