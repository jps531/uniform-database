/**
 * The uniform database: Postgres, through Drizzle.
 *
 * DRAFT for review. docs/schema.md explains each table and the decisions
 * behind it; read it before changing one.
 *
 * Three groups of tables:
 *
 *   1. Who and what: sports, teams, programs, seasons and coaches.
 *   2. Artwork: elements (the folders) and their files (the variants),
 *      loaded from assets/inventory.tsv, plus the token vocabulary and logos.
 *      The configs and the inventory stay the source of truth; these tables
 *      are loaded from them, never edited by hand.
 *   3. Games: games, appearances (a team in a game), combinations (what it
 *      wore), articles, and legacy_rows, which records where every imported
 *      row came from in the old MySQL database.
 *
 * Column names are camelCase here and snake_case in Postgres
 * (`casing: "snake_case"` in drizzle.config.ts).
 */
import { sql } from "drizzle-orm";
import {
  boolean,
  check,
  date,
  index,
  integer,
  pgEnum,
  pgTable,
  primaryKey,
  smallint,
  text,
  unique,
} from "drizzle-orm/pg-core";

// ------------------------------------------------------------------ enums

/** A team's level of play. */
export const level = pgEnum("level", ["college", "juco", "high_school"]);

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

/** Where a team played a game. */
export const side = pgEnum("side", ["home", "away"]);

/** Whether a game happened. Legacy CNLD is cancelled; SUSP is suspended. */
export const gameStatus = pgEnum("game_status", ["scheduled", "final", "suspended", "cancelled"]);

// ------------------------------------------------------- who and what

/** A sport, by the slug every config uses (`mens_basketball`). */
export const sports = pgTable("sports", {
  slug: text().primaryKey(),
  /** The artwork directory name: `Men's Basketball`. */
  directory: text().notNull().unique(),
  label: text().notNull(),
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
  },
  (t) => [unique().on(t.teamId, t.sport)],
);

/**
 * One season of a program. `yearStart` is the calendar year it began
 * (2019 for basketball's 2019-20); `label` is how it is shown.
 *
 * A season with its full schedule in `games` (`scheduleComplete`) has its
 * record derived from them, never stored. A season with only some games
 * (MSU baseball before 2011 keeps only games with uniform data) stores its
 * record here instead, entered by hand; the check enforces one or the other.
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
    /** The conference that season (SEC, C-USA, a high school region). */
    conference: text(),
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

/** A season's head coach, or coaches in order when one took over mid-season. */
export const seasonCoaches = pgTable(
  "season_coaches",
  {
    seasonId: integer()
      .notNull()
      .references(() => seasons.id, { onDelete: "cascade" }),
    ordinal: smallint().notNull().default(1),
    name: text().notNull(),
  },
  (t) => [primaryKey({ columns: [t.seasonId, t.ordinal] })],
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
  (t) => [unique().on(t.programId, t.slot, t.name)],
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

/** The element in each slot of a combination; `fileId` when one file is meant (a number, a shell). */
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
    fileId: integer().references(() => elementFiles.id),
  },
  (t) => [primaryKey({ columns: [t.combinationId, t.slot] }), index().on(t.elementId)],
);

/**
 * A game, once, however many tracked teams played in it: Raleigh against
 * Taylorsville is one row with two appearances. Scores belong to the sides
 * through `appearances`.
 */
export const games = pgTable(
  "games",
  {
    id: integer().primaryKey().generatedAlwaysAsIdentity(),
    sport: text()
      .notNull()
      .references(() => sports.slug),
    playedOn: date().notNull(),
    /** Baseball doubleheaders: 1 or 2; null otherwise. */
    gameOfDay: smallint(),
    status: gameStatus().notNull().default("final"),
    /** Played at neither team's home. */
    neutralSite: boolean().notNull().default(false),
    /** Where it was played, when that is worth saying: `Wayne County` for a neutral-site game. */
    site: text(),
    /** Won or lost by forfeit, not played. Scored as MHSAA scores a forfeit: 12-0. */
    forfeit: boolean().notNull().default(false),
    /** The event, if any: `Orange Bowl`, `NCAA Starkville Regional`, `MHSAA Playoffs`. */
    event: text(),
    /** The round within it: `Championship Game`, `Second Round`, `SEC Game 2`. */
    round: text(),
    /** The playoff engine's game_id, for a game it also has. */
    engineGameId: text().unique(),
  },
  (t) => [
    index().on(t.playedOn),
    check("game_of_day", sql`${t.gameOfDay} IN (1, 2)`),
    check("forfeit_is_final", sql`NOT ${t.forfeit} OR ${t.status} = 'final'`),
  ],
);

/**
 * A team in a game: its side, score and what it wore. Every game has two;
 * an opponent's appearance may have no combination, or only a helmet.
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
    combinationId: integer().references(() => combinations.id),
  },
  (t) => [unique().on(t.gameId, t.teamId), unique().on(t.gameId, t.side), index().on(t.combinationId)],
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
 * the import re-run without duplicating anything.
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
