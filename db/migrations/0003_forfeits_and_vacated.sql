CREATE TYPE "public"."official_result" AS ENUM('win', 'loss', 'tie', 'vacated');--> statement-breakpoint
ALTER TABLE "appearances" ADD COLUMN "official_result" "official_result";--> statement-breakpoint
ALTER TABLE "games" ADD COLUMN "played" boolean DEFAULT true NOT NULL;--> statement-breakpoint
ALTER TABLE "games" ADD COLUMN "ruling" text;--> statement-breakpoint
ALTER TABLE "games" ADD CONSTRAINT "unplayed_is_forfeit" CHECK ("games"."played" OR "games"."forfeit");