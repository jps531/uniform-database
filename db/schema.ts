/**
 * The uniform database: Postgres, through Drizzle.
 *
 * DRAFT for review. docs/schema.md explains each table and the decisions
 * behind it; read it before changing one.
 *
 * Four groups of tables:
 *
 *   1. Who and what: sports, teams, programs, conferences, seasons and
 *      coaches (people, linked to seasons).
 *   2. Artwork: elements (the folders) and their files (the variants),
 *      loaded from assets/inventory.tsv, plus the token vocabulary, logos,
 *      and the attributes the site filters by.
 *      The configs and the inventory stay the source of truth; these tables
 *      are loaded from them, never edited by hand.
 *   3. Games: games, venues, tags, appearances (a team in a game),
 *      combinations (what it wore), articles, and legacy_rows, which records
 *      where every imported row came from in the old MySQL database.
 *   4. Pictures: the finished drawings of uniforms worn and of single
 *      elements, and which games, combinations and elements show each.
 *
 * Column names are camelCase here and snake_case in Postgres
 * (`casing: "snake_case"` in drizzle.config.ts).
 */
import { sql } from "drizzle-orm";
import {
  boolean,
  check,
  date,
  doublePrecision,
  foreignKey,
  index,
  integer,
  pgEnum,
  pgTable,
  pgView,
  primaryKey,
  smallint,
  text,
  unique,
} from "drizzle-orm/pg-core";

// ------------------------------------------------------------------ enums

/** A team's level of play. */
export const level = pgEnum("level", ["college", "juco", "high_school"]);

/**
 * The level a conference or a program competed at in a season, highest first in each era: the NCAA's University and
 * College Divisions (1956-57 to 1972-73), its numbered divisions since, and football's two subdivisions from 1978.
 * `none`: before there were levels. What each was called, and when, is in `level_names`.
 */
export const competitionLevel = pgEnum("competition_level", [
  "university_division",
  "college_division",
  "division_1",
  "fbs",
  "fcs",
  "division_2",
  "division_3",
  "naia",
  "juco",
  "none",
]);

/** The slots of configs/slots_global.yaml: what a combination picks from. */
export const slot = pgEnum("slot", ["helmet", "hat", "jersey", "pants", "shorts", "socks"]);

/** The viewpoints of configs/slots_global.yaml (icon is a render type, on the same axis). */
export const viewpoint = pgEnum("viewpoint", ["front", "back", "left", "right", "icon"]);

/**
 * Which tree a file is in. `uniform`: the sport tree, on its canvas
 * ({Sport}/{Team}/…). `mark`: native scale, Marks/Football and
 * Marks/Baseball, which matchup graphics use. A helmet has both, so the
 * tree is part of a file's discriminator.
 */
export const tree = pgEnum("tree", ["uniform", "mark"]);

/** Token scope (modifiers_{sport}.yaml): design names a folder; patch and variation name files. */
export const tokenScope = pgEnum("token_scope", ["design", "patch", "variation"]);

/** Token kind (modifiers_{sport}.yaml): which field the token fills. shell, cut and style are forms. */
export const tokenKind = pgEnum("token_kind", ["modifier", "finish", "sequence", "shell", "cut", "style"]);

/**
 * What a patch or variation does to its design: most add something (a bowl
 * patch); some take something away (`Empty Shoulders`: the 2015 jerseys
 * before shoulder numbers were sewn on). Set by `operation: removes` in the
 * vocabulary, `adds` otherwise; null for designs, finishes, sequences and forms.
 */
export const tokenOperation = pgEnum("token_operation", ["adds", "removes"]);

/** A logo's treatment: the Logos Standard and Logos Inverse folders. */
export const logoTreatment = pgEnum("logo_treatment", ["standard", "inverse"]);

/**
 * A team's side of a game: the home team or the visitors. A neutral-site
 * game still has one of each (the designated home team), which is how the
 * old database's `home` and `road` read.
 */
export const side = pgEnum("side", ["home", "away"]);

/**
 * A team's result as ruled after the game, where it differs from the one on
 * the field: a forfeit gives one side the win and the other the loss; a
 * vacated result counts as nothing for that team, and its opponent's result
 * stands.
 */
export const officialResult = pgEnum("official_result", ["win", "loss", "tie", "vacated"]);

/** Whether a game happened. Legacy CNLD is cancelled; SUSP is suspended. */
export const gameStatus = pgEnum("game_status", ["scheduled", "final", "suspended", "cancelled"]);

/**
 * What a seed ranks a team among. `tournament`: the whole field, where that is the event's one kind of seed (the
 * SEC Tournament, the College Football Playoff). `national`: the whole field, where teams are also seeded within a
 * regional or are otherwise unseeded (the NCAA baseball, softball and soccer tournaments; in
 * basketball, only a year's four 1 seeds are ranked). `regional`: one regional
 * or region of an NCAA tournament or the NIT (1 to 4 in baseball, 1 to 16 in basketball). `region`: a Mississippi high school's
 * finish in its region, which places it in the playoffs. `world_series`: the teams at the College World Series, where it
 * seeded them itself (baseball's in 1990, 1997 and 1998); only its games carry one. `division`: its division of a conference, where the
 * conference tournament seeded each division apart (the SEC's men's basketball, 1994 to 2011: West 5, East 4).
 */
export const seedKind = pgEnum("seed_kind", ["tournament", "national", "regional", "region", "world_series", "division"]);

/** How a tag reaches a game: by hand (Homecoming), or by a rule (Thanksgiving Day). */
export const tagSource = pgEnum("tag_source", ["manual", "rule"]);

// ------------------------------------------------------- who and what

/** A sport, by the slug every config uses (`mens_basketball`). */
export const sports = pgTable("sports", {
  slug: text().primaryKey(),
  /** The artwork directory name: `Men's Basketball`. */
  directory: text().notNull().unique(),
  label: text().notNull(),
  /**
   * Its season is played in the spring, and its `year_start` is the year the school year ends in: baseball's 2023 is
   * the school year 2022-23, football's 2023 the year 2023-24.
   */
  spring: boolean().notNull().default(false),
});

/**
 * Every team in configs/teams.yaml, tracked or opponent. `name` is the
 * folder name and the key shared with the playoff engine; it is spelled one
 * way everywhere.
 */
export const teams = pgTable("teams", {
  id: integer().primaryKey().generatedAlwaysAsIdentity(),
  name: text().notNull().unique(),
  /** publish.py's slug of the name: `st_andrews`. */
  slug: text().notNull().unique(),
  level: level(),
  /** A Mississippi high school (`mshs: true`). */
  mshs: boolean().notNull().default(false),
  /** False for an mshs team the playoff engine does not have. */
  inEngine: boolean().notNull().default(true),
  /**
   * The name the site shows, where it isn't the folder name `name`: `Hawaiʻi` for Hawaii, `Pittsburgh` for
   * Pitt (teams.yaml `display`). Null shows `name`. A former name still wins for its seasons.
   */
  displayName: text(),
  primaryColor: text(),
  secondaryColor: text(),
});

/**
 * Other spellings a team has been filed under (teams.yaml `aliases`). An
 * alias can be another team's name (Louisville, Columbia), so it is never
 * unique and never a lookup of last resort.
 */
export const teamAliases = pgTable(
  "team_aliases",
  {
    teamId: integer()
      .notNull()
      .references(() => teams.id, { onDelete: "cascade" }),
    alias: text().notNull(),
  },
  (t) => [primaryKey({ columns: [t.teamId, t.alias] }), index().on(t.alias)],
);

/**
 * A name a team really had before a rename, shown for its games in those
 * seasons: Memphis was Memphis State through 1993. Loaded from
 * `former_names` in configs/teams.yaml; a spelling or short name is an alias
 * instead. The seasons are school years, by the year each began: a spring
 * sport's 2024 season is in 2023's. Either may be open-ended, not both. A team can have had
 * one name twice (LSU New Orleans through 1973, and again from 2026).
 */
export const teamNames = pgTable(
  "team_names",
  {
    id: integer().primaryKey().generatedAlwaysAsIdentity(),
    teamId: integer()
      .notNull()
      .references(() => teams.id, { onDelete: "cascade" }),
    name: text().notNull(),
    firstSeason: smallint(),
    lastSeason: smallint(),
  },
  (t) => [
    unique().on(t.teamId, t.name, t.firstSeason).nullsNotDistinct(),
    check("team_name_span", sql`num_nonnulls(${t.firstSeason}, ${t.lastSeason}) > 0`),
    check("team_name_order", sql`${t.lastSeason} IS NULL OR ${t.firstSeason} IS NULL OR ${t.firstSeason} <= ${t.lastSeason}`),
  ],
);

/** A team in a sport: Mississippi State football. Seasons, elements and combinations belong to one. */
export const programs = pgTable(
  "programs",
  {
    id: integer().primaryKey().generatedAlwaysAsIdentity(),
    teamId: integer()
      .notNull()
      .references(() => teams.id),
    sport: text()
      .notNull()
      .references(() => sports.slug),
    /** Whether the school no longer has the team, or has closed. False says only that nothing records it: read `current_conferences`. */
    discontinued: boolean().notNull().default(false),
    /** A discontinued team's last season (`seasons.year_start`); null where that hasn't been found. */
    lastSeason: smallint(),
  },
  (t) => [
    unique().on(t.teamId, t.sport),
    check("program_last_season", sql`${t.lastSeason} IS NULL OR ${t.discontinued}`),
  ],
);

/**
 * A conference, or a high school region: `Southeastern Conference`, `Region 4-3A`. `name` is its key in
 * configs/conferences.yaml: today's name, or its last, with its years where another conference has the name too.
 */
export const conferences = pgTable("conferences", {
  id: integer().primaryKey().generatedAlwaysAsIdentity(),
  name: text().notNull().unique(),
  /** The name shown, where it isn't `name`: `Metro Conference` for `Metro Conference (1975-1995)`. */
  displayName: text(),
  /** As shown where space is short: `CUSA`. */
  shortName: text(),
});

/**
 * A name a conference had for a span of school years, each by the year it began (2025 for 2025-26), either end open:
 * the Metro Conference was the Metro Atlantic Athletic Conference through 2025. The view `program_conferences` shows it.
 */
export const conferenceNames = pgTable(
  "conference_names",
  {
    id: integer().primaryKey().generatedAlwaysAsIdentity(),
    conferenceId: integer()
      .notNull()
      .references(() => conferences.id, { onDelete: "cascade" }),
    name: text().notNull(),
    shortName: text(),
    firstYear: smallint(),
    lastYear: smallint(),
  },
  (t) => [
    unique().on(t.conferenceId, t.name, t.shortName, t.firstYear).nullsNotDistinct(),
    check("conference_name_span", sql`num_nonnulls(${t.firstYear}, ${t.lastYear}) > 0`),
    check("conference_name_order", sql`${t.lastYear} IS NULL OR ${t.firstYear} IS NULL OR ${t.firstYear} <= ${t.lastYear}`),
  ],
);

/**
 * The level a conference played a sport at over a span of that sport's seasons (`seasons.year_start`): the Southland's
 * football was FBS to 1981 and FCS since, and its basketball Division I throughout. A null `level` is one known to be
 * missing; no row means nothing is recorded. A team can differ from its conference: read `program_levels` for a team's.
 */
export const conferenceLevels = pgTable(
  "conference_levels",
  {
    conferenceId: integer()
      .notNull()
      .references(() => conferences.id, { onDelete: "cascade" }),
    sport: text()
      .notNull()
      .references(() => sports.slug),
    yearStart: smallint().notNull(),
    /** The last season in it; null while it still is. */
    yearEnd: smallint(),
    level: competitionLevel(),
  },
  (t) => [
    primaryKey({ columns: [t.conferenceId, t.sport, t.yearStart] }),
    check("conference_level_span", sql`${t.yearEnd} IS NULL OR ${t.yearEnd} >= ${t.yearStart}`),
  ],
);

/**
 * The level a program competed at over a span of seasons: its conference's, or its own where it was independent or
 * played at another. There is a row for every season in `conference_memberships`; a null `level` hasn't been found, and
 * may not be shown as anything else.
 */
export const programLevels = pgTable(
  "program_levels",
  {
    programId: integer()
      .notNull()
      .references(() => programs.id, { onDelete: "cascade" }),
    yearStart: smallint().notNull(),
    /** The last season in it; null while it still is. */
    yearEnd: smallint(),
    level: competitionLevel(),
  },
  (t) => [
    primaryKey({ columns: [t.programId, t.yearStart] }),
    check("program_level_span", sql`${t.yearEnd} IS NULL OR ${t.yearEnd} >= ${t.yearStart}`),
  ],
);

/**
 * What a level is called, and was, by season, either end open: `fbs` is `Division I-A` through 2005 and the `Football
 * Bowl Subdivision` since. `none` has no name. The view `program_level_names` gives each program's.
 */
export const levelNames = pgTable(
  "level_names",
  {
    id: integer().primaryKey().generatedAlwaysAsIdentity(),
    level: competitionLevel().notNull(),
    name: text().notNull(),
    /** As shown where space is short: `FBS`. */
    shortName: text(),
    firstYear: smallint(),
    lastYear: smallint(),
  },
  (t) => [
    unique().on(t.level, t.firstYear).nullsNotDistinct(),
    check("level_name_order", sql`${t.lastYear} IS NULL OR ${t.firstYear} IS NULL OR ${t.firstYear} <= ${t.lastYear}`),
  ],
);

/**
 * Each program's level with its name as it was, one row for each name it had in the span: a season's is the row whose
 * years hold its `year_start`. `name` is null where `level` is (not found yet) or is `none` (before there were levels).
 */
export const programLevelNames = pgView("program_level_names", {
  programId: integer().notNull(),
  teamId: integer().notNull(),
  sport: text().notNull(),
  level: competitionLevel(),
  name: text(),
  shortName: text(),
  yearStart: smallint().notNull(),
  yearEnd: smallint(),
}).as(
  sql`SELECT l.program_id, p.team_id, p.sport, l.level, n.name, n.short_name,
        GREATEST(l.year_start, n.first_year) AS year_start, LEAST(l.year_end, n.last_year) AS year_end
      FROM program_levels l
      JOIN programs p ON p.id = l.program_id
      LEFT JOIN level_names n ON n.level = l.level
        AND COALESCE(n.first_year, 0) <= COALESCE(l.year_end, 32767)
        AND COALESCE(n.last_year, 32767) >= l.year_start`,
);

/**
 * A program's conference over a span of seasons, like the playoff engine's
 * region files. By program, not team: a school's baseball can play in a
 * different conference from its football. A season's conference is the
 * membership whose span holds its `year_start`; no such membership means
 * nothing is recorded for it, never that it was independent. A season known
 * to be missing says so (`known`), and one no source gives, worked out from
 * others, says how (`unconfirmed_reason`): neither may be shown as a fact.
 */
export const conferenceMemberships = pgTable(
  "conference_memberships",
  {
    programId: integer()
      .notNull()
      .references(() => programs.id, { onDelete: "cascade" }),
    /** Null where it was independent, or where `known` is false. */
    conferenceId: integer().references(() => conferences.id),
    /** False where its conference, or whether it had a team, hasn't been found. */
    known: boolean().notNull().default(true),
    /** Why the conference given isn't certain: what it was worked out from. Null where a source gives it. */
    unconfirmedReason: text(),
    /** The first season in it that is recorded. */
    yearStart: smallint().notNull(),
    /** The last season in it; null while it still is. */
    yearEnd: smallint(),
    /** A division within it, where it had them: `West`. */
    division: text(),
  },
  (t) => [
    primaryKey({ columns: [t.programId, t.yearStart] }),
    check("membership_span", sql`${t.yearEnd} IS NULL OR ${t.yearEnd} >= ${t.yearStart}`),
    check("membership_division", sql`${t.division} IS NULL OR ${t.conferenceId} IS NOT NULL`),
    check("membership_unknown", sql`${t.known} OR num_nonnulls(${t.conferenceId}, ${t.unconfirmedReason}) = 0`),
    check("membership_unconfirmed_reason_not_empty", sql`${t.unconfirmedReason} <> ''`),
  ],
);

/**
 * Each membership with the conference's name as it was, one row for each name it had in the span, and `Independent`
 * where there was no conference, or `Unknown` where it hasn't been found. A season's is the row whose years hold its
 * `year_start`; a season with no row is unknown too. Show a row's `unconfirmed_reason` wherever its name is shown.
 */
export const programConferences = pgView("program_conferences", {
  programId: integer().notNull(),
  teamId: integer().notNull(),
  sport: text().notNull(),
  conferenceId: integer(),
  name: text().notNull(),
  shortName: text(),
  division: text(),
  yearStart: smallint().notNull(),
  yearEnd: smallint(),
  known: boolean().notNull(),
  unconfirmedReason: text(),
}).as(
  sql`WITH named AS (
        SELECT n.conference_id, n.name, n.short_name, COALESCE(n.first_year, 0) AS first_year, n.last_year
        FROM conference_names n
        UNION ALL
        SELECT c.id, COALESCE(c.display_name, c.name), c.short_name,
          COALESCE((SELECT max(n.last_year) + 1 FROM conference_names n WHERE n.conference_id = c.id), 0), NULL
        FROM conferences c
      )
      SELECT m.program_id, p.team_id, p.sport, m.conference_id,
        CASE WHEN m.known THEN COALESCE(n.name, 'Independent') ELSE 'Unknown' END AS name, n.short_name,
        m.division,
        GREATEST(m.year_start, n.first_year + s.spring::int)::smallint AS year_start,
        LEAST(m.year_end, n.last_year + s.spring::int)::smallint AS year_end,
        m.known, m.unconfirmed_reason
      FROM conference_memberships m
      JOIN programs p ON p.id = m.program_id
      JOIN sports s ON s.slug = p.sport
      LEFT JOIN named n ON n.conference_id = m.conference_id
        AND n.first_year + s.spring::int <= COALESCE(m.year_end, 32767)
        AND COALESCE(n.last_year + s.spring::int, 32767) >= m.year_start`,
);

/**
 * Where each college program is today, one row each: `active`, with its conference (`Independent` where it has none),
 * `discontinued`, or `unknown` where that hasn't been found. Today is the school year, which turns over on July 1, so a
 * spring sport's is the season it ends in. "Against teams now in the SEC" joins on this; "against teams in the SEC at
 * the time" joins `program_conferences` on the game's season. A high school's region is the playoff engine's.
 */
export const currentConferences = pgView("current_conferences", {
  programId: integer().notNull(),
  teamId: integer().notNull(),
  sport: text().notNull(),
  status: text().notNull(),
  conferenceId: integer(),
  name: text(),
  shortName: text(),
  division: text(),
  unconfirmedReason: text(),
  lastSeason: smallint(),
}).as(
  sql`SELECT p.id AS program_id, p.team_id, p.sport,
        CASE WHEN p.discontinued THEN 'discontinued' WHEN c.known THEN 'active' ELSE 'unknown' END AS status,
        c.conference_id, CASE WHEN c.known THEN c.name END AS name, c.short_name, c.division, c.unconfirmed_reason,
        p.last_season
      FROM programs p
      JOIN teams t ON t.id = p.team_id AND NOT t.mshs
      JOIN sports s ON s.slug = p.sport
      LEFT JOIN program_conferences c ON c.program_id = p.id AND NOT p.discontinued
        AND EXTRACT(YEAR FROM now() - interval '6 months')::int + s.spring::int
          BETWEEN c.year_start AND COALESCE(c.year_end, 32767)`,
);

/**
 * One season of a program. `yearStart` is the calendar year it began
 * (2019 for basketball's 2019-20); `label` is how it is shown.
 *
 * A season with its full schedule in `games` (`scheduleComplete`) has its
 * record derived from them, never stored. A season with only some games
 * (MSU baseball before 2011 keeps only games with uniform data) stores its
 * record here instead, entered by hand: the official record, as its
 * sources publish it. The check enforces one or the other.
 */
export const seasons = pgTable(
  "seasons",
  {
    id: integer().primaryKey().generatedAlwaysAsIdentity(),
    programId: integer()
      .notNull()
      .references(() => programs.id),
    yearStart: smallint().notNull(),
    label: text().notNull(),
    /** Every game of the season is in `games`, so its record is derived. */
    scheduleComplete: boolean().notNull().default(false),
    /** Stored only for a season without its full schedule; null otherwise. */
    wins: smallint(),
    losses: smallint(),
    ties: smallint(),
    conferenceWins: smallint(),
    conferenceLosses: smallint(),
    conferenceTies: smallint(),
  },
  (t) => [
    unique().on(t.programId, t.yearStart),
    check(
      "record_stored_only_without_full_schedule",
      sql`NOT ${t.scheduleComplete} OR num_nonnulls(${t.wins}, ${t.losses}, ${t.ties}, ${t.conferenceWins}, ${t.conferenceLosses}, ${t.conferenceTies}) = 0`,
    ),
  ],
);

/** A coach, once, however many seasons and schools: a person, not a name on a season. */
export const coaches = pgTable("coaches", {
  id: integer().primaryKey().generatedAlwaysAsIdentity(),
  name: text().notNull(),
  /** For a page of their own: `jackie_sherrill`. Unique, so two coaches of one name differ here. */
  slug: text().notNull().unique(),
});

/** A season's head coach, or coaches in order when one took over mid-season. */
export const seasonCoaches = pgTable(
  "season_coaches",
  {
    seasonId: integer()
      .notNull()
      .references(() => seasons.id, { onDelete: "cascade" }),
    ordinal: smallint().notNull().default(1),
    coachId: integer()
      .notNull()
      .references(() => coaches.id),
    /** Interim, co-head coach: shown beside the name. */
    note: text(),
  },
  (t) => [primaryKey({ columns: [t.seasonId, t.ordinal] }), unique().on(t.seasonId, t.coachId), index().on(t.coachId)],
);

// ----------------------------------------------------------------- artwork

/**
 * The token vocabulary of modifiers_{sport}.yaml, after `extends` is
 * followed: one row per sport per token, so a lookup never walks the chain.
 */
export const tokens = pgTable(
  "tokens",
  {
    id: integer().primaryKey().generatedAlwaysAsIdentity(),
    sport: text()
      .notNull()
      .references(() => sports.slug),
    /** The exact string in file and folder names: `SBC`. */
    token: text().notNull(),
    /** The display name: `Sun Belt Conference`. */
    label: text().notNull(),
    kind: tokenKind().notNull(),
    /** Set for modifiers; null for finishes, sequences and forms. */
    scope: tokenScope(),
    operation: tokenOperation(),
    theme: text(),
    /** A form that wins unasked (Speedflex, Modern). */
    isDefault: boolean().notNull().default(false),
  },
  (t) => [
    unique().on(t.sport, t.token),
    check(
      "operation_on_patches_and_variations",
      sql`(${t.scope} IN ('patch', 'variation')) = (${t.operation} IS NOT NULL)`,
    ),
  ],
);

/**
 * An element: one FOLDER, `{first year} {colorway} [{design}]`, in one
 * program and slot. Its viewpoints, forms, numbers and patches are its
 * files. Opponent helmets from Marks/Football are elements of the
 * opponent's football program.
 */
export const elements = pgTable(
  "elements",
  {
    id: integer().primaryKey().generatedAlwaysAsIdentity(),
    programId: integer()
      .notNull()
      .references(() => programs.id),
    slot: slot().notNull(),
    /** The folder name, exactly: `2004 Maroon`, `2019 Maroon Egg Bowl`. */
    name: text().notNull(),
    /** Null where the folder has no year: opponent hats in Marks/Baseball (`Camo`). */
    firstYear: smallint(),
    /** A colorway key of slots_global.yaml: `maroon`, `dark_gray`. */
    colorway: text().notNull(),
    finish: text(),
    /** The design modifier, if any: `Egg Bowl`. */
    design: text(),
    sequence: text(),
  },
  // The second is for element_attributes, whose slot must be its element's.
  (t) => [unique().on(t.programId, t.slot, t.name), unique().on(t.id, t.slot)],
);

/**
 * What a piece can be filtered by, for each slot: `stripe_color` of a
 * helmet. Loaded from configs/attributes.yaml, as its values are.
 */
export const attributes = pgTable(
  "attributes",
  {
    slot: slot().notNull(),
    /** `stripe_color`; or a group's own, `stripe`, which is yes or no. */
    key: text().notNull(),
    label: text().notNull(),
    /** The group it belongs to (`stripe`), or its own key if none: a variation's labels replace the piece's a group at a time. */
    groupKey: text().notNull(),
    /** What the order of several values means: `most prominent first`. Null when a piece has only one. */
    valueOrder: text(),
    /** Its place in a list of filters. */
    position: smallint().notNull(),
  },
  (t) => [primaryKey({ columns: [t.slot, t.key] })],
);

/**
 * The approved values of each attribute. `none` is one of every attribute
 * but a yes/no: looked for, and not there.
 */
export const attributeValues = pgTable(
  "attribute_values",
  {
    slot: slot().notNull(),
    attribute: text().notNull(),
    /** `silver`, a colorway's key; `Egg Bowl`, a patch's token. */
    value: text().notNull(),
    label: text().notNull(),
    position: smallint().notNull(),
  },
  (t) => [
    primaryKey({ columns: [t.slot, t.attribute, t.value] }),
    foreignKey({ columns: [t.slot, t.attribute], foreignColumns: [attributes.slot, attributes.key] }).onDelete("cascade"),
  ],
);

/**
 * One fact about a piece: this helmet has silver in its stripe. Loaded from
 * the reviewed labels in configs/labels/. A piece with no row for an
 * attribute hasn't been labeled with it, which is not `none`: a record by an
 * attribute says how many games it leaves out for that.
 */
export const elementAttributes = pgTable(
  "element_attributes",
  {
    id: integer().primaryKey().generatedAlwaysAsIdentity(),
    elementId: integer().notNull(),
    /** The element's own slot, so the database can refuse an attribute its slot doesn't have. */
    slot: slot().notNull(),
    attribute: text().notNull(),
    value: text().notNull(),
    /** The patch or variation it is true with (`NoName`), in place of the piece's own; null for the piece itself. */
    tokenId: integer().references(() => tokens.id),
    /** Which of a group it is: 2 for a jersey's second stripe. Or which of the values that differ by drawing or season. 1 for everything else. */
    item: smallint().notNull().default(1),
    /** Its place among several, from 1, in the attribute's `value_order`. */
    position: smallint().notNull().default(1),
    /** True only of the drawings in `element_attribute_files`: the sticker on back B. */
    byDrawing: boolean().notNull().default(false),
    /** With a token: true as well as the piece's own, not in place of them. A bowl patch beside the SEC's. */
    adds: boolean().notNull().default(false),
    /** The first and last seasons (`seasons.year_start`) it is true in; null for no limit. The 1991 jersey had a CFB 125 patch in 1994 alone. */
    firstSeason: smallint(),
    lastSeason: smallint(),
  },
  (t) => [
    unique("element_attributes_place").on(t.elementId, t.attribute, t.tokenId, t.item, t.position).nullsNotDistinct(),
    index().on(t.slot, t.attribute, t.value),
    foreignKey({ columns: [t.elementId, t.slot], foreignColumns: [elements.id, elements.slot] }).onDelete("cascade"),
    foreignKey({
      columns: [t.slot, t.attribute, t.value],
      foreignColumns: [attributeValues.slot, attributeValues.attribute, attributeValues.value],
      name: "element_attributes_value_fk",
    }),
    check("item_and_position_from_1", sql`${t.item} >= 1 AND ${t.position} >= 1`),
    check("adds_with_a_token", sql`NOT ${t.adds} OR ${t.tokenId} IS NOT NULL`),
    check("label_span", sql`${t.lastSeason} >= ${t.firstSeason}`),
  ],
);

/**
 * One artwork file of an element: a row of assets/inventory.tsv. The full
 * discriminator set is (element, tree, viewpoint, form, sequence, number,
 * surname, patches); `path` is the key.
 */
export const elementFiles = pgTable(
  "element_files",
  {
    id: integer().primaryKey().generatedAlwaysAsIdentity(),
    elementId: integer()
      .notNull()
      .references(() => elements.id, { onDelete: "cascade" }),
    tree: tree().notNull(),
    viewpoint: viewpoint().notNull(),
    /** The artwork path, relative to assets/. */
    path: text().notNull().unique(),
    /** The inventory's hash: the first 16 hex of the file's sha256. */
    sha256: text().notNull(),
    /** A shell, cut or style token: `Speedflex`, `Vest`. */
    form: text(),
    sequence: text(),
    /** Opaque: `03` is not `3`. Never cast to a number. */
    number: text(),
    surname: text(),
    /** The era profile, by content size (never by year). */
    era: text(),
    width: integer().notNull(),
    height: integer().notNull(),
    /** The R2 key prefix once published (publish.py), else null. */
    imagePrefix: text(),
  },
  (t) => [index().on(t.elementId, t.viewpoint), check("number_is_text", sql`${t.number} <> ''`)],
);

/** The drawings of its piece that a label is true of, where it isn't true of them all (`by_drawing`). */
export const elementAttributeFiles = pgTable(
  "element_attribute_files",
  {
    labelId: integer()
      .notNull()
      .references(() => elementAttributes.id, { onDelete: "cascade" }),
    fileId: integer()
      .notNull()
      .references(() => elementFiles.id, { onDelete: "cascade" }),
  },
  (t) => [primaryKey({ columns: [t.labelId, t.fileId] }), index().on(t.fileId)],
);

/** The patches and variations a file names, in file-name order. */
export const elementFileTokens = pgTable(
  "element_file_tokens",
  {
    fileId: integer()
      .notNull()
      .references(() => elementFiles.id, { onDelete: "cascade" }),
    tokenId: integer()
      .notNull()
      .references(() => tokens.id),
    ordinal: smallint().notNull(),
  },
  (t) => [primaryKey({ columns: [t.fileId, t.tokenId] })],
);

/** A school logo, Marks/Logos/{Team}: not a uniform element, but published beside helmets. */
export const logos = pgTable(
  "logos",
  {
    id: integer().primaryKey().generatedAlwaysAsIdentity(),
    teamId: integer()
      .notNull()
      .references(() => teams.id),
    /** The folder name: `2019 Baseball Secondary A`. */
    name: text().notNull(),
    treatment: logoTreatment().notNull(),
    /** A sport slug for a program's logo; null for the whole school. */
    sport: text().references(() => sports.slug),
    role: text().notNull(),
    yearStart: smallint(),
    yearEnd: smallint(),
    path: text().notNull().unique(),
    sha256: text().notNull(),
    imagePrefix: text(),
  },
  (t) => [unique().on(t.teamId, t.name, t.treatment)],
);

// ------------------------------------------------------------------- games

/**
 * What a team wore, as a set: one element per slot. Shared by every game it
 * was worn in. A combination may hold a single slot: an opponent seen only
 * by its helmet in a matchup graphic.
 */
export const combinations = pgTable("combinations", {
  id: integer().primaryKey().generatedAlwaysAsIdentity(),
  programId: integer()
    .notNull()
    .references(() => programs.id),
  /** A display name, where it has one: `Egg Bowl alternates`. */
  name: text(),
});

/** The element in each slot of a combination. */
export const combinationElements = pgTable(
  "combination_elements",
  {
    combinationId: integer()
      .notNull()
      .references(() => combinations.id, { onDelete: "cascade" }),
    slot: slot().notNull(),
    elementId: integer()
      .notNull()
      .references(() => elements.id),
  },
  (t) => [primaryKey({ columns: [t.combinationId, t.slot] }), index().on(t.elementId)],
);

/**
 * Where games are played. Mississippi high school venues carry the playoff
 * engine's location id, and their coordinates are copied from it, so a map
 * shows the same place on both sites. One row is one place, under its
 * current (or last) name: earlier names are in `venue_names`.
 */
export const venues = pgTable("venues", {
  id: integer().primaryKey().generatedAlwaysAsIdentity(),
  /** `Davis Wade Stadium`, `Wayne County`. */
  name: text().notNull(),
  /** The name to show, where `name` ends in a place that tells two apart: `Tiger Stadium` for `Tiger Stadium (LA)`. */
  displayName: text(),
  city: text(),
  state: text(),
  latitude: doublePrecision(),
  longitude: doublePrecision(),
  /** The team that calls it home, if one does. */
  homeTeamId: integer().references(() => teams.id),
  /** The playoff engine's `locations.id`, for a venue it also has. */
  engineLocationId: integer().unique(),
});

/**
 * A name a venue had before a rename, shown for its games of those days:
 * Keesler Federal Park was MGM Park until May 2023. Loaded from
 * `former_names` in configs/venues.yaml. By date, not season, since a
 * stadium can be renamed in the middle of one. Either date may be
 * open-ended, not both.
 */
export const venueNames = pgTable(
  "venue_names",
  {
    id: integer().primaryKey().generatedAlwaysAsIdentity(),
    venueId: integer()
      .notNull()
      .references(() => venues.id, { onDelete: "cascade" }),
    name: text().notNull(),
    firstDate: date(),
    lastDate: date(),
  },
  (t) => [
    unique().on(t.venueId, t.name, t.firstDate).nullsNotDistinct(),
    check("venue_name_span", sql`num_nonnulls(${t.firstDate}, ${t.lastDate}) > 0`),
    check("venue_name_order", sql`${t.lastDate} IS NULL OR ${t.firstDate} IS NULL OR ${t.firstDate} <= ${t.lastDate}`),
  ],
);

/**
 * A game, once, however many tracked teams played in it: Raleigh against
 * Taylorsville is one row with two appearances. Scores belong to the sides
 * through `appearances`. A game cancelled before its opponent was known
 * has one appearance, and no scores.
 */
export const games = pgTable(
  "games",
  {
    id: integer().primaryKey().generatedAlwaysAsIdentity(),
    sport: text()
      .notNull()
      .references(() => sports.slug),
    playedOn: date().notNull(),
    /** The game of a baseball or softball doubleheader, 1 or 2 (3 for a third, finished from the day before); null otherwise. */
    gameOfDay: smallint(),
    status: gameStatus().notNull().default("final"),
    /**
     * Played at neither team's home. Null when no source says where it was played (Taylorsville's 1991 regular
     * season): its two `side`s then mean nothing, and it is shown as neither home, away nor neutral.
     */
    neutralSite: boolean().default(false),
    /** Where it was played, when known: Wayne County for Raleigh's and Taylorsville's 2022 openers. */
    venueId: integer().references(() => venues.id),
    /**
     * Won or lost by forfeit. The score is the one played on the field (Raleigh 34, Morton 29 in 2015,
     * forfeited later), or 12-0 for a game never played. Tiebreakers count every forfeit as 12-0, as MHSAA does.
     */
    forfeit: boolean().notNull().default(false),
    /**
     * Played on the field. False only for a forfeit never played (Taylorsville's three 2020 forfeit wins):
     * it has no result on the field, and its official result comes from its score.
     */
    played: boolean().notNull().default(true),
    /**
     * Who changed the result after the game, and why: `NCAA: Alabama forfeited eight 1993 games.`
     * Null when the result on the field stands for both teams.
     */
    ruling: text(),
    /** A conference or region game, counted in the conference record; null where the source doesn't say. */
    conferenceGame: boolean(),
    /** Overtime periods played: 0 for none, 2 for double overtime; null where the source doesn't say. */
    overtimes: smallint(),
    /**
     * Baseball and softball: innings played, when the game didn't go the regulation length: 10 for one extra
     * inning, 7 for a game shortened by weather or the run rule. Null for a regulation game, for other sports, and
     * where the source doesn't say. Always given with `scheduledInnings`, whatever it is.
     */
    innings: smallint(),
    /**
     * Baseball and softball: the innings a game was scheduled for, when they weren't the regulation length: 7 for
     * a doubleheader game made shorter by design. With it, 8 innings played are extra innings and 9 are two of
     * them. Null for a game scheduled for the regulation length, and for other sports.
     */
    scheduledInnings: smallint(),
    /** The event, if any: `Orange Bowl`, `NCAA Tournament`, `MHSAA Playoffs`, `SEC Tournament`. */
    event: text(),
    /** The part of the event, if it has parts: `Starkville Regional`, `Hattiesburg Super Regional`. */
    subEvent: text(),
    /** The round within it: `Championship Game`, `Game 7`, `Second Round`. */
    round: text(),
    /**
     * Where the game's data came from: `legacy`, `ahsfhs`, `cfbd`, `cbbd`,
     * `engine`, `csv` (hand entry), or `override` once an approved
     * correction has changed it.
     */
    source: text().notNull(),
    /** The playoff engine's game_id, for a game it also has. */
    engineGameId: text().unique(),
    /**
     * What the site says about the game that no other column holds: for Mississippi State's 2020 SEC
     * Tournament quarterfinal, cancelled before its opponent was known, who it would have been.
     */
    note: text(),
  },
  (t) => [
    index().on(t.playedOn),
    check("game_of_day", sql`${t.gameOfDay} IN (1, 2, 3)`),
    check("forfeit_is_final", sql`NOT ${t.forfeit} OR ${t.status} = 'final'`),
    check("unplayed_is_forfeit", sql`${t.played} OR ${t.forfeit}`),
    check("overtimes_not_negative", sql`${t.overtimes} >= 0`),
    check("innings_positive", sql`${t.innings} > 0`),
    check("scheduled_innings_positive", sql`${t.scheduledInnings} > 0`),
  ],
);

/**
 * A team in a game: its side, score and what it wore. Every game has two;
 * an opponent's appearance may have no combination, or only a helmet. A
 * tracked team's appearance names its season (a January bowl counts in the
 * season before) and, where the season had more than one coach, which
 * coach; a null `coachOrdinal` means the season's only coach.
 */
export const appearances = pgTable(
  "appearances",
  {
    id: integer().primaryKey().generatedAlwaysAsIdentity(),
    gameId: integer()
      .notNull()
      .references(() => games.id, { onDelete: "cascade" }),
    teamId: integer()
      .notNull()
      .references(() => teams.id),
    side: side().notNull(),
    score: smallint(),
    /**
     * Soccer: the penalty kicks made in the shootout that decided who went on from a tied tournament match, 2 and 0.
     * The match itself stays a tie, in the scores and the record. Null when there was no shootout.
     */
    shootoutScore: smallint(),
    combinationId: integer().references(() => combinations.id),
    /**
     * Why the combination isn't certain, for a game no photo or video shows: `No photo or video found. White was
     * very likely worn, as State was the home team.` Null when the combination is confirmed, or there is none.
     */
    unconfirmedReason: text(),
    seasonId: integer().references(() => seasons.id),
    coachOrdinal: smallint(),
    /**
     * The result as officially ruled, where it differs from the field's: `win` for Mississippi State's 1993 loss
     * to Alabama, which Alabama forfeited; `vacated` for a win taken away, the opponent's loss unchanged. Null
     * when the field's result, from the two scores, stands. A record counts each game by this when set: the
     * official record always, and the on-field record never.
     */
    officialResult: officialResult(),
  },
  (t) => [
    unique().on(t.gameId, t.teamId),
    // Deferrable (written by hand in migration 0000: Drizzle can't declare it), so a load can swap the two sides.
    unique().on(t.gameId, t.side),
    index().on(t.combinationId),
    index().on(t.seasonId),
    foreignKey({
      columns: [t.seasonId, t.coachOrdinal],
      foreignColumns: [seasonCoaches.seasonId, seasonCoaches.ordinal],
      name: "appearances_coach_fk",
    }),
    check("shootout_needs_score", sql`${t.shootoutScore} IS NULL OR (${t.score} IS NOT NULL AND ${t.shootoutScore} >= 0)`),
    check("unconfirmed_needs_combination", sql`${t.unconfirmedReason} IS NULL OR ${t.combinationId} IS NOT NULL`),
    check("unconfirmed_reason_not_empty", sql`${t.unconfirmedReason} <> ''`),
    check("coach_needs_season", sql`${t.coachOrdinal} IS NULL OR ${t.seasonId} IS NOT NULL`),
  ],
);

/**
 * Soccer: the goalkeeper's kit in a game, worn beside the team's (`appearances.combination_id`): a combination of the
 * same program, and the number and player to show on it. No row means it isn't known. A shootout or a change of
 * keeper doesn't add a second. Volleyball: the libero's jersey, the same way.
 */
export const appearanceKeepers = pgTable(
  "appearance_keepers",
  {
    appearanceId: integer()
      .primaryKey()
      .references(() => appearances.id, { onDelete: "cascade" }),
    combinationId: integer()
      .notNull()
      .references(() => combinations.id),
    /** Opaque: `00` is not `0`. Never cast to a number. */
    number: text(),
    player: text(),
    /** Why the kit isn't certain, as `appearances.unconfirmed_reason` says for the team's. */
    unconfirmedReason: text(),
  },
  (t) => [
    index().on(t.combinationId),
    check("keeper_number_not_empty", sql`${t.number} <> ''`),
    check("keeper_player_needs_number", sql`${t.player} IS NULL OR ${t.number} IS NOT NULL`),
    check("keeper_unconfirmed_reason_not_empty", sql`${t.unconfirmedReason} <> ''`),
  ],
);

/**
 * Which file to show for an appearance in one view of one slot, in place of
 * the combination's choice: a player's number and name on the day he had a
 * memorable game, or one bowl's drawing where an element has two. The file
 * must be one of the element the combination wore in that slot, in that
 * view; the loader checks that.
 */
export const appearanceFiles = pgTable(
  "appearance_files",
  {
    appearanceId: integer()
      .notNull()
      .references(() => appearances.id, { onDelete: "cascade" }),
    /** Whether it is the goalkeeper's kit it shows (`appearance_keepers`), not the team's. */
    keeper: boolean().notNull().default(false),
    slot: slot().notNull(),
    viewpoint: viewpoint().notNull(),
    fileId: integer()
      .notNull()
      .references(() => elementFiles.id),
  },
  (t) => [primaryKey({ columns: [t.appearanceId, t.keeper, t.slot, t.viewpoint] })],
);

/**
 * The drawing of each piece a game shows from each side: the one chosen in
 * `appearance_files`, else the one its number, helmet type and patches pick,
 * as its pictures do. Worked out by drawings.py, never entered: it is what
 * says which version of a helmet a game wore.
 */
export const appearanceDrawings = pgTable(
  "appearance_drawings",
  {
    appearanceId: integer()
      .notNull()
      .references(() => appearances.id, { onDelete: "cascade" }),
    /** Whether it is of the goalkeeper's kit (`appearance_keepers`), not the team's. */
    keeper: boolean().notNull().default(false),
    slot: slot().notNull(),
    viewpoint: viewpoint().notNull(),
    fileId: integer()
      .notNull()
      .references(() => elementFiles.id, { onDelete: "cascade" }),
  },
  (t) => [primaryKey({ columns: [t.appearanceId, t.keeper, t.slot, t.viewpoint] }), index().on(t.fileId)],
);

/**
 * A patch or variation worn in a game beyond its combination's elements: a
 * bowl patch, a season patch, a memorial sticker. This records what was worn;
 * `appearance_files` says which drawn file to show, and the loader picks a
 * file carrying these tokens where one exists.
 */
export const appearanceTokens = pgTable(
  "appearance_tokens",
  {
    appearanceId: integer()
      .notNull()
      .references(() => appearances.id, { onDelete: "cascade" }),
    /** Whether the goalkeeper's kit wore it (`appearance_keepers`), not the team's. */
    keeper: boolean().notNull().default(false),
    slot: slot().notNull(),
    tokenId: integer()
      .notNull()
      .references(() => tokens.id),
  },
  (t) => [primaryKey({ columns: [t.appearanceId, t.keeper, t.slot, t.tokenId] }), index().on(t.tokenId)],
);

/**
 * A team's seed in a tournament game, for either side. By game, not season: a team can be a 2 seed in its
 * conference tournament and a 7 seed in the NCAA's. One row per kind, so a team can have two at once: LSU in 2019's
 * Baton Rouge Regional was its 1 seed and the No. 13 national seed. No row means unseeded, or not found.
 */
export const appearanceSeeds = pgTable(
  "appearance_seeds",
  {
    appearanceId: integer()
      .notNull()
      .references(() => appearances.id, { onDelete: "cascade" }),
    kind: seedKind().notNull(),
    seed: smallint().notNull(),
    /**
     * What it was seeded within: `Baton Rouge Regional`, `East Region`, `Region 5-2A`, `West Division`. Always
     * given for a high school's region and a conference's division; for a regional seed, where known; null for the others. It is the
     * team's own, so it can differ from the game's `subEvent` and from its opponent's: two super regional teams
     * come from different regionals.
     */
    groupName: text(),
  },
  (t) => [
    primaryKey({ columns: [t.appearanceId, t.kind] }),
    check("seed_positive", sql`${t.seed} > 0`),
    check("seed_group_not_empty", sql`${t.groupName} <> ''`),
    check("seed_group_named", sql`${t.kind}::text NOT IN ('region', 'division') OR ${t.groupName} IS NOT NULL`),
    check("seed_ungrouped_has_no_group", sql`${t.kind}::text IN ('regional', 'region', 'division') OR ${t.groupName} IS NULL`),
  ],
);

/**
 * A label for games: `Homecoming`, `Season Opener`, `Easter`. Loaded from configs/tags.yaml, with the tags on each
 * game, by tags.py.
 */
export const tags = pgTable("tags", {
  id: integer().primaryKey().generatedAlwaysAsIdentity(),
  slug: text().notNull().unique(),
  label: text().notNull(),
  /** What a high school's game shows instead: `Region Opener` for `Conference Opener`. Null when it is the same. */
  highSchoolLabel: text(),
  /** What it is listed under: `Season`, `Holidays`. */
  groupName: text().notNull(),
  /** What it means, and for a rule-applied tag, the rule. */
  description: text().notNull(),
  /** Its place in a list of tags. */
  position: smallint().notNull(),
});

/**
 * A tag on a team's game, and how it got there. It is the team's, not the game's: one game can be Jones's road
 * opener and MGCCC's homecoming.
 */
export const appearanceTags = pgTable(
  "appearance_tags",
  {
    appearanceId: integer()
      .notNull()
      .references(() => appearances.id, { onDelete: "cascade" }),
    tagId: integer()
      .notNull()
      .references(() => tags.id, { onDelete: "cascade" }),
    source: tagSource().notNull(),
  },
  (t) => [primaryKey({ columns: [t.appearanceId, t.tagId] }), index().on(t.tagId)],
);

/** A write-up about uniforms, on hailstateunis.com or elsewhere. */
export const articles = pgTable("articles", {
  id: integer().primaryKey().generatedAlwaysAsIdentity(),
  url: text().notNull().unique(),
  title: text().notNull(),
});

/** Which games an article covers. */
export const gameArticles = pgTable(
  "game_articles",
  {
    gameId: integer()
      .notNull()
      .references(() => games.id, { onDelete: "cascade" }),
    articleId: integer()
      .notNull()
      .references(() => articles.id, { onDelete: "cascade" }),
  },
  (t) => [primaryKey({ columns: [t.gameId, t.articleId] })],
);

// ------------------------------------------------------------------ legacy

/**
 * Every row imported from the old MySQL database (hailstateunisdatabase.com),
 * and what it became. It is the review list for the import: a legacy helmet,
 * jersey, pants, hat or uniform row points at its element; an opponent at its
 * team; a combination at its combination; a game at its game. It also lets
 * the import re-run without duplicating anything. Kept after the import,
 * so every old record can be traced to what it became.
 */
export const legacyRows = pgTable(
  "legacy_rows",
  {
    /** The MySQL schema: `footballtabledata`. */
    schema: text().notNull(),
    /** The MySQL table: `helmet`. */
    table: text().notNull(),
    /** Its key there, as text (opponent rows are keyed by name). */
    legacyId: text().notNull(),
    /** Its name there: hName, jName, cName, opponentName. */
    name: text(),
    /** Its imgur image there, kept for review only. */
    imageUrl: text(),
    elementId: integer().references(() => elements.id),
    teamId: integer().references(() => teams.id),
    combinationId: integer().references(() => combinations.id),
    gameId: integer().references(() => games.id),
    /** Whoever confirmed the mapping; null until reviewed. */
    reviewedBy: text(),
    notes: text(),
  },
  (t) => [primaryKey({ columns: [t.schema, t.table, t.legacyId] })],
);

/**
 * The name to show for each appearance: the team's former name whose
 * seasons cover the game's season, else its display name, else its folder
 * name. The game's season is the
 * appearance's, or the other side's when the team isn't tracked (a January
 * bowl counts in the season before).
 */
export const appearanceNames = pgView("appearance_names", {
  appearanceId: integer().notNull(),
  teamId: integer().notNull(),
  name: text().notNull(),
}).as(
  sql`SELECT a.id AS appearance_id, a.team_id, COALESCE(n.name, t.display_name, t.name) AS name
      FROM appearances a
      JOIN teams t ON t.id = a.team_id
      JOIN games g ON g.id = a.game_id
      JOIN sports sp ON sp.slug = g.sport
      LEFT JOIN seasons s ON s.id = COALESCE(
        a.season_id,
        (SELECT o.season_id FROM appearances o WHERE o.game_id = a.game_id AND o.id <> a.id)
      )
      LEFT JOIN team_names n ON n.team_id = a.team_id
        AND s.year_start - sp.spring::int
          BETWEEN COALESCE(n.first_season, s.year_start - sp.spring::int)
          AND COALESCE(n.last_season, s.year_start - sp.spring::int)`,
);

/** Each game's venue by the name it had that day: the former name whose dates cover the game, else its current one. */
export const gameVenues = pgView("game_venues", {
  gameId: integer().notNull(),
  venueId: integer().notNull(),
  name: text().notNull(),
}).as(
  sql`SELECT g.id AS game_id, v.id AS venue_id, COALESCE(n.name, v.display_name, v.name) AS name
      FROM games g
      JOIN venues v ON v.id = g.venue_id
      LEFT JOIN venue_names n ON n.venue_id = v.id
        AND g.played_on BETWEEN COALESCE(n.first_date, g.played_on) AND COALESCE(n.last_date, g.played_on)`,
);

/**
 * A uniform number to show, and the player who wore it: a number picks the
 * drawn file each slot shows in each view (the element's file with that
 * number, else its unnumbered one). A rule's scope is its program; with a
 * span of seasons (`firstSeason`, `lastSeason`, either open), those
 * seasons; with an element, that jersey in those seasons; with a
 * combination, that combination in those seasons; with an appearance, that
 * game alone. A game's number is the rule of the narrowest scope that
 * covers it: game, then combination, then jersey, then season, then
 * program (`appearance_numbers`). Loaded from a uniform config's `numbers`.
 */
export const numberRules = pgTable(
  "number_rules",
  {
    id: integer().primaryKey().generatedAlwaysAsIdentity(),
    programId: integer()
      .notNull()
      .references(() => programs.id, { onDelete: "cascade" }),
    firstSeason: smallint(),
    lastSeason: smallint(),
    /** A jersey element: the rule is for that jersey in its seasons. */
    elementId: integer().references(() => elements.id, { onDelete: "cascade" }),
    combinationId: integer().references(() => combinations.id, { onDelete: "cascade" }),
    appearanceId: integer().references(() => appearances.id, { onDelete: "cascade" }),
    /** Opaque: `03` is not `3`. Never cast to a number. */
    number: text().notNull(),
    /** Who wore it, where known: `Ty Keyes`. */
    player: text(),
  },
  (t) => [
    index().on(t.programId),
    check("number_rule_number", sql`${t.number} <> ''`),
    check("number_rule_scope", sql`num_nonnulls(${t.elementId}, ${t.combinationId}, ${t.appearanceId}) <= 1`),
    check("number_rule_game_has_no_seasons", sql`${t.appearanceId} IS NULL OR num_nonnulls(${t.firstSeason}, ${t.lastSeason}) = 0`),
    check("number_rule_order", sql`${t.firstSeason} IS NULL OR ${t.lastSeason} IS NULL OR ${t.firstSeason} <= ${t.lastSeason}`),
  ],
);

/**
 * Each appearance's number and player: the narrowest number rule of its
 * combination's program that covers it (game, combination, jersey, season,
 * program). An appearance no rule covers has no row.
 */
export const appearanceNumbers = pgView("appearance_numbers", {
  appearanceId: integer().notNull(),
  ruleId: integer().notNull(),
  number: text().notNull(),
  player: text(),
}).as(
  sql`SELECT a.id AS appearance_id, r.id AS rule_id, r.number, r.player
      FROM appearances a
      JOIN combinations c ON c.id = a.combination_id
      LEFT JOIN seasons s ON s.id = a.season_id
      CROSS JOIN LATERAL (
        SELECT r.* FROM number_rules r
        WHERE r.program_id = c.program_id
          AND (r.appearance_id = a.id
            OR r.appearance_id IS NULL
              AND (r.combination_id = c.id
                OR r.combination_id IS NULL
                  AND (r.element_id IS NULL
                    OR r.element_id = (SELECT ce.element_id FROM combination_elements ce
                                       WHERE ce.combination_id = c.id AND ce.slot = 'jersey')))
              AND s.year_start BETWEEN COALESCE(r.first_season, s.year_start) AND COALESCE(r.last_season, s.year_start))
        ORDER BY r.appearance_id IS NOT NULL DESC, r.combination_id IS NOT NULL DESC, r.element_id IS NOT NULL DESC,
                 num_nonnulls(r.first_season, r.last_season) > 0 DESC, r.id
        LIMIT 1
      ) r`,
);

/**
 * A school's games on one day in different sports, each paired with each other one, both ways: what baseball and men's
 * basketball wore the same day. `bothHome` when each was at home. Games cancelled or never played are left out, and
 * so are two of one sport.
 */
export const sameDayAppearances = pgView("same_day_appearances", {
  appearanceId: integer().notNull(),
  otherAppearanceId: integer().notNull(),
  teamId: integer().notNull(),
  playedOn: date().notNull(),
  bothHome: boolean().notNull(),
}).as(
  sql`SELECT a.id AS appearance_id, b.id AS other_appearance_id, a.team_id, g.played_on,
             a.side = 'home' AND b.side = 'home'
             AND g.neutral_site IS FALSE AND h.neutral_site IS FALSE AS both_home
      FROM appearances a
      JOIN games g ON g.id = a.game_id
      JOIN games h ON h.played_on = g.played_on AND h.sport <> g.sport
      JOIN appearances b ON b.game_id = h.id AND b.team_id = a.team_id
      WHERE a.season_id IS NOT NULL AND b.season_id IS NOT NULL
        AND g.status <> 'cancelled' AND h.status <> 'cancelled' AND g.played AND h.played`,
);

// ---------------------------------------------------------------- pictures

/**
 * A finished picture on the image bucket: one view (a `view_kind` of
 * configs/view_templates.yaml) of what a program wore, drawn by compose.py.
 * A row is added once its files are uploaded, so every row can be shown.
 * `fingerprint` is compose.py's, of the drawings and the layout: games that
 * look alike share a picture, and a changed drawing makes a new one.
 */
export const pictures = pgTable(
  "pictures",
  {
    id: integer().primaryKey().generatedAlwaysAsIdentity(),
    programId: integer()
      .notNull()
      .references(() => programs.id),
    /**
     * `jersey-full`, `soccer-combo-ls`; or a viewpoint (`front`) for one drawing by itself, which has no layout.
     */
    view: text().notNull(),
    fingerprint: text().notNull(),
    /** The size it was drawn at, for its shape. The files saved are no longer than 1600, 800 and 400 pixels. */
    width: integer().notNull(),
    height: integer().notNull(),
    /** Its folder on the bucket, ending in `/`; the files are `1600.webp`, `800.webp` and `400.webp`. */
    imagePrefix: text().notNull().unique(),
    /** The day it was found to have no use left; it is deleted 90 days later. Null while something uses it. */
    unusedSince: date(),
  },
  (t) => [
    unique().on(t.programId, t.view, t.fingerprint),
    unique().on(t.id, t.view), // for appearance_pictures' foreign key
    check("picture_fingerprint", sql`${t.fingerprint} ~ '^[0-9a-f]{16}$'`),
    check("picture_size", sql`${t.width} > 0 AND ${t.height} > 0`),
    check("picture_prefix", sql`${t.imagePrefix} ~ '^[^/].*/$'`),
  ],
);

/**
 * What a team wore in a game, drawn with that game's number, patches and
 * chosen files: one picture a view. `combinationId` is the combination it
 * was drawn for, and `withCombinationId` the goalkeeper's or libero's in a
 * view that shows both. When a correction changes the game's combination
 * the row no longer matches, and isn't shown (`game_pictures`), until it is
 * drawn again.
 */
export const appearancePictures = pgTable(
  "appearance_pictures",
  {
    appearanceId: integer()
      .notNull()
      .references(() => appearances.id, { onDelete: "cascade" }),
    /** Whether it shows the goalkeeper's or libero's kit by itself (`appearance_keepers`). */
    keeper: boolean().notNull().default(false),
    /** The picture's view, so an appearance has one a view. */
    view: text().notNull(),
    combinationId: integer()
      .notNull()
      .references(() => combinations.id, { onDelete: "cascade" }),
    withCombinationId: integer().references(() => combinations.id, { onDelete: "cascade" }),
    pictureId: integer().notNull(),
  },
  (t) => [
    primaryKey({ columns: [t.appearanceId, t.keeper, t.view] }),
    foreignKey({ columns: [t.pictureId, t.view], foreignColumns: [pictures.id, pictures.view], name: "appearance_pictures_picture_fk" }),
    index().on(t.pictureId),
    index().on(t.combinationId),
    index().on(t.withCombinationId),
    check("keeper_alone", sql`NOT ${t.keeper} OR ${t.withCombinationId} IS NULL`),
  ],
);

/**
 * An element by itself, for its history page. With no `fileId`, the one
 * picture that stands for it (compose.py's `piece()`); with one, that
 * drawing alone, for a patch or variation: only the side that differs. The
 * file must be one of the element's; the command that draws them checks.
 */
export const elementPictures = pgTable(
  "element_pictures",
  {
    id: integer().primaryKey().generatedAlwaysAsIdentity(),
    elementId: integer()
      .notNull()
      .references(() => elements.id, { onDelete: "cascade" }),
    fileId: integer().references(() => elementFiles.id, { onDelete: "cascade" }),
    pictureId: integer()
      .notNull()
      .references(() => pictures.id),
  },
  (t) => [
    unique().on(t.elementId, t.fileId).nullsNotDistinct(),
    index().on(t.fileId),
    index().on(t.pictureId),
  ],
);

/**
 * A combination's usual picture in each view: the look worn in the most
 * games, the earliest worn on a tie. A goalkeeper's kit is a combination of
 * its own here. A view showing two kits has a row for each pair
 * (`withCombinationId`); a combination's own page wants those without.
 */
export const combinationPictures = pgView("combination_pictures", {
  combinationId: integer().notNull(),
  withCombinationId: integer(),
  view: text().notNull(),
  pictureId: integer().notNull(),
  /** How many games show this picture. */
  games: integer().notNull(),
}).as(
  sql`SELECT DISTINCT ON (ap.combination_id, ap.with_combination_id, ap.view)
             ap.combination_id, ap.with_combination_id, ap.view, ap.picture_id, count(*)::int AS games
      FROM appearance_pictures ap
      JOIN appearances a ON a.id = ap.appearance_id
      JOIN games g ON g.id = a.game_id
      LEFT JOIN appearance_keepers k ON k.appearance_id = a.id
      WHERE ap.combination_id = CASE WHEN ap.keeper THEN k.combination_id ELSE a.combination_id END
        AND (ap.with_combination_id IS NULL OR ap.with_combination_id = k.combination_id)
      GROUP BY ap.combination_id, ap.with_combination_id, ap.view, ap.picture_id
      ORDER BY ap.combination_id, ap.with_combination_id, ap.view, count(*) DESC, min(g.played_on), ap.picture_id`,
);

/**
 * The picture to show for each appearance in each view: its own, or its
 * combination's usual one until its own is drawn (`own` false: the number
 * or patch may not be that day's). A combination never drawn has no row.
 */
export const gamePictures = pgView("game_pictures", {
  appearanceId: integer().notNull(),
  keeper: boolean().notNull(),
  view: text().notNull(),
  pictureId: integer().notNull(),
  own: boolean().notNull(),
}).as(
  sql`SELECT w.appearance_id, w.keeper, c.view, COALESCE(ap.picture_id, c.picture_id) AS picture_id,
             ap.picture_id IS NOT NULL AS own
      FROM (
        SELECT a.id AS appearance_id, false AS keeper, a.combination_id, k.combination_id AS with_id
        FROM appearances a LEFT JOIN appearance_keepers k ON k.appearance_id = a.id
        UNION ALL
        SELECT appearance_id, true, combination_id, NULL FROM appearance_keepers
      ) w
      JOIN combination_pictures c ON c.combination_id = w.combination_id
        AND (c.with_combination_id IS NULL OR c.with_combination_id = w.with_id)
      LEFT JOIN appearance_pictures ap ON ap.appearance_id = w.appearance_id AND ap.keeper = w.keeper
        AND ap.view = c.view AND ap.combination_id = c.combination_id
        AND ap.with_combination_id IS NOT DISTINCT FROM c.with_combination_id`,
);

/**
 * What each uniform worn can be filtered by: the attributes of its pieces,
 * with a patch or variation worn that day (`appearance_tokens`) replacing
 * those it changes, or beside them (`adds`). A patch worn that day is as the
 * jersey's labels describe it; one they don't is a `patch` of its own, with its name alone.
 * A label true of some drawings only is there if the game shows one of them
 * (`appearance_drawings`), and one true in some seasons only if it was one of them.
 * Values of one stripe or logo share `item`; a patch no label describes is 0. It is a patch, so a piece that has none of
 * its own doesn't say `none` that day.
 */
export const appearanceAttributes = pgView("appearance_attributes", {
  appearanceId: integer().notNull(),
  keeper: boolean().notNull(),
  elementId: integer().notNull(),
  slot: slot().notNull(),
  attribute: text().notNull(),
  value: text().notNull(),
  item: smallint().notNull(),
  position: smallint().notNull(),
}).as(
  sql`SELECT w.appearance_id, w.keeper, ea.element_id, ea.slot, ea.attribute, ea.value, ea.item, ea.position
      FROM (
        SELECT a.id AS appearance_id, false AS keeper, a.combination_id, s.year_start AS season
        FROM appearances a LEFT JOIN seasons s ON s.id = a.season_id
        UNION ALL
        SELECT k.appearance_id, true, k.combination_id, s.year_start
        FROM appearance_keepers k JOIN appearances a ON a.id = k.appearance_id LEFT JOIN seasons s ON s.id = a.season_id
      ) w
      JOIN combination_elements ce ON ce.combination_id = w.combination_id
      JOIN element_attributes ea ON ea.element_id = ce.element_id
      WHERE (NOT ea.by_drawing OR EXISTS (
        SELECT 1 FROM element_attribute_files ef JOIN appearance_drawings d ON d.file_id = ef.file_id
        WHERE ef.label_id = ea.id AND d.appearance_id = w.appearance_id AND d.keeper = w.keeper
      )) AND (ea.first_season IS NULL OR w.season >= ea.first_season)
      AND (ea.last_season IS NULL OR w.season <= ea.last_season)
      AND CASE WHEN ea.token_id IS NOT NULL THEN EXISTS (
        SELECT 1 FROM appearance_tokens t
        WHERE t.appearance_id = w.appearance_id AND t.keeper = w.keeper AND t.slot = ea.slot AND t.token_id = ea.token_id
      ) ELSE NOT EXISTS (
        SELECT 1 FROM appearance_tokens t
        JOIN element_attributes o ON o.element_id = ea.element_id AND o.token_id = t.token_id AND NOT o.adds
        JOIN attributes ao ON ao.slot = o.slot AND ao.key = o.attribute
        JOIN attributes a ON a.slot = ea.slot AND a.key = ea.attribute AND a.group_key = ao.group_key
        WHERE t.appearance_id = w.appearance_id AND t.keeper = w.keeper AND t.slot = ea.slot
          AND (o.first_season IS NULL OR w.season >= o.first_season)
          AND (o.last_season IS NULL OR w.season <= o.last_season)
      ) END
      AND NOT EXISTS (
        SELECT 1 FROM element_attributes n
        JOIN attributes na ON na.slot = ea.slot AND na.key = ea.attribute AND na.group_key = 'patch'
        JOIN appearance_tokens t ON t.appearance_id = w.appearance_id AND t.keeper = w.keeper AND t.slot = ea.slot
        JOIN tokens k ON k.id = t.token_id AND k.scope = 'patch'
        JOIN attribute_values v ON v.slot = t.slot AND v.attribute = 'patch_name' AND v.value = k.token
        WHERE n.element_id = ea.element_id AND n.token_id IS NOT DISTINCT FROM ea.token_id AND n.item = ea.item
          AND n.attribute = 'patch' AND n.value = 'no'
      )
      UNION ALL
      SELECT DISTINCT t.appearance_id, t.keeper, ce.element_id, t.slot, v.attribute, v.value, 0::smallint, 1::smallint
      FROM appearance_tokens t
      JOIN tokens k ON k.id = t.token_id AND k.scope = 'patch'
      JOIN attribute_values v ON v.slot = t.slot AND (v.attribute, v.value) IN (('patch', 'yes'), ('patch_name', k.token))
      JOIN appearances a ON a.id = t.appearance_id
      LEFT JOIN seasons s ON s.id = a.season_id
      LEFT JOIN appearance_keepers g ON g.appearance_id = t.appearance_id
      JOIN combination_elements ce ON ce.slot = t.slot
        AND ce.combination_id = CASE WHEN t.keeper THEN g.combination_id ELSE a.combination_id END
      WHERE NOT EXISTS (
        SELECT 1 FROM element_attributes d
        WHERE d.element_id = ce.element_id AND d.token_id = t.token_id AND d.attribute = 'patch' AND d.value = 'yes'
          AND (d.first_season IS NULL OR s.year_start >= d.first_season) AND (d.last_season IS NULL OR s.year_start <= d.last_season)
      )`,
);
