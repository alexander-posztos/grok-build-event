import test from "node:test";
import assert from "node:assert/strict";
import { CLEARANCE, crosses, roundCorners, routeArrows } from "../src/arrowRouting.ts";

// Cards on the default grid: 264x128 with 120px between columns and 94px between rows.
const card = (col, row) => ({ x: col * 384, y: row * 222, w: 264, h: 128 });
const grid = (cols, rows) => {
  const boxes = new Map();
  for (let row = 0; row < rows; row++) for (let col = 0; col < cols; col++) boxes.set(`n${row * cols + col + 1}`, card(col, row));
  return boxes;
};
const route = (boxes, pairs) =>
  routeArrows(pairs.map(([from, to], i) => ({ id: `e${i}`, from, to })), boxes, [...boxes.keys()]);
// Every shape the path passes through, other than the two it joins.
const crossed = (points, boxes, from, to) =>
  [...boxes].filter(([id, box]) => id !== from && id !== to && points.slice(1).some((p, i) => crosses(points[i], p, box)))
    .map(([id]) => id);

test("adjacent items connect straight between their facing sides", () => {
  const boxes = grid(2, 2);
  const routes = route(boxes, [["n1", "n2"], ["n4", "n3"], ["n1", "n3"], ["n4", "n2"]]);
  assert.deepEqual(routes.get("e0"), [[269, 64], [379, 64]]);
  assert.deepEqual(routes.get("e1"), [[379, 286], [269, 286]]);
  assert.deepEqual(routes.get("e2"), [[132, 133], [132, 217]]);
  assert.deepEqual(routes.get("e3"), [[516, 217], [516, 133]]);
});

test("n1 -> n3 past n2 detours above n2 with clearance", () => {
  const boxes = grid(3, 1);
  const points = route(boxes, [["n1", "n3"]]).get("e0");
  assert.ok(points.length > 2);
  assert.deepEqual(crossed(points, boxes, "n1", "n3"), []);
  assert.deepEqual(crossed(roundCorners(points), boxes, "n1", "n3"), []);
  assert.equal(points[0][0], 269);
  assert.equal(points.at(-1)[0], 763);
  assert.equal(Math.min(...points.map(([, y]) => y)), -CLEARANCE);
});

test("arrows across a multi-row grid cross no shape", () => {
  const boxes = grid(3, 3);
  const ids = [...boxes.keys()];
  const pairs = ids.flatMap((from) => ids.filter((to) => to !== from).map((to) => [from, to]));
  for (const [i, points] of route(boxes, pairs)) {
    const [from, to] = pairs[Number(i.slice(1))];
    assert.deepEqual(crossed(points, boxes, from, to), [], `${from} -> ${to}`);
  }
});

test("an arrow down a tightly stacked column detours beside the middle card", () => {
  const boxes = new Map([["a", { x: 0, y: 0, w: 264, h: 128 }], ["b", { x: 0, y: 182, w: 264, h: 128 }], ["c", { x: 0, y: 364, w: 264, h: 128 }]]);
  const points = route(boxes, [["a", "c"]]).get("e0");
  assert.deepEqual(crossed(points, boxes, "a", "c"), []);
});

test("a straight arrow keeps clear of a shape it would graze", () => {
  const boxes = new Map([["a", { x: 0, y: 0, w: 100, h: 100 }], ["b", { x: 400, y: 0, w: 100, h: 100 }], ["o", { x: 200, y: 65, w: 100, h: 100 }]]);
  const points = route(boxes, [["a", "b"]]).get("e0");
  const margin = new Map([["o", { x: 176, y: 41, w: 148, h: 148 }]]);
  assert.ok(points.length > 2);
  assert.deepEqual(crossed(points, margin, "a", "b"), []);
});

test("arrows sharing a face spread along it in the order of their other ends", () => {
  const boxes = new Map([["hub", card(0, 1)], ["up", card(1, 0)], ["mid", card(1, 1)], ["down", card(1, 2)]]);
  const routes = route(boxes, [["hub", "down"], ["hub", "up"], ["hub", "mid"]]);
  const starts = ["e1", "e2", "e0"].map((id) => routes.get(id)[0]);
  assert.deepEqual(starts.map(([x]) => x), [269, 269, 269]);
  assert.deepEqual(starts.map(([, y]) => y), [266, 286, 306]);
});
