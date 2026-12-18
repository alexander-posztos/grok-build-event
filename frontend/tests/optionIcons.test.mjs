import test from "node:test";
import assert from "node:assert/strict";
import { iconFor } from "../src/optionIcons.ts";

test("options get a symbol from their name, and a monogram otherwise", () => {
  assert.equal(iconFor("PostgreSQL"), "database");
  assert.equal(iconFor("SQLite"), "file");
  assert.equal(iconFor("Postgres on AWS"), "database");
  assert.equal(iconFor("Fly.io"), "cloud");
  assert.equal(iconFor("Self-hosted VPS"), "server");
  assert.equal(iconFor("iOS app"), "phone");
  assert.equal(iconFor("Hire a contractor"), "person");
  assert.equal(iconFor("Zebra"), "monogram");
});
