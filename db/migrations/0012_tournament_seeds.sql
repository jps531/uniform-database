CREATE TYPE "public"."seed_kind" AS ENUM('tournament', 'national', 'regional', 'region');--> statement-breakpoint
CREATE TABLE "appearance_seeds" (
	"appearance_id" integer NOT NULL,
	"kind" "seed_kind" NOT NULL,
	"seed" smallint NOT NULL,
	"group_name" text,
	CONSTRAINT "appearance_seeds_appearance_id_kind_pk" PRIMARY KEY("appearance_id","kind"),
	CONSTRAINT "seed_positive" CHECK ("appearance_seeds"."seed" > 0),
	CONSTRAINT "seed_group_not_empty" CHECK ("appearance_seeds"."group_name" <> ''),
	CONSTRAINT "seed_region_named" CHECK ("appearance_seeds"."kind" <> 'region' OR "appearance_seeds"."group_name" IS NOT NULL),
	CONSTRAINT "seed_whole_field_has_no_group" CHECK ("appearance_seeds"."kind" NOT IN ('tournament', 'national') OR "appearance_seeds"."group_name" IS NULL)
);
--> statement-breakpoint
ALTER TABLE "appearance_seeds" ADD CONSTRAINT "appearance_seeds_appearance_id_appearances_id_fk" FOREIGN KEY ("appearance_id") REFERENCES "public"."appearances"("id") ON DELETE cascade ON UPDATE no action;