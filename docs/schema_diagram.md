# Schema diagram

<!-- Written by db/diagram.mjs. Don't edit it by hand: run `npm run diagram` in db/. -->

Every table in the database, as of migration `0005_patches_described`. [schema.md](schema.md) says what each is for.

**Keeping it current:** this page is written from the schema, never by hand. `npm run generate` (in `db/`), which every schema change needs, rewrites it; commit it with the migration. CI fails if it's out of date. A new table also needs a group in `db/diagram.mjs`, which stops until it has one.

**Reading it:** `PK` is a primary key, `FK` a foreign key, `UK` a unique column, and "null" a column that can be empty. A line runs from a table to one whose rows point to it, and names the column that does. `||` is exactly one, `|o` is none or one, and `o{` is any number.

## Every table

How the tables connect, without their columns.

```mermaid
erDiagram
    appearance_drawings
    appearance_files
    appearance_keepers
    appearance_pictures
    appearance_seeds
    appearance_tags
    appearance_tokens
    appearances
    articles
    attribute_values
    attributes
    coaches
    combination_elements
    combinations
    conference_levels
    conference_memberships
    conference_names
    conferences
    element_attribute_files
    element_attributes
    element_file_tokens
    element_files
    element_pictures
    elements
    game_articles
    games
    legacy_rows
    level_names
    logos
    number_rules
    pictures
    program_levels
    programs
    season_coaches
    seasons
    sports
    tags
    team_aliases
    team_names
    teams
    tokens
    venue_names
    venues
    appearances |o--o{ number_rules : "appearance_id"
    appearances ||--o{ appearance_drawings : "appearance_id"
    appearances ||--o{ appearance_files : "appearance_id"
    appearances ||--o{ appearance_pictures : "appearance_id"
    appearances ||--o{ appearance_seeds : "appearance_id"
    appearances ||--o{ appearance_tags : "appearance_id"
    appearances ||--o{ appearance_tokens : "appearance_id"
    appearances ||--o| appearance_keepers : "appearance_id"
    articles ||--o{ game_articles : "article_id"
    attribute_values ||--o{ element_attributes : "slot, attribute, value"
    attributes ||--o{ attribute_values : "slot, attribute"
    coaches ||--o{ season_coaches : "coach_id"
    combinations |o--o{ appearance_pictures : "with_combination_id"
    combinations |o--o{ appearances : "combination_id"
    combinations |o--o{ legacy_rows : "combination_id"
    combinations |o--o{ number_rules : "combination_id"
    combinations ||--o{ appearance_keepers : "combination_id"
    combinations ||--o{ appearance_pictures : "combination_id"
    combinations ||--o{ combination_elements : "combination_id"
    conferences |o--o{ conference_memberships : "conference_id"
    conferences ||--o{ conference_levels : "conference_id"
    conferences ||--o{ conference_names : "conference_id"
    element_attributes ||--o{ element_attribute_files : "label_id"
    element_files |o--o{ element_pictures : "file_id"
    element_files ||--o{ appearance_drawings : "file_id"
    element_files ||--o{ appearance_files : "file_id"
    element_files ||--o{ element_attribute_files : "file_id"
    element_files ||--o{ element_file_tokens : "file_id"
    elements |o--o{ legacy_rows : "element_id"
    elements |o--o{ number_rules : "element_id"
    elements ||--o{ combination_elements : "element_id"
    elements ||--o{ element_attributes : "element_id, slot"
    elements ||--o{ element_files : "element_id"
    elements ||--o{ element_pictures : "element_id"
    games |o--o{ legacy_rows : "game_id"
    games ||--o{ appearances : "game_id"
    games ||--o{ game_articles : "game_id"
    pictures ||--o{ appearance_pictures : "picture_id, view"
    pictures ||--o{ element_pictures : "picture_id"
    programs ||--o{ combinations : "program_id"
    programs ||--o{ conference_memberships : "program_id"
    programs ||--o{ elements : "program_id"
    programs ||--o{ number_rules : "program_id"
    programs ||--o{ pictures : "program_id"
    programs ||--o{ program_levels : "program_id"
    programs ||--o{ seasons : "program_id"
    season_coaches |o--o{ appearances : "season_id, coach_ordinal"
    seasons |o--o{ appearances : "season_id"
    seasons ||--o{ season_coaches : "season_id"
    sports |o--o{ logos : "sport"
    sports ||--o{ conference_levels : "sport"
    sports ||--o{ games : "sport"
    sports ||--o{ programs : "sport"
    sports ||--o{ tokens : "sport"
    tags ||--o{ appearance_tags : "tag_id"
    teams |o--o{ legacy_rows : "team_id"
    teams |o--o{ venues : "home_team_id"
    teams ||--o{ appearances : "team_id"
    teams ||--o{ logos : "team_id"
    teams ||--o{ programs : "team_id"
    teams ||--o{ team_aliases : "team_id"
    teams ||--o{ team_names : "team_id"
    tokens |o--o{ element_attributes : "token_id"
    tokens ||--o{ appearance_tokens : "token_id"
    tokens ||--o{ element_file_tokens : "token_id"
    venues |o--o{ games : "venue_id"
    venues ||--o{ venue_names : "venue_id"
```

## Who and what

Sports, teams, their programs (a team in a sport), seasons and coaches. A box without columns is a table from another section.

```mermaid
erDiagram
    sports {
        text slug PK
        text directory UK
        text label
        boolean spring
    }
    teams {
        integer id PK
        text name UK
        text slug UK
        level level "null"
        boolean mshs
        boolean in_engine
        text display_name "null"
        text primary_color "null"
        text secondary_color "null"
    }
    team_aliases {
        integer team_id PK, FK
        text alias PK
    }
    team_names {
        integer id PK
        integer team_id FK
        text name
        smallint first_season "null"
        smallint last_season "null"
    }
    programs {
        integer id PK
        integer team_id FK
        text sport FK
        boolean discontinued
        smallint last_season "null"
    }
    seasons {
        integer id PK
        integer program_id FK
        smallint year_start
        text label
        boolean schedule_complete
        smallint wins "null"
        smallint losses "null"
        smallint ties "null"
        smallint conference_wins "null"
        smallint conference_losses "null"
        smallint conference_ties "null"
    }
    coaches {
        integer id PK
        text name
        text slug UK
    }
    season_coaches {
        integer season_id PK, FK
        smallint ordinal PK
        integer coach_id FK
        text note "null"
    }
    teams ||--o{ team_aliases : "team_id"
    teams ||--o{ team_names : "team_id"
    sports ||--o{ programs : "sport"
    teams ||--o{ programs : "team_id"
    programs ||--o{ seasons : "program_id"
    coaches ||--o{ season_coaches : "coach_id"
    seasons ||--o{ season_coaches : "season_id"
```

## Conferences and levels

Each program's conference and level by school year, and what each was called. A box without columns is a table from another section.

```mermaid
erDiagram
    conferences {
        integer id PK
        text name UK
        text display_name "null"
        text short_name "null"
    }
    conference_names {
        integer id PK
        integer conference_id FK
        text name
        text short_name "null"
        smallint first_year "null"
        smallint last_year "null"
    }
    conference_levels {
        integer conference_id PK, FK
        text sport PK, FK
        smallint year_start PK
        smallint year_end "null"
        competition_level level "null"
    }
    conference_memberships {
        integer program_id PK, FK
        integer conference_id FK "null"
        boolean known
        text unconfirmed_reason "null"
        smallint year_start PK
        smallint year_end "null"
        text division "null"
    }
    program_levels {
        integer program_id PK, FK
        smallint year_start PK
        smallint year_end "null"
        competition_level level "null"
    }
    level_names {
        integer id PK
        competition_level level
        text name
        text short_name "null"
        smallint first_year "null"
        smallint last_year "null"
    }
    conferences ||--o{ conference_names : "conference_id"
    conferences ||--o{ conference_levels : "conference_id"
    sports ||--o{ conference_levels : "sport"
    conferences |o--o{ conference_memberships : "conference_id"
    programs ||--o{ conference_memberships : "program_id"
    programs ||--o{ program_levels : "program_id"
```

## Artwork

Elements (the folders), their files (the variants), the token vocabulary, logos, and what pieces are filtered by. A box without columns is a table from another section.

```mermaid
erDiagram
    tokens {
        integer id PK
        text sport FK
        text token
        text label
        token_kind kind
        token_scope scope "null"
        token_operation operation "null"
        text theme "null"
        boolean is_default
    }
    elements {
        integer id PK
        integer program_id FK
        slot slot
        text name
        smallint first_year "null"
        text colorway
        text finish "null"
        text design "null"
        text sequence "null"
    }
    element_files {
        integer id PK
        integer element_id FK
        tree tree
        viewpoint viewpoint
        text path UK
        text sha256
        text form "null"
        text sequence "null"
        text number "null"
        text surname "null"
        text era "null"
        integer width
        integer height
        text image_prefix "null"
    }
    element_file_tokens {
        integer file_id PK, FK
        integer token_id PK, FK
        smallint ordinal
    }
    logos {
        integer id PK
        integer team_id FK
        text name
        logo_treatment treatment
        text sport FK "null"
        text role
        smallint year_start "null"
        smallint year_end "null"
        text path UK
        text sha256
        text image_prefix "null"
    }
    attributes {
        slot slot PK
        text key PK
        text label
        text group_key
        text value_order "null"
        smallint position
    }
    attribute_values {
        slot slot PK, FK
        text attribute PK, FK
        text value PK
        text label
        smallint position
    }
    element_attributes {
        integer id PK
        integer element_id FK
        slot slot FK
        text attribute FK
        text value FK
        integer token_id FK "null"
        smallint item
        smallint position
        boolean by_drawing
        boolean adds
        smallint first_season "null"
        smallint last_season "null"
    }
    element_attribute_files {
        integer label_id PK, FK
        integer file_id PK, FK
    }
    sports ||--o{ tokens : "sport"
    programs ||--o{ elements : "program_id"
    elements ||--o{ element_files : "element_id"
    element_files ||--o{ element_file_tokens : "file_id"
    tokens ||--o{ element_file_tokens : "token_id"
    sports |o--o{ logos : "sport"
    teams ||--o{ logos : "team_id"
    attributes ||--o{ attribute_values : "slot, attribute"
    attribute_values ||--o{ element_attributes : "slot, attribute, value"
    elements ||--o{ element_attributes : "element_id, slot"
    tokens |o--o{ element_attributes : "token_id"
    element_attributes ||--o{ element_attribute_files : "label_id"
    element_files ||--o{ element_attribute_files : "file_id"
```

## Games

Games and where they were played, articles, and where each imported row came from. A box without columns is a table from another section.

```mermaid
erDiagram
    games {
        integer id PK
        text sport FK
        date played_on
        smallint game_of_day "null"
        game_status status
        boolean neutral_site "null"
        integer venue_id FK "null"
        boolean forfeit
        boolean played
        text ruling "null"
        boolean conference_game "null"
        smallint overtimes "null"
        smallint innings "null"
        smallint scheduled_innings "null"
        text event "null"
        text sub_event "null"
        text round "null"
        text source
        text engine_game_id UK "null"
        text note "null"
    }
    venues {
        integer id PK
        text name
        text display_name "null"
        text city "null"
        text state "null"
        double_precision latitude "null"
        double_precision longitude "null"
        integer home_team_id FK "null"
        integer engine_location_id UK "null"
    }
    venue_names {
        integer id PK
        integer venue_id FK
        text name
        date first_date "null"
        date last_date "null"
    }
    articles {
        integer id PK
        text url UK
        text title
    }
    game_articles {
        integer game_id PK, FK
        integer article_id PK, FK
    }
    legacy_rows {
        text schema PK
        text table PK
        text legacy_id PK
        text name "null"
        text image_url "null"
        integer element_id FK "null"
        integer team_id FK "null"
        integer combination_id FK "null"
        integer game_id FK "null"
        text reviewed_by "null"
        text notes "null"
    }
    sports ||--o{ games : "sport"
    venues |o--o{ games : "venue_id"
    teams |o--o{ venues : "home_team_id"
    venues ||--o{ venue_names : "venue_id"
    articles ||--o{ game_articles : "article_id"
    games ||--o{ game_articles : "game_id"
    combinations |o--o{ legacy_rows : "combination_id"
    elements |o--o{ legacy_rows : "element_id"
    games |o--o{ legacy_rows : "game_id"
    teams |o--o{ legacy_rows : "team_id"
```

## What was worn

A team in a game (an appearance), what it wore, the number on it, and the game's tags. A box without columns is a table from another section.

```mermaid
erDiagram
    appearances {
        integer id PK
        integer game_id FK
        integer team_id FK
        side side
        smallint score "null"
        smallint shootout_score "null"
        integer combination_id FK "null"
        text unconfirmed_reason "null"
        integer season_id FK "null"
        smallint coach_ordinal FK "null"
        official_result official_result "null"
    }
    combinations {
        integer id PK
        integer program_id FK
        text name "null"
    }
    combination_elements {
        integer combination_id PK, FK
        slot slot PK
        integer element_id FK
    }
    appearance_keepers {
        integer appearance_id PK, FK
        integer combination_id FK
        text number "null"
        text player "null"
        text unconfirmed_reason "null"
    }
    appearance_files {
        integer appearance_id PK, FK
        boolean keeper PK
        slot slot PK
        viewpoint viewpoint PK
        integer file_id FK
    }
    appearance_drawings {
        integer appearance_id PK, FK
        boolean keeper PK
        slot slot PK
        viewpoint viewpoint PK
        integer file_id FK
    }
    appearance_tokens {
        integer appearance_id PK, FK
        boolean keeper PK
        slot slot PK
        integer token_id PK, FK
    }
    appearance_seeds {
        integer appearance_id PK, FK
        seed_kind kind PK
        smallint seed
        text group_name "null"
    }
    tags {
        integer id PK
        text slug UK
        text label
        text high_school_label "null"
        text group_name
        text description
        smallint position
    }
    appearance_tags {
        integer appearance_id PK, FK
        integer tag_id PK, FK
        tag_source source
    }
    number_rules {
        integer id PK
        integer program_id FK
        smallint first_season "null"
        smallint last_season "null"
        integer element_id FK "null"
        integer combination_id FK "null"
        integer appearance_id FK "null"
        text number
        text player "null"
    }
    combinations |o--o{ appearances : "combination_id"
    games ||--o{ appearances : "game_id"
    season_coaches |o--o{ appearances : "season_id, coach_ordinal"
    seasons |o--o{ appearances : "season_id"
    teams ||--o{ appearances : "team_id"
    programs ||--o{ combinations : "program_id"
    combinations ||--o{ combination_elements : "combination_id"
    elements ||--o{ combination_elements : "element_id"
    appearances ||--o| appearance_keepers : "appearance_id"
    combinations ||--o{ appearance_keepers : "combination_id"
    appearances ||--o{ appearance_files : "appearance_id"
    element_files ||--o{ appearance_files : "file_id"
    appearances ||--o{ appearance_drawings : "appearance_id"
    element_files ||--o{ appearance_drawings : "file_id"
    appearances ||--o{ appearance_tokens : "appearance_id"
    tokens ||--o{ appearance_tokens : "token_id"
    appearances ||--o{ appearance_seeds : "appearance_id"
    appearances ||--o{ appearance_tags : "appearance_id"
    tags ||--o{ appearance_tags : "tag_id"
    appearances |o--o{ number_rules : "appearance_id"
    combinations |o--o{ number_rules : "combination_id"
    elements |o--o{ number_rules : "element_id"
    programs ||--o{ number_rules : "program_id"
```

## Pictures

The finished drawings, and which games, combinations and elements show each. A box without columns is a table from another section.

```mermaid
erDiagram
    pictures {
        integer id PK
        integer program_id FK
        text view
        text fingerprint
        integer width
        integer height
        text image_prefix UK
        date unused_since "null"
    }
    appearance_pictures {
        integer appearance_id PK, FK
        boolean keeper PK
        text view PK, FK
        integer combination_id FK
        integer with_combination_id FK "null"
        integer picture_id FK
    }
    element_pictures {
        integer id PK
        integer element_id FK
        integer file_id FK "null"
        integer picture_id FK
    }
    programs ||--o{ pictures : "program_id"
    appearances ||--o{ appearance_pictures : "appearance_id"
    combinations |o--o{ appearance_pictures : "with_combination_id"
    combinations ||--o{ appearance_pictures : "combination_id"
    pictures ||--o{ appearance_pictures : "picture_id, view"
    element_files |o--o{ element_pictures : "file_id"
    elements ||--o{ element_pictures : "element_id"
    pictures ||--o{ element_pictures : "picture_id"
```

## Views

Worked out from the tables whenever they're read; nothing is stored in them.

| View | Columns |
|---|---|
| `appearance_attributes` | `appearance_id`, `keeper`, `element_id`, `slot`, `attribute`, `value`, `item`, `position` |
| `appearance_names` | `appearance_id`, `team_id`, `name` |
| `appearance_numbers` | `appearance_id`, `rule_id`, `number`, `player` |
| `combination_pictures` | `combination_id`, `with_combination_id`, `view`, `picture_id`, `games` |
| `current_conferences` | `program_id`, `team_id`, `sport`, `status`, `conference_id`, `name`, `short_name`, `division`, `unconfirmed_reason`, `last_season` |
| `game_pictures` | `appearance_id`, `keeper`, `view`, `picture_id`, `own` |
| `game_venues` | `game_id`, `venue_id`, `name` |
| `program_conferences` | `program_id`, `team_id`, `sport`, `conference_id`, `name`, `short_name`, `division`, `year_start`, `year_end`, `known`, `unconfirmed_reason` |
| `program_level_names` | `program_id`, `team_id`, `sport`, `level`, `name`, `short_name`, `year_start`, `year_end` |
| `same_day_appearances` | `appearance_id`, `other_appearance_id`, `team_id`, `played_on`, `both_home` |

## Lists of values

The Postgres enums: a column of one of these types holds one of its values.

| Type | Values |
|---|---|
| `competition_level` | `university_division`, `college_division`, `division_1`, `fbs`, `fcs`, `division_2`, `division_3`, `naia`, `juco`, `none` |
| `game_status` | `scheduled`, `final`, `suspended`, `cancelled` |
| `level` | `college`, `juco`, `high_school` |
| `logo_treatment` | `standard`, `inverse` |
| `official_result` | `win`, `loss`, `tie`, `vacated` |
| `seed_kind` | `tournament`, `national`, `regional`, `region`, `world_series`, `division` |
| `side` | `home`, `away` |
| `slot` | `helmet`, `hat`, `jersey`, `pants`, `shorts`, `socks` |
| `tag_source` | `manual`, `rule` |
| `token_kind` | `modifier`, `finish`, `sequence`, `shell`, `cut`, `style` |
| `token_operation` | `adds`, `removes` |
| `token_scope` | `design`, `patch`, `variation` |
| `tree` | `uniform`, `mark` |
| `viewpoint` | `front`, `back`, `left`, `right`, `icon` |
