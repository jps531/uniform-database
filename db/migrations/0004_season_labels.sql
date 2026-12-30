DROP VIEW "public"."appearance_attributes";--> statement-breakpoint
ALTER TABLE "element_attributes" ADD COLUMN "first_season" smallint;--> statement-breakpoint
ALTER TABLE "element_attributes" ADD COLUMN "last_season" smallint;--> statement-breakpoint
ALTER TABLE "element_attributes" ADD CONSTRAINT "label_span" CHECK ("element_attributes"."last_season" >= "element_attributes"."first_season");--> statement-breakpoint
CREATE VIEW "public"."appearance_attributes" AS (SELECT w.appearance_id, w.keeper, ea.element_id, ea.slot, ea.attribute, ea.value, ea.item, ea.position
      FROM (
        SELECT a.id AS appearance_id, false AS keeper, a.combination_id, s.year_start AS season
        FROM appearances a LEFT JOIN seasons s ON s.id = a.season_id
        UNION ALL
        SELECT k.appearance_id, true, k.combination_id, s.year_start
        FROM appearance_keepers k JOIN appearances a ON a.id = k.appearance_id LEFT JOIN seasons s ON s.id = a.season_id
      ) w
      JOIN combination_elements ce ON ce.combination_id = w.combination_id
      JOIN element_attributes ea ON ea.element_id = ce.element_id
      WHERE (NOT ea.by_drawing OR EXISTS (
        SELECT 1 FROM element_attribute_files ef JOIN appearance_drawings d ON d.file_id = ef.file_id
        WHERE ef.label_id = ea.id AND d.appearance_id = w.appearance_id AND d.keeper = w.keeper
      )) AND (ea.first_season IS NULL OR w.season >= ea.first_season)
      AND (ea.last_season IS NULL OR w.season <= ea.last_season)
      AND CASE WHEN ea.token_id IS NOT NULL THEN EXISTS (
        SELECT 1 FROM appearance_tokens t
        WHERE t.appearance_id = w.appearance_id AND t.keeper = w.keeper AND t.slot = ea.slot AND t.token_id = ea.token_id
      ) ELSE NOT EXISTS (
        SELECT 1 FROM appearance_tokens t
        JOIN element_attributes o ON o.element_id = ea.element_id AND o.token_id = t.token_id
        JOIN attributes ao ON ao.slot = o.slot AND ao.key = o.attribute
        JOIN attributes a ON a.slot = ea.slot AND a.key = ea.attribute AND a.group_key = ao.group_key
        WHERE t.appearance_id = w.appearance_id AND t.keeper = w.keeper AND t.slot = ea.slot
          AND (o.first_season IS NULL OR w.season >= o.first_season)
          AND (o.last_season IS NULL OR w.season <= o.last_season)
      ) END
      AND NOT (ea.attribute IN ('patch', 'patch_name') AND ea.value IN ('no', 'none') AND EXISTS (
        SELECT 1 FROM appearance_tokens t
        JOIN tokens k ON k.id = t.token_id AND k.scope = 'patch'
        JOIN attribute_values v ON v.slot = t.slot AND v.attribute = 'patch_name' AND v.value = k.token
        WHERE t.appearance_id = w.appearance_id AND t.keeper = w.keeper AND t.slot = ea.slot
      ))
      UNION ALL
      SELECT DISTINCT t.appearance_id, t.keeper, ce.element_id, t.slot, v.attribute, v.value, 0::smallint, 1::smallint
      FROM appearance_tokens t
      JOIN tokens k ON k.id = t.token_id AND k.scope = 'patch'
      JOIN attribute_values v ON v.slot = t.slot AND (v.attribute, v.value) IN (('patch', 'yes'), ('patch_name', k.token))
      JOIN appearances a ON a.id = t.appearance_id
      LEFT JOIN appearance_keepers g ON g.appearance_id = t.appearance_id
      JOIN combination_elements ce ON ce.slot = t.slot
        AND ce.combination_id = CASE WHEN t.keeper THEN g.combination_id ELSE a.combination_id END);