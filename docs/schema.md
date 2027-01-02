# The database schema

The site's Postgres database, defined with Drizzle in `db/schema.ts`. Its
migrations are generated into `db/migrations/`. This page explains the
tables and the decisions behind them; the schema file has a comment on
every table and on the columns that need one.
[schema_diagram.md](schema_diagram.md) draws every table and how they
connect; it is written from the schema, never by hand.

**Status:** four loaders write to it: every element and artwork file
from the inventory (`scripts/database/elements.py`), Raleigh's and
Taylorsville's football games (`scripts/database/hs_games.py`), what
those two teams wore in each game (`scripts/database/hs_uniforms.py`), and
Southern Miss's football games (`scripts/database/cfb_games.py`), all
below. The other legacy programs and logos come next, in their own PRs.

## Where the data comes from

The configs and the artwork stay the source of truth for the artwork. The
database is loaded from them and never edited by hand where they already
say something:

| Tables | Loaded from |
|---|---|
| `sports` | the sport directories (`canvas_definitions.yaml`) |
| `teams`, `team_aliases`, `team_names` | `configs/teams.yaml` |
| `tokens` | `configs/modifiers_{sport}.yaml`, with `extends` followed |
| `elements`, `element_files`, `element_file_tokens` | `assets/inventory.tsv`, by `elements.py` |
| `attributes`, `attribute_values` | `configs/attributes.yaml`, by `attributes.py` |
| `element_attributes` | the reviewed labels in `configs/labels/`, by `attributes.py` |
| `element_attribute_files` | the same labels, for those true of some drawings only |
| `appearance_drawings` | worked out from the games and the drawings, by `drawings.py` |
| `logos` | `assets/inventory.tsv`, in a later loader |
| `programs`, `seasons`, `coaches`, `season_coaches`, `games`, `appearances`, `appearance_keepers`, `appearance_files`, `appearance_tokens`, `appearance_seeds`, `combinations`, `articles` | the legacy MySQL database first; then the importers and the site |
| `conferences`, `conference_names`, `conference_memberships`, `conference_levels`, `program_levels`, `level_names` | `configs/conferences.yaml`, by `conferences.py` |
| `venues` | the playoff engine's locations, for Mississippi high schools; by hand elsewhere |
| `tags`, `appearance_tags` | `configs/tags.yaml`, by `tags.py`: by rule, and from its list |
| `legacy_rows` | the legacy MySQL database |

Games don't stay frozen at the import. Once the site is live, two more
sources write to them:

- **Importers** from the APIs: CollegeFootballData and
  CollegeBasketballData for college schedules and scores, and the playoff
  engine for Mississippi high school games from 2025 on. Each game records
  where it came from in `games.source`.
- **Submitted corrections,** reviewed and approved before they change
  anything, as the playoff engine's overrides are. Their table comes with
  the site; an approved one sets `source` to `override`.

## The tables

**Who and what.**
- `sports`: keyed by slug (`mens_basketball`), with the artwork directory name.
- `teams`: every team in `teams.yaml`, tracked or opponent. `name` is the
  folder name, which is also the key shared with the playoff engine.
  `display_name` is the name the site shows where it isn't the folder
  name (`Hawaiʻi` for Hawaii, `Pittsburgh` for Pitt), from `display` in
  `teams.yaml`; null shows `name`.
- `team_aliases`: other spellings. An alias can be another team's name, so
  it is never unique.
- `team_names`: names a team really had before a rename, each over a span
  of school years, by the year each began (Memphis was Memphis State
  through 1993), from `former_names` in `teams.yaml`. A spring sport's
  season falls in the school year before: IUPUI, renamed in July 2024,
  through 2023, is football's 2023 season and softball's 2024. A game shows the name the team had that season: the
  view `appearance_names` gives each appearance its name, the former name
  whose seasons cover the game's season, else its display name, else its
  folder name. The game's season is the appearance's, or the other side's
  for a team that isn't tracked, so a January bowl counts in the season
  before. A spelling or
  short name (Miami (FL), Gardner–Webb) is an alias, not a former name. A
  team can have had one name twice: New Orleans was LSU New Orleans
  through 1973 and is again from 2026.
  The years are reviewed: Mississippi State's Wikipedia pages fix Memphis
  State's last season (1993) and bound the others, whose rename years are
  recalled and were confirmed in review.
- `programs`: a team in a sport. Seasons, elements and combinations belong
  to one.
- `conferences`, `conference_names` and `conference_memberships`: a
  program's conference over a span of seasons, as the playoff engine keeps
  regions. By program, not team, since a school's baseball can be in a
  different conference from its football. A season's conference is the
  membership that covers it: one with no conference means independent,
  unless `known` is false, and no membership means it isn't recorded. One no
  source gives says what it was worked out from (`unconfirmed_reason`). The
  view `program_conferences` gives each with the conference's name at the
  time, `Independent` or `Unknown`, and `current_conferences` each program's
  today, or that it is discontinued (`programs.discontinued`).
  `conference_levels` and `program_levels`
  give the level each played at (FBS, Division II, NAIA), and
  `level_names` what it was called at the time. "Conferences", below, has how it is
  loaded.
- `coaches`: a coach as a person, once, so one coach's seasons at every
  school they led can be listed together.
- `seasons` and `season_coaches`: a program's season. `year_start` is the
  year it began (2019 for 2019-20), and `label` is how it is shown.
  `season_coaches` links a season to its coaches, in order, so a season can
  have two or more, each with a note (`Interim`). Each of a team's games names its coach (below).
  A season with its full schedule (`schedule_complete`) holds no record: it
  is derived from its games. One without stores its record, entered by
  hand.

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
  neutral-site flag and the venue, the event, sub-event and round, a
  doubleheader number, a forfeit flag, whether it was played (a forfeit
  may not have been), the ruling that changed its result, if one did,
  whether it was a conference or region game, how many overtimes, for
  baseball and softball the innings played when they weren't the
  regulation length (10 for one extra inning, 7 for a game shortened by
  weather or the run rule; null for a regulation game: nine innings, seven in high school) and those it was
  scheduled for, when they weren't (7 for a shorter doubleheader game, so
  8 innings played are extra innings), its source, the playoff engine's
  `game_id`, and a note for what no other column holds.
  A game cancelled before its opponent was known (Mississippi State's
  2020 SEC Tournament quarterfinal) has one appearance, no scores, and its
  note says who it would have been.
- `venues` and `venue_names`: where games are played, with coordinates for
  maps. One row is one place, under its current name, and `venue_names`
  has the names it had before, each over a span of days (Keesler Federal
  Park was MGM Park until May 2023), from `former_names` in
  `configs/venues.yaml`. The view `game_venues` gives each game the name
  its venue had that day, else the current one, without a place in
  parentheses (`Tiger Stadium (LA)`), which `display_name` drops. A
  Mississippi high school venue carries the playoff engine's location id,
  and its coordinates are copied from the engine, so both sites put it in
  the same place. A college stadium the engine also uses goes the other
  way: its names and coordinates are `configs/venues.yaml`'s, published for
  the engine by `publish.py`.
- `appearances`: a team in a game, with its side, score (and, in soccer, its
  shootout's) and combination,
  and its official result where a ruling changed it. Every game has
  exactly two, one per side. A tracked team's appearance
  also names its season and, when the season had more than one coach, which
  coach coached that game. Where no photo or video shows what it wore,
  `unconfirmed_reason` says so, and why the combination given is the
  likeliest; null means confirmed.
- `appearance_keepers`: in soccer, the goalkeeper's kit, worn beside the
  team's: a combination of the same program, with the number and player to
  show on it, and why it isn't certain, if it isn't. No row means it isn't
  known. A row of `appearance_files` or `appearance_tokens` marked `keeper`
  is about this kit. In volleyball it is the libero's jersey, one of the
  team's own in another color.
- `appearance_files`: which file to show for one game in place of the
  combination's, one per slot and view: a player's number and name on the
  day he had a memorable game, or one bowl's drawing where an element has
  two. A file is one drawn image in one view, so each view drawn gets its
  own row, and a number and a patch show together only where a file was
  drawn with both.
- `appearance_drawings`: the drawing a game shows of each piece from each
  side: the file chosen above, else the one its number, helmet type and
  patches pick. `drawings.py` works it out just as the pictures are, so it
  is never entered. It is how a search knows which version of a helmet a
  game wore.
- `appearance_tokens`: the patches and variations worn in a game beyond
  its combination's elements: a bowl patch, a season patch (Southern Miss's
  CFB150 in 2019), a memorial sticker.
  This is the record of what was worn, whatever file is shown; where no
  file is chosen, the loader picks one carrying these tokens, as
  `compose.py --with` does.
- `appearance_seeds`: a team's seed in a tournament game, for either side,
  one row per kind, so a team can have two at once. It belongs to the game,
  not the season: conference and NCAA seeds differ. No row means unseeded,
  or not found. The kinds:

  | Kind | Ranks the team among | `group_name` | Used for |
  |---|---|---|---|
  | `tournament` | the whole field, the event's one kind of seed | none | conference tournaments, the College Football Playoff |
  | `national` | the whole field, beside or instead of a regional seed | none | NCAA baseball, softball and soccer; NCAA basketball's four 1 seeds, ranked since 2004 |
  | `regional` | one regional or region of an NCAA tournament or the NIT | its name, where known: `Baton Rouge Regional`, `East Region` | NCAA baseball, softball, soccer and basketball, and the NIT |
  | `region` | its Mississippi high school region, by finish | the region, always: `Region 5-2A` | MHSAA playoffs |
  | `world_series` | the teams at the College World Series, seeded there | none | the College World Series of 1990, 1997 and 1998, in its games alone |
  | `division` | its division of a conference, each seeded apart | the division, always: `West Division` | the SEC Tournament in men's basketball, 1994 to 2011 |

  LSU in the 2019 Baton Rouge Regional has two rows: `regional` 1 and
  `national` 13. `group_name` is the team's own, so in a super regional it
  can differ from the game's `sub_event` and from the opponent's.
- `tags` and `appearance_tags`: labels for games. Some are added by hand
  (`Homecoming`, `Super Bulldog Weekend`); others by rule
  (`Opening Weekend`, `Thanksgiving Day`). Each tag on a game records
  which. A tag is on a team's side of a game, as one game can be Jones's
  road opener and MGCCC's homecoming. "Tags", below, has the rules.
- `same_day_appearances` (a view): a school's games on one day in different
  sports, each paired with each other one, and whether both were at home.
  With `combinations` it answers what baseball and men's basketball wore
  the same day, and whether those two were ever worn together again.
- `combinations` and `combination_elements`: what a team wore, one element
  per slot, shared by every game it was worn in. A combination can hold a
  single slot: an opponent seen only by its helmet.
- `number_rules`: the uniform number a program's games show, and who wore
  it. A number picks the drawn file in every slot and view drawn with it:
  the element's file with that number (and no patch), else its unnumbered
  one. Each rule has a scope, and a game takes the narrowest that covers
  it: a game; a combination in a span of seasons; a jersey in a span of
  seasons; a span of seasons; or the program's default. A player is named
  on a rule, so a name shows only in that rule's games (Raleigh is #4 by
  default, and #4 Suntarine Perkins in 2019-2022). The view
  `appearance_numbers` gives each appearance its rule, number and player.
  A combination is its elements alone: a number never makes a combination
  of its own.
- `articles` and `game_articles`: write-ups linked to games.

**Attributes.** What a piece can be filtered by beyond its color, finish and
design, which are columns of `elements`: Mississippi State's record in
helmets with a silver stripe.
- `attributes`: what can be recorded for each slot (`stripe_color` of a
  helmet), with its name on the site.
- `attribute_values`: the approved values of each. An attribute or value not
  here can't be recorded: the database refuses it.
- `element_attributes`: one fact about one piece. A stripe of three colors
  is three rows, in order (`position`; the attribute's `value_order` says
  what the order means). A jersey's second stripe is `item` 2, so its
  style, colors and location stay together. A row with a `token_id` is true
  when that patch or variation is worn, in place of the piece's own, or
  beside them if it `adds`.
- `element_attribute_files`: the drawings a fact is true of, when it isn't
  true of them all (`by_drawing`). The 1996 Maroon helmet's Keffer McGee
  sticker is on back B alone, so only the games showing back B have it.
- A fact true in some seasons only has its `first_season` and `last_season`,
  either empty for no limit: the 1991 White jersey was Apex's from 1993.
- **Patches.** A jersey's labels describe every patch it ever had; its games
  record only that one was worn (`appearance_tokens`), and only if the jersey
  didn't always have it. So the 2019 Maroon jersey's labels have the SEC's,
  CFB 150 and three bowls', and a game of 2019 has the token `CFB150`. Where
  each sits (`patch_location`) is the player's own right or left.
- The view `appearance_attributes` puts them on each uniform worn, with any
  patch or variation of that day, and the season, taken into account. A
  patch worn that day is there as the jersey's labels describe it. One they
  don't (a sport not labeled yet) is there by its name alone. Either way, a
  jersey with no patch of its own doesn't say `none` that day. A fact true of
  some drawings is there only if the game shows one of them, so it reads as
  not labeled until `drawings.py` has run.

A helmet can have a second logo on its back, so a filter by logo should
mean the one on the side: `logo_location` is `sides`, `left` or `right` for
the same `item`.

A group, such as `stripe` or `logo`, is an attribute itself, yes or no,
filled in from its parts. A part that can't apply is `none`: the M color of
a logo that isn't the M-State. `none` means looked for and not there. **No row means not
labeled yet**, so a filter must count those apart and say so. A record in
helmets with a silver stripe:

```sql
SELECT count(*) FILTER (WHERE silver AND us > them) AS wins,
       count(*) FILTER (WHERE silver AND us < them) AS losses,
       count(*) FILTER (WHERE silver AND us = them) AS ties,
       count(*) FILTER (WHERE NOT labeled)          AS not_labeled
FROM (
  SELECT a.score AS us, o.score AS them,
         EXISTS (SELECT 1 FROM appearance_attributes x WHERE x.appearance_id = a.id AND NOT x.keeper
                 AND x.slot = 'helmet' AND x.attribute = 'stripe_color' AND x.value = 'silver') AS silver,
         EXISTS (SELECT 1 FROM appearance_attributes x WHERE x.appearance_id = a.id AND NOT x.keeper
                 AND x.slot = 'helmet' AND x.attribute = 'stripe_color') AS labeled
  FROM appearances a
  JOIN appearances o ON o.game_id = a.game_id AND o.id <> a.id
  JOIN games g ON g.id = a.game_id AND g.status = 'final' AND g.sport = 'football'
  JOIN teams t ON t.id = a.team_id AND t.name = 'Mississippi State'
) game;
```

That is the record on the field; the official one also counts
`official_result`. A game whose uniform isn't known has no pieces, so it
is among those not labeled.

To count the games behind every choice, for a filter's menu, pick the games
first and pass their ids in (`x.appearance_id = ANY (ARRAY(SELECT a.id …))`).
Joining the view straight to `games` gives the same answer about 20 times
slower. With made-up labels on every piece and all 5,744 games, the
record above took about 35 ms and the menu about 100 ms.
With the reviewed labels of Mississippi State's 63 helmets, on every game,
they took about 65 ms and 440 ms: the menu wants speeding up, or its counts
kept, when the site's filter is built.

**Pictures.** The finished drawings `compose.py` makes, kept on the image
bucket. Games that look alike share one.
- `pictures`: one finished picture: its program, its view, `compose.py`'s
  fingerprint of its drawings and layout, its size, and its folder on the
  bucket. A row is added only once its files are uploaded, so every row can
  be shown. A changed drawing makes a new row; one with no use left gets
  `unused_since`, and is deleted 90 days later.
- `appearance_pictures`: what a team wore in a game, one picture a view,
  drawn with that game's number, patches and chosen files. A row marked
  `keeper` shows the goalkeeper's or libero's kit alone; `with_combination_id`
  is that kit's in a view of both. Each row names the combination it was
  drawn for, so when a game's uniform is corrected its old picture stops
  showing at once.
- `element_pictures`: an element by itself, for the history pages. With no
  `file_id` it is the one picture that stands for the element
  (`docs/reference.md`, "One element by itself"); with one, it is that
  drawing alone, for a patch or variation.
- The view `combination_pictures` gives a combination's usual picture in
  each view: the look worn in the most games, the earliest on a tie. The view
  `game_pictures` gives the picture to show for each game: its own, or its
  combination's usual one until its own is drawn. Then `own` is false, as the
  number or patch may not be that day's.
- An opponent known only by its helmet has no picture here: it shows the
  helmet's own published file (`element_files.image_prefix`).

**Legacy.**
- `legacy_rows`: every row imported from the old MySQL database, keyed by
  schema, table and old id, with what it became (element, team, combination
  or game). It is the review list for the import, and it lets the import
  run again without duplicating anything. It stays after the import, so
  every old record can be traced to what it became.

## Decisions

- **Attributes are rows, not columns or a JSON column.** A new one needs no
  change to the tables; the database refuses a misspelled one, which JSON
  wouldn't; a piece can have several values in order; and a filter's menu,
  with a count for each choice, is one query.
- **Scores live on appearances, not on the game.** There is no "points for"
  or "points against": each side has its own score, so the game reads the
  same from both teams.
- **The old `location` column splits into three:** each team's side, a
  neutral-site flag, and the event. A side is `home` or `away`, and every
  game has one of each: at a neutral site the designated home team is
  `home`. For example, `orangeBowl` becomes a neutral-site game with event
  `Orange Bowl`. Where no source says where a game was, `neutral_site` is
  null and its sides mean nothing: show it as neither home, away nor
  neutral. Only Taylorsville's ten regular-season games of 1991 are so.
- **An event has three levels:** event, sub-event and round. A regional
  final in Starkville is event `NCAA Tournament`, sub-event `Starkville
  Regional`, round `Game 7`; a Mississippi high school football playoff game
  is event `MHSAA Playoffs`, round `Semifinals`, with no sub-event. The old
  `type` column (`SEC Game 2`, `NCAA Round of 64`) becomes these too.
- **Results are not stored.** They come from the two scores. Legacy `CNLD`
  and `SUSP` become the status `cancelled` and `suspended`. A baseball game
  suspended one day and finished another is two games: the first day's,
  `suspended` with the score when it stopped, and the `final` on the day it
  was finished. The team often wore something else to finish it, and only
  the final counts in the record.
- **A season's record is derived when its full schedule is in, and stored
  only when it isn't.** `seasons.schedule_complete` says which. A complete
  season's wins, losses and ties, overall and in conference, come from its
  games and can't be stored (a check enforces it). An incomplete one stores
  its record, entered by hand.
- **Which seasons get full schedules.** Every season with at least one
  uniform recorded, for Mississippi State football every season from
  1936 on, and for Southern Miss football every season from 1987 on. Where only some games have uniform data and the rest are not
  wanted (Mississippi State baseball before 2011, which records only the
  postseason), the season keeps just those games and stores its record.
- **The old database's season records** are checked, not trusted: the
  import compares each with the games and lists the differences. Many old
  seasons hold only some games (1936 football is stored as 7-3, with only
  its Orange Bowl among the games).
- **Every game has two results: the one on the field and the official
  one.** The field's comes from the two scores. The official one is the
  same unless a ruling after the game changed it, and then it is stored
  on each appearance it changed (`appearances.official_result`), with
  `games.ruling` saying who ruled and why. A record can be counted either
  way, so the site can show on-field or official results. Anything that
  ranks teams, like the playoff engine's tiebreakers, uses the official
  ones.
  - **A forfeit** changes the result for both teams. It is a final game
    with `forfeit` set, and its official result names both teams. Alabama
    forfeited eight of its 1993 games by NCAA ruling: Mississippi State's
    25-36 loss there is a loss on the field and an official win, so 1993
    is 3-6-2 on the field and 4-5-2 official. A forfeit that went to the
    team that won on the field (Raleigh beat Morton 34-29 in 2015, and
    Morton forfeited it for an ineligible player) changes nothing, and
    stores no official result.
  - **A vacated result** counts for nothing in that team's official
    record, and only that team's: `vacated` on its appearance, and the
    opponent's result stands.
  - **A forfeit never played** is `played` false. It has no result on
    the field, and on-field records leave it out. It is scored 12-0
    (Taylorsville's three 2020 forfeit wins), so its official result comes from
    the score, and anything ranking teams counts every forfeit as 12-0,
    as MHSAA does for its playoff tiebreakers, not by the score shown.
  - **A stored record** (a season without its full schedule) is the
    official one, as the sources publish it.
- **A game's venue is set when it is known,** neutral sites first:
  Raleigh's and Taylorsville's 2022 openers were played at Wayne County,
  Taylorsville's 2012 game against Collins at Petal, and Taylorsville's 2020 title game at Mississippi Veterans Memorial
  Stadium.
- **A stadium's name depends on the day.** `configs/venues.yaml` lists every
  stadium with its city, the years it was open and its former names, by
  date and not season, since one can be renamed mid-season. The dates are
  from each stadium's Wikipedia page, reviewed on a form (December 2026).
  Of 2,260 games with a stadium, 823 were at one that has since been
  renamed and show the older name.
  A new stadium on an old one's site is its own venue: the Gator Bowl
  Stadium, torn down in 1994, is not EverBank Stadium.
- **Conferences are kept as history, by program.** Realignment means a
  team's conference depends on the season, and a school's sports can be
  in different conferences, so memberships run over spans of seasons for
  each program, the way the playoff engine stores regions.
- **A season's games count by `appearances.season_id`,** not by date, so a
  January bowl counts in the season before.

## Safeguards for new games

Every way a game gets in, or changes, must run the same checks: today's
importers, a future pull from an API, a moderation screen, a submitted
correction. A new one calls the shared functions below rather than its own
version, and stops for a person rather than guess. The one call every path
makes, with every game it would write, is `game_checks.problems`
(`scripts/database/game_checks.py`); the matching and decisions around it
are each importer's.

**In place:**

| What | Check | Where |
|---|---|---|
| Teams | A name must be in `configs/teams.yaml`, by name or alias; one that isn't stops the import and is listed. | `hs_games.name_index`, `resolve` |
| Stadiums | A venue must be in `configs/venues.yaml` by one of its names; the source's city and state must be the registry's; the game can't be from before it opened or after it closed. A name two places have had (Cardinal Stadium) is refused. | `game_checks.venue_problems` |
| Home and away | A home game must be at one of the home team's stadiums (`home` in `configs/venues.yaml`), and a visitor can't be at its own, but for a postseason host. | `game_checks`, `home` |
| Games in a day | One a day for a team, two in baseball, softball and volleyball; a forfeit never played doesn't count. | `game_checks`, `day` |
| Scores | A final game has a score, in the sport's range; no tie where the sport had none (basketball, baseball, college football since the 1995 season's bowls); a volleyball match, scored in sets, has a winner with three; a line score must be whole and add up. | `game_checks`, `score` |
| Overtime | None before the sport had it; a margin the overtimes allow (football 8, and exactly 2 once only two-point tries are played; basketball 15 before it is looked at); a period past regulation counts only if the score was tied going into it; CFBD and Wikipedia must agree. In college soccer a tie has two overtimes and a golden goal wins by one, until 2022; from then only a tournament match has any, always two. A tournament tie, and nothing else, has a shootout. | `game_checks`, `overtimes`; `cfb_games.wikipedia_details` |
| Innings | A game shorter than scheduled must fit its level's run rule (college baseball: 10 runs after seven; high school, whose games are seven innings: 10 after five or 15 after three); a home team can't win by more than four in extra innings; seven scheduled innings only in a doubleheader. | `game_checks`, `innings` |
| Two sources | A difference in date, score, side or event is listed until a config `decisions` entry settles it, and a decision that settles nothing is refused, so a source that changes later shows up. | each importer's `Decisions` |
| Two tracked teams | Both teams' accounts of one game must agree. | `hs_games.merge` |
| Season records | The games must add up to the record the source gives. | the record book readers |
| Postseason | A tournament game must have its event, and a team in a listed tournament its seed. | `cbb_games.events`, `seeds.py` |

The stadium check exists because names alone put four games in the wrong
place: Lamar's Cardinal Stadium was taken for Louisville's, and a 1938 game
was given a stadium that opened in 1939.

A game that really was that odd is confirmed in its config's `games` entry,
`checked: [innings]`, by the name of the check. A `checked` that excuses
nothing is refused, so one left after a source is corrected shows up. The
venue checks can't be excused: the registry is corrected instead.

Across the games imported when these were written, they found four wrong
overtimes (the 2018 NIT was played in quarters, which CollegeBasketballData
lists as periods) and five missing ones (CFBD has no line scores before
2001; Wikipedia has them), and listed four games that really were odd: the
2016 baseball tie at Oklahoma, two games shortened by weather or travel, and
Southern Miss's 2024 football game at Kentucky, ended in the third quarter.

What they can't see: a wrong number that is still possible (10 innings for
11), where no second source has it; a high school football tie, which is let
through; and a baseball line score, which no source read here has. A sport
not yet loaded is refused until its limits are added to `game_checks.SCORES`.

## Where it runs

On AWS Lightsail, as its own database (`unisdatabase`, with its own roles)
in the playoff engine's Postgres 17, with a nightly dump copied off the
server. The new site goes on the engine's server too if it fits: the
server has 3.7 GiB of memory and no swap, so the site must be built in
GitHub Actions rather than on the server, run with a memory limit, and the
server needs a swap file. If it still doesn't fit, the site moves to its
own Lightsail server and connects to the database there.

## Imports

**Elements and their files** (`scripts/database/elements.py`), from the
committed inventory, so it runs anywhere a checkout does. Every PNG in a
sport tree or a `Marks/` helmet or hat tree: its element folder becomes an
`elements` row of the team's program, the file an `element_files` row, and
the patches and variations it names `element_file_tokens` rows, in name
order. Each sport's vocabulary becomes its `tokens`. The folder name gives
the first year, the colorway (stored as its `slots_global.yaml` key:
`Dark Gray` is `dark_gray`), a finish, a final sequence letter, and the
rest as the design, as written. The file name gives the form, sequence
letters (any single capital, as `audit.py` has it), a number kept as text,
patches and variations, and, on a jersey, a surname. A name that doesn't
parse stops the load; CI runs `elements.py check` on every pull request.
A file gone from the inventory is deleted, and an element left with no
files, unless something points at it: then the load stops and says so.
It loads 2,352 elements and 8,295 files, in one transaction, dry-run
until `--apply`, and can run again.

**Attributes** (`scripts/database/attributes.py`), after the elements: the
approved list in `configs/attributes.yaml`, whose comments explain its
format, and the labels in `configs/labels/`, whose format is in the
script's docstring. Only labels a person has reviewed go there. A piece not
in the inventory, an attribute its slot doesn't have, a value not approved,
or a finish that disagrees with the element's name stops the load. What
differs between the versions of one piece (its back drawn A, B and C as the
stickers changed) names its versions, and is loaded with their drawings;
what was true in some seasons only (its manufacturer) names its seasons. A
patch any of a jersey's drawings names must be described. CI
runs `attributes.py check` on every pull request. The database's attributes
and labels become exactly the files'.

**Drawings** (`scripts/database/drawings.py`), after the games and what they
wore: which drawing of each piece every game shows, chosen by `compose.py`
from the inventory as `pictures.py` does. Run it again after any change to
games, uniforms or elements. The table becomes exactly what the games show.

**Taylorsville baseball** (`scripts/database/listed_games.py`, configured by
`configs/imports/hs_baseball.yaml`). Every playoff game from 2011 through
2026, and the 2006 state championship series, from the owner's own records:
144 entries, two of them games suspended and finished another day. The
importer is for any program whose games are listed in full in a config
rather than matched between sources. The seasons keep only these games, so
each stores its whole record. Each series
is the sub-event and its game the round, as an NCAA super regional's are:
`First Round`, `Second Round`, `Quarterfinals` (the notes' third round),
`Semifinals` (South State) or `Championship Series`, then `Game 1` to `Game 3`.
The first four names are the playoff engine's. The title
series are at a named neutral stadium, the home side being the designated
home team; other games name no stadium. Region finishes are in
`hs_baseball_seeds.yaml`.

**Taylorsville softball** (`listed_games.py --config
configs/imports/hs_softball.yaml`), the same way: the state championship
series of 2014, 2016, 2017 and 2022, 9 games, each season storing its whole
record. Region finishes are in `hs_softball_seeds.yaml`.

**Raleigh and Taylorsville football** (`scripts/database/hs_games.py`,
configured by `configs/imports/hs_football.yaml`). Every season the old
database has, through 2024, is imported with its full schedule from
AHSFHS, so `schedule_complete` is true and the record is derived. The
head coach comes from the old database, or the program's `coaches` in the
config for a season it doesn't have. From 2025 on, up to the config's
`engine_through`, the source is the playoff engine (mshsfootball.com, read
by `engine.py`), checked against the old database the same way; its id for
each game is `engine_game_id`, by which a game it later moves is found
again. `fetch` asks for the latest season afresh each time, since it is
still being played, and a game with no final result is left out with a note.
Raise `engine_through` for each new season.

Each old game is matched to an AHSFHS game of the same season and
opponent: the same date, else the nearest within a week, else the same
score. A difference in date, score or side, or an old game AHSFHS doesn't
have, needs a decision in the config (`keep: legacy`, or the
season's source, `ahsfhs` or `engine`).
An unsettled difference, a decision that matches nothing, or an opponent
missing from `configs/teams.yaml` stops the import and is listed. The
config's `games` entries add what neither source has: a venue, or a
forfeit's 12-0 score where AHSFHS shows 1-0 for a game never played. Its
`venues` give a venue's city, coordinates, home team and the playoff
engine's location id: Taylorsville's 2020 title game, which AHSFHS places
in "Jackson", was at Mississippi Veterans Memorial Stadium, the engine's
location 4. A site AHSFHS gives with no venue loaded is listed as a note.

AHSFHS details: `@` is away, `vs.` home, neither a neutral site; `*` marks
a district (region) game, which becomes `conference_game`; `W (2OT)` is a
win in double overtime; `#Won` is a forfeit. A neutral-site game with no
designated home team takes the opponent as home. AHSFHS writes a game
whose site it doesn't know the same way as a neutral one: `side: unknown` in
`games` says so. Playoff games get event
`MHSAA Playoffs` and the playoff engine's round names: `First Round`, `Second
Round`, `Quarterfinals`, `Semifinals` and `Championship Game`. AHSFHS numbers
the rounds before the semifinals, so the last of those is the Quarterfinals:
the third in a bracket of five rounds, the second in one of four (1991 to
1998, and Class 1A in 2021 and 2022), which the config's `four_rounds` lists.
The old database's `South State` is the Semifinals, and isn't kept.

Every old game gets a `legacy_rows` row: the game it became, or none, with
a note, when a decision left it out. The load runs in one transaction,
dry-run until `--apply`, and finds an existing game by sport, date and
teams, so it can run again without duplicating anything. A rerun updates
a game's two appearances in place, so what `hs_uniforms.py` recorded they
wore stays; a game whose home and away teams have swapped since stops the
load, to be put right by hand.

**What Raleigh and Taylorsville wore** (`scripts/database/hs_uniforms.py`,
configured by `configs/imports/hs_uniforms.yaml`). The old database gives
each game a combination of a helmet, a jersey and a pants row. The config
maps each of those rows to the elements it stands for, by the artwork's
folder names (`2011 maroon rhs helmet` is the element `2004 Maroon`).
Usually that's one element. Where the old site used one picture for a
piece that was later redrawn, it lists each: Raleigh's maroon pants are
`1995 Maroon`, `2011 Maroon` and `2018 Maroon`. A game takes the listed
element with the latest first year no later than its season. Its three
elements are its combination: one `combinations` row per program and set
of elements, shared by every game that wore it, whichever old combination
it came from. The mapping was reviewed row by row; seven old rows are
split this way.

Numbers are the config's `numbers` rules (`number_rules`), as you gave
them: Raleigh is #4, and #4 Suntarine Perkins in 2019-2022; Taylorsville
is #8 by default, with #10 in 1990 (player not known), #32 Gary McGill (1991-1994), #12 Mitch Evans
(1995-1996), #7 Jason Campbell (1997-1999), #2 Kris Thigpen (2002-2004),
#3 Billy Hamilton (2005-2008) and #8 Ty Keyes (2017-2020).

The import stops, listing every problem, on: an old row left unmapped, or
mapped but not in the dump; an element not in the inventory, or listed and
never taken; a game with no element out by its season; and a game taking
an element when a newer one of the same colorway, finish, design and
sequence was out by then. CI can't run it, since the dump stays on the
Mac, but `tests/test_configs.py` checks every element the config names
against the inventory.

Each old game's tracked team gets its combination, through the game's
`legacy_rows` row. Old games not in the database (after
`engine_through`, or left out by decision) are counted but not written. Every old
helmet, jersey, pants and combination row gets a `legacy_rows` row
pointing at its element or combination, the earliest where it was split,
with the split in its notes. A combination of these programs that nothing
points at any more is deleted. One transaction, dry-run until `--apply`;
combinations are matched by their elements, so it can run again.

**Southern Miss and Mississippi State football** (`scripts/database/cfb_games.py`, configured
by `configs/imports/cfb_football.yaml`). The same import as Raleigh's and
Taylorsville's, with CollegeFootballData (CFBD) as the schedule source:
every season the old database has a uniform for (all 24, 2003 to 2026)
with its full schedule, matched game by game to the old one, each
difference settled by a decision (`keep: legacy` or `keep: cfbd`), and
written by `hs_games.load`, so it reruns the same way. All 301 old games
match a CFBD game; three scores and three dates were typos in the old
database, settled for CFBD.

Mississippi State takes every season from 1936 on (`from: 1936`), uniforms
or not: 90 seasons (1943 has no games), 993 games, every one of its 566
old games matched. A season the old database lacks has no head coach. The
5 games between the two programs that both old schemas record merge into
one each, and agree. 44 differences were reviewed in the Mississippi State
games review form and settled in the config, with every new opponent's
name (21 teams) and the venues CFBD lacks.

From CFBD come the date, the side (at a neutral site, CFBD's designated
home team), the neutral-site flag, both scores, whether it was a
conference game, and overtimes, counted from the line score (six periods
is double overtime). CFBD gives kickoffs in UTC, so each date is taken in
the venue's time zone (Central where CFBD has no venue): a 9 pm kickoff on
Sept. 3 is Sept. 4 in UTC. Before 2001 CFBD has no kickoff times: every
game of such a season starts at exactly midnight UTC, the date alone, so a
season whose every game does takes its dates as given. The event comes from
the old database: its `location` is `home`, `road`, `neutral`, or a key the
config's `events` names, as the bowl was called that season (`gmacBowl` is
the GMAC Bowl); a `games` entry renames one season's (2017's `gatorBowl`
was the TaxSlayer Bowl). A CFBD postseason game with no event stops the
import.

The old database's `neutral` is compared with CFBD's neutral flag, and
`home` or `road` with its side: a difference needs a decision. Before 2010
CFBD marks no Mississippi State regular-season game neutral, so there the
old database is the only record of a neutral site (33 games in Jackson,
1980-1991). Each game takes CFBD's venue where it has one (from 2000 on),
named as CFBD names it, with its city, state and coordinates; a name two
CFBD venues share gets its city. A `games` entry names the venue where CFBD
has none, and a config venue's details win over CFBD's: Mississippi
Veterans Memorial Stadium is the same row as the high school import's, with
the playoff engine's location. A bowl renamed over the years is linked by
its stadium: the Gator and TaxSlayer Bowls at EverBank Stadium, the Outback
and ReliaQuest Bowls at Raymond James Stadium.

A game counts in the conference record only if CFBD calls it a
conference game, both teams were in the same conference that season (by
CFBD's conference for each), and it is a regular-season game at no event.
Bowls and conference championships never count, whatever CFBD says: it
flags all three Southern Miss C-USA title games, the 2003 Liberty Bowl and
two games against California (Pac-10) as conference games. Each game the
rule overrules is listed as a note, and so is one between members that
CFBD doesn't flag. A config `games` entry can still set `conference_game`
outright. The old database's stored records, overall and in conference
(`cusa_wins`, `sec_wins`), are compared with the games' official results:
with the rule, every C-USA record it stored agrees except 2006, where it
counted the title game, and every Mississippi State record agrees once
Alabama's 1993 forfeit is entered (a `games` entry with `forfeit`,
`official` and `ruling`), except 2018, whose wins were later vacated.

A college schedule names opponents as college teams first: where a
Mississippi high school and a college team share a name ("Louisville"),
the college import takes the college team's alias over the high school's
own name. Nine Mississippi State and Southern Miss games were first written
against the high school Louisville; the load now moves each such
appearance to the Louisville Cardinals before it writes the games.

Southern Miss takes every season from 1987 on (`from: 1987`), uniforms or
not; the old database has its games only from 2003. Its seven bowls before
2003 are named as its record book has them. A game between the two
programs before 2003 has a settled view on Mississippi State's side only (a
neutral site in Jackson, from the old database), so Southern Miss's view,
which only CFBD gives, takes that one's facts (`defer`). Southern Miss's
games take their venues as Mississippi State's do: CFBD's from 2000 on,
else the stadium its Wikipedia season page names (`wikipedia` titles on
the program). Every one of its 485 games has a venue, its bowls as its
record book places them (the 1990 All-American Bowl at Legion Field, the
2005 New Orleans Bowl at Cajun Field in Lafayette, after Hurricane
Katrina). Its home stadium is Renasant Stadium, as the playoff engine
lists it: CFBD and Wikipedia still call it M. M. Roberts Stadium, so
`cfbd_venues` renames a CFBD venue whose name is out of date.

**Against the record books.** Every Mississippi State game from 1936 and
Southern Miss game from 1987 was compared with the school's own record
book: Mississippi State's 2026 media guide program history
(static.hailstate.com) and Southern Miss's 2026 record book
(southernmiss.com), kept in the gitignored `cache/`. Each season's games
add up to the record the book prints, and every forfeit and vacated result
matches. The differences, with Wikipedia as a third source, were settled on
review forms (December 2026):
- **Neutral sites.** Mississippi State's book calls 78 games neutral that
  CFBD gives as home or road: mostly Jackson, Birmingham, Memphis and
  Little Rock. Each is now a neutral site with CFBD's side kept, so
  Mississippi State stays the designated home or road team (`side:
  neutral` in `games`). Two Southern Miss games likewise: Texas A&M 1987
  in Jackson and Florida State 1989 in Jacksonville.
- **Taken from the books:** 1940 Samford 40-7 (Wikipedia has CFBD's 41-7),
  Southern Miss's 1993 Tulsa game on the road, and its 2001 Louisville
  game on Oct. 16.
- **Kept from CFBD** where a book differs: eighteen dates, scores and
  sites. Wikipedia agrees with CFBD on each it has, except Southern Miss's
  2016 Louisiana Tech game, played Friday, Nov. 25, which the book and
  Wikipedia both put on Nov. 26.

**Mississippi State against Wikipedia** (`cfb_wikipedia.py`). Every
imported season, 1936 to 2026, is compared with its Wikipedia season page
(cached in `cache/wikipedia/`, fetched once each): dates, scores, results,
sides, venues and the head coach. Every game matched, once Wikipedia's old
names for opponents were aliases (Memphis State, Howard (AL) for Samford)
and two vague ones were mapped for the cross-check only (`wikipedia_names`:
Southwestern is Rhodes in 1941, Eastern Flying Training Command is Maxwell
Field in 1945, an inference). Wikipedia's W/L is the official result, `v`
for vacated and `f` for forfeited, so the cross-check finds rulings: what
the review settled is in the config, as `games` entries.

- **Rulings.** Mississippi State forfeited 19 games of 1975 to 1977 (four
  wins and a tie in 1975, all 9 wins of 1976, all 5 of 1977: an ineligible
  player) and vacated its 8 wins of 2018. Opponents' vacated wins over
  Mississippi State and Southern Miss come from Wikipedia's list of vacated
  FBS games, which is incomplete, so it only points at seasons: a team that
  vacated every win that season, or whose own season page marks the game
  `v` (Ole Miss's 2014 Egg Bowl), has its win vacated; Georgia Tech's 2009
  win, in a season it vacated only its ACC title, is not.
- **Corrections.** A `games` entry's `side` (45 games, mostly before 1980,
  where CFBD gives a home team and no site: the Memphis games at Crump
  Stadium and the Liberty Bowl, Egg Bowls in Jackson), `moved_to` (three
  dates) and `score` (1940 Florida, 25-7) take Wikipedia's where the review
  chose it. A corrected side can make the database's home team the away
  team: the load swaps the two appearances in place (migration 0000 lets
  the one-home-one-away check wait for the end of the transaction), and a
  moved game is found at its old date.
- **Venues.** Where a game has none (CFBD has none before 2000), the
  import takes the stadium its Wikipedia season page names, as the venue of
  that name (dashes aside) or as `wikipedia_venues` maps it: a venue is a
  place under its current name, so Scott Field is Davis Wade Stadium and
  Commonwealth Stadium is Kroger Field. Stadiums CFBD lacks (Crump Stadium,
  Tulane Stadium, the Astrodome) are config venues with a city and state
  but no coordinates. A stadium it can't place stops the import.
- **Coaches.** The config's `coaches` fills the 39 seasons the old database
  has no row for, from Wikipedia, and `coach_names` corrects a spelling
  (Jackie Sherill is Jackie Sherrill). Paul Davis keeps that name, which
  Wikipedia gives as Paul E. Davis; Slick Morton (1949-1951) is the name
  the media guide uses, where Wikipedia has Arthur Morton.
- **Coaching changes** (the coaching review, December 2026, from the record
  books). A season's coaches are listed in order, each later one from the
  first game they coached, with a note where interim, and each game's
  appearance names its coach (`coach_ordinal`): Mississippi State 2017
  (Greg Knox, interim, the TaxSlayer Bowl), 2022 (Zach Arnett, the
  ReliaQuest Bowl) and 2023 (Greg Knox, interim, the last two games);
  Southern Miss 1990 (Jeff Bower, the All-American Bowl), 2020 (Scotty
  Walden, then Tim Billings, both interim) and 2024 (Reed Stringer,
  interim). Southern Miss's 1987-2002 coaches come from its record book.
  The Wikipedia cross-check compares a season's first coach.

**What Southern Miss wore** (`hs_uniforms.py --config
configs/imports/cfb_uniforms.yaml`). The same import, reviewed row by row in
the same way, with four things Raleigh and Taylorsville didn't need:

- **Held rows.** A row marked `held` may wear an element after a newer one
  of its colorway, finish, design and sequence was out: a throwback (the
  1997 helmet worn in 2017 is `1991 Black`), or a piece kept on (the 2021
  gold jersey through 2025). Every other row still stops the import if it
  lands on an outdated element.
- **Numbers.** The program's `numbers` rules (`number_rules`), from the
  numbers-and-players review: a season rule, with its player, for each of
  2003 to 2026 (#9 Dustin Almond 2003-2005, #25 Damion Fletcher 2006-2009,
  through #14 Steven Robinson in 2026), and one game rule. The old "black
  44" jersey row was the 2014 Rice game, Nick Mullens's #44, so that game
  shows `2013 Black 44` in each jersey view and `2003 Black Speed G 44` on
  the helmet's back. Every game takes a number with a file to show: the
  import's report lists any piece that has neither its game's number drawn
  nor an unnumbered file, and for Southern Miss there are none.
- **A chosen file.** A row's `file` is the file its games show
  (`appearance_files`), in every view drawn with it: the 2004 and 2005 New
  Orleans Bowls each show their own of `2003 White`'s two New Orleans Bowl
  drawings, front and icon.
- **Backs and front bumpers.** Where two or more of a helmet's drawings fit
  a game after the season picks the shell and the number the back, `files`
  rules say which was worn, by season or game: Southern Miss's and
  Mississippi State's in `cfb_uniforms.yaml` and Raleigh's in
  `hs_uniforms.yaml`, from the owner's form (December 2026). The last rule
  that fits wins, view by view, so a back and a front each have their own.
- **Patches** (`appearance_tokens`, on the jersey). Season patches, each
  over its seasons (`from` and `to` give days within them), and only where
  the jersey didn't always have it: with `drawn`, one with a file drawn with
  it, and with `elements`, those listed. Southern Miss's are USM100 (2010),
  USMFB100 (2012), CFB150 (2019), SBC (2022-2025) and For Life (2026, on the
  2025 Gold alone); Mississippi State's are in its config. With `event_patches`, a game whose event
  is a patch's label gets that patch: each bowl's event name is its
  patch's label in `modifiers_football.yaml` (whose `token` keeps the file
  spelling, `Beef O Bradys Bowl` for "Beef 'O' Brady's Bowl"). A
  variation is recorded the same way: Mississippi State's first three games
  of 2015 wore Empty Shoulders.

A bowl jersey's old row is its base element; the patch comes from the game.
That folds Southern Miss's 171 old combinations into 123. The import owns
the patches and chosen files of every appearance it gives a combination: a
rerun replaces them, so a correction to one of those games goes in the
config, and so does the program's `number_rules`. Loaded into a scratch
database: 301 appearances, 123 combinations, 86 patches, 4 chosen files (2
games, 2 views each) and 14 number rules; a second run changed nothing.

**What Mississippi State wore** (`hs_uniforms.py --config
configs/imports/cfb_uniforms.yaml`, its second program). The same import,
reviewed row by row: the old database's 49 helmet, 82 jersey and 46 pants
rows, mapped to the drawn elements, with:

- **Matte helmets.** Where the artwork has a matte element (2011, 2012,
  2015, 2018, 2019 maroon), a matte row maps to it; where it has none (the
  white, black and bulldog helmets), to the plain one.
- **Rows dated after any drawing** take the newest element of their kind
  drawn by their season: the 1980-1983 jerseys are 1973's.
- **Held rows and `by_game`.** The 1996 interlocking helmet, worn again in
  2023, 2025 and 2026, and the 2000 white helmet, worn again in 2025 and
  2026, are held, as are the 2015 black jersey and pants, back for the 2017
  UMass game after `2016 Black`. The "2011 Music City Bowl" helmet row is
  `2011 Maroon Matte B` in 2011 and `2012 Maroon Matte B` in 2012, and with
  `by_game` the 2014 bowl takes `2011 Maroon Matte B` again: a row's `by_game` gives
  a game, by date, any of its listed elements, so an older piece can come
  back in any later game.
- **Bowls.** A bowl jersey's old row is its base jersey, and the patch
  comes from the game's event, as for Southern Miss. The 2014 Orange
  Bowl's jersey is `2014 White DWS100`, whose drawing carries the Orange
  Bowl patch. Bowls through 1980 and the SEC Championship wore none, so
  with `event_patches_from: 1981` the 1963 Liberty Bowl gets no patch, and
  neither do the Orange Bowls, Sun Bowls or SEC Championship (the
  vocabulary has no such patch).
- **Numbers and players** from the numbers-and-players review: #1 by
  default, a season rule for every season from 1936 to 2026 (1945 is #41
  Billy Howard, between Shorty McWilliams's 1944 and 1946-1948), and
  single games: #36 Chris Relf in the 2010 Gator Bowl, #10 Keytaon
  Thompson in the 2017 TaxSlayer Bowl and the 2018 opener, #3 KJ Costello
  in the 2020 opener, and #1 Kelley Jones from the 2026 LSU game on
  (Kamario Taylor before).

Loaded into a scratch database: 566 appearances, 162 combinations (from
242 old ones), 21 bowl patches and 73 number rules, every appearance
numbered with its player (31 players); a second run changed nothing.

**What their opponents wore on their heads**
(`scripts/database/opponent_helmets.py`, configured by
`configs/imports/opponent_helmets.yaml`). The old database names two
helmet images for every game, `away_helmet` and `home_helmet`. A
program's own images are the home column of its home games and the away
column of its road games, and the opponent's is the other column; a
neutral, bowl or playoff game takes the column that isn't one of the
program's own (an inference from how the old site filled them, which
settles every game but 19 bowl and title games, where neither image is
one of the program's own). The config matches each opponent image to one of the
opponent's drawn helmets in Marks, with its number where the drawings are
numbered (`1961 Crimson #12`), or to `~`, no helmet, for an image
matching nothing drawn; none is now. An image from before the team's
earliest drawing may take the nearest one. A game may take its own helmet
(`games`): an image worn as different helmets (South Carolina's, Arkansas
State's, Middle Tennessee's), and those 19 games. The check refuses a number not
drawn in the shell the game shows.

The opponent's appearance gets a combination of its program holding only
the helmet, and a game number rule for the number shown. An opponent that
is itself tracked (Southern Miss against Mississippi State) is left to its
own uniform import, as is an appearance already holding more than a
helmet, so a later import of an opponent's full uniforms is never
overwritten. Reviewed image by image on three forms (December 2026):
Mississippi State 566 games, Southern Miss 301, Raleigh 204, Taylorsville
218, 844 images; every opponent has a helmet. Loaded into a scratch
database (the college games; the high school games aren't in it): 846
opponents given a helmet, 52 with a number, and 21 left to their own
import; a second run changed nothing.

The junior colleges aren't in the old database, so their opponents' helmets
are listed game by game in `configs/imports/juco_opponent_helmets.yaml`
(`--config`, no `--dump`), each game found in the database by its date and
teams. Jones's 124 games, MGCCC's 117, EMCC's 122 and Northwest's 131 are the
site owner's picks (December 2026): where an
opponent had several colors drawn by then, a new one may be an alternate, not
a replacement, so each was chosen. The four's games with each other are
`left_out`, for their own uniform imports; any other
game not listed stops the load.

**What the junior colleges wore** is listed game by game in
`configs/imports/juco_uniforms.yaml` (`hs_uniforms.py --config`, no
`--dump`), from the site owner's season graphics, with lists for 2010 and
2026: Jones's 159 games, MGCCC's 160, EMCC's 164 and
Northwest's 171. Every college's jerseys are drawn as #1, and its helmets are
the Speed through 2018 and the Speedflex since. EMCC's 2011 Black and 2024
Black helmets had a new back every season or two, and its 2012 White jersey
lost its names in 2014 (`files`). Jones's 2024 Gold
helmet shows a Cats front bumper in 2024 and a JC one since (`files`). Where a
graphic and Jones's own pages differ, the pages are kept: 37-13, not 37-17,
over Pearl River in 2020; 27-21, not 27-17, over Southwest in 2023; and
October 23, not 24, for Co-Lin in 2014. The graphic showed that 2012's game
with Hinds was in Raymond, as its box score says; the schedule page has it at
home.

**What Mississippi College wore** is listed game by game in
`configs/imports/mississippi_college_uniforms.yaml` (no `--dump`): the site
owner's notes for 2013 to 2023 and a graphic for 2024, 112 games. The notes
give colors, and the site owner confirmed which drawing each season's are.
Its jerseys are drawn as #1, and its helmets are the Speed through 2018 and
the Speedflex since.

**Mississippi State men's basketball** (`scripts/database/cbb_games.py`,
configured by `configs/imports/cbb_basketball.yaml`). Every season the old
database has, 38 of them from 1962-63 to 2026-27, is imported with its
full schedule. A season is keyed by the year it began (1962 for 1962-63)
and labelled `1962-63`. Seasons through 2009-10 come from the 2026-27
media guide's year-by-year results (pages 328-358, read by `pdftotext
-layout` a column at a time: `media_guide.py`); CollegeBasketballData
(`cbbd.py`) lacks 61 of their games and records most neutral sites as home
or road. From 2010-11 on, CBBD agrees with the guide game for game and is
the source, with its venues. Every season's games add up to the record the
guide's header gives, which the parser checks.

Matching and decisions work as for football, with `keep: legacy` or
`keep: source`: six scores the old database mistyped, and one site (Utah
2025, at the Delta Center), were settled for the source. All 701 old
games match. The event and round come from the old database's `type`,
named in the config's `types`: the SEC Tournament, NCAA Tournament and NIT,
with rounds named for the field they leave (`Round of 64`, `Round of 32`)
whatever a year called them, the First Four as `Play-In Round`. Two NIT
first rounds differ: 2021's field was 16, so its first round is the
`Round of 16`, and 1979's was 24, all playing in the first round, the
`Round of 24` (Wikipedia's tournament pages). Six SEC Tournament games only the guide
has take their round from its headings, in `games` entries. A game at an
event is never a conference game. In-season tournaments aren't events;
they are tags ("Tags", below).

The guide marks the 17 wins of 2018-19 later vacated (`[V]`); each is
Mississippi State's official result `vacated`, with the season's ruling
from the config's `vacated`. CBBD's postponed games never made up (Auburn
2021, Missouri 2022) and games still scheduled are left out; a cancelled
one is loaded only with a `cancelled` entry: the 2020 SEC Tournament
quarterfinal, with no opponent and a note. The old database's head coach
is each season's. Loaded into the scratch database: 1,205 games, every
season's record the guide's, a second run inserting nothing.

A venue two imports share keeps the details one gave that the other
doesn't: basketball's Georgia Dome, from CBBD with a city alone, keeps
football's coordinates.

**Mississippi State women's basketball** (`cbb_games.py --config
configs/imports/cbb_womens_basketball.yaml`). The same import, from other
sources: CBBD has no women's games. Every season the old database has, 30
of them from 1997-98 to 2026-27, is imported in full (935 games); for
1997-98 to 2009-10 the old database has only the postseason games, so 357
regular-season games come from the guide alone, with no uniform. Seasons
through 2025-26 come from the 2026-27 women's media guide's year-by-year
schedule history (pages 112-122). It sets up to three seasons a page,
placed differently on each, so `media_guide.py` reads each word's place
(`pdftotext -bbox`) and starts a column at each `DATE OPPONENT` line. That
guide leaves out 2018-19, which comes from the 2025-26 guide: a program
lists its `guides` in order, and a season comes from the first that has
it. 2026-27, the season after them, comes from its Wikipedia season page
(`after: wikipedia`): every game but the exhibitions, and none not yet
played. Every guide season's games add up to its header's record, and the
loaded seasons' records, overall and SEC, are the guides'.

The guide's score is Mississippi State's first, so a result is read from
it (the 2022-23 LSU game's `W 59-74` is a typo). Its misspellings
(`Illinios`), and Howard University, whose plain name is Samford's former
one, are read through the config's `names`, kept out of teams.yaml. Two
new kinds of decision: `opponent`, where the 2026-27 guide swaps
Georgetown and Old Dominion in 2022-23, keeps the old database's; and
`conference`, a conference flag the old type contradicts (six 2011-12 SEC
games the guide left unmarked). The 19 games where the old database and
the guide differ were settled by the review form, against Wikipedia's
season and tournament pages and one box score: 11 for the guide, 8 for the
old database. Events are the SEC Tournament, NCAA Tournament, WNIT and
WBIT, rounds named for the field they leave (the WBIT's first round is its
Round of 32, the 48-team WNIT's second round in 2007 and 2008 its Round of
32), the NCAA final its own `National Championship`. Loaded into the
scratch database: 935 games, a second run inserting nothing.

**Mississippi State baseball** (`baseball_games.py`, configured by
`configs/imports/baseball.yaml`). Every season the old database has is
imported, 30 of them from 1971 to 2026: 1,025 games. From 2011 on a season
has its full schedule. The 14 before it (1971 to 2007) keep the 60
postseason games the old database records and store the record book's
record. Seasons through 2025 come from the 2026 record book's all-time
results (pages 56-86), set in columns that `media_guide.py` finds where the
game dates line up; every season's games from 1971 on add up to its
header's record. 2026 comes from the game log on its Wikipedia season page,
which gives 43-19 (16-14 SEC), as the page says.

Every game from 2011 to 2019 was also checked against Mississippi State's
own season stats pages, and every one from 2020 on against Wikipedia's game
logs, for scores, dates and innings. The record book misprints the innings
of eight games (Texas A&M's 12 in 2021 as 9), corrected in the config's
`games`. `innings` is null for nine; nine doubleheader games scheduled for
seven have `scheduled_innings` 7, among them Alabama's of April 30, 2016,
which went nine.

The old database has a row for each day of six suspended games, in a
different uniform for four of them; the record book has one. Both are kept
(a `missing` and a `date` decision each). Two games called off after they
started (UTRGV 2018, Memphis 2023) are `cancelled`, with the score in the
note. The two games of a day are `game_of_day` 1 and 2, whoever the
opponents were, and a decision can name one with `game`. A home game away
from the opponent's usual park (Memphis at AutoZone Park, Samford in Hoover
in 2022) is a road game with that venue. The other differences were settled
by the review forms: the record book was right about every score, and
unmarked only Vanderbilt's 2024 series as SEC games. Loaded into the scratch
database: 1,025 games, a second run inserting nothing.

**Southern Miss baseball** is a second program in the same config, so a
game against Mississippi State is one game and the two schools' accounts
of it must agree; all six from 2023 on do. The old database has none of
it, so the program lists its `seasons` instead of a `schema`: 2023 to 2026
in full, and the postseason of 2019, 2021 and 2022 with the record book's
record, which is what the owner's own uniform records cover. (2020 ended
before its postseason.) That is 282 games, 276 of them new. Seasons
through 2025 come from the record book's year-by-year results (pages
42-44, `layout: yearly`), 2026 from its Wikipedia page's game log. Every
season's games add up to its header's record, and from 2023 its home, away
and neutral records too, with the neutral sites the book doesn't mark
given in `games`. The book misprints one score (UNCW, March 7, 2025, 3-6),
which its own 2025 results give right.

A game in no schedule is an `added` entry: Ole Miss at Pearl on March 28,
2023, called in the fourth inning and declared no contest, is `suspended`
at 2-1. Tournament rounds are the owner's names, and for the Sun Belt
Tournaments and the NCAA Tournaments after 2023 follow from each bracket's
results. Loaded into the scratch database with Mississippi State's: 1,301
games, a second run inserting nothing.

**Mississippi State softball** (`baseball_games.py --config
configs/imports/softball.yaml`, no `--dump`: the old database has none of
it). Fifteen seasons, 2012 to 2026: 686 games, counting the first day of
four suspended ones. From 2015 on a season has its
full schedule; 2012 to 2014 keep their SEC and NCAA tournament games and
store the record book's record. Seasons through 2025 come from the 2026
record book's annual results (pages 93-97, `layout: annual`), three seasons
side by side, whose marks (`^ - NCAA Eugene Regional (Eugene, Ore.)`) say
which games were at an event. 2026 comes from the results in State's notes
before the Women's College World Series (`layout: results`) and its two games
there from the notes after each. Every season's games add up to its header's
record.

Every game from 2012 to the 2026 super regional was checked against State's
official box score for its date, score, innings and home or away. The record
book, some of whose own lists disagree, has four dates wrong (two of them
Florida's doubleheader of April 21, 2018), one site (South Alabama in 2015),
two scores (Arkansas in 2023, North Alabama in 2025) and the innings of seven
games, corrected in the config's `redated` and `games`. It also prints `vs.`
for four tournament games on the host's own field, given their `side` there.

`innings` is null for seven. An exhibition against the U.S. Olympic Team in
2020 is left out, as the record leaves it out. A game suspended one day and
finished the next is two rows, as in baseball: the record book has one, so
the first day is an `added` entry and, where the book dates the game by it,
the final a `redated` one. Ohio's, suspended by rain on March 1, 2019, was
finished between two others, so State finished three games on March 2:
`game_of_day` may be 3, and `checked: [day]` confirms the day. Tournament
rounds are the owner's, from hailstateunis.com, with baseball's names.
Loaded into the scratch database: 686 games, a second run inserting nothing.

**Mississippi State soccer** (`baseball_games.py --config
configs/imports/soccer.yaml`, no `--dump`: the old database has none of
it). Nine full seasons, 2018 to 2026: 173 matches. Seasons through 2024 come
from the 2026 record book's annual results (`layout: soccer`), 2025 from its
results table (`soccer_results`) and 2026 from the schedule in State's match
notes before its last match (`soccer_schedule`), that match being `added`. A
season is its fall's, so 2020 has the four matches of spring 2021. Every
season's matches add up to its record, overall and in the SEC.

Every match was checked against State's official box score for its opponent,
score and overtimes. The record book has one date wrong (BYU in 2019), one
score (LSU in 2024) and one match's overtimes (Texas A&M in 2022), and the
notes leave the conference star off 2026's win over Alabama, all corrected in
the config.

Tournament rounds are the owner's, from hailstateunis.com. Every match has its stadium, by the box scores: `home_venues` gives each
host's, one apiece in these seasons, and a neutral site is on its `games`
entry.

A match tied after two overtimes stays a tie, in the scores and the record,
when a shootout decides who goes on; each side's `shootout_score` has the
penalty kicks it made. State has had two: 2023's SEC quarterfinal (2-0 over
Alabama) and 2026's first round (5-4 to Texas). Loaded into the scratch
database: 173 matches, a second run inserting nothing.

**Mississippi State volleyball** (`baseball_games.py --config
configs/imports/volleyball.yaml`, no `--dump`: the old database has none of
it). Six full seasons, 2021 to 2026, the ones hailstateunis.com has uniforms
for: 165 matches. They come from State's own statistics for each season
(`layout: volleyball`; 2025's are in its last match notes), whose matches
must give the season's record overall, in the SEC, and at home, away and at
neutral sites. A match's score is the sets each team won, and the reader
stops on one whose sets don't add up to it; the sets' own points aren't kept.

Every match through 2025 was checked against the 2026 record book, whose
sets and results all agree. The book lists two exhibitions (Southern Miss in
2021, Louisiana in 2022) its records leave out, leaves out one match its
record counts (Auburn, 2024-10-13), and marks the site of three wrongly; the
config's head has them. Every match has its arena, from State's box scores
and, for 2025, its match notes. One is inferred: Indiana on 2021-09-09, whose
box score names no site, is at the arena of the host's match that night.
Rounds are the owner's, from hailstateunis.com. Loaded into the scratch
database: 165 matches, a second run inserting nothing.

**Jones football** (`baseball_games.py --config
configs/imports/juco_football.yaml`, no `--dump`: the old database has no
junior college football). Seventeen full seasons, 2010 to 2026: 159 games.
They come from Jones's own schedule pages, a season to a page (`schedule`,
read by `sidearm.py`), whose games must give the season's record overall, at
home, away and at neutral sites. Every score through 2025 was checked against
the 2026 media guide, which has no dates before 2025, and one there is a
misprint (the 2025 finale was October 30, not 31). The guide also has the
2010 Pearl River game's second overtime.

Every game has its stadium, from Jones's recaps and box scores. Hinds hosted
2018's at Mississippi College. Playoff rounds are from the recaps, and the
site owner for the semifinals of 2013, 2019 and 2022; the league's playoffs
are the MACJC's until its new name in August 2020, then the MACCC's. The pages
don't say which games were conference games. By the site owner's rule, a
regular-season game between two Mississippi colleges is one, so the config
has `conference_games: members`: both teams in one conference that season, by
`configs/conferences.yaml`. Division games are the ones between two teams of
one division there, and aren't stored. Jones played all six other South
Division colleges in every season but 2020, when Co-Lin was cancelled and left
out, so its division hasn't changed since 2010. Loaded into the scratch database: 159 games, a second run inserting
nothing.

**MGCCC, EMCC and Northwest football** are in the same config, 2011 to 2026
(EMCC didn't play in 2020). Northwest's games come from its schedule pages,
as Jones's do. MGCCC's and EMCC's sites refuse automated visits, so those two
are `listed: true` and every game is an `added` entry: through 2025 from the
site owner's graphic of each season, checked against the Higginbotham Report
(MGCCC) and the NJCAA's site (EMCC), which give 2026. Two of these colleges'
accounts of one game must agree, or the check stops. With Jones, that is 64
seasons and 574 games. Northwest's 2017 opener with Hinds, suspended in the
fourth quarter and never finished, is kept as suspended, 0-0.
Every out-of-state opponent of the four has its conference for the seasons it
was played; Georgia Military was an independent in 2013.

**Mississippi College football** (`baseball_games.py --config
configs/imports/mississippi_college_football.yaml`, no `--dump`). Every game
from 2013 to 2024, its last season: 112, from its schedule pages, which hold
the schedule as JSON (`sidearm.py` reads both kinds). They say which were
conference games, and each season must give its overall, home, away and
conference records. 2020 is one game, in March 2021. Stadiums are from the box
scores, as are two overtimes the schedule doesn't mark. The memberships are
the American Southwest Conference in 2013 (Division III) and the Gulf South
since (Division II). Every opponent has its conference, or its independence,
for the seasons it was played; Faith's in 2014, which no source gives, is
unconfirmed. CollegeFootballData has 45 of
the games and agrees on every score; the box scores add up to the rest.
Its opponents have no helmets recorded.

**What Mississippi State men's basketball wore** (`hs_uniforms.py --config
configs/imports/cbb_uniforms.yaml`). Basketball's old database has one
`uniform` table instead of a table per piece: each row is a whole uniform,
named for the player whose number it shows (`2020 white uniforms perry`),
and each game names one. The config's `legacy` says so, and each row maps
to a jersey element and a shorts element. Seasons are academic (`seasons:
academic`): `19-2020` is 2019-20, stored as 2019, and an element's first
year is the year a season ends (2020 White is first worn in 2019-20). A
row no game names needs no mapping.

Each row gives the number and player its games show, from Wikipedia's
season rosters or read off the jersey back in the row's picture, and
reviewed. The import turns them into the fewest number rules: a jersey and
its run of seasons, or a game where two rows give one jersey different
numbers in one season (the two 2019-20 gray uniforms). A row's `file` may
be a list, each file for the views it is drawn in that no earlier one
has taken: a patched front, then a lettered back. Patches: the NCAA
Tournament's on its games from 2006-07 (none were worn before 2007), the
SEC 75th anniversary's on 2007-08's jerseys drawn with it, and the
American flag on the 1990-91 game.

Reviewed row by row on two forms (December 2026). The first form left four rows
for new artwork, since added to the inventory: the 44s filed under 2007
White and the 25 under 1995 White were maroon, now 2007 Maroon and 1995
Maroon. Two cream rows (2018-19 and 2019-20) keep 2016's shorts after
2018 Cream's were drawn (`held`). Loaded into the scratch database: 74
combinations for all 701 games, 102 number rules, 28 patches and 654 drawings chosen; a
second run inserted nothing.

**What Mississippi State women's basketball wore** (`hs_uniforms.py
--config configs/imports/cbb_womens_uniforms.yaml`). The same layout and
seasons as men's. Each row's number is read off the jersey back in its
picture, and every one Wikipedia's rosters can check (57 row-seasons, from
2013-14 on) agrees; its player is the surname in its name, found in the
media guide's letterwinners for its seasons (`tan` is Tan White, as row
65's back shows). The pictures also settled seven elements: the
"starkvegas black" row the old database calls maroon is 2023 Black, the
2021 "maroon state" row is 2021 Maroon Script, and the white STATE
jerseys go with each season's plain white shorts. 2026-27's three rows
show a stand-in back, 27 BULLDOGS, and take number 27 with no player, so
their games show the drawings made to match.

**Games since the old database was copied** (17 December 2026) go in a
program's `later`, in the same uniform config: the game's date and the old
uniform row worn (`2026-12-28: 116`). It takes that row's pieces, number and
drawings, and is found by its date. A later copy of the old database that has
the game stops the import until the line is taken out.

Patches: the NCAA Tournament's and the WBIT's on their games, as the
event's patch, from 2006-07; the SEC 75th anniversary's on 2007-08's
jerseys drawn with it. The SEC patch, worn on every jersey from 2008-09
on, is marked only on 2008-09's (the 2007 jerseys' SEC versions), to tell
them from the seasons before it; later jerseys are drawn with it. The Final
Four is a round, not an event, so its two rows show the Final Four
drawings through `file`. Reviewed row by row on one form (December 2026).
Loaded into the scratch database: 61 combinations for all 553 games, 89
number rules, 40 patches and 462 drawings chosen; a second run inserted
nothing.

**What Mississippi State baseball wore** (`hs_uniforms.py --config
configs/imports/baseball_uniforms.yaml`). Basketball's layout with a hat:
each row of the one `uniform` table maps to a hat, a jersey and a pants
element. The elements came from the rows' pictures, which hold only 18
different hats and 23 different pants: the old names' "single stripe" and
"double stripe" are several pants over the years. Each number is read off
the jersey back and agrees with Wikipedia's rosters for the four seasons
that could be checked (2013, 2019, 2025, 2026). Its player is the surname
in the row's name, found in the record book's letterwinners.

A row can name its own `patches`, since many rows are one event's
uniform: the College World Series patch from 1997 on, with 2019's and
2021's own on the maroon jerseys, and the NCAA Tournament patch from 2024
(it began with the 2023 super regionals, which Mississippi State didn't
reach). The SEC patch's GRADUATE banner is the player's, so those games
show the graduate drawing but record no patch. Where rows give one jersey
different numbers in a season, `row_rules` gives each combination the
number most of its regular-season games show and the other games rules of
their own; postseason games count only to break a tie, or where it was
worn in no other game. A doubleheader's games are told apart by the
dump's `dh`. Reviewed on one form (December 2026). Loaded into the
scratch database: 130 combinations for all 1,025 games, 322 number rules,
44 patches and 1,058 drawings chosen; a second run inserted nothing.

**Unconfirmed uniforms.** A program's `unconfirmed`, in its uniform
config, lists the games whose uniform isn't certain, each group with its
reason, and `hs_uniforms.py` writes it to the appearance. There are 16
(owner's lists, December 2026). Baseball has four, all in 2011: the game at
UAB suspended March 9 and finished April 13 (a row for each day), with no
evidence at all, and one game each of the February 19 and March 5
doubleheaders, given the day's other uniform. Men's basketball has six in
2010-11 and one in 2009-10; women's has two in 2010-11, two in 2011-12 and
one in 2012-13: white at home, maroon away. Football has none. When
evidence turns up, take the game off the list and load again.

**What Southern Miss baseball wore** (`hs_uniforms.py --config
configs/imports/usm_baseball_uniforms.yaml`). The old database has none of
it, so the config lists the hat, jersey and pants of each of the 282 games
itself, from the owner's own records: graphics of every game and of the
season's uniform records for 2024 to 2026, notes and a records graphic for
2023, and graphics of each tournament from 2019. Each season's games were
totaled and compared with its records graphic; the owner settled what
differed. The number is the head coach's: 40 for Scott Berry through 2023,
34 for Christian Ostrander since. `files` picks the drawing a jersey's games
show: the Conference USA patch's through 2022 or the Sun Belt's in 2023, a
lettered version by season, and the NCAA patch's on the 14 games that wore
it (2023's super regional, 2024's to 2026's regionals). The conference
patches are drawn but not recorded as patches, as the SEC's aren't on
Mississippi State's. Loaded into the scratch database: 34 combinations for
all 282 games, 14 patches and 500 drawings chosen; a second run inserted
nothing.

**What Taylorsville baseball wore** (`hs_uniforms.py --config
configs/imports/hs_baseball_uniforms.yaml`), the same way from the site
owner's records: hat, jersey and pants in all 144 entries of its playoff
games, 29 combinations. Every jersey is number 12, the owner's own from 2013
to 2016.

**What Taylorsville softball wore** (`hs_uniforms.py --config
configs/imports/hs_softball_uniforms.yaml`), the same way: jersey and pants
in all 9 of its state championship games, 6 combinations. Every jersey is
number 26, Lauren Stringer's from 2014 to 2018, by the owner's choice.

**What Mississippi State softball wore** (`hs_uniforms.py --config
configs/imports/softball_uniforms.yaml`), the same way: jersey and pants in
all 66 of its SEC and NCAA tournament entries since 2012, from the owner's
graphics on hailstateunis.com, reviewed game by game on a form, and in every
game of 2015 to 2026, whose wins and losses in each combination agree with
the season's records graphic: 686 entries, 45 combinations. A postseason game has
the number its own graphic shows, a regular-season one the number the
season's uniform graphic shows in that combination, with the player from
State's official box scores, record book and 2018 media guide. The NCAA patch was first worn
in 2024, and the Women's College World Series' at both of 2026's games
there.

**What Mississippi State soccer wore** (`hs_uniforms.py --config
configs/imports/soccer_uniforms.yaml`), the same way, with the goalkeeper's
kit beside the team's: jersey and shorts of both in every match of 2018 to
2026, from the owner's season graphics and notes, whose wins, losses and ties
in each combination agree with the season's records graphic. The number can depend on the keeper's kit worn with
a combination, so some matches have a rule of their own.

**What Mississippi State volleyball wore** (`hs_uniforms.py --config
configs/imports/volleyball_uniforms.yaml`), the same way, with the libero's
jersey beside the team's (`libero`, loaded into `appearance_keepers`): both
jerseys in every match of 2021 to 2026, from the owner's season graphics and
notes, whose wins and losses in each combination agree with the season's
records graphic.

**Tournament seeds** (`scripts/database/seeds.py`, one reviewed config a
sport). The old database has no seeds, so a config lists them by
tournament (an event and the year its season began) and kind, and the
loader puts each team's on its side of every game it has in that
tournament. The load stops on a team with a game in a listed tournament
and no seed, unless the config says it was unseeded or that its seed was
not found, and a tournament the config doesn't list is named in the
output. Run it after the games; a rerun replaces the seeds.

- **Baseball** (`configs/imports/baseball_seeds.yaml`): Mississippi
  State's 179 NCAA and SEC Tournament games and Southern Miss's 65 NCAA,
  Conference USA and Sun Belt Tournament games, read from Wikipedia's page
  for each tournament. Every seed on the Southern Miss owner's own
  graphics agrees. Loaded into a scratch database: 576 seeds (320
  regional, 94 national, 144 conference tournament, 18 College World
  Series), both teams seeded in all 232 games from 1990 on; a second run
  changed nothing. The 12 College World
  Series games of 1971, 1979, 1981 and 1985 have none: the pages give no
  seeds for those years. In 1990, 1997 and 1998 the College World Series
  also seeded its eight teams, and its 9 games carry those seeds
  (`world_series`) beside the regional ones.
- **Softball** (`configs/imports/softball_seeds.yaml`): Mississippi State's
  66 NCAA and SEC Tournament entries since 2012, from the owner's graphics.
  National and SEC Tournament seeds were checked against Wikipedia's page
  for each tournament, which corrected two; regional seeds are the
  graphics' alone. Loaded into a
  scratch database: 149 seeds (96 regional, 17 national, 36 SEC Tournament),
  a second run changing nothing.
- **Soccer** (`configs/imports/soccer_seeds.yaml`): Mississippi State's 24
  NCAA and SEC Tournament matches since 2018, from the owner's graphics,
  each checked against Wikipedia's page for the tournament or, for 2026's
  SEC Tournament, State's bracket. The NCAA's are its bracket's (`regional`).
  Loaded into a scratch database: 39 seeds (15 regional, 24 SEC
  Tournament), a second run changing nothing.
- **Volleyball** (`configs/imports/volleyball_seeds.yaml`): Mississippi
  State's three NCAA and SEC Tournament matches since 2021, from the owner's
  graphics, each checked against Wikipedia's page for the tournament or, for
  2025's SEC Tournament, Vanderbilt's preview. Loaded into a scratch
  database: 4 seeds, a second run changing nothing; neither team was seeded
  in 2021's NCAA Tournament.
- **Men's basketball** (`configs/imports/mens_basketball_seeds.yaml`):
  Mississippi State's 113 NCAA, NIT and SEC Tournament games, read from
  Wikipedia's page for each tournament. Loaded into a scratch database: 207
  seeds (78 regional, 2 national, 70 division, 57 SEC Tournament), both teams seeded in
  102 games, and Mississippi State's own in the cancelled 2020 one; a second
  run changed nothing. The SEC Tournament seeded each division apart from
  1994 to 2011 (`division`). 1963's two NCAA
  games are unseeded: seeding began in 1978. The 8 NIT games of 1979, 1990,
  1994, 1999 and 2001 are unseeded too, by the site owner's word.
  Checked against hailstateunis.com's postseason graphics, which differ in
  five seeds; the config says why Wikipedia's are kept.
- **Women's basketball** (`configs/imports/womens_basketball_seeds.yaml`):
  Mississippi State's 104 NCAA, WNIT, WBIT and SEC Tournament games, read
  from Wikipedia's page for each tournament and checked against
  hailstateunis.com's postseason graphics, which differ only in 2001's SEC
  Tournament and fill what the pages leave out; the config lists both.
  Loaded into a scratch database: 200 seeds (81 regional, 17 national, 102
  SEC Tournament), both teams seeded in 91 games; a second run changed
  nothing. The other 13 are the 12 WNIT games, which had no seeds, and the
  2024 WBIT's first round, Georgia Tech being unseeded.
- **High school football** (`configs/imports/hs_football_seeds.yaml`):
  Raleigh's and Taylorsville's 126 MHSAA playoff games, 1991 to 2026, each
  team's finish in its own region (`region`). Read from AHSFHS's region
  standings through 2024, with ties settled by its champion marks and the playoff
  pairings, and from mshsfootball.com's brackets after; the config says how.
  Loaded into a scratch database: 252 seeds,
  both teams seeded in every game; a second run changed nothing.

### Tags

`tags.py` puts the tags of `configs/tags.yaml` on the games. Run it last,
after every program's games are loaded, and again after any change to them:
the automatic tags are worked out anew each time, and the tags in the
database are then exactly the config's. It needs no dump.

```
uv run scripts/database/tags.py check           # the config alone; writes nothing
uv run scripts/database/tags.py load --apply    # write (without --apply: dry run)
```

**To tag a game by hand**, add a line under `games` in the config, with the
tag, team, sport and dates. `remove` takes an automatic tag off a game, with
a reason. The load stops on a date with no game, and on a second homecoming
in a season. A date after the last game loaded of a team is passed over, and
said, until its season is imported.

**Events.** A tournament, a showcase or a challenge between conferences is one
entry under `events`: its name, its group and its games, by team and sport. To
add a season, add its dates. The 149 there are from Mississippi State's
basketball, baseball, softball and volleyball record books, volleyball's match
notes and Wikipedia's season pages, reviewed by the owner. Where names differ
the record book's is used, except for volleyball's 2021 and 2025 (the match
notes'); an event under two sponsors is one tag, by its newer name. A trip no
source names has no tag. Postseason tournaments aren't tags: they are
`games.event`.

**The rules**, on games that were played or begun, for the teams whose games
we track:

- **Openers, finales and opening weekends** need the season's full schedule
  (`schedule_complete`), as the first game we have of any other may not be
  its first. A neutral-site game can be the Season Opener, but is neither a
  home nor a road opener. In a doubleheader the first game is the opener and
  the second the finale. A postseason game is none of them, and finales wait for the
  day in `regular_season_ends` to pass. 2020's seasons cut short have one
  too: the last game they played.
- **Opening weekends** (baseball and softball) run from the first game
  through Sunday, and Monday if that finishes the same series or tournament:
  Mississippi State's 2021 opener in Arlington does, Southern Miss's Monday
  game against Air Force in 2024 doesn't.
- **Holidays** are by date. Several have a first year: a June 19 game before
  2021 isn't tagged Juneteenth.
- **Coach's First Game** needs the season before to be in the database, or
  the coach to have taken over mid-season. `coaches_began` in the config has
  the first season of the coaches who may have begun before our records, from
  the owner: a first game in a season we have in full is tagged (Jim
  Hatfield's, 1978-79), and an earlier one isn't.
- **Multi-Sport Day** is on every game of a school that played more than one
  sport that day; **Multi-Sport Home Day** on its home games when more than
  one sport was at home. They know only the seasons we have: a day missing a
  sport may be one we haven't loaded.

**Homecoming.** Mississippi State's are its football guide's list (1937 to
2025), which agrees with every score we have; 2026's, and Southern Miss's, are
marked on Wikipedia's season pages; Jones's from 2016, Northwest's and
Mississippi College's are on their own schedules and recaps; the rest are the
owner's. A homecoming whose game was cancelled (four schools' in 2020) tags no
game. Mississippi State's 1939 was October 21, by its yearbook and the next
day's newspaper, not the guide's November 4.

**Super Bulldog Weekend** is the home conference series alone, 2011 on, from
the owner; 2020 had none.

A high school's conference tags read `Region Opener` and so on
(`tags.high_school_label`).

Loaded into a scratch database with every program but Raleigh and
Taylorsville football: 321 season openers, 307 conference openers, 61 first
games of a coach, 17 Easter games, and 747 days Mississippi State played more
than one sport, 213 of them with more than one at home.

### Conferences

`conferences.py` loads `configs/conferences.yaml`, a reviewed list: each
conference with its names over time, and each college's conference in every
sport recorded. The list is by school year (2022 is 2022-23), because schools
move in the summer and take most of their sports with them: one line for `all`
of them, and a sport's own spans where it differs. The loader writes each
sport's own seasons, so Southern Miss's move to the Sun Belt in 2022 is
football's 2022 season and baseball's 2023. `sports.spring` marks the sports
whose season's year is the one the school year ends in; `conference_names`
keeps school years, and `program_conferences` turns them into seasons too.
A span with no end runs on until someone ends it, so the list is checked for the
new year's moves every July 1 (CONTRIBUTING.md, "Every July 1").

A load checks the list against the games: a game counted as a conference game
must be between two teams of one conference that season. One with a team whose
conference isn't recorded, or is unknown, is only counted.

**Then and now.** A page can show a team's history against the teams that were
in a conference at the time, or against the teams in it today. The first joins
each game to `program_conferences` on its season. The second joins it to
`current_conferences`, which has one row for each college program:

| `status` | Means | In the config |
| --- | --- | --- |
| `active` | it plays, in the conference named, or as an `Independent` | a span that covers this school year |
| `discontinued` | the school dropped the team, or closed; `last_season` is its last, where known | `discontinued`, with the last school year |
| `unknown` | nobody has found out | a span of `Unknown` that covers this school year |

Today is the school year, by the date, and turns over on July 1. Every college
played by one of the programs here must have one of the three: the load stops
on one with none, and a test checks football's opponents in CI. A small
college's years between the seasons it was played and now are left out unless
they were looked up, so it can be in one conference then, another today, and
have nothing between. Programs never played here can have no status yet. High
schools aren't in the view: their region today is the playoff engine's
(mshsfootball.com).

**Unknown and unconfirmed.** Nothing in the list passes for a fact that isn't
one, and the database keeps the difference:

| The season | In the config | In the database | Shown as |
| --- | --- | --- | --- |
| A source gives it | its conference, or `Independent` | a membership | the name |
| Worked out from other seasons or teams | the same, and a span under `unconfirmed` with a `reason` | a membership with its `unconfirmed_reason` | the name, marked unconfirmed |
| Known to be missing | conference `Unknown` | a membership with `known` false | `Unknown` |
| Not covered: no team, a lower division, or before the list starts | outside the sport's years | no membership | never `Independent`; if the team has a game that season, `Unknown` |

`Unknown` means that its conference, or whether it had a team, hasn't been
found. A season no list covers for any school (soccer in 2007 and volleyball in
2010) is unconfirmed for all of them at once,
except one whose entry has it as `confirmed`: Mississippi State's volleyball is
from Wikipedia's page on the team, and its soccer and Southern Miss's are
confirmed by the owner. A year the list says a sport is recorded, with none of
these, stops the import. A season is only worth more research when a team is
needed: replace its `Unknown`, or remove its `unconfirmed` span or add a
`confirmed` one, once a source gives it.

**Levels.** Each conference has a level in each sport by school year, and each
team has its conference's unless its own entry gives another. `conference_levels`
and `program_levels` hold them by the sport's own seasons; read
`program_levels` for the level a team played at, since it already has the
exceptions worked in. A null `level` is one not found yet.

| Level | In the database | Years |
| --- | --- | --- |
| University Division, College Division | `university_division`, `college_division` | 1956-57 to 1972-73 |
| Division I | `division_1` | from 1973-74; in football to 1977 |
| FBS, FCS | `fbs`, `fcs` | football, from 1978 |
| Division II, Division III | `division_2`, `division_3` | from 1973-74 |
| NAIA, Junior College | `naia`, `juco` | |
| No levels yet | `none` | before 1956-57 |

`level_names` has what each level is called and was, so a page can show the
name of the time: the FBS is Division I-A through 2005, and the FCS Division
I-AA. The view `program_level_names` gives each program's level with its name
by season; read it, rather than naming a level in the site's code.

A few conferences had teams at two levels at once. The conference has the
higher, and the others have their own: the Missouri Valley's football from 1982
to 1985, the Mid-American's in 1982 (only Central Michigan and Toledo stayed
FBS), and the Southern's from 1978 to 1981, with Davidson in the FCS. An
independent is at the top level unless its school's entry says otherwise, so a
new one below it must be given its own.

Football's levels are Wikipedia's to 1985: the division whose season page or
standings has the conference, the team or its independents table, down to which
teams of a mixed conference were which. From 1978 an independent in the FCS is
CollegeFootballData's; its labels before then don't follow the divisions of the
time (Arkansas State, a College Division team, is at the top), so they were
only a check. Cincinnati is FCS in 1983 alone: it was moved down with most of the
Mid-American in 1982, but a court order kept it up that season. Wikipedia tells major
independents from the rest from 1956, but gives small football conferences the
College Division only from 1962; before that the Ohio Valley, Yankee,
Southwestern and Middle Atlantic are worked out from CollegeFootballData's
labels or from what they were in 1962, and the owner agreed. Basketball's are
from the notes and standings on Wikipedia's season pages: the Southland moved
up in 1968-69, the Southwestern in 1977-78 and the Mid-Eastern in 1979-80.
Every other sport's list is of Division I teams, so its conferences are
Division I except where an opponent below it was looked up; the owner agreed
to that too.

A level isn't known where the conference isn't, and in a few other seasons, none of an opponent in a game
imported so far. The owner gave the last six of those: Trinity football in 1956
and Southern Miss men's basketball in 1962-63 are College Division, Christian
Brothers, Delta State and Louisiana College that season NAIA, and Alabama A&M
women's basketball in 1998-99 Division I.

Recorded so far are football and men's basketball, from 1936, for every
school that has played either in Division I and the earlier schools of its
conferences; and every Division I school's women's basketball from 1992-93,
baseball from the 1980 season, soccer and softball from 2002 and volleyball
from 2008. Mississippi State and Southern Miss go further back in some
of them. Other wartime service teams than Jackson Field and Maxwell Field are left
out, and so are a few colleges whose only record is as an independent long ago.

A season outside those years is recorded where Mississippi State played the
team and Wikipedia gives its conference: BYU and Tulsa baseball in 1971,
Cal State Fullerton, Pepperdine and Texas in 1979, and South Carolina in 1981.
So is the football of six Dixie Conference schools, from its standings for
1936 to 1941: Loyola New Orleans and Birmingham Southern to 1939, and Mercer,
Millsaps, Rhodes (then Southwestern) and Samford (then Howard) to 1941.
CollegeFootballData calls Loyola and Rhodes independent.

Football is CollegeFootballData's, every season and division. Before 1978 a
school is included in its conference's lower-division years too; after that,
only its seasons in the FBS or FCS. Southern Miss's football from 1912 to
1935 is the owner's list.

Men's basketball is CollegeBasketballData's, checked against the membership
timelines on Wikipedia's page for each conference. It leaves out leagues that
no longer exist, or calls their members independent (Connecticut, in the
Yankee Conference until 1976), so those leagues are Wikipedia's: the Big
Eight, Southwest, Metro, Great Midwest, Border, Skyline, Yankee, East Coast,
American South and Gulf Star. It is wrong about Nebraska (Big Eight, not
Missouri Valley) and Old Dominion (Sun Belt from 1982 to 1990). Three things
are `Unknown` rather than guessed: independents before 1976, a year the two
sources disagree on, and a year neither gives.
Houston, Loyola Chicago, Memphis and Xavier are independent in 1962-63, from
Wikipedia's list of that season's independents.

Mississippi State's baseball and volleyball are from Wikipedia's pages on the
teams, and its softball from there and softballR-data, which republishes the
NCAA's team histories and gives Southern Miss's softball. Southern Miss's
baseball is from Wikipedia's pages on its conferences.

The other sports are where a school's teams most often split up: Coppin
State's baseball is in the NEC and its basketball in the MEAC. Each is from a
published dataset or a season's standings, and any year it differs from the
school's basketball is in the file as that sport's own span.

- Women's basketball is ESPN's schedules, as published by SportsDataverse:
  the conference each game counted in. ESPN labels no Great West game, no Ohio
  Valley game before 2012-13, no Southland game from 2002-03 to 2012-13 and no
  Summit League game before 2007-08, so those are left out. It labels the
  Southland of 2001-02 as the Horizon League. Those years, and everything
  before 2001-02, are the NCAA's: its standings for 1999-2000 to 2001-02 and
  2008-09, and the alignment history in its 2015 record book, which gives each league's members and
  their years to 2013-14. The history dates some leagues by the year a season
  began and some by the year it ended, so a school's first or last season in
  a league is taken from it only where the school's men's team agrees. The
  NCAA's lists of champions say how many teams each league had, and from
  1992-93 to 2000-01 that count matches ours in all but two (the Trans
  America of 1993-94 and the East Coast of 1992-93). Where it was short, the
  schools whose men were in the league make it up.
- Women's independents are the NCAA's for 1999-2000, 2000-01 and 2008-09. In
  other years the NCAA lists none, so a school in no league's list is recorded
  as independent where its men's team was: an inference, so those seasons are
  unconfirmed.
- Soccer is the standings in the NCAA's record books, every season from 2002 to
  2024 except 2007, 2022 and 2023, and the standings on Wikipedia's season
  pages for 2022, 2023, 2025 and 2026 and for a few schools the books drop in
  2014 to 2018. For 2024, which both give, all 347
  schools on Wikipedia's page match.
- Baseball is baseballr's list of NCAA teams, from the 2010 season, the
  standings on Wikipedia's season pages for 2004 to 2009, and Boyd's World's
  standings for 1980 to 2003, which Wikipedia's pages for those seasons cite.
  The seasons before 1986 are incomplete, and 1984 and 1985 lack most eastern
  leagues. The Ivy League played as the Eastern Intercollegiate
  Baseball League, with Army and Navy, until 1992; the ECAC and two
  California associations were leagues of their own. The ECAC's New England
  and upstate New York divisions of 1989 are listed without its name.
- Softball is softballR-data to the 2025 season, and Wikipedia's page on the
  2026 season. Volleyball is ncaavolleyballr from 2020 to 2025, and before
  that the NCAA's record books: 2008 to 2019 except 2010.
- The school year 2026-27 in baseball, softball, volleyball and soccer is
  Wikipedia's lists of Division I programs. Its soccer list shows six moves a
  year early (Fairfield, James Madison, Le Moyne, Stonehill, UC San Diego and
  UC Santa Barbara all move in 2027 or later); its 2026 season page has each in
  its present conference, which is what is recorded.

**Seasons filled in.** No list was found for soccer in 2007 or volleyball in
2010, and a list sometimes drops a school.
Such a season is worked out, not read, and unconfirmed: a school in one league
both before and after is recorded there between; one that moved is dated by its
basketball team's move between the same two leagues, or by an announcement.
That worked where it could be tested: soccer in 2009, 2022, 2023 and 2025 and
volleyball in 2013 were filled in this way before their lists were found, and
not one conference was wrong, though 19 team seasons were missing. The 64 teams
of the 2007 NCAA tournament, whose conferences Wikipedia gives, match too.

The books have misprints: volleyball's 2015 Big Ten table is the Big South's
and its 2017 Conference USA table the Horizon League's, and soccer's 2002
Horizon table is basketball's. The seasons either side settle those.

Baseball and softball seasons a list drops are filled in the same way, and a
baseball team between two seasons, one of them independent, is independent
where its men's basketball team was. Five are from the schools' own or press
accounts: SIU Edwardsville's baseball (independent to 2011, though the NCAA's
books put it in the Ohio Valley) and volleyball (2010), Dallas Baptist
(independent to 2012), Miami (independent to 2004) and Delaware State's
soccer (independent from 2019 to 2022). South Carolina State's soccer is
recorded as independent from 2019 to 2025 because it was either side.

The years the lists don't reach, for schools a game was played against, were
looked up one at a time by the site's owner: the small-college leagues, the
early independents, and two wartime service teams, Jackson Field and Maxwell
Field, as independents. Each says in the config where it came from. Only the
years asked about, or that the page cited covers, are recorded, so a school's
years either side are still to come. Sources disagree on two, which the owner settled: Arkansas State football in
1950 is in the Arkansas Intercollegiate Conference, and Delta State football in
1937 is independent.

A year is `Unknown` where the sources disagree, or give a school in a league
it had not joined yet.

Three traps. The NCAA's lists call the Big East of
before 2013 the American. Wikipedia's dates are the calendar years a school
joined and left, so its last school year is the one before. And one name can
be two leagues: the Metro of 1975 to 1995 and today's (the MAAC until 2026),
or the football-only United Athletic Conference of 2023 to 2025 and today's
(the WAC until 2026).

## Sources

`configs/sources.yaml` lists every source the database is drawn from or
checked against, with its name, publisher, URL and what it was used for,
for the site's citations. A game's `source` (`legacy`, `ahsfhs`, `cfbd`,
`cbbd`, `engine`, `csv`, `override`, or a record book whose games are
imported, `msu-mens-basketball-record-book`) is a key there; the other entries are
the references each import was checked against: Wikipedia's season pages
and the schools' record books, with the date each was read. A test fails an
importer that writes a `source` with no entry.

## Fetched data

Pages and API responses fetched for an import are kept in `cache/` at the
project root, which git ignores; CI fails if anything under it is tracked.
They are the sources' data, not ours to republish, and the
CollegeFootballData and CollegeBasketballData terms forbid publishing their
data as a dataset or putting a key in a public repository. AHSFHS pages
are fetched at least 10 seconds apart and never twice; Wikipedia's season
pages at least 15 seconds apart, waiting out a rate limit, and never twice.
The one exception is basketball's season under way, which each
`cbb_games.py fetch` asks CBBD and Wikipedia for again. A women's score
Wikipedia doesn't have yet goes in the config's `scores`, from the school's
recap.
API keys come from
the keychain or the environment. The old database's dump stays on the Mac.

## Open questions

- **Older conference history**: the years before each sport's list starts,
  the men's basketball years left out ("Conferences" says which), and a few
  schools' years no source was found for. Each is `Unknown` in the config, and
  worth looking for only when a team is needed:
  - Women's basketball: East Coast Conference members in 1992-93 other than
    Buffalo; Centenary (1995-96 to 1998-99), Denver (1992-93 to 1997-98),
    Samford (1992-93 to 1996-97), and single years of others.
  - Baseball: the eastern leagues of 1984 and 1985, the Mid-Eastern Athletic
    Conference of 1988 to 1991, Georgia State from 1987 to 1992, and UNC
    Greensboro and Milwaukee in 1993.

## Checked

The first draft migration was applied to a scratch Postgres 16 and loaded
with:

- every team in `teams.yaml`;
- every uniform and `Marks/` file in the inventory: 2,352 elements and
  8,295 files in all 7 sports;
- the legacy Raleigh and Taylorsville seasons and games.

The two schools' 15 games against each other merge into single games.
Both old schemas agree on every score and side, and they also agree on the
5 Mississippi State–Southern Miss games recorded in both.

## Changing the schema

Edit `db/schema.ts`, then generate a new migration from `db/`, named for
the change:

```
npm ci
npm run typecheck
npm run generate -- --name what_changed
```

`npm run generate` also rewrites the diagram, `docs/schema_diagram.md`
(`npm run diagram` does that alone). A new table needs a group in
`db/diagram.mjs`, which stops until it has one.

Commit the schema, the migration and the diagram together. `0000_init.sql` is the whole
schema as it stood before the first deployment, the 26 migrations before it
combined. Never edit a migration already merged, or combine them again: a
deployed database has already run them, so each change is a new one.

Read what Drizzle generates before committing it. It can write a statement
ahead of one it needs (a view before the view it reads), and can't declare
everything (a deferrable constraint). `0000_init.sql` notes the two places
it was changed by hand for that. CI regenerates and fails if the
schema has a change no migration covers, or the diagram is out of date.
