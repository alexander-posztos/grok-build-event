import test from "node:test";
import assert from "node:assert/strict";
import { sketchSkeletons } from "../src/sketch.ts";
import { THEME } from "../src/theme.ts";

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

test("every sketch element, cylinders and labels included, takes the theme's line style and font", () => {
  const elements = sketch([
    { ...box, type: "cylinder", label: "DB" },
    { ...box, type: "rectangle", label: "API" },
    { type: "arrow", x1: 0, y1: 0, x2: 50, y2: 0, label: "calls" },
    { x: 100, y: 210, type: "text", text: "Note" },
  ]);
  assert.ok(elements.every(e => e.roughness === THEME.roughness));
  const fonts = elements.flatMap(e => [e.type === "text" ? e : null, e.label]).filter(Boolean);
  assert.equal(fonts.length, 4);
  assert.ok(fonts.every(t => t.fontFamily === THEME.fontFamily));
  const arrow = elements.find(e => e.type === "arrow");
  assert.equal(arrow.strokeWidth, THEME.thinStrokeWidth);
  assert.ok(elements.filter(e => e !== arrow).every(e => e.strokeWidth === THEME.strokeWidth));
});
