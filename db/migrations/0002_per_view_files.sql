CREATE TABLE "combination_files" (
	"combination_id" integer NOT NULL,
	"slot" "slot" NOT NULL,
	"viewpoint" "viewpoint" NOT NULL,
	"file_id" integer NOT NULL,
	CONSTRAINT "combination_files_combination_id_slot_viewpoint_pk" PRIMARY KEY("combination_id","slot","viewpoint")
);
--> statement-breakpoint
ALTER TABLE "combination_files" ADD CONSTRAINT "combination_files_combination_id_combinations_id_fk" FOREIGN KEY ("combination_id") REFERENCES "public"."combinations"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "combination_files" ADD CONSTRAINT "combination_files_file_id_element_files_id_fk" FOREIGN KEY ("file_id") REFERENCES "public"."element_files"("id") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
CREATE INDEX "combination_files_file_id_index" ON "combination_files" USING btree ("file_id");--> statement-breakpoint
-- Hand-ordered after generation: a combination's single file moves to its view, then the column goes.
INSERT INTO "combination_files" ("combination_id", "slot", "viewpoint", "file_id")
	SELECT ce."combination_id", ce."slot", f."viewpoint", ce."file_id"
	FROM "combination_elements" ce JOIN "element_files" f ON f."id" = ce."file_id";--> statement-breakpoint
ALTER TABLE "combination_elements" DROP CONSTRAINT "combination_elements_file_id_element_files_id_fk";--> statement-breakpoint
ALTER TABLE "combination_elements" DROP COLUMN "file_id";--> statement-breakpoint
-- The column is added and filled from each file's own view before it becomes part of the key.
ALTER TABLE "appearance_files" ADD COLUMN "viewpoint" "viewpoint";--> statement-breakpoint
UPDATE "appearance_files" af SET "viewpoint" = f."viewpoint" FROM "element_files" f WHERE f."id" = af."file_id";--> statement-breakpoint
ALTER TABLE "appearance_files" ALTER COLUMN "viewpoint" SET NOT NULL;--> statement-breakpoint
ALTER TABLE "appearance_files" DROP CONSTRAINT "appearance_files_appearance_id_slot_pk";--> statement-breakpoint
ALTER TABLE "appearance_files" ADD CONSTRAINT "appearance_files_appearance_id_slot_viewpoint_pk" PRIMARY KEY("appearance_id","slot","viewpoint");
