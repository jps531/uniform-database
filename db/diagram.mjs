/**
 * Draws the database: writes docs/schema_diagram.md (Mermaid, which GitHub renders) from the newest migration
 * snapshot in db/migrations/meta.
 *
 * `npm run generate` runs it after every migration, and `npm run diagram` runs it alone. The page is never edited by
 * hand: CI writes it again and fails if it differs from the one committed.
 *
 * A new table goes in GROUPS below; the script stops until it does.
 */
import { readFileSync, writeFileSync } from "node:fs";

/** Which diagram each table's columns are drawn in: the groups at the top of schema.ts, the conferences on their own. */
const GROUPS = [
  {
    title: "Who and what",
    about: "Sports, teams, their programs (a team in a sport), seasons and coaches.",
    tables: ["sports", "teams", "team_aliases", "team_names", "programs", "seasons", "coaches", "season_coaches"],
  },
  {
    title: "Conferences and levels",
    about: "Each program's conference and level by school year, and what each was called.",
    tables: [
      "conferences",
      "conference_names",
      "conference_levels",
      "conference_memberships",
      "program_levels",
      "level_names",
    ],
  },
  {
    title: "Artwork",
    about: "Elements (the folders), their files (the variants), the token vocabulary, logos, and what pieces are filtered by.",
    tables: [
      "tokens",
      "elements",
      "element_files",
      "element_file_tokens",
      "logos",
      "attributes",
      "attribute_values",
      "element_attributes",
      "element_attribute_files",
    ],
  },
  {
    title: "Games",
    about: "Games and where they were played, articles, and where each imported row came from.",
    tables: ["games", "venues", "venue_names", "articles", "game_articles", "legacy_rows"],
  },
  {
    title: "What was worn",
    about: "A team in a game (an appearance), what it wore, the number on it, and the game's tags.",
    tables: [
      "appearances",
      "combinations",
      "combination_elements",
      "appearance_keepers",
      "appearance_files",
      "appearance_drawings",
      "appearance_tokens",
      "appearance_seeds",
      "tags",
      "appearance_tags",
      "number_rules",
    ],
  },
  {
    title: "Pictures",
    about: "The finished drawings, and which games, combinations and elements show each.",
    tables: ["pictures", "appearance_pictures", "element_pictures"],
  },
];

const META = new URL("./migrations/meta/", import.meta.url);
const PAGE = new URL("../docs/schema_diagram.md", import.meta.url);

/** A snapshot or journal in migrations/meta. */
const read = (name) => JSON.parse(readFileSync(new URL(name, META), "utf8"));

const newest = read("_journal.json").entries.at(-1);
const snapshot = read(`${String(newest.idx).padStart(4, "0")}_snapshot.json`);
const tables = new Map(Object.values(snapshot.tables).map((table) => [table.name, table]));

/** Stop on a table no group draws, or one drawn twice or no longer there. */
function checkGroups() {
  const drawn = GROUPS.flatMap((group) => group.tables);
  const problems = [
    ...[...tables.keys()].filter((name) => !drawn.includes(name)).map((name) => `${name}: in no group`),
    ...drawn.filter((name) => !tables.has(name)).map((name) => `${name}: not in the schema`),
    ...drawn.filter((name, i) => drawn.indexOf(name) !== i).map((name) => `${name}: in two groups`),
  ];
  if (problems.length) {
    console.error(`Fix GROUPS in db/diagram.mjs:\n  ${problems.join("\n  ")}`);
    process.exit(1);
  }
}

/** The columns of a table's primary key. */
function primaryKey(table) {
  const composite = Object.values(table.compositePrimaryKeys).flatMap((key) => key.columns);
  return composite.length ? composite : Object.values(table.columns).flatMap((c) => (c.primaryKey ? [c.name] : []));
}

/** A name as Postgres has it: the snapshot keeps a view's columns as schema.ts writes them. */
const snakeCase = (name) => name.replace(/[A-Z]/g, (letter) => `_${letter.toLowerCase()}`);

/** Whether at most one row of a table can hold the same values in these columns. */
function isUnique(table, columns) {
  const keys = [primaryKey(table), ...Object.values(table.uniqueConstraints).map((key) => key.columns)];
  return keys.some((key) => key.length > 0 && key.every((column) => columns.includes(column)));
}

/** A table as a Mermaid entity: its type, name and keys, and "null" where a column may be empty. */
function entity(table) {
  const primary = primaryKey(table);
  const foreign = Object.values(table.foreignKeys).flatMap((key) => key.columnsFrom);
  const lines = Object.values(table.columns).map(({ name, type, notNull }) => {
    const keys = [
      primary.includes(name) && "PK",
      foreign.includes(name) && "FK",
      !primary.includes(name) && isUnique(table, [name]) && "UK",
    ].filter(Boolean);
    const optional = notNull || primary.includes(name) ? "" : ' "null"';
    return `        ${type.replaceAll(" ", "_")} ${name}${keys.length ? ` ${keys.join(", ")}` : ""}${optional}`;
  });
  return [`    ${table.name} {`, ...lines, "    }"].join("\n");
}

/** A table's foreign keys as Mermaid relationships, each labelled with its columns. */
function relationships(table) {
  return Object.values(table.foreignKeys)
    .map((key) => {
      const required = key.columnsFrom.every((column) => table.columns[column].notNull);
      const one = isUnique(table, key.columnsFrom);
      const line = `${required ? "||" : "|o"}--${one ? "o|" : "o{"}`;
      return `    ${key.tableTo} ${line} ${table.name} : "${key.columnsFrom.join(", ")}"`;
    })
    .sort();
}

/** A Mermaid entity-relationship diagram, fenced for Markdown. */
const diagram = (parts) => ["```mermaid", "erDiagram", ...parts, "```"].join("\n");

checkGroups();
const page = [
  "# Schema diagram",
  `<!-- Written by db/diagram.mjs. Don't edit it by hand: run \`npm run diagram\` in db/. -->`,
  `Every table in the database, as of migration \`${newest.tag}\`. [schema.md](schema.md) says what each is for.`,
  "**Keeping it current:** this page is written from the schema, never by hand. `npm run generate` (in `db/`), " +
    "which every schema change needs, rewrites it; commit it with the migration. CI fails if it's out of date. " +
    "A new table also needs a group in `db/diagram.mjs`, which stops until it has one.",
  "**Reading it:** `PK` is a primary key, `FK` a foreign key, `UK` a unique column, and \"null\" a column that can be " +
    "empty. A line runs from a table to one whose rows point to it, and names the column that does. `||` is exactly " +
    "one, `|o` is none or one, and `o{` is any number.",
  "## Every table",
  "How the tables connect, without their columns.",
  diagram([...[...tables.keys()].sort().map((name) => `    ${name}`), ...[...tables.values()].flatMap(relationships).sort()]),
];
for (const group of GROUPS) {
  const own = group.tables.map((name) => tables.get(name));
  page.push(
    `## ${group.title}`,
    `${group.about} A box without columns is a table from another section.`,
    diagram([...own.map(entity), ...own.flatMap(relationships)]),
  );
}
page.push(
  "## Views",
  "Worked out from the tables whenever they're read; nothing is stored in them.",
  ["| View | Columns |", "|---|---|"]
    .concat(
      Object.values(snapshot.views)
        .sort((a, b) => a.name.localeCompare(b.name))
        .map((view) => `| \`${view.name}\` | ${Object.values(view.columns).map((c) => `\`${snakeCase(c.name)}\``).join(", ")} |`),
    )
    .join("\n"),
  "## Lists of values",
  "The Postgres enums: a column of one of these types holds one of its values.",
  ["| Type | Values |", "|---|---|"]
    .concat(
      Object.values(snapshot.enums)
        .sort((a, b) => a.name.localeCompare(b.name))
        .map((list) => `| \`${list.name}\` | ${list.values.map((value) => `\`${value}\``).join(", ")} |`),
    )
    .join("\n"),
);
writeFileSync(PAGE, `${page.join("\n\n")}\n`);
console.log(`docs/schema_diagram.md: ${tables.size} tables, as of ${newest.tag}`);
