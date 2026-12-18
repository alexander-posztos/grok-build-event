import test from "node:test";
import assert from "node:assert/strict";
import { checkLayout, reportFor, visibleScene } from "../src/layoutCheck.ts";

const el = (id, itemId, x, y, width, height, extra = {}) => ({ id, x, y, width, height, customData: { boardItemId: itemId }, ...extra });
const kinds = new Map([["n1", "rectangle"], ["n2", "ellipse"], ["n3", "rectangle"], ["f1", "frame"]]);
const view = { x: 0, y: 0, w: 1000, h: 800 };

test("overlapping items are reported once, touching ones and frames are not", () => {
  const scene = [
    el("item-n1", "n1", 0, 0, 200, 100),
    el("item-n2", "n2", 150, 50, 200, 100),
    el("item-n3", "n3", 0, 103, 100, 100),
    el("item-f1", "f1", -20, -20, 400, 200),
    el("user-drawn", undefined, 0, 0, 500, 500),
  ];
  assert.deepEqual(checkLayout(scene, kinds, view).overlaps, [["n1", "n2"]]);
  assert.deepEqual(checkLayout(scene.slice(0, 1), kinds, view).overlaps, []);
});

test("an item is measured across all of its elements, ignoring deleted ones", () => {
  const scene = [
    el("item-n1", "n1", 0, 0, 100, 100),
    el("text-n1", "n1", 0, 110, 100, 40),
    el("item-n3", "n3", 0, 120, 100, 50),
    el("old-n3", "n3", 0, 0, 100, 100, { isDeleted: true }),
  ];
  const report = checkLayout(scene, kinds, view, ["n1", "n3"]);
  assert.deepEqual(report.overlaps, [["n1", "n3"]]);
  assert.deepEqual(report.boxes, { n1: [0, 0, 100, 150], n3: [0, 120, 100, 50] });
});

test("an arrow running through a third item is a crossing, one between its own ends is not", () => {
  const arrow = (id, x, y, dx) => ({ id, type: "arrow", x, y, width: dx, height: 0, points: [[0, 0], [dx, 0]], customData: { boardEdgeId: id } });
  const scene = [
    el("item-n1", "n1", 0, 0, 100, 80),
    el("item-n3", "n3", 200, 0, 100, 80),
    el("item-n2", "n2", 400, 0, 100, 80),
    arrow("e1", 100, 40, 300),
    arrow("e2", 100, 40, 100),
    el("label-e1", undefined, 240, 30, 20, 20, { type: "text", containerId: "e1" }),
  ];
  const ends = new Map([["e1", ["n1", "n2"]], ["e2", ["n1", "n3"]]]);
  assert.deepEqual(checkLayout(scene, kinds, view, [], ends).crossings, [["n1", "n2", "n3"]]);
});

test("text spilling out of its shape is clipped", () => {
  const scene = [
    el("item-n1", "n1", 0, 0, 100, 60),
    el("label-n1", "n1", 10, 10, 80, 40, { type: "text", containerId: "item-n1" }),
    el("item-n2", "n2", 300, 0, 100, 60),
    el("label-n2", "n2", 310, 10, 80, 90, { type: "text", containerId: "item-n2" }),
  ];
  assert.deepEqual(checkLayout(scene, kinds, view).clipped, ["n2"]);
});

test("only touched items count as off screen", () => {
  const scene = [el("item-n1", "n1", 900, 0, 200, 100), el("item-n2", "n2", 2000, 0, 100, 100), el("item-n3", "n3", 0, 0, 100, 100)];
  assert.deepEqual(checkLayout(scene, kinds, view, ["n1", "n3"]).off_screen, ["n1"]);
});

test("a call checked with its group gets its own boxes and the group's off screen items", () => {
  const scene = [el("item-n1", "n1", -400, 0, 200, 100), el("item-n2", "n2", 100, 0, 100, 100), el("item-n3", "n3", 300, 0, 100, 100)];
  const report = reportFor(checkLayout(scene, kinds, view, ["n1", "n2", "n3"]), ["n2", "n3"]);
  assert.deepEqual(report.boxes, { n2: [100, 0, 100, 100], n3: [300, 0, 100, 100] });
  assert.deepEqual(report.off_screen, ["n1"]);
});

test("the visible scene follows scroll and zoom", () => {
  assert.deepEqual(visibleScene({ scrollX: -100, scrollY: 50, width: 1000, height: 800, zoom: { value: 2 } }), { x: 100, y: -50, w: 500, h: 400 });
});

test("a diagram that failed to draw is reported with its error", () => {
  const scene = [{ id: "item-n1", type: "rectangle", x: 0, y: 0, width: 100, height: 50, customData: { boardItemId: "n1", diagramError: "Parse error" } }];
  assert.deepEqual(checkLayout(scene, new Map([["n1", "diagram"]]), { x: 0, y: 0, w: 500, h: 500 }).failed, [["n1", "Parse error"]]);
});

test("an arrow label wider than its arrow is not clipped text", () => {
  const scene = [
    el("a", "n1", 0, 0, 0, 100, { type: "arrow" }),
    el("t", "n1", -20, 40, 40, 20, { type: "text", containerId: "a" }),
  ];
  assert.deepEqual(checkLayout(scene, kinds, view).clipped, []);
});
