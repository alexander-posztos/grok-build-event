import test from "node:test";
import assert from "node:assert/strict";
import { circlePoints, densify } from "../src/freehand.ts";
import { classifyStroke, itemTargets } from "../src/gestures.ts";

const postgres = { id: "n2", box: { x: 400, y: 100, w: 264, h: 72 } };
const sqlite = { id: "n3", box: { x: 400, y: 230, w: 264, h: 72 } };
const targets = [postgres, sqlite];

test("a loop around one option circles it", () => {
  for (const outline of ["box", "ellipse"]) {
    assert.deepEqual(classifyStroke(circlePoints(sqlite.box, outline, 5), targets), { gesture: "circle", itemId: "n3" });
  }
  // A tight hand-drawn ellipse that cuts the card's corners still counts.
  const { x, y, w, h } = postgres.box;
  const tight = Array.from({ length: 50 }, (_, i) => {
    const a = (i / 48) * 2 * Math.PI;
    return [x + w / 2 + (w / 2 + 12) * Math.cos(a), y + h / 2 + (h / 2 + 12) * Math.sin(a)];
  });
  assert.deepEqual(classifyStroke(tight, targets), { gesture: "circle", itemId: "n2" });
});

test("a loop around both options, around nothing, or an open arc picks nothing", () => {
  const both = { x: 400, y: 100, w: 264, h: 202 };
  assert.equal(classifyStroke(circlePoints(both, "ellipse", 1), targets), null);
  assert.equal(classifyStroke(circlePoints({ x: 900, y: 100, w: 80, h: 80 }, "ellipse", 1), targets), null);
  const arc = circlePoints(sqlite.box, "ellipse", 5).slice(0, 50);
  assert.notEqual(classifyStroke(arc, targets)?.gesture, "circle");
});

test("a stroke through an option strikes it", () => {
  const across = densify([[410, 270], [655, 262]]);
  assert.deepEqual(classifyStroke(across, targets), { gesture: "strike", itemId: "n3" });
  const diagonal = densify([[405, 105], [660, 168]]);
  assert.deepEqual(classifyStroke(diagonal, targets), { gesture: "strike", itemId: "n2" });
  // A fast stroke arrives with few points.
  assert.deepEqual(classifyStroke([[380, 136], [480, 136], [580, 136], [680, 136]], targets), { gesture: "strike", itemId: "n2" });
});

test("short ticks, long lines past an item, underlines and scribbles strike nothing", () => {
  assert.equal(classifyStroke(densify([[420, 266], [480, 266]]), targets), null);
  assert.equal(classifyStroke(densify([[0, 266], [1400, 266]]), targets), null);
  assert.equal(classifyStroke(densify([[400, 178], [664, 178]]), targets), null);
  const zigzag = densify([[410, 250], [450, 290], [490, 250], [530, 290], [570, 250], [610, 290], [650, 250]]);
  assert.equal(classifyStroke(zigzag, targets), null);
});

test("items are targets by the bounds of all their elements, lines and frames are not", () => {
  const elements = [
    { id: "item-n2", type: "rectangle", x: 400, y: 100, width: 264, height: 72, customData: { boardItemId: "n2" } },
    { id: "icon-n2-0", type: "ellipse", x: 390, y: 90, width: 30, height: 30, customData: { boardItemId: "n2" } },
    { id: "strike-n2", type: "line", x: 0, y: 0, width: 2000, height: 2000, customData: { boardItemId: "n2", isStrikeOverlay: true } },
    { id: "item-n4", type: "frame", x: 0, y: 0, width: 900, height: 900, customData: { boardItemId: "n4" } },
    { id: "item-n5", type: "line", x: 0, y: 0, width: 90, height: 9, customData: { boardItemId: "n5" } },
    { id: "item-n6", type: "rectangle", x: 0, y: 0, width: 9, height: 9, isDeleted: true, customData: { boardItemId: "n6" } },
    { id: "pen", type: "freedraw", x: 0, y: 0, width: 9, height: 9 },
  ];
  assert.deepEqual(itemTargets(elements), [{ id: "n2", box: { x: 390, y: 90, w: 274, h: 82 } }]);
});
