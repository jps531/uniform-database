CREATE TABLE "number_rules" (
	"id" integer PRIMARY KEY GENERATED ALWAYS AS IDENTITY (sequence name "number_rules_id_seq" INCREMENT BY 1 MINVALUE 1 MAXVALUE 2147483647 START WITH 1 CACHE 1),
	"program_id" integer NOT NULL,
	"first_season" smallint,
	"last_season" smallint,
	"element_id" integer,
	"combination_id" integer,
	"appearance_id" integer,
	"number" text NOT NULL,
	"player" text,
	CONSTRAINT "number_rule_number" CHECK ("number_rules"."number" <> ''),
	CONSTRAINT "number_rule_scope" CHECK (num_nonnulls("number_rules"."element_id", "number_rules"."combination_id", "number_rules"."appearance_id") <= 1),
	CONSTRAINT "number_rule_game_has_no_seasons" CHECK ("number_rules"."appearance_id" IS NULL OR num_nonnulls("number_rules"."first_season", "number_rules"."last_season") = 0),
	CONSTRAINT "number_rule_order" CHECK ("number_rules"."first_season" IS NULL OR "number_rules"."last_season" IS NULL OR "number_rules"."first_season" <= "number_rules"."last_season")
);
--> statement-breakpoint
DROP TABLE "combination_files" CASCADE;--> statement-breakpoint
ALTER TABLE "number_rules" ADD CONSTRAINT "number_rules_program_id_programs_id_fk" FOREIGN KEY ("program_id") REFERENCES "public"."programs"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "number_rules" ADD CONSTRAINT "number_rules_element_id_elements_id_fk" FOREIGN KEY ("element_id") REFERENCES "public"."elements"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "number_rules" ADD CONSTRAINT "number_rules_combination_id_combinations_id_fk" FOREIGN KEY ("combination_id") REFERENCES "public"."combinations"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "number_rules" ADD CONSTRAINT "number_rules_appearance_id_appearances_id_fk" FOREIGN KEY ("appearance_id") REFERENCES "public"."appearances"("id") ON DELETE cascade ON UPDATE no action;--> statement-breakpoint
CREATE INDEX "number_rules_program_id_index" ON "number_rules" USING btree ("program_id");--> statement-breakpoint
CREATE VIEW "public"."appearance_numbers" AS (SELECT a.id AS appearance_id, r.id AS rule_id, r.number, r.player
      FROM appearances a
      JOIN combinations c ON c.id = a.combination_id
      LEFT JOIN seasons s ON s.id = a.season_id
      CROSS JOIN LATERAL (
        SELECT r.* FROM number_rules r
        WHERE r.program_id = c.program_id
          AND (r.appearance_id = a.id
            OR r.appearance_id IS NULL
              AND (r.combination_id = c.id
                OR r.combination_id IS NULL
                  AND (r.element_id IS NULL
                    OR r.element_id = (SELECT ce.element_id FROM combination_elements ce
                                       WHERE ce.combination_id = c.id AND ce.slot = 'jersey')))
              AND s.year_start BETWEEN COALESCE(r.first_season, s.year_start) AND COALESCE(r.last_season, s.year_start))
        ORDER BY r.appearance_id IS NOT NULL DESC, r.combination_id IS NOT NULL DESC, r.element_id IS NOT NULL DESC,
                 num_nonnulls(r.first_season, r.last_season) > 0 DESC, r.id
        LIMIT 1
      ) r);