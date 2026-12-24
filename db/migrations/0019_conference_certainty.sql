DROP VIEW "public"."program_conferences";--> statement-breakpoint
ALTER TABLE "conference_memberships" ADD COLUMN "known" boolean DEFAULT true NOT NULL;--> statement-breakpoint
ALTER TABLE "conference_memberships" ADD COLUMN "unconfirmed_reason" text;--> statement-breakpoint
ALTER TABLE "conference_memberships" ADD CONSTRAINT "membership_unknown" CHECK ("conference_memberships"."known" OR num_nonnulls("conference_memberships"."conference_id", "conference_memberships"."unconfirmed_reason") = 0);--> statement-breakpoint
ALTER TABLE "conference_memberships" ADD CONSTRAINT "membership_unconfirmed_reason_not_empty" CHECK ("conference_memberships"."unconfirmed_reason" <> '');--> statement-breakpoint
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
        AND COALESCE(n.last_year + s.spring::int, 32767) >= m.year_start);