CREATE TABLE "appearance_drawings" (
	"appearance_id" integer NOT NULL,
	"keeper" boolean DEFAULT false NOT NULL,
	"slot" "slot" NOT NULL,
	"viewpoint" "viewpoint" NOT NULL,
	"file_id" integer NOT NULL,
	CONSTRAINT "appearance_drawings_appearance_id_keeper_slot_viewpoint_pk" PRIMARY KEY("appearance_id","keeper","slot","viewpoint")
);
--> statement-breakpoint
CREATE TABLE "element_attribute_files" (
	"label_id" integer NOT NULL,
	"file_id" integer NOT NULL,
	CONSTRAINT "element_attribute_files_label_id_file_id_pk" PRIMARY KEY("label_id","file_id")
);
--> statement-breakpoint
DROP VIEW "public"."appearance_attributes";--> statement-breakpoint
ALTER TABLE "element_attributes" ADD COLUMN "by_drawing" boolean DEFAULT false NOT NULL;--> statement-breakpoint
ALTER TABLE "appearance_drawings" ADD CONSTRAINT "appearance_drawings_appearance_id_appearances_id_fk" FOREIGN KEY ("appearance_id") REFERENCES "public"."appearances"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "appearance_drawings" ADD CONSTRAINT "appearance_drawings_file_id_element_files_id_fk" FOREIGN KEY ("file_id") REFERENCES "public"."element_files"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "element_attribute_files" ADD CONSTRAINT "element_attribute_files_label_id_element_attributes_id_fk" FOREIGN KEY ("label_id") REFERENCES "public"."element_attributes"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "element_attribute_files" ADD CONSTRAINT "element_attribute_files_file_id_element_files_id_fk" FOREIGN KEY ("file_id") REFERENCES "public"."element_files"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
CREATE INDEX "appearance_drawings_file_id_index" ON "appearance_drawings" USING btree ("file_id");--> statement-breakpoint
CREATE INDEX "element_attribute_files_file_id_index" ON "element_attribute_files" USING btree ("file_id");--> statement-breakpoint
CREATE VIEW "public"."appearance_attributes" AS (SELECT w.appearance_id, w.keeper, ea.element_id, ea.slot, ea.attribute, ea.value, ea.item, ea.position
      FROM (
        SELECT id AS appearance_id, false AS keeper, combination_id FROM appearances
        UNION ALL
        SELECT appearance_id, true, combination_id FROM appearance_keepers
      ) w
      JOIN combination_elements ce ON ce.combination_id = w.combination_id
      JOIN element_attributes ea ON ea.element_id = ce.element_id
      WHERE (NOT ea.by_drawing OR EXISTS (
        SELECT 1 FROM element_attribute_files ef JOIN appearance_drawings d ON d.file_id = ef.file_id
        WHERE ef.label_id = ea.id AND d.appearance_id = w.appearance_id AND d.keeper = w.keeper
      )) AND CASE WHEN ea.token_id IS NOT NULL THEN EXISTS (
        SELECT 1 FROM appearance_tokens t
        WHERE t.appearance_id = w.appearance_id AND t.keeper = w.keeper AND t.slot = ea.slot AND t.token_id = ea.token_id
      ) ELSE NOT EXISTS (
        SELECT 1 FROM appearance_tokens t
        JOIN element_attributes o ON o.element_id = ea.element_id AND o.token_id = t.token_id
        JOIN attributes ao ON ao.slot = o.slot AND ao.key = o.attribute
        JOIN attributes a ON a.slot = ea.slot AND a.key = ea.attribute AND a.group_key = ao.group_key
        WHERE t.appearance_id = w.appearance_id AND t.keeper = w.keeper AND t.slot = ea.slot
      ) END
      UNION ALL
      SELECT t.appearance_id, t.keeper, ce.element_id, t.slot, v.attribute, v.value, 0::smallint, 1::smallint
      FROM appearance_tokens t
      JOIN tokens k ON k.id = t.token_id AND k.scope = 'patch'
      JOIN attribute_values v ON v.slot = t.slot AND v.attribute = 'patch' AND v.value = k.token
      JOIN appearances a ON a.id = t.appearance_id
      LEFT JOIN appearance_keepers g ON g.appearance_id = t.appearance_id
      JOIN combination_elements ce ON ce.slot = t.slot
        AND ce.combination_id = CASE WHEN t.keeper THEN g.combination_id ELSE a.combination_id END);