CREATE TABLE "team_names" (
	"team_id" integer NOT NULL,
	"name" text NOT NULL,
	"first_season" smallint,
	"last_season" smallint,
	CONSTRAINT "team_names_team_id_name_pk" PRIMARY KEY("team_id","name"),
	CONSTRAINT "team_name_span" CHECK (num_nonnulls("team_names"."first_season", "team_names"."last_season") > 0),
	CONSTRAINT "team_name_order" CHECK ("team_names"."last_season" IS NULL OR "team_names"."first_season" IS NULL OR "team_names"."first_season" <= "team_names"."last_season")
);
--> statement-breakpoint
ALTER TABLE "team_names" ADD CONSTRAINT "team_names_team_id_teams_id_fk" FOREIGN KEY ("team_id") REFERENCES "public"."teams"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
CREATE VIEW "public"."appearance_names" AS (SELECT a.id AS appearance_id, a.team_id, COALESCE(n.name, t.name) AS name
      FROM appearances a
      JOIN teams t ON t.id = a.team_id
      LEFT JOIN seasons s ON s.id = COALESCE(
        a.season_id,
        (SELECT o.season_id FROM appearances o WHERE o.game_id = a.game_id AND o.id <> a.id)
      )
      LEFT JOIN team_names n ON n.team_id = a.team_id
        AND s.year_start BETWEEN COALESCE(n.first_season, s.year_start) AND COALESCE(n.last_season, s.year_start));