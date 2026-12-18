import test from "node:test";
import assert from "node:assert/strict";
import { cameraTargets } from "../src/autoZoom.ts";

const el = (id, boardItemId, isDeleted = false) => ({ id, isDeleted, customData: boardItemId ? { boardItemId } : undefined });
const scene = [el("a", "n1"), el("a-text", "n1"), el("b", "n2"), el("gone", "n3", true), el("user-drawn")];

test("the camera frames every element of the items an agent call touched", () => {
  assert.deepEqual(cameraTargets(["n1"], scene).map((e) => e.id), ["a", "a-text"]);
  assert.deepEqual(cameraTargets(["n1", "n2"], scene).map((e) => e.id), ["a", "a-text", "b"]);
});

test("the camera stays put without affected items on the canvas", () => {
  assert.deepEqual(cameraTargets(undefined, scene), []);
  assert.deepEqual(cameraTargets([], scene), []);
  assert.deepEqual(cameraTargets(["n3", "n9"], scene), []);
  assert.deepEqual(cameraTargets(["n1"], []), []);
});
