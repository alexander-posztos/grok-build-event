import test from "node:test";
import assert from "node:assert/strict";
import { BURST_GAP, CAMERA_FIT, NO_BURST, cameraTargets, joinBurst, moveCamera, zoomedView } from "../src/autoZoom.ts";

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

test("the camera frames a freehand stroke the agent just drew", () => {
  const stroke = { id: "stroke-s1", customData: { boardStrokeId: "s1", strokeTargetId: "n1" } };
  assert.deepEqual(cameraTargets(["s1"], [...scene, stroke]).map((e) => e.id), ["stroke-s1"]);
});

test("quick agent calls are framed as one group, a call after a pause only frames its own items", () => {
  let burst = joinBurst(NO_BURST, ["n1", "n2"], 0);
  burst = joinBurst(burst, ["n3"], 800);
  burst = joinBurst(burst, [], 1600);
  burst = joinBurst(burst, ["n2", "n4"], 800 + BURST_GAP);
  assert.deepEqual(burst.ids, ["n1", "n2", "n3", "n4"]);
  assert.deepEqual(joinBurst(burst, ["n9"], 801 + 2 * BURST_GAP).ids, ["n9"]);
  assert.deepEqual(joinBurst(burst, [], 801 + 2 * BURST_GAP).ids, []);
});

test("zooming keeps the screen center in place and stays within bounds", () => {
  const app = { scrollX: -100, scrollY: 50, width: 1000, height: 800, zoom: { value: 1 } };
  const center = (v) => [v.width / (2 * v.zoom.value) - v.scrollX, v.height / (2 * v.zoom.value) - v.scrollY];
  const zoomed = zoomedView(app, 2);
  assert.equal(zoomed.zoom.value, 2);
  assert.deepEqual(center({ ...app, ...zoomed }), center(app));
  assert.equal(zoomedView(app, 50).zoom.value, 3);
  assert.equal(zoomedView(app, 0.01).zoom.value, 0.2);
});

test("a second zoom step during the animation builds on the first", async () => {
  let app = { scrollX: 0, scrollY: 0, width: 1000, height: 800, zoom: { value: 1 } };
  const api = { getAppState: () => app, updateScene: ({ appState }) => (app = { ...app, ...appState }) };
  globalThis.requestAnimationFrame ??= (fn) => setTimeout(() => fn(performance.now()), 16);
  globalThis.cancelAnimationFrame ??= (id) => clearTimeout(id);
  moveCamera(api, { action: "in", item_ids: [], step: 1.5 });
  moveCamera(api, { action: "in", item_ids: [], step: 1.5 });
  await new Promise((resolve) => setTimeout(resolve, CAMERA_FIT.duration + 100));
  assert.equal(app.zoom.value, 2.25);
});
