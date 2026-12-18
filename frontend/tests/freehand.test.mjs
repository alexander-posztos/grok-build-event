import test from "node:test";
import assert from "node:assert/strict";
import { arrowEnds, arrowPoints, circlePoints, densify, pointBounds, underlinePoints } from "../src/freehand.ts";

const box = { x: 100, y: 200, w: 260, h: 120 };
const corners = [[100, 200], [360, 200], [100, 320], [360, 320]];

test("a circle loops around the whole target and overshoots its start", () => {
  for (const outline of ["box", "ellipse", "diamond"]) {
    const points = circlePoints(box, outline, 7);
    const b = pointBounds(points);
    assert.ok(b.x < 100 && b.y < 200 && b.x + b.w > 360 && b.y + b.h > 320, outline);
    const [first, last] = [points[0], points.at(-1)];
    assert.ok(Math.hypot(first[0] - last[0], first[1] - last[1]) > 8, outline);
  }
  // A loop around a box clears its corners instead of cutting through them.
  const loop = circlePoints(box, "box", 7);
  for (const [cx, cy] of corners) {
    assert.ok(Math.min(...loop.map(([x, y]) => Math.hypot(x - cx, y - cy))) > 4);
  }
  assert.deepEqual(circlePoints(box, "box", 7), loop);
  assert.notDeepEqual(circlePoints(box, "box", 8), loop);
});

test("an underline runs the width of the target just below it", () => {
  const points = underlinePoints(box, 3);
  const b = pointBounds(points);
  assert.ok(b.x <= 100 && b.x + b.w >= 360);
  assert.ok(b.y > 320 && b.y + b.h < 340);
});

test("a pointer arrow stops just outside the outline it points at", () => {
  for (const outline of ["box", "ellipse", "diamond"]) {
    const { tail, tip } = arrowEnds(box, outline, 1, -0.8);
    assert.ok(tip[0] > 230 && tip[1] < 260 && tail[0] > tip[0] && tail[1] < tip[1], outline);
    const points = arrowPoints(tail, tip, 5);
    assert.deepEqual(points[0], tail);
    // The head is part of the same stroke and stays near the tip.
    assert.ok(points.slice(17).every(([x, y]) => Math.hypot(x - tip[0], y - tip[1]) < 17), outline);
  }
  // A diamond's outline is closer to the centre along a diagonal than its bounding box.
  const centre = [230, 260];
  const dist = (o) => Math.hypot(arrowEnds(box, o, 1, -0.8).tip[0] - centre[0], arrowEnds(box, o, 1, -0.8).tip[1] - centre[1]);
  assert.ok(dist("diamond") < dist("ellipse") && dist("ellipse") < dist("box"));
});

test("sparse raw points are filled in without moving their corners", () => {
  const dense = densify([[0, 0], [30, 0], [30, 3]]);
  assert.deepEqual(dense, [[0, 0], [6, 0], [12, 0], [18, 0], [24, 0], [30, 0], [30, 3]]);
});
