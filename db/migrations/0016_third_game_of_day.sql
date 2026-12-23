ALTER TABLE "games" DROP CONSTRAINT "game_of_day";--> statement-breakpoint
ALTER TABLE "games" ADD CONSTRAINT "game_of_day" CHECK ("games"."game_of_day" IN (1, 2, 3));