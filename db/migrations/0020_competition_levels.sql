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
ALTER TABLE "program_levels" ADD CONSTRAINT "program_levels_program_id_programs_id_fk" FOREIGN KEY ("program_id") REFERENCES "public"."programs"("id") ON DELETE cascade ON UPDATE no action;