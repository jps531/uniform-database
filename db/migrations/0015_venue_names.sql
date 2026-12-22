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
ALTER TABLE "venues" ADD COLUMN "display_name" text;--> statement-breakpoint
ALTER TABLE "venue_names" ADD CONSTRAINT "venue_names_venue_id_venues_id_fk" FOREIGN KEY ("venue_id") REFERENCES "public"."venues"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
CREATE VIEW "public"."game_venues" AS (SELECT g.id AS game_id, v.id AS venue_id, COALESCE(n.name, v.display_name, v.name) AS name
      FROM games g
      JOIN venues v ON v.id = g.venue_id
      LEFT JOIN venue_names n ON n.venue_id = v.id
        AND g.played_on BETWEEN COALESCE(n.first_date, g.played_on) AND COALESCE(n.last_date, g.played_on));