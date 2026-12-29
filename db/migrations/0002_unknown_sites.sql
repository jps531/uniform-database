DROP VIEW "public"."same_day_appearances";--> statement-breakpoint
ALTER TABLE "games" ALTER COLUMN "neutral_site" DROP NOT NULL;--> statement-breakpoint
CREATE VIEW "public"."same_day_appearances" AS (SELECT a.id AS appearance_id, b.id AS other_appearance_id, a.team_id, g.played_on,
             a.side = 'home' AND b.side = 'home'
             AND g.neutral_site IS FALSE AND h.neutral_site IS FALSE AS both_home
      FROM appearances a
      JOIN games g ON g.id = a.game_id
      JOIN games h ON h.played_on = g.played_on AND h.sport <> g.sport
      JOIN appearances b ON b.game_id = h.id AND b.team_id = a.team_id
      WHERE a.season_id IS NOT NULL AND b.season_id IS NOT NULL
        AND g.status <> 'cancelled' AND h.status <> 'cancelled' AND g.played AND h.played);