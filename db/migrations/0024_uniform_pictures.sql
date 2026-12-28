CREATE TABLE "appearance_pictures" (
	"appearance_id" integer NOT NULL,
	"keeper" boolean DEFAULT false NOT NULL,
	"view" text NOT NULL,
	"combination_id" integer NOT NULL,
	"with_combination_id" integer,
	"picture_id" integer NOT NULL,
	CONSTRAINT "appearance_pictures_appearance_id_keeper_view_pk" PRIMARY KEY("appearance_id","keeper","view"),
	CONSTRAINT "keeper_alone" CHECK (NOT "appearance_pictures"."keeper" OR "appearance_pictures"."with_combination_id" IS NULL)
);
--> statement-breakpoint
CREATE TABLE "element_pictures" (
	"id" integer PRIMARY KEY GENERATED ALWAYS AS IDENTITY (sequence name "element_pictures_id_seq" INCREMENT BY 1 MINVALUE 1 MAXVALUE 2147483647 START WITH 1 CACHE 1),
	"element_id" integer NOT NULL,
	"file_id" integer,
	"picture_id" integer NOT NULL,
	CONSTRAINT "element_pictures_elementId_fileId_unique" UNIQUE NULLS NOT DISTINCT("element_id","file_id")
);
--> statement-breakpoint
CREATE TABLE "pictures" (
	"id" integer PRIMARY KEY GENERATED ALWAYS AS IDENTITY (sequence name "pictures_id_seq" INCREMENT BY 1 MINVALUE 1 MAXVALUE 2147483647 START WITH 1 CACHE 1),
	"program_id" integer NOT NULL,
	"view" text NOT NULL,
	"fingerprint" text NOT NULL,
	"width" integer NOT NULL,
	"height" integer NOT NULL,
	"image_prefix" text NOT NULL,
	"unused_since" date,
	CONSTRAINT "pictures_imagePrefix_unique" UNIQUE("image_prefix"),
	CONSTRAINT "pictures_programId_view_fingerprint_unique" UNIQUE("program_id","view","fingerprint"),
	CONSTRAINT "pictures_id_view_unique" UNIQUE("id","view"),
	CONSTRAINT "picture_fingerprint" CHECK ("pictures"."fingerprint" ~ '^[0-9a-f]{16}$'),
	CONSTRAINT "picture_size" CHECK ("pictures"."width" > 0 AND "pictures"."height" > 0),
	CONSTRAINT "picture_prefix" CHECK ("pictures"."image_prefix" ~ '^[^/].*/$')
);
--> statement-breakpoint
ALTER TABLE "appearance_pictures" ADD CONSTRAINT "appearance_pictures_appearance_id_appearances_id_fk" FOREIGN KEY ("appearance_id") REFERENCES "public"."appearances"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "appearance_pictures" ADD CONSTRAINT "appearance_pictures_combination_id_combinations_id_fk" FOREIGN KEY ("combination_id") REFERENCES "public"."combinations"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "appearance_pictures" ADD CONSTRAINT "appearance_pictures_with_combination_id_combinations_id_fk" FOREIGN KEY ("with_combination_id") REFERENCES "public"."combinations"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "appearance_pictures" ADD CONSTRAINT "appearance_pictures_picture_fk" FOREIGN KEY ("picture_id","view") REFERENCES "public"."pictures"("id","view") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "element_pictures" ADD CONSTRAINT "element_pictures_element_id_elements_id_fk" FOREIGN KEY ("element_id") REFERENCES "public"."elements"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "element_pictures" ADD CONSTRAINT "element_pictures_file_id_element_files_id_fk" FOREIGN KEY ("file_id") REFERENCES "public"."element_files"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "element_pictures" ADD CONSTRAINT "element_pictures_picture_id_pictures_id_fk" FOREIGN KEY ("picture_id") REFERENCES "public"."pictures"("id") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "pictures" ADD CONSTRAINT "pictures_program_id_programs_id_fk" FOREIGN KEY ("program_id") REFERENCES "public"."programs"("id") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
CREATE INDEX "appearance_pictures_picture_id_index" ON "appearance_pictures" USING btree ("picture_id");--> statement-breakpoint
CREATE INDEX "appearance_pictures_combination_id_index" ON "appearance_pictures" USING btree ("combination_id");--> statement-breakpoint
CREATE INDEX "appearance_pictures_with_combination_id_index" ON "appearance_pictures" USING btree ("with_combination_id");--> statement-breakpoint
CREATE INDEX "element_pictures_file_id_index" ON "element_pictures" USING btree ("file_id");--> statement-breakpoint
CREATE INDEX "element_pictures_picture_id_index" ON "element_pictures" USING btree ("picture_id");--> statement-breakpoint
CREATE VIEW "public"."combination_pictures" AS (SELECT DISTINCT ON (ap.combination_id, ap.with_combination_id, ap.view)
             ap.combination_id, ap.with_combination_id, ap.view, ap.picture_id, count(*)::int AS games
      FROM appearance_pictures ap
      JOIN appearances a ON a.id = ap.appearance_id
      JOIN games g ON g.id = a.game_id
      LEFT JOIN appearance_keepers k ON k.appearance_id = a.id
      WHERE ap.combination_id = CASE WHEN ap.keeper THEN k.combination_id ELSE a.combination_id END
        AND (ap.with_combination_id IS NULL OR ap.with_combination_id = k.combination_id)
      GROUP BY ap.combination_id, ap.with_combination_id, ap.view, ap.picture_id
      ORDER BY ap.combination_id, ap.with_combination_id, ap.view, count(*) DESC, min(g.played_on), ap.picture_id);--> statement-breakpoint
CREATE VIEW "public"."game_pictures" AS (SELECT w.appearance_id, w.keeper, c.view, COALESCE(ap.picture_id, c.picture_id) AS picture_id,
             ap.picture_id IS NOT NULL AS own
      FROM (
        SELECT a.id AS appearance_id, false AS keeper, a.combination_id, k.combination_id AS with_id
        FROM appearances a LEFT JOIN appearance_keepers k ON k.appearance_id = a.id
        UNION ALL
        SELECT appearance_id, true, combination_id, NULL FROM appearance_keepers
      ) w
      JOIN combination_pictures c ON c.combination_id = w.combination_id
        AND (c.with_combination_id IS NULL OR c.with_combination_id = w.with_id)
      LEFT JOIN appearance_pictures ap ON ap.appearance_id = w.appearance_id AND ap.keeper = w.keeper
        AND ap.view = c.view AND ap.combination_id = c.combination_id
        AND ap.with_combination_id IS NOT DISTINCT FROM c.with_combination_id);