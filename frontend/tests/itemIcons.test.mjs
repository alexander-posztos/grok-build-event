import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { iconFor, iconSkeletons } from "../src/itemIcons.ts";

test("options get a symbol from their name, and a monogram otherwise", () => {
  assert.equal(iconFor("PostgreSQL"), "database");
  assert.equal(iconFor("SQLite"), "doc");
  assert.equal(iconFor("Postgres on AWS"), "database");
  assert.equal(iconFor("Fly.io"), "cloud");
  assert.equal(iconFor("Self-hosted VPS"), "server");
  assert.equal(iconFor("iOS app"), "mobile");
  assert.equal(iconFor("Hire a contractor"), "user");
  assert.equal(iconFor("Zebra"), "monogram");
});

test("every icon the backend accepts has its own symbol inside the 40px slot", () => {
  const board = readFileSync(new URL("../../backend/board.py", import.meta.url), "utf8");
  const names = [...board.match(/VALID_ICONS = \{([^}]*)\}/)[1].matchAll(/"(\w+)"/g)].map((m) => m[1]);
  assert.equal(names.length, 14);
  const fallback = JSON.stringify(iconSkeletons("monogram", "Zebra", 0, 0, "#000", "i", {}));
  for (const name of names) {
    const parts = iconSkeletons(name, "Zebra", 0, 0, "#000", "i", {});
    assert.notEqual(JSON.stringify(parts), fallback, name);
    for (const p of parts) {
      const xs = p.points ? p.points.map(([x]) => p.x + x) : [p.x, p.x + (p.width ?? 0)];
      const ys = p.points ? p.points.map(([, y]) => p.y + y) : [p.y, p.y + (p.height ?? 0)];
      assert.ok(Math.min(...xs, ...ys) >= 0 && Math.max(...xs, ...ys) <= 40, name);
    }
  }
});
