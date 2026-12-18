CREATE TYPE "public"."game_status" AS ENUM('scheduled', 'final', 'suspended', 'cancelled');--> statement-breakpoint
CREATE TYPE "public"."level" AS ENUM('college', 'juco', 'high_school');--> statement-breakpoint
CREATE TYPE "public"."logo_treatment" AS ENUM('standard', 'inverse');--> statement-breakpoint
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
	"slot" "slot" NOT NULL,
	"file_id" integer NOT NULL,
	CONSTRAINT "appearance_files_appearance_id_slot_pk" PRIMARY KEY("appearance_id","slot")
);
--> statement-breakpoint
CREATE TABLE "appearance_tokens" (
	"appearance_id" integer NOT NULL,
	"slot" "slot" NOT NULL,
	"token_id" integer NOT NULL,
	CONSTRAINT "appearance_tokens_appearance_id_slot_token_id_pk" PRIMARY KEY("appearance_id","slot","token_id")
);
--> statement-breakpoint
CREATE TABLE "appearances" (
	"id" integer PRIMARY KEY GENERATED ALWAYS AS IDENTITY (sequence name "appearances_id_seq" INCREMENT BY 1 MINVALUE 1 MAXVALUE 2147483647 START WITH 1 CACHE 1),
	"game_id" integer NOT NULL,
	"team_id" integer NOT NULL,
	"side" "side" NOT NULL,
	"score" smallint,
	"combination_id" integer,
	"season_id" integer,
	"coach_ordinal" smallint,
	CONSTRAINT "appearances_gameId_teamId_unique" UNIQUE("game_id","team_id"),
	CONSTRAINT "appearances_gameId_side_unique" UNIQUE("game_id","side"),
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
	"file_id" integer,
	CONSTRAINT "combination_elements_combination_id_slot_pk" PRIMARY KEY("combination_id","slot")
);
--> statement-breakpoint
CREATE TABLE "combinations" (
	"id" integer PRIMARY KEY GENERATED ALWAYS AS IDENTITY (sequence name "combinations_id_seq" INCREMENT BY 1 MINVALUE 1 MAXVALUE 2147483647 START WITH 1 CACHE 1),
	"program_id" integer NOT NULL,
	"name" text
);
--> statement-breakpoint
CREATE TABLE "conference_memberships" (
	"program_id" integer NOT NULL,
	"conference_id" integer NOT NULL,
	"year_start" smallint NOT NULL,
	"year_end" smallint,
	"division" text,
	CONSTRAINT "conference_memberships_program_id_year_start_pk" PRIMARY KEY("program_id","year_start"),
	CONSTRAINT "membership_span" CHECK ("conference_memberships"."year_end" IS NULL OR "conference_memberships"."year_end" >= "conference_memberships"."year_start")
);
--> statement-breakpoint
CREATE TABLE "conferences" (
	"id" integer PRIMARY KEY GENERATED ALWAYS AS IDENTITY (sequence name "conferences_id_seq" INCREMENT BY 1 MINVALUE 1 MAXVALUE 2147483647 START WITH 1 CACHE 1),
	"name" text NOT NULL,
	"short_name" text,
	CONSTRAINT "conferences_name_unique" UNIQUE("name")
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
	CONSTRAINT "elements_programId_slot_name_unique" UNIQUE("program_id","slot","name")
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
	"event" text,
	"sub_event" text,
	"round" text,
	"source" text NOT NULL,
	"engine_game_id" text,
	CONSTRAINT "games_engineGameId_unique" UNIQUE("engine_game_id"),
	CONSTRAINT "game_of_day" CHECK ("games"."game_of_day" IN (1, 2)),
	CONSTRAINT "forfeit_is_final" CHECK (NOT "games"."forfeit" OR "games"."status" = 'final')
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
CREATE TABLE "programs" (
	"id" integer PRIMARY KEY GENERATED ALWAYS AS IDENTITY (sequence name "programs_id_seq" INCREMENT BY 1 MINVALUE 1 MAXVALUE 2147483647 START WITH 1 CACHE 1),
	"team_id" integer NOT NULL,
	"sport" text NOT NULL,
	CONSTRAINT "programs_teamId_sport_unique" UNIQUE("team_id","sport")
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
CREATE TABLE "venues" (
	"id" integer PRIMARY KEY GENERATED ALWAYS AS IDENTITY (sequence name "venues_id_seq" INCREMENT BY 1 MINVALUE 1 MAXVALUE 2147483647 START WITH 1 CACHE 1),
	"name" text NOT NULL,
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
ALTER TABLE "appearance_tokens" ADD CONSTRAINT "appearance_tokens_appearance_id_appearances_id_fk" FOREIGN KEY ("appearance_id") REFERENCES "public"."appearances"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "appearance_tokens" ADD CONSTRAINT "appearance_tokens_token_id_tokens_id_fk" FOREIGN KEY ("token_id") REFERENCES "public"."tokens"("id") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "appearances" ADD CONSTRAINT "appearances_game_id_games_id_fk" FOREIGN KEY ("game_id") REFERENCES "public"."games"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "appearances" ADD CONSTRAINT "appearances_team_id_teams_id_fk" FOREIGN KEY ("team_id") REFERENCES "public"."teams"("id") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "appearances" ADD CONSTRAINT "appearances_combination_id_combinations_id_fk" FOREIGN KEY ("combination_id") REFERENCES "public"."combinations"("id") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "appearances" ADD CONSTRAINT "appearances_season_id_seasons_id_fk" FOREIGN KEY ("season_id") REFERENCES "public"."seasons"("id") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "appearances" ADD CONSTRAINT "appearances_coach_fk" FOREIGN KEY ("season_id","coach_ordinal") REFERENCES "public"."season_coaches"("season_id","ordinal") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "combination_elements" ADD CONSTRAINT "combination_elements_combination_id_combinations_id_fk" FOREIGN KEY ("combination_id") REFERENCES "public"."combinations"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "combination_elements" ADD CONSTRAINT "combination_elements_element_id_elements_id_fk" FOREIGN KEY ("element_id") REFERENCES "public"."elements"("id") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "combination_elements" ADD CONSTRAINT "combination_elements_file_id_element_files_id_fk" FOREIGN KEY ("file_id") REFERENCES "public"."element_files"("id") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "combinations" ADD CONSTRAINT "combinations_program_id_programs_id_fk" FOREIGN KEY ("program_id") REFERENCES "public"."programs"("id") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "conference_memberships" ADD CONSTRAINT "conference_memberships_program_id_programs_id_fk" FOREIGN KEY ("program_id") REFERENCES "public"."programs"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "conference_memberships" ADD CONSTRAINT "conference_memberships_conference_id_conferences_id_fk" FOREIGN KEY ("conference_id") REFERENCES "public"."conferences"("id") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "element_file_tokens" ADD CONSTRAINT "element_file_tokens_file_id_element_files_id_fk" FOREIGN KEY ("file_id") REFERENCES "public"."element_files"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "element_file_tokens" ADD CONSTRAINT "element_file_tokens_token_id_tokens_id_fk" FOREIGN KEY ("token_id") REFERENCES "public"."tokens"("id") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "element_files" ADD CONSTRAINT "element_files_element_id_elements_id_fk" FOREIGN KEY ("element_id") REFERENCES "public"."elements"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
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
ALTER TABLE "programs" ADD CONSTRAINT "programs_team_id_teams_id_fk" FOREIGN KEY ("team_id") REFERENCES "public"."teams"("id") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "programs" ADD CONSTRAINT "programs_sport_sports_slug_fk" FOREIGN KEY ("sport") REFERENCES "public"."sports"("slug") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "season_coaches" ADD CONSTRAINT "season_coaches_season_id_seasons_id_fk" FOREIGN KEY ("season_id") REFERENCES "public"."seasons"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "season_coaches" ADD CONSTRAINT "season_coaches_coach_id_coaches_id_fk" FOREIGN KEY ("coach_id") REFERENCES "public"."coaches"("id") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "seasons" ADD CONSTRAINT "seasons_program_id_programs_id_fk" FOREIGN KEY ("program_id") REFERENCES "public"."programs"("id") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "team_aliases" ADD CONSTRAINT "team_aliases_team_id_teams_id_fk" FOREIGN KEY ("team_id") REFERENCES "public"."teams"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "tokens" ADD CONSTRAINT "tokens_sport_sports_slug_fk" FOREIGN KEY ("sport") REFERENCES "public"."sports"("slug") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "venues" ADD CONSTRAINT "venues_home_team_id_teams_id_fk" FOREIGN KEY ("home_team_id") REFERENCES "public"."teams"("id") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
CREATE INDEX "appearance_tokens_token_id_index" ON "appearance_tokens" USING btree ("token_id");--> statement-breakpoint
CREATE INDEX "appearances_combination_id_index" ON "appearances" USING btree ("combination_id");--> statement-breakpoint
CREATE INDEX "appearances_season_id_index" ON "appearances" USING btree ("season_id");--> statement-breakpoint
CREATE INDEX "combination_elements_element_id_index" ON "combination_elements" USING btree ("element_id");--> statement-breakpoint
CREATE INDEX "element_files_element_id_viewpoint_index" ON "element_files" USING btree ("element_id","viewpoint");--> statement-breakpoint
CREATE INDEX "game_tags_tag_id_index" ON "game_tags" USING btree ("tag_id");--> statement-breakpoint
CREATE INDEX "games_played_on_index" ON "games" USING btree ("played_on");--> statement-breakpoint
CREATE INDEX "season_coaches_coach_id_index" ON "season_coaches" USING btree ("coach_id");--> statement-breakpoint
CREATE INDEX "team_aliases_alias_index" ON "team_aliases" USING btree ("alias");