-- Custom SQL migration file, put your code below! --
-- A game's two appearances may swap sides (a correction that makes the away
-- team the home team): checking one-home-one-away at the end of the
-- transaction, when asked, lets a load swap them in place, keeping what
-- each team wore. Drizzle can't declare a deferrable constraint, so this is
-- hand-written; schema.ts notes it.
ALTER TABLE "appearances" DROP CONSTRAINT "appearances_gameId_side_unique";--> statement-breakpoint
ALTER TABLE "appearances" ADD CONSTRAINT "appearances_gameId_side_unique" UNIQUE("game_id","side") DEFERRABLE INITIALLY IMMEDIATE;
