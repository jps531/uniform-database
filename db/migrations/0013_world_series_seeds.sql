ALTER TYPE "public"."seed_kind" ADD VALUE 'world_series';--> statement-breakpoint
ALTER TABLE "appearance_seeds" DROP CONSTRAINT "seed_whole_field_has_no_group";--> statement-breakpoint
ALTER TABLE "appearance_seeds" ADD CONSTRAINT "seed_ungrouped_has_no_group" CHECK ("appearance_seeds"."kind" IN ('regional', 'region') OR "appearance_seeds"."group_name" IS NULL);