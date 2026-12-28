-- The whole schema, generated from schema.ts, with two changes made by hand that Drizzle can't make itself. Keep both
-- if this file is ever generated again: without the first, a test in tests/test_hs_games.py fails, and without the
-- second the file doesn't apply.
--   1. `appearances_gameId_side_unique` is DEFERRABLE, so a load can swap a game's two sides in one transaction
--      (scripts/database/hs_games.py).
--   2. The view `current_conferences` comes after `program_conferences`, which it reads.
CREATE TYPE "public"."competition_level" AS ENUM('university_division', 'college_division', 'division_1', 'fbs', 'fcs', 'division_2', 'division_3', 'naia', 'juco', 'none');--> statement-breakpoint
CREATE TYPE "public"."game_status" AS ENUM('scheduled', 'final', 'suspended', 'cancelled');--> statement-breakpoint
CREATE TYPE "public"."level" AS ENUM('college', 'juco', 'high_school');--> statement-breakpoint
CREATE TYPE "public"."logo_treatment" AS ENUM('standard', 'inverse');--> statement-breakpoint
CREATE TYPE "public"."official_result" AS ENUM('win', 'loss', 'tie', 'vacated');--> statement-breakpoint
CREATE TYPE "public"."seed_kind" AS ENUM('tournament', 'national', 'regional', 'region', 'world_series', 'division');--> statement-breakpoint
CREATE TYPE "public"."side" AS ENUM('home', 'away');--> statement-breakpoint
CREATE TYPE "public"."slot" AS ENUM('helmet', 'hat', 'jersey', 'pants', 'shorts', 'socks');--> statement-breakpoint
CREATE TYPE "public"."tag_source" AS ENUM('manual', 'rule');--> statement-breakpoint
CREATE TYPE "public"."token_kind" AS ENUM('modifier', 'finish', 'sequence', 'shell', 'cut', 'style');--> statement-breakpoint
CREATE TYPE "public"."token_operation" AS ENUM('adds', 'removes');--> statement-breakpoint
CREATE TYPE "public"."token_scope" AS ENUM('design', 'patch', 'variation');--> statement-breakpoint
CREATE TYPE "public"."tree" AS ENUM('uniform', 'mark');--> statement-breakpoint
CREATE TYPE "public"."viewpoint" AS ENUM('front', 'back', 'left', 'right', 'icon');--> statement-breakpoint
CREATE TABLE "appearance_files" (
	"appearance_id" integer NOT NULL,
	"keeper" boolean DEFAULT false NOT NULL,
	"slot" "slot" NOT NULL,
	"viewpoint" "viewpoint" NOT NULL,
	"file_id" integer NOT NULL,
	CONSTRAINT "appearance_files_appearance_id_keeper_slot_viewpoint_pk" PRIMARY KEY("appearance_id","keeper","slot","viewpoint")
);
--> statement-breakpoint
CREATE TABLE "appearance_keepers" (
	"appearance_id" integer PRIMARY KEY NOT NULL,
	"combination_id" integer NOT NULL,
	"number" text,
	"player" text,
	"unconfirmed_reason" text,
	CONSTRAINT "keeper_number_not_empty" CHECK ("appearance_keepers"."number" <> ''),
	CONSTRAINT "keeper_player_needs_number" CHECK ("appearance_keepers"."player" IS NULL OR "appearance_keepers"."number" IS NOT NULL),
	CONSTRAINT "keeper_unconfirmed_reason_not_empty" CHECK ("appearance_keepers"."unconfirmed_reason" <> '')
);
--> statement-breakpoint
CREATE TABLE "appearance_pictures" (
	"appearance_id" integer NOT NULL,
	"keeper" boolean DEFAULT false NOT NULL,
	"view" text NOT NULL,
	"combination_id" integer NOT NULL,
	"with_combination_id" integer,
	"picture_id" integer NOT NULL,
	CONSTRAINT "appearance_pictures_appearance_id_keeper_view_pk" PRIMARY KEY("appearance_id","keeper","view"),
	CONSTRAINT "keeper_alone" CHECK (NOT "appearance_pictures"."keeper" OR "appearance_pictures"."with_combination_id" IS NULL)
);
--> statement-breakpoint
CREATE TABLE "appearance_seeds" (
	"appearance_id" integer NOT NULL,
	"kind" "seed_kind" NOT NULL,
	"seed" smallint NOT NULL,
	"group_name" text,
	CONSTRAINT "appearance_seeds_appearance_id_kind_pk" PRIMARY KEY("appearance_id","kind"),
	CONSTRAINT "seed_positive" CHECK ("appearance_seeds"."seed" > 0),
	CONSTRAINT "seed_group_not_empty" CHECK ("appearance_seeds"."group_name" <> ''),
	CONSTRAINT "seed_group_named" CHECK ("appearance_seeds"."kind"::text NOT IN ('region', 'division') OR "appearance_seeds"."group_name" IS NOT NULL),
	CONSTRAINT "seed_ungrouped_has_no_group" CHECK ("appearance_seeds"."kind"::text IN ('regional', 'region', 'division') OR "appearance_seeds"."group_name" IS NULL)
);
--> statement-breakpoint
CREATE TABLE "appearance_tokens" (
	"appearance_id" integer NOT NULL,
	"keeper" boolean DEFAULT false NOT NULL,
	"slot" "slot" NOT NULL,
	"token_id" integer NOT NULL,
	CONSTRAINT "appearance_tokens_appearance_id_keeper_slot_token_id_pk" PRIMARY KEY("appearance_id","keeper","slot","token_id")
);
--> statement-breakpoint
CREATE TABLE "appearances" (
	"id" integer PRIMARY KEY GENERATED ALWAYS AS IDENTITY (sequence name "appearances_id_seq" INCREMENT BY 1 MINVALUE 1 MAXVALUE 2147483647 START WITH 1 CACHE 1),
	"game_id" integer NOT NULL,
	"team_id" integer NOT NULL,
	"side" "side" NOT NULL,
	"score" smallint,
	"shootout_score" smallint,
	"combination_id" integer,
	"unconfirmed_reason" text,
	"season_id" integer,
	"coach_ordinal" smallint,
	"official_result" "official_result",
	CONSTRAINT "appearances_gameId_teamId_unique" UNIQUE("game_id","team_id"),
	CONSTRAINT "appearances_gameId_side_unique" UNIQUE("game_id","side") DEFERRABLE INITIALLY IMMEDIATE,
	CONSTRAINT "shootout_needs_score" CHECK ("appearances"."shootout_score" IS NULL OR ("appearances"."score" IS NOT NULL AND "appearances"."shootout_score" >= 0)),
	CONSTRAINT "unconfirmed_needs_combination" CHECK ("appearances"."unconfirmed_reason" IS NULL OR "appearances"."combination_id" IS NOT NULL),
	CONSTRAINT "unconfirmed_reason_not_empty" CHECK ("appearances"."unconfirmed_reason" <> ''),
	CONSTRAINT "coach_needs_season" CHECK ("appearances"."coach_ordinal" IS NULL OR "appearances"."season_id" IS NOT NULL)
);
--> statement-breakpoint
CREATE TABLE "articles" (
	"id" integer PRIMARY KEY GENERATED ALWAYS AS IDENTITY (sequence name "articles_id_seq" INCREMENT BY 1 MINVALUE 1 MAXVALUE 2147483647 START WITH 1 CACHE 1),
	"url" text NOT NULL,
	"title" text NOT NULL,
	CONSTRAINT "articles_url_unique" UNIQUE("url")
);
--> statement-breakpoint
CREATE TABLE "attribute_values" (
	"slot" "slot" NOT NULL,
	"attribute" text NOT NULL,
	"value" text NOT NULL,
	"label" text NOT NULL,
	"position" smallint NOT NULL,
	CONSTRAINT "attribute_values_slot_attribute_value_pk" PRIMARY KEY("slot","attribute","value")
);
--> statement-breakpoint
CREATE TABLE "attributes" (
	"slot" "slot" NOT NULL,
	"key" text NOT NULL,
	"label" text NOT NULL,
	"group_key" text NOT NULL,
	"value_order" text,
	"position" smallint NOT NULL,
	CONSTRAINT "attributes_slot_key_pk" PRIMARY KEY("slot","key")
);
--> statement-breakpoint
CREATE TABLE "coaches" (
	"id" integer PRIMARY KEY GENERATED ALWAYS AS IDENTITY (sequence name "coaches_id_seq" INCREMENT BY 1 MINVALUE 1 MAXVALUE 2147483647 START WITH 1 CACHE 1),
	"name" text NOT NULL,
	"slug" text NOT NULL,
	CONSTRAINT "coaches_slug_unique" UNIQUE("slug")
);
--> statement-breakpoint
CREATE TABLE "combination_elements" (
	"combination_id" integer NOT NULL,
	"slot" "slot" NOT NULL,
	"element_id" integer NOT NULL,
	CONSTRAINT "combination_elements_combination_id_slot_pk" PRIMARY KEY("combination_id","slot")
);
--> statement-breakpoint
CREATE TABLE "combinations" (
	"id" integer PRIMARY KEY GENERATED ALWAYS AS IDENTITY (sequence name "combinations_id_seq" INCREMENT BY 1 MINVALUE 1 MAXVALUE 2147483647 START WITH 1 CACHE 1),
	"program_id" integer NOT NULL,
	"name" text
);
--> statement-breakpoint
CREATE TABLE "conference_levels" (
	"conference_id" integer NOT NULL,
	"sport" text NOT NULL,
	"year_start" smallint NOT NULL,
	"year_end" smallint,
	"level" "competition_level",
	CONSTRAINT "conference_levels_conference_id_sport_year_start_pk" PRIMARY KEY("conference_id","sport","year_start"),
	CONSTRAINT "conference_level_span" CHECK ("conference_levels"."year_end" IS NULL OR "conference_levels"."year_end" >= "conference_levels"."year_start")
);
--> statement-breakpoint
CREATE TABLE "conference_memberships" (
	"program_id" integer NOT NULL,
	"conference_id" integer,
	"known" boolean DEFAULT true NOT NULL,
	"unconfirmed_reason" text,
	"year_start" smallint NOT NULL,
	"year_end" smallint,
	"division" text,
	CONSTRAINT "conference_memberships_program_id_year_start_pk" PRIMARY KEY("program_id","year_start"),
	CONSTRAINT "membership_span" CHECK ("conference_memberships"."year_end" IS NULL OR "conference_memberships"."year_end" >= "conference_memberships"."year_start"),
	CONSTRAINT "membership_division" CHECK ("conference_memberships"."division" IS NULL OR "conference_memberships"."conference_id" IS NOT NULL),
	CONSTRAINT "membership_unknown" CHECK ("conference_memberships"."known" OR num_nonnulls("conference_memberships"."conference_id", "conference_memberships"."unconfirmed_reason") = 0),
	CONSTRAINT "membership_unconfirmed_reason_not_empty" CHECK ("conference_memberships"."unconfirmed_reason" <> '')
);
--> statement-breakpoint
CREATE TABLE "conference_names" (
	"id" integer PRIMARY KEY GENERATED ALWAYS AS IDENTITY (sequence name "conference_names_id_seq" INCREMENT BY 1 MINVALUE 1 MAXVALUE 2147483647 START WITH 1 CACHE 1),
	"conference_id" integer NOT NULL,
	"name" text NOT NULL,
	"short_name" text,
	"first_year" smallint,
	"last_year" smallint,
	CONSTRAINT "conference_names_conferenceId_name_shortName_firstYear_unique" UNIQUE NULLS NOT DISTINCT("conference_id","name","short_name","first_year"),
	CONSTRAINT "conference_name_span" CHECK (num_nonnulls("conference_names"."first_year", "conference_names"."last_year") > 0),
	CONSTRAINT "conference_name_order" CHECK ("conference_names"."last_year" IS NULL OR "conference_names"."first_year" IS NULL OR "conference_names"."first_year" <= "conference_names"."last_year")
);
--> statement-breakpoint
CREATE TABLE "conferences" (
	"id" integer PRIMARY KEY GENERATED ALWAYS AS IDENTITY (sequence name "conferences_id_seq" INCREMENT BY 1 MINVALUE 1 MAXVALUE 2147483647 START WITH 1 CACHE 1),
	"name" text NOT NULL,
	"display_name" text,
	"short_name" text,
	CONSTRAINT "conferences_name_unique" UNIQUE("name")
);
--> statement-breakpoint
CREATE TABLE "element_attributes" (
	"id" integer PRIMARY KEY GENERATED ALWAYS AS IDENTITY (sequence name "element_attributes_id_seq" INCREMENT BY 1 MINVALUE 1 MAXVALUE 2147483647 START WITH 1 CACHE 1),
	"element_id" integer NOT NULL,
	"slot" "slot" NOT NULL,
	"attribute" text NOT NULL,
	"value" text NOT NULL,
	"token_id" integer,
	"item" smallint DEFAULT 1 NOT NULL,
	"position" smallint DEFAULT 1 NOT NULL,
	CONSTRAINT "element_attributes_place" UNIQUE NULLS NOT DISTINCT("element_id","attribute","token_id","item","position"),
	CONSTRAINT "item_and_position_from_1" CHECK ("element_attributes"."item" >= 1 AND "element_attributes"."position" >= 1)
);
--> statement-breakpoint
CREATE TABLE "element_file_tokens" (
	"file_id" integer NOT NULL,
	"token_id" integer NOT NULL,
	"ordinal" smallint NOT NULL,
	CONSTRAINT "element_file_tokens_file_id_token_id_pk" PRIMARY KEY("file_id","token_id")
);
--> statement-breakpoint
CREATE TABLE "element_files" (
	"id" integer PRIMARY KEY GENERATED ALWAYS AS IDENTITY (sequence name "element_files_id_seq" INCREMENT BY 1 MINVALUE 1 MAXVALUE 2147483647 START WITH 1 CACHE 1),
	"element_id" integer NOT NULL,
	"tree" "tree" NOT NULL,
	"viewpoint" "viewpoint" NOT NULL,
	"path" text NOT NULL,
	"sha256" text NOT NULL,
	"form" text,
	"sequence" text,
	"number" text,
	"surname" text,
	"era" text,
	"width" integer NOT NULL,
	"height" integer NOT NULL,
	"image_prefix" text,
	CONSTRAINT "element_files_path_unique" UNIQUE("path"),
	CONSTRAINT "number_is_text" CHECK ("element_files"."number" <> '')
);
--> statement-breakpoint
CREATE TABLE "element_pictures" (
	"id" integer PRIMARY KEY GENERATED ALWAYS AS IDENTITY (sequence name "element_pictures_id_seq" INCREMENT BY 1 MINVALUE 1 MAXVALUE 2147483647 START WITH 1 CACHE 1),
	"element_id" integer NOT NULL,
	"file_id" integer,
	"picture_id" integer NOT NULL,
	CONSTRAINT "element_pictures_elementId_fileId_unique" UNIQUE NULLS NOT DISTINCT("element_id","file_id")
);
--> statement-breakpoint
CREATE TABLE "elements" (
	"id" integer PRIMARY KEY GENERATED ALWAYS AS IDENTITY (sequence name "elements_id_seq" INCREMENT BY 1 MINVALUE 1 MAXVALUE 2147483647 START WITH 1 CACHE 1),
	"program_id" integer NOT NULL,
	"slot" "slot" NOT NULL,
	"name" text NOT NULL,
	"first_year" smallint,
	"colorway" text NOT NULL,
	"finish" text,
	"design" text,
	"sequence" text,
	CONSTRAINT "elements_programId_slot_name_unique" UNIQUE("program_id","slot","name"),
	CONSTRAINT "elements_id_slot_unique" UNIQUE("id","slot")
);
--> statement-breakpoint
CREATE TABLE "game_articles" (
	"game_id" integer NOT NULL,
	"article_id" integer NOT NULL,
	CONSTRAINT "game_articles_game_id_article_id_pk" PRIMARY KEY("game_id","article_id")
);
--> statement-breakpoint
CREATE TABLE "game_tags" (
	"game_id" integer NOT NULL,
	"tag_id" integer NOT NULL,
	"source" "tag_source" NOT NULL,
	CONSTRAINT "game_tags_game_id_tag_id_pk" PRIMARY KEY("game_id","tag_id")
);
--> statement-breakpoint
CREATE TABLE "games" (
	"id" integer PRIMARY KEY GENERATED ALWAYS AS IDENTITY (sequence name "games_id_seq" INCREMENT BY 1 MINVALUE 1 MAXVALUE 2147483647 START WITH 1 CACHE 1),
	"sport" text NOT NULL,
	"played_on" date NOT NULL,
	"game_of_day" smallint,
	"status" "game_status" DEFAULT 'final' NOT NULL,
	"neutral_site" boolean DEFAULT false NOT NULL,
	"venue_id" integer,
	"forfeit" boolean DEFAULT false NOT NULL,
	"played" boolean DEFAULT true NOT NULL,
	"ruling" text,
	"conference_game" boolean,
	"overtimes" smallint,
	"innings" smallint,
	"scheduled_innings" smallint,
	"event" text,
	"sub_event" text,
	"round" text,
	"source" text NOT NULL,
	"engine_game_id" text,
	"note" text,
	CONSTRAINT "games_engineGameId_unique" UNIQUE("engine_game_id"),
	CONSTRAINT "game_of_day" CHECK ("games"."game_of_day" IN (1, 2, 3)),
	CONSTRAINT "forfeit_is_final" CHECK (NOT "games"."forfeit" OR "games"."status" = 'final'),
	CONSTRAINT "unplayed_is_forfeit" CHECK ("games"."played" OR "games"."forfeit"),
	CONSTRAINT "overtimes_not_negative" CHECK ("games"."overtimes" >= 0),
	CONSTRAINT "innings_positive" CHECK ("games"."innings" > 0),
	CONSTRAINT "scheduled_innings_positive" CHECK ("games"."scheduled_innings" > 0)
);
--> statement-breakpoint
CREATE TABLE "legacy_rows" (
	"schema" text NOT NULL,
	"table" text NOT NULL,
	"legacy_id" text NOT NULL,
	"name" text,
	"image_url" text,
	"element_id" integer,
	"team_id" integer,
	"combination_id" integer,
	"game_id" integer,
	"reviewed_by" text,
	"notes" text,
	CONSTRAINT "legacy_rows_schema_table_legacy_id_pk" PRIMARY KEY("schema","table","legacy_id")
);
--> statement-breakpoint
CREATE TABLE "level_names" (
	"id" integer PRIMARY KEY GENERATED ALWAYS AS IDENTITY (sequence name "level_names_id_seq" INCREMENT BY 1 MINVALUE 1 MAXVALUE 2147483647 START WITH 1 CACHE 1),
	"level" "competition_level" NOT NULL,
	"name" text NOT NULL,
	"short_name" text,
	"first_year" smallint,
	"last_year" smallint,
	CONSTRAINT "level_names_level_firstYear_unique" UNIQUE NULLS NOT DISTINCT("level","first_year"),
	CONSTRAINT "level_name_order" CHECK ("level_names"."last_year" IS NULL OR "level_names"."first_year" IS NULL OR "level_names"."first_year" <= "level_names"."last_year")
);
--> statement-breakpoint
CREATE TABLE "logos" (
	"id" integer PRIMARY KEY GENERATED ALWAYS AS IDENTITY (sequence name "logos_id_seq" INCREMENT BY 1 MINVALUE 1 MAXVALUE 2147483647 START WITH 1 CACHE 1),
	"team_id" integer NOT NULL,
	"name" text NOT NULL,
	"treatment" "logo_treatment" NOT NULL,
	"sport" text,
	"role" text NOT NULL,
	"year_start" smallint,
	"year_end" smallint,
	"path" text NOT NULL,
	"sha256" text NOT NULL,
	"image_prefix" text,
	CONSTRAINT "logos_path_unique" UNIQUE("path"),
	CONSTRAINT "logos_teamId_name_treatment_unique" UNIQUE("team_id","name","treatment")
);
--> statement-breakpoint
CREATE TABLE "number_rules" (
	"id" integer PRIMARY KEY GENERATED ALWAYS AS IDENTITY (sequence name "number_rules_id_seq" INCREMENT BY 1 MINVALUE 1 MAXVALUE 2147483647 START WITH 1 CACHE 1),
	"program_id" integer NOT NULL,
	"first_season" smallint,
	"last_season" smallint,
	"element_id" integer,
	"combination_id" integer,
	"appearance_id" integer,
	"number" text NOT NULL,
	"player" text,
	CONSTRAINT "number_rule_number" CHECK ("number_rules"."number" <> ''),
	CONSTRAINT "number_rule_scope" CHECK (num_nonnulls("number_rules"."element_id", "number_rules"."combination_id", "number_rules"."appearance_id") <= 1),
	CONSTRAINT "number_rule_game_has_no_seasons" CHECK ("number_rules"."appearance_id" IS NULL OR num_nonnulls("number_rules"."first_season", "number_rules"."last_season") = 0),
	CONSTRAINT "number_rule_order" CHECK ("number_rules"."first_season" IS NULL OR "number_rules"."last_season" IS NULL OR "number_rules"."first_season" <= "number_rules"."last_season")
);
--> statement-breakpoint
CREATE TABLE "pictures" (
	"id" integer PRIMARY KEY GENERATED ALWAYS AS IDENTITY (sequence name "pictures_id_seq" INCREMENT BY 1 MINVALUE 1 MAXVALUE 2147483647 START WITH 1 CACHE 1),
	"program_id" integer NOT NULL,
	"view" text NOT NULL,
	"fingerprint" text NOT NULL,
	"width" integer NOT NULL,
	"height" integer NOT NULL,
	"image_prefix" text NOT NULL,
	"unused_since" date,
	CONSTRAINT "pictures_imagePrefix_unique" UNIQUE("image_prefix"),
	CONSTRAINT "pictures_programId_view_fingerprint_unique" UNIQUE("program_id","view","fingerprint"),
	CONSTRAINT "pictures_id_view_unique" UNIQUE("id","view"),
	CONSTRAINT "picture_fingerprint" CHECK ("pictures"."fingerprint" ~ '^[0-9a-f]{16}$'),
	CONSTRAINT "picture_size" CHECK ("pictures"."width" > 0 AND "pictures"."height" > 0),
	CONSTRAINT "picture_prefix" CHECK ("pictures"."image_prefix" ~ '^[^/].*/$')
);
--> statement-breakpoint
CREATE TABLE "program_levels" (
	"program_id" integer NOT NULL,
	"year_start" smallint NOT NULL,
	"year_end" smallint,
	"level" "competition_level",
	CONSTRAINT "program_levels_program_id_year_start_pk" PRIMARY KEY("program_id","year_start"),
	CONSTRAINT "program_level_span" CHECK ("program_levels"."year_end" IS NULL OR "program_levels"."year_end" >= "program_levels"."year_start")
);
--> statement-breakpoint
CREATE TABLE "programs" (
	"id" integer PRIMARY KEY GENERATED ALWAYS AS IDENTITY (sequence name "programs_id_seq" INCREMENT BY 1 MINVALUE 1 MAXVALUE 2147483647 START WITH 1 CACHE 1),
	"team_id" integer NOT NULL,
	"sport" text NOT NULL,
	"discontinued" boolean DEFAULT false NOT NULL,
	"last_season" smallint,
	CONSTRAINT "programs_teamId_sport_unique" UNIQUE("team_id","sport"),
	CONSTRAINT "program_last_season" CHECK ("programs"."last_season" IS NULL OR "programs"."discontinued")
);
--> statement-breakpoint
CREATE TABLE "season_coaches" (
	"season_id" integer NOT NULL,
	"ordinal" smallint DEFAULT 1 NOT NULL,
	"coach_id" integer NOT NULL,
	"note" text,
	CONSTRAINT "season_coaches_season_id_ordinal_pk" PRIMARY KEY("season_id","ordinal"),
	CONSTRAINT "season_coaches_seasonId_coachId_unique" UNIQUE("season_id","coach_id")
);
--> statement-breakpoint
CREATE TABLE "seasons" (
	"id" integer PRIMARY KEY GENERATED ALWAYS AS IDENTITY (sequence name "seasons_id_seq" INCREMENT BY 1 MINVALUE 1 MAXVALUE 2147483647 START WITH 1 CACHE 1),
	"program_id" integer NOT NULL,
	"year_start" smallint NOT NULL,
	"label" text NOT NULL,
	"schedule_complete" boolean DEFAULT false NOT NULL,
	"wins" smallint,
	"losses" smallint,
	"ties" smallint,
	"conference_wins" smallint,
	"conference_losses" smallint,
	"conference_ties" smallint,
	CONSTRAINT "seasons_programId_yearStart_unique" UNIQUE("program_id","year_start"),
	CONSTRAINT "record_stored_only_without_full_schedule" CHECK (NOT "seasons"."schedule_complete" OR num_nonnulls("seasons"."wins", "seasons"."losses", "seasons"."ties", "seasons"."conference_wins", "seasons"."conference_losses", "seasons"."conference_ties") = 0)
);
--> statement-breakpoint
CREATE TABLE "sports" (
	"slug" text PRIMARY KEY NOT NULL,
	"directory" text NOT NULL,
	"label" text NOT NULL,
	"spring" boolean DEFAULT false NOT NULL,
	CONSTRAINT "sports_directory_unique" UNIQUE("directory")
);
--> statement-breakpoint
CREATE TABLE "tags" (
	"id" integer PRIMARY KEY GENERATED ALWAYS AS IDENTITY (sequence name "tags_id_seq" INCREMENT BY 1 MINVALUE 1 MAXVALUE 2147483647 START WITH 1 CACHE 1),
	"slug" text NOT NULL,
	"label" text NOT NULL,
	"description" text,
	CONSTRAINT "tags_slug_unique" UNIQUE("slug")
);
--> statement-breakpoint
CREATE TABLE "team_aliases" (
	"team_id" integer NOT NULL,
	"alias" text NOT NULL,
	CONSTRAINT "team_aliases_team_id_alias_pk" PRIMARY KEY("team_id","alias")
);
--> statement-breakpoint
CREATE TABLE "team_names" (
	"id" integer PRIMARY KEY GENERATED ALWAYS AS IDENTITY (sequence name "team_names_id_seq" INCREMENT BY 1 MINVALUE 1 MAXVALUE 2147483647 START WITH 1 CACHE 1),
	"team_id" integer NOT NULL,
	"name" text NOT NULL,
	"first_season" smallint,
	"last_season" smallint,
	CONSTRAINT "team_names_teamId_name_firstSeason_unique" UNIQUE NULLS NOT DISTINCT("team_id","name","first_season"),
	CONSTRAINT "team_name_span" CHECK (num_nonnulls("team_names"."first_season", "team_names"."last_season") > 0),
	CONSTRAINT "team_name_order" CHECK ("team_names"."last_season" IS NULL OR "team_names"."first_season" IS NULL OR "team_names"."first_season" <= "team_names"."last_season")
);
--> statement-breakpoint
CREATE TABLE "teams" (
	"id" integer PRIMARY KEY GENERATED ALWAYS AS IDENTITY (sequence name "teams_id_seq" INCREMENT BY 1 MINVALUE 1 MAXVALUE 2147483647 START WITH 1 CACHE 1),
	"name" text NOT NULL,
	"slug" text NOT NULL,
	"level" "level",
	"mshs" boolean DEFAULT false NOT NULL,
	"in_engine" boolean DEFAULT true NOT NULL,
	"display_name" text,
	"primary_color" text,
	"secondary_color" text,
	CONSTRAINT "teams_name_unique" UNIQUE("name"),
	CONSTRAINT "teams_slug_unique" UNIQUE("slug")
);
--> statement-breakpoint
CREATE TABLE "tokens" (
	"id" integer PRIMARY KEY GENERATED ALWAYS AS IDENTITY (sequence name "tokens_id_seq" INCREMENT BY 1 MINVALUE 1 MAXVALUE 2147483647 START WITH 1 CACHE 1),
	"sport" text NOT NULL,
	"token" text NOT NULL,
	"label" text NOT NULL,
	"kind" "token_kind" NOT NULL,
	"scope" "token_scope",
	"operation" "token_operation",
	"theme" text,
	"is_default" boolean DEFAULT false NOT NULL,
	CONSTRAINT "tokens_sport_token_unique" UNIQUE("sport","token"),
	CONSTRAINT "operation_on_patches_and_variations" CHECK (("tokens"."scope" IN ('patch', 'variation')) = ("tokens"."operation" IS NOT NULL))
);
--> statement-breakpoint
CREATE TABLE "venue_names" (
	"id" integer PRIMARY KEY GENERATED ALWAYS AS IDENTITY (sequence name "venue_names_id_seq" INCREMENT BY 1 MINVALUE 1 MAXVALUE 2147483647 START WITH 1 CACHE 1),
	"venue_id" integer NOT NULL,
	"name" text NOT NULL,
	"first_date" date,
	"last_date" date,
	CONSTRAINT "venue_names_venueId_name_firstDate_unique" UNIQUE NULLS NOT DISTINCT("venue_id","name","first_date"),
	CONSTRAINT "venue_name_span" CHECK (num_nonnulls("venue_names"."first_date", "venue_names"."last_date") > 0),
	CONSTRAINT "venue_name_order" CHECK ("venue_names"."last_date" IS NULL OR "venue_names"."first_date" IS NULL OR "venue_names"."first_date" <= "venue_names"."last_date")
);
--> statement-breakpoint
CREATE TABLE "venues" (
	"id" integer PRIMARY KEY GENERATED ALWAYS AS IDENTITY (sequence name "venues_id_seq" INCREMENT BY 1 MINVALUE 1 MAXVALUE 2147483647 START WITH 1 CACHE 1),
	"name" text NOT NULL,
	"display_name" text,
	"city" text,
	"state" text,
	"latitude" double precision,
	"longitude" double precision,
	"home_team_id" integer,
	"engine_location_id" integer,
	CONSTRAINT "venues_engineLocationId_unique" UNIQUE("engine_location_id")
);
--> statement-breakpoint
ALTER TABLE "appearance_files" ADD CONSTRAINT "appearance_files_appearance_id_appearances_id_fk" FOREIGN KEY ("appearance_id") REFERENCES "public"."appearances"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "appearance_files" ADD CONSTRAINT "appearance_files_file_id_element_files_id_fk" FOREIGN KEY ("file_id") REFERENCES "public"."element_files"("id") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "appearance_keepers" ADD CONSTRAINT "appearance_keepers_appearance_id_appearances_id_fk" FOREIGN KEY ("appearance_id") REFERENCES "public"."appearances"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "appearance_keepers" ADD CONSTRAINT "appearance_keepers_combination_id_combinations_id_fk" FOREIGN KEY ("combination_id") REFERENCES "public"."combinations"("id") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "appearance_pictures" ADD CONSTRAINT "appearance_pictures_appearance_id_appearances_id_fk" FOREIGN KEY ("appearance_id") REFERENCES "public"."appearances"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "appearance_pictures" ADD CONSTRAINT "appearance_pictures_combination_id_combinations_id_fk" FOREIGN KEY ("combination_id") REFERENCES "public"."combinations"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "appearance_pictures" ADD CONSTRAINT "appearance_pictures_with_combination_id_combinations_id_fk" FOREIGN KEY ("with_combination_id") REFERENCES "public"."combinations"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "appearance_pictures" ADD CONSTRAINT "appearance_pictures_picture_fk" FOREIGN KEY ("picture_id","view") REFERENCES "public"."pictures"("id","view") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "appearance_seeds" ADD CONSTRAINT "appearance_seeds_appearance_id_appearances_id_fk" FOREIGN KEY ("appearance_id") REFERENCES "public"."appearances"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "appearance_tokens" ADD CONSTRAINT "appearance_tokens_appearance_id_appearances_id_fk" FOREIGN KEY ("appearance_id") REFERENCES "public"."appearances"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "appearance_tokens" ADD CONSTRAINT "appearance_tokens_token_id_tokens_id_fk" FOREIGN KEY ("token_id") REFERENCES "public"."tokens"("id") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "appearances" ADD CONSTRAINT "appearances_game_id_games_id_fk" FOREIGN KEY ("game_id") REFERENCES "public"."games"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "appearances" ADD CONSTRAINT "appearances_team_id_teams_id_fk" FOREIGN KEY ("team_id") REFERENCES "public"."teams"("id") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "appearances" ADD CONSTRAINT "appearances_combination_id_combinations_id_fk" FOREIGN KEY ("combination_id") REFERENCES "public"."combinations"("id") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "appearances" ADD CONSTRAINT "appearances_season_id_seasons_id_fk" FOREIGN KEY ("season_id") REFERENCES "public"."seasons"("id") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "appearances" ADD CONSTRAINT "appearances_coach_fk" FOREIGN KEY ("season_id","coach_ordinal") REFERENCES "public"."season_coaches"("season_id","ordinal") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "attribute_values" ADD CONSTRAINT "attribute_values_slot_attribute_attributes_slot_key_fk" FOREIGN KEY ("slot","attribute") REFERENCES "public"."attributes"("slot","key") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "combination_elements" ADD CONSTRAINT "combination_elements_combination_id_combinations_id_fk" FOREIGN KEY ("combination_id") REFERENCES "public"."combinations"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "combination_elements" ADD CONSTRAINT "combination_elements_element_id_elements_id_fk" FOREIGN KEY ("element_id") REFERENCES "public"."elements"("id") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "combinations" ADD CONSTRAINT "combinations_program_id_programs_id_fk" FOREIGN KEY ("program_id") REFERENCES "public"."programs"("id") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "conference_levels" ADD CONSTRAINT "conference_levels_conference_id_conferences_id_fk" FOREIGN KEY ("conference_id") REFERENCES "public"."conferences"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "conference_levels" ADD CONSTRAINT "conference_levels_sport_sports_slug_fk" FOREIGN KEY ("sport") REFERENCES "public"."sports"("slug") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "conference_memberships" ADD CONSTRAINT "conference_memberships_program_id_programs_id_fk" FOREIGN KEY ("program_id") REFERENCES "public"."programs"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "conference_memberships" ADD CONSTRAINT "conference_memberships_conference_id_conferences_id_fk" FOREIGN KEY ("conference_id") REFERENCES "public"."conferences"("id") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "conference_names" ADD CONSTRAINT "conference_names_conference_id_conferences_id_fk" FOREIGN KEY ("conference_id") REFERENCES "public"."conferences"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "element_attributes" ADD CONSTRAINT "element_attributes_token_id_tokens_id_fk" FOREIGN KEY ("token_id") REFERENCES "public"."tokens"("id") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "element_attributes" ADD CONSTRAINT "element_attributes_element_id_slot_elements_id_slot_fk" FOREIGN KEY ("element_id","slot") REFERENCES "public"."elements"("id","slot") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "element_attributes" ADD CONSTRAINT "element_attributes_value_fk" FOREIGN KEY ("slot","attribute","value") REFERENCES "public"."attribute_values"("slot","attribute","value") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "element_file_tokens" ADD CONSTRAINT "element_file_tokens_file_id_element_files_id_fk" FOREIGN KEY ("file_id") REFERENCES "public"."element_files"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "element_file_tokens" ADD CONSTRAINT "element_file_tokens_token_id_tokens_id_fk" FOREIGN KEY ("token_id") REFERENCES "public"."tokens"("id") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "element_files" ADD CONSTRAINT "element_files_element_id_elements_id_fk" FOREIGN KEY ("element_id") REFERENCES "public"."elements"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "element_pictures" ADD CONSTRAINT "element_pictures_element_id_elements_id_fk" FOREIGN KEY ("element_id") REFERENCES "public"."elements"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "element_pictures" ADD CONSTRAINT "element_pictures_file_id_element_files_id_fk" FOREIGN KEY ("file_id") REFERENCES "public"."element_files"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "element_pictures" ADD CONSTRAINT "element_pictures_picture_id_pictures_id_fk" FOREIGN KEY ("picture_id") REFERENCES "public"."pictures"("id") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "elements" ADD CONSTRAINT "elements_program_id_programs_id_fk" FOREIGN KEY ("program_id") REFERENCES "public"."programs"("id") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "game_articles" ADD CONSTRAINT "game_articles_game_id_games_id_fk" FOREIGN KEY ("game_id") REFERENCES "public"."games"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "game_articles" ADD CONSTRAINT "game_articles_article_id_articles_id_fk" FOREIGN KEY ("article_id") REFERENCES "public"."articles"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "game_tags" ADD CONSTRAINT "game_tags_game_id_games_id_fk" FOREIGN KEY ("game_id") REFERENCES "public"."games"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "game_tags" ADD CONSTRAINT "game_tags_tag_id_tags_id_fk" FOREIGN KEY ("tag_id") REFERENCES "public"."tags"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "games" ADD CONSTRAINT "games_sport_sports_slug_fk" FOREIGN KEY ("sport") REFERENCES "public"."sports"("slug") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "games" ADD CONSTRAINT "games_venue_id_venues_id_fk" FOREIGN KEY ("venue_id") REFERENCES "public"."venues"("id") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "legacy_rows" ADD CONSTRAINT "legacy_rows_element_id_elements_id_fk" FOREIGN KEY ("element_id") REFERENCES "public"."elements"("id") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "legacy_rows" ADD CONSTRAINT "legacy_rows_team_id_teams_id_fk" FOREIGN KEY ("team_id") REFERENCES "public"."teams"("id") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "legacy_rows" ADD CONSTRAINT "legacy_rows_combination_id_combinations_id_fk" FOREIGN KEY ("combination_id") REFERENCES "public"."combinations"("id") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "legacy_rows" ADD CONSTRAINT "legacy_rows_game_id_games_id_fk" FOREIGN KEY ("game_id") REFERENCES "public"."games"("id") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "logos" ADD CONSTRAINT "logos_team_id_teams_id_fk" FOREIGN KEY ("team_id") REFERENCES "public"."teams"("id") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "logos" ADD CONSTRAINT "logos_sport_sports_slug_fk" FOREIGN KEY ("sport") REFERENCES "public"."sports"("slug") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "number_rules" ADD CONSTRAINT "number_rules_program_id_programs_id_fk" FOREIGN KEY ("program_id") REFERENCES "public"."programs"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "number_rules" ADD CONSTRAINT "number_rules_element_id_elements_id_fk" FOREIGN KEY ("element_id") REFERENCES "public"."elements"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "number_rules" ADD CONSTRAINT "number_rules_combination_id_combinations_id_fk" FOREIGN KEY ("combination_id") REFERENCES "public"."combinations"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "number_rules" ADD CONSTRAINT "number_rules_appearance_id_appearances_id_fk" FOREIGN KEY ("appearance_id") REFERENCES "public"."appearances"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "pictures" ADD CONSTRAINT "pictures_program_id_programs_id_fk" FOREIGN KEY ("program_id") REFERENCES "public"."programs"("id") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "program_levels" ADD CONSTRAINT "program_levels_program_id_programs_id_fk" FOREIGN KEY ("program_id") REFERENCES "public"."programs"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "programs" ADD CONSTRAINT "programs_team_id_teams_id_fk" FOREIGN KEY ("team_id") REFERENCES "public"."teams"("id") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "programs" ADD CONSTRAINT "programs_sport_sports_slug_fk" FOREIGN KEY ("sport") REFERENCES "public"."sports"("slug") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "season_coaches" ADD CONSTRAINT "season_coaches_season_id_seasons_id_fk" FOREIGN KEY ("season_id") REFERENCES "public"."seasons"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "season_coaches" ADD CONSTRAINT "season_coaches_coach_id_coaches_id_fk" FOREIGN KEY ("coach_id") REFERENCES "public"."coaches"("id") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "seasons" ADD CONSTRAINT "seasons_program_id_programs_id_fk" FOREIGN KEY ("program_id") REFERENCES "public"."programs"("id") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "team_aliases" ADD CONSTRAINT "team_aliases_team_id_teams_id_fk" FOREIGN KEY ("team_id") REFERENCES "public"."teams"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "team_names" ADD CONSTRAINT "team_names_team_id_teams_id_fk" FOREIGN KEY ("team_id") REFERENCES "public"."teams"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "tokens" ADD CONSTRAINT "tokens_sport_sports_slug_fk" FOREIGN KEY ("sport") REFERENCES "public"."sports"("slug") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "venue_names" ADD CONSTRAINT "venue_names_venue_id_venues_id_fk" FOREIGN KEY ("venue_id") REFERENCES "public"."venues"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "venues" ADD CONSTRAINT "venues_home_team_id_teams_id_fk" FOREIGN KEY ("home_team_id") REFERENCES "public"."teams"("id") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
CREATE INDEX "appearance_keepers_combination_id_index" ON "appearance_keepers" USING btree ("combination_id");--> statement-breakpoint
CREATE INDEX "appearance_pictures_picture_id_index" ON "appearance_pictures" USING btree ("picture_id");--> statement-breakpoint
CREATE INDEX "appearance_pictures_combination_id_index" ON "appearance_pictures" USING btree ("combination_id");--> statement-breakpoint
CREATE INDEX "appearance_pictures_with_combination_id_index" ON "appearance_pictures" USING btree ("with_combination_id");--> statement-breakpoint
CREATE INDEX "appearance_tokens_token_id_index" ON "appearance_tokens" USING btree ("token_id");--> statement-breakpoint
CREATE INDEX "appearances_combination_id_index" ON "appearances" USING btree ("combination_id");--> statement-breakpoint
CREATE INDEX "appearances_season_id_index" ON "appearances" USING btree ("season_id");--> statement-breakpoint
CREATE INDEX "combination_elements_element_id_index" ON "combination_elements" USING btree ("element_id");--> statement-breakpoint
CREATE INDEX "element_attributes_slot_attribute_value_index" ON "element_attributes" USING btree ("slot","attribute","value");--> statement-breakpoint
CREATE INDEX "element_files_element_id_viewpoint_index" ON "element_files" USING btree ("element_id","viewpoint");--> statement-breakpoint
CREATE INDEX "element_pictures_file_id_index" ON "element_pictures" USING btree ("file_id");--> statement-breakpoint
CREATE INDEX "element_pictures_picture_id_index" ON "element_pictures" USING btree ("picture_id");--> statement-breakpoint
CREATE INDEX "game_tags_tag_id_index" ON "game_tags" USING btree ("tag_id");--> statement-breakpoint
CREATE INDEX "games_played_on_index" ON "games" USING btree ("played_on");--> statement-breakpoint
CREATE INDEX "number_rules_program_id_index" ON "number_rules" USING btree ("program_id");--> statement-breakpoint
CREATE INDEX "season_coaches_coach_id_index" ON "season_coaches" USING btree ("coach_id");--> statement-breakpoint
CREATE INDEX "team_aliases_alias_index" ON "team_aliases" USING btree ("alias");--> statement-breakpoint
CREATE VIEW "public"."appearance_attributes" AS (SELECT w.appearance_id, w.keeper, ea.element_id, ea.slot, ea.attribute, ea.value, ea.item, ea.position
      FROM (
        SELECT id AS appearance_id, false AS keeper, combination_id FROM appearances
        UNION ALL
        SELECT appearance_id, true, combination_id FROM appearance_keepers
      ) w
      JOIN combination_elements ce ON ce.combination_id = w.combination_id
      JOIN element_attributes ea ON ea.element_id = ce.element_id
      WHERE CASE WHEN ea.token_id IS NOT NULL THEN EXISTS (
        SELECT 1 FROM appearance_tokens t
        WHERE t.appearance_id = w.appearance_id AND t.keeper = w.keeper AND t.slot = ea.slot AND t.token_id = ea.token_id
      ) ELSE NOT EXISTS (
        SELECT 1 FROM appearance_tokens t
        JOIN element_attributes o ON o.element_id = ea.element_id AND o.token_id = t.token_id
        JOIN attributes ao ON ao.slot = o.slot AND ao.key = o.attribute
        JOIN attributes a ON a.slot = ea.slot AND a.key = ea.attribute AND a.group_key = ao.group_key
        WHERE t.appearance_id = w.appearance_id AND t.keeper = w.keeper AND t.slot = ea.slot
      ) END
      UNION ALL
      SELECT t.appearance_id, t.keeper, ce.element_id, t.slot, v.attribute, v.value, 0::smallint, 1::smallint
      FROM appearance_tokens t
      JOIN tokens k ON k.id = t.token_id AND k.scope = 'patch'
      JOIN attribute_values v ON v.slot = t.slot AND v.attribute = 'patch' AND v.value = k.token
      JOIN appearances a ON a.id = t.appearance_id
      LEFT JOIN appearance_keepers g ON g.appearance_id = t.appearance_id
      JOIN combination_elements ce ON ce.slot = t.slot
        AND ce.combination_id = CASE WHEN t.keeper THEN g.combination_id ELSE a.combination_id END);--> statement-breakpoint
CREATE VIEW "public"."appearance_names" AS (SELECT a.id AS appearance_id, a.team_id, COALESCE(n.name, t.display_name, t.name) AS name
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
          AND COALESCE(n.last_season, s.year_start - sp.spring::int));--> statement-breakpoint
CREATE VIEW "public"."appearance_numbers" AS (SELECT a.id AS appearance_id, r.id AS rule_id, r.number, r.player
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
      ) r);--> statement-breakpoint
CREATE VIEW "public"."combination_pictures" AS (SELECT DISTINCT ON (ap.combination_id, ap.with_combination_id, ap.view)
             ap.combination_id, ap.with_combination_id, ap.view, ap.picture_id, count(*)::int AS games
      FROM appearance_pictures ap
      JOIN appearances a ON a.id = ap.appearance_id
      JOIN games g ON g.id = a.game_id
      LEFT JOIN appearance_keepers k ON k.appearance_id = a.id
      WHERE ap.combination_id = CASE WHEN ap.keeper THEN k.combination_id ELSE a.combination_id END
        AND (ap.with_combination_id IS NULL OR ap.with_combination_id = k.combination_id)
      GROUP BY ap.combination_id, ap.with_combination_id, ap.view, ap.picture_id
      ORDER BY ap.combination_id, ap.with_combination_id, ap.view, count(*) DESC, min(g.played_on), ap.picture_id);--> statement-breakpoint
CREATE VIEW "public"."game_pictures" AS (SELECT w.appearance_id, w.keeper, c.view, COALESCE(ap.picture_id, c.picture_id) AS picture_id,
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
        AND ap.with_combination_id IS NOT DISTINCT FROM c.with_combination_id);--> statement-breakpoint
CREATE VIEW "public"."game_venues" AS (SELECT g.id AS game_id, v.id AS venue_id, COALESCE(n.name, v.display_name, v.name) AS name
      FROM games g
      JOIN venues v ON v.id = g.venue_id
      LEFT JOIN venue_names n ON n.venue_id = v.id
        AND g.played_on BETWEEN COALESCE(n.first_date, g.played_on) AND COALESCE(n.last_date, g.played_on));--> statement-breakpoint
CREATE VIEW "public"."program_conferences" AS (WITH named AS (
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
        AND COALESCE(n.last_year + s.spring::int, 32767) >= m.year_start);--> statement-breakpoint
CREATE VIEW "public"."current_conferences" AS (SELECT p.id AS program_id, p.team_id, p.sport,
        CASE WHEN p.discontinued THEN 'discontinued' WHEN c.known THEN 'active' ELSE 'unknown' END AS status,
        c.conference_id, CASE WHEN c.known THEN c.name END AS name, c.short_name, c.division, c.unconfirmed_reason,
        p.last_season
      FROM programs p
      JOIN teams t ON t.id = p.team_id AND NOT t.mshs
      JOIN sports s ON s.slug = p.sport
      LEFT JOIN program_conferences c ON c.program_id = p.id AND NOT p.discontinued
        AND EXTRACT(YEAR FROM now() - interval '6 months')::int + s.spring::int
          BETWEEN c.year_start AND COALESCE(c.year_end, 32767));--> statement-breakpoint
CREATE VIEW "public"."program_level_names" AS (SELECT l.program_id, p.team_id, p.sport, l.level, n.name, n.short_name,
        GREATEST(l.year_start, n.first_year) AS year_start, LEAST(l.year_end, n.last_year) AS year_end
      FROM program_levels l
      JOIN programs p ON p.id = l.program_id
      LEFT JOIN level_names n ON n.level = l.level
        AND COALESCE(n.first_year, 0) <= COALESCE(l.year_end, 32767)
        AND COALESCE(n.last_year, 32767) >= l.year_start);
