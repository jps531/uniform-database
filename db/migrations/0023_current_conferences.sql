ALTER TABLE "programs" ADD COLUMN "discontinued" boolean DEFAULT false NOT NULL;--> statement-breakpoint
ALTER TABLE "programs" ADD COLUMN "last_season" smallint;--> statement-breakpoint
ALTER TABLE "programs" ADD CONSTRAINT "program_last_season" CHECK ("programs"."last_season" IS NULL OR "programs"."discontinued");--> statement-breakpoint
CREATE VIEW "public"."current_conferences" AS (SELECT p.id AS program_id, p.team_id, p.sport,
        CASE WHEN p.discontinued THEN 'discontinued' WHEN c.known THEN 'active' ELSE 'unknown' END AS status,
        c.conference_id, CASE WHEN c.known THEN c.name END AS name, c.short_name, c.division, c.unconfirmed_reason,
        p.last_season
      FROM programs p
      JOIN teams t ON t.id = p.team_id AND NOT t.mshs
      JOIN sports s ON s.slug = p.sport
      LEFT JOIN program_conferences c ON c.program_id = p.id AND NOT p.discontinued
        AND EXTRACT(YEAR FROM now() - interval '6 months')::int + s.spring::int
          BETWEEN c.year_start AND COALESCE(c.year_end, 32767));