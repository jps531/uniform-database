ALTER TABLE "team_names" DROP CONSTRAINT "team_names_team_id_name_pk";--> statement-breakpoint
ALTER TABLE "games" ADD COLUMN "note" text;--> statement-breakpoint
ALTER TABLE "team_names" ADD COLUMN "id" integer PRIMARY KEY NOT NULL GENERATED ALWAYS AS IDENTITY (sequence name "team_names_id_seq" INCREMENT BY 1 MINVALUE 1 MAXVALUE 2147483647 START WITH 1 CACHE 1);--> statement-breakpoint
ALTER TABLE "team_names" ADD CONSTRAINT "team_names_teamId_name_firstSeason_unique" UNIQUE NULLS NOT DISTINCT("team_id","name","first_season");