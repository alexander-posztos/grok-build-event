import test from "node:test";
import assert from "node:assert/strict";
import { diagramSkeletons, elementBounds } from "../src/diagram.ts";

const item = { id: "n4", mermaid: "flowchart LR\n  A --> B" };
// What the converter returns for that source, moved to start at 0,0.
const parsed = {
  skeletons: [
    { id: "A_B", type: "arrow", x: 40, y: 20, points: [[0, 0], [60, 0]], start: { id: "A" }, end: { id: "B" }, label: { text: "go", groupIds: ["g"] } },
    { id: "A", type: "rectangle", x: 0, y: 0, width: 40, height: 40, groupIds: ["g"], label: { text: "A" } },
    { type: "text", x: 100, y: 50, text: "note" },
    { id: "B", type: "rectangle", x: 100, y: 0, width: 40, height: 40 },
  ],
};

test("a diagram lands at its spot with item-scoped ids that keep arrows bound", () => {
  const [arrow, node, text] = diagramSkeletons(item, parsed, 300, 200);
  // The converter names parallel edges alike, and both stay on the board.
  const twice = diagramSkeletons(item, { skeletons: [parsed.skeletons[0], ...parsed.skeletons] }, 0, 0);
  assert.equal(new Set(twice.map((el) => el.id)).size, twice.length);
  assert.deepEqual([twice[0].start, twice[1].start], [{ id: "diagram-n4-2" }, { id: "diagram-n4-2" }]);
  assert.deepEqual([arrow.x, arrow.y, node.x, node.y, text.x, text.y], [340, 220, 300, 200, 400, 250]);
  assert.deepEqual([arrow.id, arrow.start, arrow.end], ["diagram-n4-0", { id: "diagram-n4-1" }, { id: "diagram-n4-3" }]);
  assert.deepEqual([node.id, node.groupIds, arrow.label.groupIds], ["diagram-n4-1", ["diagram-n4-g"], ["diagram-n4-g"]]);
  assert.equal(text.id, "diagram-n4-2");
  for (const el of [arrow, node, text]) {
    assert.deepEqual(el.customData, { boardItemId: "n4", diagramSource: item.mermaid });
    assert.equal(el.strokeColor, "#1e293b");
  }
});

test("diagram bounds count every arrow point", () => {
  const box = elementBounds([
    { x: 10, y: 10, width: 50, height: 20 },
    { x: 60, y: 20, points: [[0, 0], [30, -25]] },
  ]);
  assert.deepEqual(box, { x: 10, y: -5, w: 80, h: 35 });
});
