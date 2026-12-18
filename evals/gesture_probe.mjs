// Evaluates frontend/src/gestures.ts classifyStroke on a labeled set of circle, strike, and negative strokes.
// Run via: node evals/gesture_probe.mjs

import { performance } from "node:perf_hooks";
import { circlePoints, densify } from "../frontend/src/freehand.ts";
import { classifyStroke } from "../frontend/src/gestures.ts";

const t1 = { id: "n1", box: { x: 100, y: 120, w: 240, h: 72 } };
const t2 = { id: "n2", box: { x: 420, y: 120, w: 240, h: 72 } };
const t3 = { id: "n3", box: { x: 420, y: 240, w: 240, h: 72 } };
const targets = [t1, t2, t3];

function tightEllipse(box, padX = 12, padY = 12, count = 48) {
  const cx = box.x + box.w / 2;
  const cy = box.y + box.h / 2;
  return Array.from({ length: count + 2 }, (_, i) => {
    const a = (i / count) * 2 * Math.PI;
    return [cx + (box.w / 2 + padX) * Math.cos(a), cy + (box.h / 2 + padY) * Math.sin(a)];
  });
}

const samples = [
  // Circle positives
  { id: "circle_box_n1", expected: { gesture: "circle", itemId: "n1" }, points: circlePoints(t1.box, "box", 3) },
  { id: "circle_ellipse_n2", expected: { gesture: "circle", itemId: "n2" }, points: circlePoints(t2.box, "ellipse", 7) },
  { id: "circle_tight_n3", expected: { gesture: "circle", itemId: "n3" }, points: tightEllipse(t3.box, 12, 12) },
  { id: "circle_loose_n1", expected: { gesture: "circle", itemId: "n1" }, points: tightEllipse(t1.box, 35, 28) },
  { id: "circle_overshoot_n2", expected: { gesture: "circle", itemId: "n2" }, points: tightEllipse(t2.box, 16, 14, 60) },

  // Strike positives
  { id: "strike_horizontal_n1", expected: { gesture: "strike", itemId: "n1" }, points: densify([[110, 156], [330, 154]]) },
  { id: "strike_diagonal_dn_n2", expected: { gesture: "strike", itemId: "n2" }, points: densify([[426, 126], [654, 186]]) },
  { id: "strike_diagonal_up_n3", expected: { gesture: "strike", itemId: "n3" }, points: densify([[426, 304], [652, 248]]) },
  { id: "strike_fast_4pts_n2", expected: { gesture: "strike", itemId: "n2" }, points: [[415, 156], [495, 155], [585, 157], [665, 156]] },
  { id: "strike_slight_wave_n3", expected: { gesture: "strike", itemId: "n3" }, points: densify([[425, 276], [500, 268], [580, 284], [655, 275]]) },
  { id: "strike_right_to_left_n1", expected: { gesture: "strike", itemId: "n1" }, points: densify([[334, 158], [108, 154]]) },

  // Hard negatives (must return null)
  { id: "neg_circle_two_items", expected: null, points: circlePoints({ x: 420, y: 120, w: 240, h: 192 }, "ellipse", 2) },
  { id: "neg_circle_empty_space", expected: null, points: circlePoints({ x: 800, y: 100, w: 120, h: 80 }, "ellipse", 4) },
  { id: "neg_open_c_arc", expected: null, points: circlePoints(t2.box, "ellipse", 5).slice(0, 40) },
  { id: "neg_underline_below", expected: null, points: densify([[420, 198], [660, 198]]) },
  { id: "neg_short_tick", expected: null, points: densify([[440, 276], [490, 276]]) },
  { id: "neg_long_line_across_board", expected: null, points: densify([[10, 156], [900, 156]]) },
  { id: "neg_zigzag_scribble", expected: null, points: densify([[430, 250], [470, 300], [510, 250], [550, 300], [590, 250], [640, 300]]) },
];

const results = [];
const tStart = performance.now();
for (const sample of samples) {
  const s0 = performance.now();
  const actual = classifyStroke(sample.points, targets);
  const dt = +(performance.now() - s0).toFixed(3);
  const ok = JSON.stringify(actual) === JSON.stringify(sample.expected);
  results.push({ id: sample.id, expected: sample.expected, actual, passed: ok, latency_ms: dt });
}
const totalMs = +(performance.now() - tStart).toFixed(3);

function prf(gesture) {
  let tp = 0, fp = 0, fn = 0;
  for (const r of results) {
    const exp = r.expected?.gesture === gesture;
    const act = r.actual?.gesture === gesture;
    if (exp && act && r.actual.itemId === r.expected.itemId) tp++;
    else if (act) fp++;
    if (exp && !(act && r.actual.itemId === r.expected.itemId)) fn++;
  }
  const precision = tp + fp ? +(tp / (tp + fp)).toFixed(3) : 1;
  const recall = tp + fn ? +(tp / (tp + fn)).toFixed(3) : 1;
  const f1 = precision + recall ? +((2 * precision * recall) / (precision + recall)).toFixed(3) : 0;
  return { tp, fp, fn, precision, recall, f1 };
}

const payload = {
  total: results.length,
  passed: results.filter((r) => r.passed).length,
  accuracy: +(results.filter((r) => r.passed).length / results.length).toFixed(3),
  total_ms: totalMs,
  circle: prf("circle"),
  strike: prf("strike"),
  samples: results,
};
process.stdout.write(JSON.stringify(payload) + "\n");
