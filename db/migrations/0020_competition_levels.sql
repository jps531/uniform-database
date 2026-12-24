CREATE TYPE "public"."competition_level" AS ENUM('university_division', 'college_division', 'division_1', 'fbs', 'fcs', 'division_2', 'division_3', 'naia', 'juco', 'none');--> statement-breakpoint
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
CREATE TABLE "program_levels" (
	"program_id" integer NOT NULL,
	"year_start" smallint NOT NULL,
	"year_end" smallint,
	"level" "competition_level",
	CONSTRAINT "program_levels_program_id_year_start_pk" PRIMARY KEY("program_id","year_start"),
	CONSTRAINT "program_level_span" CHECK ("program_levels"."year_end" IS NULL OR "program_levels"."year_end" >= "program_levels"."year_start")
);
--> statement-breakpoint
ALTER TABLE "conference_levels" ADD CONSTRAINT "conference_levels_conference_id_conferences_id_fk" FOREIGN KEY ("conference_id") REFERENCES "public"."conferences"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "conference_levels" ADD CONSTRAINT "conference_levels_sport_sports_slug_fk" FOREIGN KEY ("sport") REFERENCES "public"."sports"("slug") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "program_levels" ADD CONSTRAINT "program_levels_program_id_programs_id_fk" FOREIGN KEY ("program_id") REFERENCES "public"."programs"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
CREATE VIEW "public"."program_level_names" AS (SELECT l.program_id, p.team_id, p.sport, l.level, n.name, n.short_name,
        GREATEST(l.year_start, n.first_year) AS year_start, LEAST(l.year_end, n.last_year) AS year_end
      FROM program_levels l
      JOIN programs p ON p.id = l.program_id
      LEFT JOIN level_names n ON n.level = l.level
        AND COALESCE(n.first_year, 0) <= COALESCE(l.year_end, 32767)
        AND COALESCE(n.last_year, 32767) >= l.year_start);