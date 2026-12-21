ALTER TABLE "games" ADD COLUMN "scheduled_innings" smallint;--> statement-breakpoint
ALTER TABLE "games" ADD CONSTRAINT "scheduled_innings_positive" CHECK ("games"."scheduled_innings" > 0);