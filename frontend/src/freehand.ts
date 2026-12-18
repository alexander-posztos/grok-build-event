// Point paths for the agent's freehand gestures. Each returns canvas coordinates for one
// continuous stroke around a target box, with a little seeded wobble so it reads as hand-drawn
// and stays identical across re-renders.

export type Point = [number, number];
export type Box = { x: number; y: number; w: number; h: number };
// Outline of the target. Loops and arrow tips follow it instead of the bounding box.
export type Outline = "box" | "ellipse" | "diamond";

// Small deterministic generator (mulberry32) yielding values in [-1, 1].
function wobble(seed: number) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = Math.imul(a ^ (a >>> 15), a | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return (((t ^ (t >>> 14)) >>> 0) / 4294967296) * 2 - 1;
  };
}

// A loop around the box that overshoots its start, like a circle drawn in one motion.
// Boxes get a rounded-rectangle loop so it hugs the corners, round shapes get an ellipse.
export function circlePoints(box: Box, outline: Outline, seed: number): Point[] {
  const rand = wobble(seed);
  const exponent = outline === "box" ? 4 : 2;
  const grow = outline === "box" ? 1.2 : outline === "diamond" ? 1.05 : 1.12;
  const rx = (box.w / 2) * grow + 10;
  const ry = (box.h / 2) * grow + 10;
  const cx = box.x + box.w / 2;
  const cy = box.y + box.h / 2;
  const start = -2 + rand() * 0.3;
  const steps = 72;
  const points: Point[] = [];
  let drift = 0;
  for (let i = 0; i <= steps; i++) {
    const t = i / steps;
    const angle = start + t * (2 * Math.PI + 0.45);
    drift = drift * 0.8 + rand() * 0.008;
    // The radius grows a little along the way, so the end passes outside the start.
    const scale = 0.97 + t * 0.1 + drift;
    const cos = Math.cos(angle);
    const sin = Math.sin(angle);
    points.push([
      cx + rx * scale * Math.sign(cos) * Math.abs(cos) ** (2 / exponent),
      cy + ry * scale * Math.sign(sin) * Math.abs(sin) ** (2 / exponent),
    ]);
  }
  return points;
}

// A slightly wavy line just below the box.
export function underlinePoints(box: Box, seed: number): Point[] {
  const rand = wobble(seed);
  const steps = 24;
  const y = box.y + box.h + 9;
  const tilt = rand() * 3;
  const phase = rand() * Math.PI;
  const points: Point[] = [];
  for (let i = 0; i <= steps; i++) {
    const t = i / steps;
    points.push([
      box.x - 6 + t * (box.w + 12),
      y + tilt * (t - 0.5) + Math.sin(phase + t * 5) * 1.6 + rand() * 0.5,
    ]);
  }
  return points;
}

// Distance from the box centre to its outline along the unit direction (ux, uy).
function reach(box: Box, outline: Outline, ux: number, uy: number) {
  const a = box.w / 2;
  const b = box.h / 2;
  if (outline === "ellipse") return 1 / Math.hypot(ux / a, uy / b);
  if (outline === "diamond") return 1 / (Math.abs(ux) / a + Math.abs(uy) / b);
  return Math.min(a / Math.abs(ux || 1e-9), b / Math.abs(uy || 1e-9));
}

// Where a pointer arrow coming in from direction (dx, dy) starts and ends.
export function arrowEnds(box: Box, outline: Outline, dx: number, dy: number, length = 78) {
  const len = Math.hypot(dx, dy);
  const ux = dx / len;
  const uy = dy / len;
  const cx = box.x + box.w / 2;
  const cy = box.y + box.h / 2;
  const edge = reach(box, outline, ux, uy) + 10;
  return {
    tip: [cx + ux * edge, cy + uy * edge] as Point,
    tail: [cx + ux * (edge + length), cy + uy * (edge + length)] as Point,
  };
}

// One stroke for a whole arrow: a bowed shaft from tail to tip, then both barbs of the head.
export function arrowPoints(tail: Point, tip: Point, seed: number): Point[] {
  const rand = wobble(seed);
  const dx = tip[0] - tail[0];
  const dy = tip[1] - tail[1];
  const len = Math.hypot(dx, dy);
  const ux = dx / len;
  const uy = dy / len;
  const bow = len * (0.1 + rand() * 0.04);
  const steps = 16;
  const points: Point[] = [];
  for (let i = 0; i <= steps; i++) {
    const t = i / steps;
    const off = Math.sin(t * Math.PI) * bow;
    points.push([tail[0] + dx * t - uy * off, tail[1] + dy * t + ux * off]);
  }
  // The shaft arrives slightly rotated because of the bow, so the head follows that angle.
  const [px, py] = points[steps - 2];
  const heading = Math.atan2(tip[1] - py, tip[0] - px);
  const barb = (side: number): Point => {
    const angle = heading + Math.PI + side * 0.5;
    return [tip[0] + Math.cos(angle) * 16, tip[1] + Math.sin(angle) * 16];
  };
  const steps2 = 4;
  for (const side of [-1, 1]) {
    const end = barb(side);
    for (let i = 1; i <= steps2; i++) points.push(lerp(tip, end, i / steps2));
    for (let i = steps2 - 1; i >= 0; i--) points.push(lerp(tip, end, i / steps2));
  }
  return points;
}

function lerp(a: Point, b: Point, t: number): Point {
  return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t];
}

// Adds points along long segments. Excalidraw smooths a freedraw path, so a sparse one
// would lose its corners.
export function densify(points: Point[], step = 6): Point[] {
  const out: Point[] = [points[0]];
  for (let i = 1; i < points.length; i++) {
    const a = points[i - 1];
    const b = points[i];
    const parts = Math.min(64, Math.max(1, Math.ceil(Math.hypot(b[0] - a[0], b[1] - a[1]) / step)));
    for (let j = 1; j <= parts; j++) out.push(lerp(a, b, j / parts));
  }
  return out;
}

export function pointBounds(points: Point[]): Box {
  let minX = Infinity;
  let minY = Infinity;
  let maxX = -Infinity;
  let maxY = -Infinity;
  for (const [x, y] of points) {
    if (x < minX) minX = x;
    if (y < minY) minY = y;
    if (x > maxX) maxX = x;
    if (y > maxY) maxY = y;
  }
  return { x: minX, y: minY, w: maxX - minX, h: maxY - minY };
}
