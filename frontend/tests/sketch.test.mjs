import test from "node:test";
import assert from "node:assert/strict";
import { sketchSkeletons } from "../src/sketch.ts";

const box = { x: 100, y: 100, width: 100, height: 100 };
const sketch = (shapes, title = "Two Circles") => sketchSkeletons({ id: "n1", title, shapes }, 80, 90);

test("sketch names and generated numbers stay off the canvas, including on rename", () => {
  const circles = [
    { ...box, type: "ellipse", label: "Circle 1" },
    { ...box, type: "ellipse", x: 300, label: "Circle 2" },
  ];
  const elements = sketch(circles);
  assert.deepEqual(elements.map(e => [e.type, e.x, e.y, e.label]), [
    ["ellipse", 80, 90, undefined], ["ellipse", 280, 90, undefined],
  ]);
  assert.deepEqual(sketch(circles, "Renamed"), elements);
  assert.equal(elements[0].customData.boardItemId, "n1");
});

test("meaningful names, explicit labels and standalone text survive", () => {
  const [api, circle, text] = sketch([
    { ...box, type: "rectangle", label: "API" },
    { ...box, type: "ellipse", label: "Circle 1", show_label: true },
    { x: 100, y: 210, type: "text", text: "Two circles" },
  ]);
  assert.equal(api.label.text, "API");
  assert.equal(circle.label.text, "Circle 1");
  assert.equal(text.text, "Two circles");
});

test("cylinders have a grouped rim and curved bottom, including the recorded placeholder", () => {
  const cylinder = sketch([{ ...box, type: "cylinder" }]);
  const legacy = sketch([{ ...box, type: "rectangle", label: "Cylinder" }]);
  const geometry = elements => elements.map(({ customData, ...shape }) => shape);
  assert.deepEqual(geometry(legacy), geometry(cylinder));
  const [rim, body] = cylinder;
  assert.equal(rim.type, "ellipse");
  assert.equal(body.type, "line");
  assert.deepEqual(body.groupIds, rim.groupIds);
  assert.deepEqual(body.points.at(-1), [box.width, 0]);
  assert.equal(Math.max(...body.points.map(p => p[1])) + body.y, 90 + box.height);
  assert.equal(sketch([{ ...box, type: "rectangle", label: "Cylinder", show_label: true }])[0].type, "rectangle");
});
