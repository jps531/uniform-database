ALTER TABLE "games" ADD COLUMN "innings" smallint;--> statement-breakpoint
ALTER TABLE "games" ADD CONSTRAINT "innings_positive" CHECK ("games"."innings" > 0);