CREATE TABLE "appearance_keepers" (
	"appearance_id" integer PRIMARY KEY NOT NULL,
	"combination_id" integer NOT NULL,
	"number" text,
	"player" text,
	"unconfirmed_reason" text,
	CONSTRAINT "keeper_number_not_empty" CHECK ("appearance_keepers"."number" <> ''),
	CONSTRAINT "keeper_player_needs_number" CHECK ("appearance_keepers"."player" IS NULL OR "appearance_keepers"."number" IS NOT NULL),
	CONSTRAINT "keeper_unconfirmed_reason_not_empty" CHECK ("appearance_keepers"."unconfirmed_reason" <> '')
);
--> statement-breakpoint
ALTER TABLE "appearance_files" ADD COLUMN "keeper" boolean DEFAULT false NOT NULL;--> statement-breakpoint
ALTER TABLE "appearance_tokens" ADD COLUMN "keeper" boolean DEFAULT false NOT NULL;--> statement-breakpoint
ALTER TABLE "appearance_files" DROP CONSTRAINT "appearance_files_appearance_id_slot_viewpoint_pk";--> statement-breakpoint
ALTER TABLE "appearance_tokens" DROP CONSTRAINT "appearance_tokens_appearance_id_slot_token_id_pk";--> statement-breakpoint
ALTER TABLE "appearance_files" ADD CONSTRAINT "appearance_files_appearance_id_keeper_slot_viewpoint_pk" PRIMARY KEY("appearance_id","keeper","slot","viewpoint");--> statement-breakpoint
ALTER TABLE "appearance_tokens" ADD CONSTRAINT "appearance_tokens_appearance_id_keeper_slot_token_id_pk" PRIMARY KEY("appearance_id","keeper","slot","token_id");--> statement-breakpoint
ALTER TABLE "appearance_keepers" ADD CONSTRAINT "appearance_keepers_appearance_id_appearances_id_fk" FOREIGN KEY ("appearance_id") REFERENCES "public"."appearances"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "appearance_keepers" ADD CONSTRAINT "appearance_keepers_combination_id_combinations_id_fk" FOREIGN KEY ("combination_id") REFERENCES "public"."combinations"("id") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
CREATE INDEX "appearance_keepers_combination_id_index" ON "appearance_keepers" USING btree ("combination_id");