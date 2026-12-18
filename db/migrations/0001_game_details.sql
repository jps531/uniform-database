ALTER TABLE "games" ADD COLUMN "conference_game" boolean;--> statement-breakpoint
ALTER TABLE "games" ADD COLUMN "overtimes" smallint;--> statement-breakpoint
ALTER TABLE "games" ADD CONSTRAINT "overtimes_not_negative" CHECK ("games"."overtimes" >= 0);