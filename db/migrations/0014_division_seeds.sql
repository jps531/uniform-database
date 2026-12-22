ALTER TYPE "public"."seed_kind" ADD VALUE 'division';--> statement-breakpoint
ALTER TABLE "appearance_seeds" DROP CONSTRAINT "seed_region_named";--> statement-breakpoint
ALTER TABLE "appearance_seeds" DROP CONSTRAINT "seed_ungrouped_has_no_group";--> statement-breakpoint
ALTER TABLE "appearance_seeds" ADD CONSTRAINT "seed_group_named" CHECK ("appearance_seeds"."kind"::text NOT IN ('region', 'division') OR "appearance_seeds"."group_name" IS NOT NULL);--> statement-breakpoint
ALTER TABLE "appearance_seeds" ADD CONSTRAINT "seed_ungrouped_has_no_group" CHECK ("appearance_seeds"."kind"::text IN ('regional', 'region', 'division') OR "appearance_seeds"."group_name" IS NULL);