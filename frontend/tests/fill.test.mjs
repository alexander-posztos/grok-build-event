import test from "node:test";
import assert from "node:assert/strict";
import { STATUS_STYLE, statusStyle } from "../src/theme.ts";

test("a fill replaces only the status background and keeps the status outline", () => {
  for (const status of Object.keys(STATUS_STYLE)) {
    const plain = statusStyle({ status, fill: "" });
    const filled = statusStyle({ status, fill: "#a5d8ff" });
    assert.deepEqual(plain, STATUS_STYLE[status]);
    assert.deepEqual(filled, { ...STATUS_STYLE[status], backgroundColor: "#a5d8ff" });
  }
});
