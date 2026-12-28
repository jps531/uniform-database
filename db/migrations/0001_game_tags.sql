CREATE TABLE "appearance_tags" (
	"appearance_id" integer NOT NULL,
	"tag_id" integer NOT NULL,
	"source" "tag_source" NOT NULL,
	CONSTRAINT "appearance_tags_appearance_id_tag_id_pk" PRIMARY KEY("appearance_id","tag_id")
);
--> statement-breakpoint
ALTER TABLE "game_tags" DISABLE ROW LEVEL SECURITY;--> statement-breakpoint
DROP TABLE "game_tags" CASCADE;--> statement-breakpoint
ALTER TABLE "tags" ALTER COLUMN "description" SET NOT NULL;--> statement-breakpoint
ALTER TABLE "tags" ADD COLUMN "high_school_label" text;--> statement-breakpoint
ALTER TABLE "tags" ADD COLUMN "group_name" text NOT NULL;--> statement-breakpoint
ALTER TABLE "tags" ADD COLUMN "position" smallint NOT NULL;--> statement-breakpoint
ALTER TABLE "appearance_tags" ADD CONSTRAINT "appearance_tags_appearance_id_appearances_id_fk" FOREIGN KEY ("appearance_id") REFERENCES "public"."appearances"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "appearance_tags" ADD CONSTRAINT "appearance_tags_tag_id_tags_id_fk" FOREIGN KEY ("tag_id") REFERENCES "public"."tags"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
CREATE INDEX "appearance_tags_tag_id_index" ON "appearance_tags" USING btree ("tag_id");--> statement-breakpoint
CREATE VIEW "public"."same_day_appearances" AS (SELECT a.id AS appearance_id, b.id AS other_appearance_id, a.team_id, g.played_on,
             a.side = 'home' AND b.side = 'home' AND NOT g.neutral_site AND NOT h.neutral_site AS both_home
      FROM appearances a
      JOIN games g ON g.id = a.game_id
      JOIN games h ON h.played_on = g.played_on AND h.sport <> g.sport
      JOIN appearances b ON b.game_id = h.id AND b.team_id = a.team_id
      WHERE a.season_id IS NOT NULL AND b.season_id IS NOT NULL
        AND g.status <> 'cancelled' AND h.status <> 'cancelled' AND g.played AND h.played);