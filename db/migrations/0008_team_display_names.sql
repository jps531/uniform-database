DROP VIEW "public"."appearance_names";--> statement-breakpoint
CREATE VIEW "public"."appearance_names" AS (SELECT a.id AS appearance_id, a.team_id, COALESCE(n.name, t.display_name, t.name) AS name
      FROM appearances a
      JOIN teams t ON t.id = a.team_id
      LEFT JOIN seasons s ON s.id = COALESCE(
        a.season_id,
        (SELECT o.season_id FROM appearances o WHERE o.game_id = a.game_id AND o.id <> a.id)
      )
      LEFT JOIN team_names n ON n.team_id = a.team_id
        AND s.year_start BETWEEN COALESCE(n.first_season, s.year_start) AND COALESCE(n.last_season, s.year_start));