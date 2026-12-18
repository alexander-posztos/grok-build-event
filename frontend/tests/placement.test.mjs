import test from "node:test";
import assert from "node:assert/strict";
import { placeRelative } from "../src/placement.ts";

const gap = { x: 100, y: 50 };
const size = { w: 200, h: 100 };
const box = (x, y) => ({ x, y, ...size });
const overlaps = (a, b) => a.x < b.x + b.w && a.x + a.w > b.x && a.y < b.y + b.h && a.y + a.h > b.y;

test("between widens a tight pair and pushes what stood behind it", () => {
  const boxes = new Map([["a", box(0, 0)], ["b", box(300, 0)], ["c", box(600, 0)], ["below", box(0, 400)]]);
  const { x, y, moved } = placeRelative(size, "between", ["b", "a"], boxes, gap);
  assert.deepEqual({ x, y }, { x: 300, y: 0 });
  assert.deepEqual([...moved], [["b", box(600, 0)], ["c", box(900, 0)]]);
});

test("between uses the room that is already there and stacks vertically for a column", () => {
  const wide = new Map([["a", box(0, 0)], ["b", box(800, 40)]]);
  assert.deepEqual(placeRelative(size, "between", ["a", "b"], wide, gap), { x: 400, y: 20, moved: new Map() });
  const column = new Map([["a", box(0, 0)], ["b", box(0, 150)]]);
  const placed = placeRelative(size, "between", ["a", "b"], column, gap);
  assert.deepEqual({ x: placed.x, y: placed.y }, { x: 0, y: 150 });
  assert.deepEqual([...placed.moved], [["b", box(0, 300)]]);
});

test("each side relation lands clear of the anchor and moves the occupant on", () => {
  const boxes = new Map([["a", box(300, 150)], ["l", box(0, 150)], ["r", box(600, 150)], ["u", box(300, 0)], ["d", box(300, 300)]]);
  const expected = { left_of: ["l", box(0, 150), box(-300, 150)], right_of: ["r", box(600, 150), box(900, 150)],
    above: ["u", box(300, 0), box(300, -150)], below: ["d", box(300, 300), box(300, 450)] };
  for (const [relation, [occupant, spot, pushedTo]] of Object.entries(expected)) {
    const { x, y, moved } = placeRelative(size, relation, ["a"], boxes, gap);
    assert.deepEqual(box(x, y), spot, relation);
    assert.deepEqual([...moved], [[occupant, pushedTo]], relation);
    assert.ok(!overlaps(box(x, y), boxes.get("a")), relation);
  }
});

test("a tall item pushes a whole stack down without looping", () => {
  const card = (y) => ({ x: 0, y, w: 200, h: 57 });
  const boxes = new Map([["a", card(0)], ["b", card(111)], ["c", card(222)], ["d", card(333)]]);
  const { y, moved } = placeRelative({ w: 200, h: 110 }, "below", ["a"], boxes, { x: 120, y: 54 });
  assert.equal(y, 111);
  assert.deepEqual([...moved].map(([id, b]) => [id, b.y]), [["b", 275], ["c", 386], ["d", 497]]);
});

test("an anchor that is not on the canvas gives no placement", () => {
  assert.equal(placeRelative(size, "between", ["a", "gone"], new Map([["a", box(0, 0)]]), gap), undefined);
  assert.equal(placeRelative(size, "right_of", ["gone"], new Map(), gap), undefined);
});
