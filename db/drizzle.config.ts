import { defineConfig } from "drizzle-kit";

/** Migrations are generated from schema.ts into migrations/; see docs/schema.md. */
export default defineConfig({
  dialect: "postgresql",
  schema: "./schema.ts",
  out: "./migrations",
  casing: "snake_case",
  dbCredentials: { url: process.env.DATABASE_URL ?? "" },
});
