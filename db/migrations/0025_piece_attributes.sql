-- Moved to the top by hand: element_attributes' foreign key needs it, and Drizzle writes it last.
ALTER TABLE "elements" ADD CONSTRAINT "elements_id_slot_unique" UNIQUE("id","slot");--> statement-breakpoint
CREATE TABLE "attribute_values" (
	"slot" "slot" NOT NULL,
	"attribute" text NOT NULL,
	"value" text NOT NULL,
	"label" text NOT NULL,
	"position" smallint NOT NULL,
	CONSTRAINT "attribute_values_slot_attribute_value_pk" PRIMARY KEY("slot","attribute","value")
);
--> statement-breakpoint
CREATE TABLE "attributes" (
	"slot" "slot" NOT NULL,
	"key" text NOT NULL,
	"label" text NOT NULL,
	"group_key" text NOT NULL,
	"value_order" text,
	"position" smallint NOT NULL,
	CONSTRAINT "attributes_slot_key_pk" PRIMARY KEY("slot","key")
);
--> statement-breakpoint
CREATE TABLE "element_attributes" (
	"id" integer PRIMARY KEY GENERATED ALWAYS AS IDENTITY (sequence name "element_attributes_id_seq" INCREMENT BY 1 MINVALUE 1 MAXVALUE 2147483647 START WITH 1 CACHE 1),
	"element_id" integer NOT NULL,
	"slot" "slot" NOT NULL,
	"attribute" text NOT NULL,
	"value" text NOT NULL,
	"token_id" integer,
	"item" smallint DEFAULT 1 NOT NULL,
	"position" smallint DEFAULT 1 NOT NULL,
	CONSTRAINT "element_attributes_place" UNIQUE NULLS NOT DISTINCT("element_id","attribute","token_id","item","position"),
	CONSTRAINT "item_and_position_from_1" CHECK ("element_attributes"."item" >= 1 AND "element_attributes"."position" >= 1)
);
--> statement-breakpoint
ALTER TABLE "attribute_values" ADD CONSTRAINT "attribute_values_slot_attribute_attributes_slot_key_fk" FOREIGN KEY ("slot","attribute") REFERENCES "public"."attributes"("slot","key") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "element_attributes" ADD CONSTRAINT "element_attributes_token_id_tokens_id_fk" FOREIGN KEY ("token_id") REFERENCES "public"."tokens"("id") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "element_attributes" ADD CONSTRAINT "element_attributes_element_id_slot_elements_id_slot_fk" FOREIGN KEY ("element_id","slot") REFERENCES "public"."elements"("id","slot") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "element_attributes" ADD CONSTRAINT "element_attributes_value_fk" FOREIGN KEY ("slot","attribute","value") REFERENCES "public"."attribute_values"("slot","attribute","value") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
CREATE INDEX "element_attributes_slot_attribute_value_index" ON "element_attributes" USING btree ("slot","attribute","value");--> statement-breakpoint
CREATE VIEW "public"."appearance_attributes" AS (SELECT w.appearance_id, w.keeper, ea.element_id, ea.slot, ea.attribute, ea.value, ea.item, ea.position
      FROM (
        SELECT id AS appearance_id, false AS keeper, combination_id FROM appearances
        UNION ALL
        SELECT appearance_id, true, combination_id FROM appearance_keepers
      ) w
      JOIN combination_elements ce ON ce.combination_id = w.combination_id
      JOIN element_attributes ea ON ea.element_id = ce.element_id
      WHERE CASE WHEN ea.token_id IS NOT NULL THEN EXISTS (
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