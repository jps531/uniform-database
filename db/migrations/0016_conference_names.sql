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
ALTER TABLE "conference_memberships" ALTER COLUMN "conference_id" DROP NOT NULL;--> statement-breakpoint
ALTER TABLE "conferences" ADD COLUMN "display_name" text;--> statement-breakpoint
ALTER TABLE "sports" ADD COLUMN "spring" boolean DEFAULT false NOT NULL;--> statement-breakpoint
ALTER TABLE "conference_names" ADD CONSTRAINT "conference_names_conference_id_conferences_id_fk" FOREIGN KEY ("conference_id") REFERENCES "public"."conferences"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "conference_memberships" ADD CONSTRAINT "membership_division" CHECK ("conference_memberships"."division" IS NULL OR "conference_memberships"."conference_id" IS NOT NULL);--> statement-breakpoint
CREATE VIEW "public"."program_conferences" AS (WITH named AS (
        SELECT n.conference_id, n.name, n.short_name, COALESCE(n.first_year, 0) AS first_year, n.last_year
        FROM conference_names n
        UNION ALL
        SELECT c.id, COALESCE(c.display_name, c.name), c.short_name,
          COALESCE((SELECT max(n.last_year) + 1 FROM conference_names n WHERE n.conference_id = c.id), 0), NULL
        FROM conferences c
      )
      SELECT m.program_id, p.team_id, p.sport, m.conference_id, COALESCE(n.name, 'Independent') AS name, n.short_name,
        m.division,
        GREATEST(m.year_start, n.first_year + s.spring::int)::smallint AS year_start,
        LEAST(m.year_end, n.last_year + s.spring::int)::smallint AS year_end
      FROM conference_memberships m
      JOIN programs p ON p.id = m.program_id
      JOIN sports s ON s.slug = p.sport
      LEFT JOIN named n ON n.conference_id = m.conference_id
        AND n.first_year + s.spring::int <= COALESCE(m.year_end, 32767)
        AND COALESCE(n.last_year + s.spring::int, 32767) >= m.year_start);