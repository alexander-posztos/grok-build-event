// Arrow geometry between board items. buildSceneElements calls routeArrows once per sync with
// every edge, and connector() in renderers/shared uses facingSides and anchor for straight lines.

export type Point = [number, number];
export type Box = { x: number; y: number; w: number; h: number };
export type Side = "left" | "right" | "top" | "bottom";

// Gap between a box face and the arrow end touching it.
const GAP = 5;
// How far a detour keeps from the shapes it passes, about half the gap between grid cards.
export const CLEARANCE = 48;
// Every path keeps at least this far from the shapes it passes.
const MARGIN = 24;
// Space between arrows sharing one face of a shape.
const SPREAD = 20;
// Radius of a detour's rounded corners.
const RADIUS = 16;

// Left/right faces when the boxes sit apart horizontally, top/bottom otherwise.
export function facingSides(from: Box, to: Box): [Side, Side] {
  const dx = to.x + to.w / 2 - (from.x + from.w / 2);
  const dy = to.y + to.h / 2 - (from.y + from.h / 2);
  if (Math.abs(dx) >= (from.w + to.w) / 2) return dx >= 0 ? ["right", "left"] : ["left", "right"];
  return dy >= 0 ? ["bottom", "top"] : ["top", "bottom"];
}

// The point just outside the middle of a face, slid along the face by offset.
export function anchor(box: Box, side: Side, offset = 0): Point {
  const cx = box.x + box.w / 2;
  const cy = box.y + box.h / 2;
  if (side === "left") return [box.x - GAP, cy + offset];
  if (side === "right") return [box.x + box.w + GAP, cy + offset];
  if (side === "top") return [cx + offset, box.y - GAP];
  return [cx + offset, box.y + box.h + GAP];
}

// Whether segment a-b passes through box (Liang-Barsky clipping).
export function crosses(a: Point, b: Point, box: Box) {
  const dx = b[0] - a[0];
  const dy = b[1] - a[1];
  let t0 = 0;
  let t1 = 1;
  const edges: [number, number][] = [
    [-dx, a[0] - box.x],
    [dx, box.x + box.w - a[0]],
    [-dy, a[1] - box.y],
    [dy, box.y + box.h - a[1]],
  ];
  for (const [p, q] of edges) {
    if (p === 0) {
      if (q < 0) return false;
      continue;
    }
    const r = q / p;
    if (p < 0) t0 = Math.max(t0, r);
    else t1 = Math.min(t1, r);
    if (t0 > t1) return false;
  }
  return true;
}

const pad = (box: Box, by: number): Box => ({ x: box.x - by, y: box.y - by, w: box.w + 2 * by, h: box.h + 2 * by });
const inside = ([x, y]: Point, b: Box) => x > b.x && x < b.x + b.w && y > b.y && y < b.y + b.h;

// The obstacles any segment of a polyline passes through.
export function hits(points: Point[], obstacles: Box[]) {
  return obstacles.filter((box) => {
    const padded = pad(box, MARGIN);
    return points.slice(1).some((p, i) => crosses(points[i], p, padded));
  });
}

const length = (points: Point[]) =>
  points.slice(1).reduce((sum, p, i) => sum + Math.hypot(p[0] - points[i][0], p[1] - points[i][1]), 0);
const flip = (points: Point[]): Point[] => points.map(([x, y]) => [y, x]);
const flipBox = (b: Box): Box => ({ x: b.y, y: b.x, w: b.h, h: b.w });

// Corner points of the path from start to end: straight when nothing is in the way, else
// out of the start face, along a lane above or below everything blocking it, and into the end
// face. A left/right start face detours above or below, a top/bottom one to the left or right.
export function routePath(start: Point, end: Point, side: Side, obstacles: Box[]): Point[] {
  if (side === "top" || side === "bottom") {
    return flip(routePath(flip([start])[0], flip([end])[0], "left", obstacles.map(flipBox)));
  }
  // Shapes the arrow starts or ends in cannot be routed around.
  const solid = obstacles.filter((box) => !inside(start, pad(box, MARGIN)) && !inside(end, pad(box, MARGIN)));
  const straight: Point[] = [start, end];
  const blocking = hits(straight, solid);
  if (blocking.length === 0) return straight;

  const s = Math.sign(end[0] - start[0]) || 1;
  const detour = (stub: number, lane: number): Point[] => [
    start,
    [start[0] + s * stub, start[1]],
    [start[0] + s * stub, lane],
    [end[0] - s * stub, lane],
    [end[0] - s * stub, end[1]],
    end,
  ];
  // Pushes the lane past whatever it still hits, until it is clear or stops moving.
  const lane = (stub: number, dir: -1 | 1) => {
    const beyond = (boxes: Box[]) =>
      dir < 0 ? Math.min(...boxes.map((b) => b.y)) - CLEARANCE : Math.max(...boxes.map((b) => b.y + b.h)) + CLEARANCE;
    let y = beyond(blocking);
    for (let i = 0; i < 8; i++) {
      const hit = hits(detour(stub, y), solid);
      if (hit.length === 0) break;
      const next = dir < 0 ? Math.min(y, beyond(hit)) : Math.max(y, beyond(hit));
      if (next === y) break;
      y = next;
    }
    return detour(stub, y);
  };
  // Shorter legs out of a face fit between shapes stacked close together.
  const room = Math.abs(end[0] - start[0]) / 2;
  const stubs = [CLEARANCE, CLEARANCE / 2, CLEARANCE / 4].map((stub) => Math.min(stub, room));
  const candidates = [straight, ...stubs.flatMap((stub) => [lane(stub, -1), lane(stub, 1)])];
  // The clear path that is shortest, or the one crossing the fewest shapes.
  const score = (points: Point[]) => hits(points, solid).length * 1e6 + length(points);
  return candidates.sort((a, b) => score(a) - score(b))[0];
}

// Rounds the right-angle corners of a detour into sampled quarter arcs, so the arrow draws as a
// plain polyline. Excalidraw's own curved arrows overshoot corners that sit between long runs.
export function roundCorners(points: Point[], radius = RADIUS): Point[] {
  const out: Point[] = [points[0]];
  for (let i = 1; i < points.length - 1; i++) {
    const [a, c, b] = [points[i - 1], points[i], points[i + 1]];
    const inLen = Math.hypot(c[0] - a[0], c[1] - a[1]);
    const outLen = Math.hypot(b[0] - c[0], b[1] - c[1]);
    const r = Math.min(radius, inLen / 2, outLen / 2);
    const square = Math.abs((a[0] - c[0]) * (b[0] - c[0]) + (a[1] - c[1]) * (b[1] - c[1])) < 1e-6;
    if (r < 1 || !square) {
      if (r >= 1) out.push(c);
      continue;
    }
    // u and v run from the corner to where the arc meets each leg, the arc's center is c + u + v.
    const u = [((a[0] - c[0]) / inLen) * r, ((a[1] - c[1]) / inLen) * r];
    const v = [((b[0] - c[0]) / outLen) * r, ((b[1] - c[1]) / outLen) * r];
    for (let k = 0; k <= 4; k++) {
      const t = (k / 4) * (Math.PI / 2);
      out.push([c[0] + u[0] + v[0] - v[0] * Math.cos(t) - u[0] * Math.sin(t), c[1] + u[1] + v[1] - v[1] * Math.cos(t) - u[1] * Math.sin(t)]);
    }
  }
  out.push(points[points.length - 1]);
  return out;
}

export type ArrowEdge = { id: string; from: string; to: string };

// Points for every edge whose two ends are in boxes. Arrows sharing one face of a shape spread
// out along it, ordered by where their other end sits, and each routes around every box in
// obstacles except its own two ends. A path of more than two points is a cornered detour.
export function routeArrows(edges: ArrowEdge[], boxes: Map<string, Box>, obstacles: string[]) {
  const drawn = edges.filter((edge) => boxes.has(edge.from) && boxes.has(edge.to) && edge.from !== edge.to);
  const ends = drawn.map((edge) => {
    const [fromSide, toSide] = facingSides(boxes.get(edge.from)!, boxes.get(edge.to)!);
    return [
      { item: edge.from, side: fromSide, other: edge.to },
      { item: edge.to, side: toSide, other: edge.from },
    ];
  });

  const offsets = new Map<object, number>();
  const faces = new Map<string, (typeof ends)[number][number][]>();
  for (const end of ends.flat()) {
    const key = `${end.item}:${end.side}`;
    faces.set(key, [...(faces.get(key) ?? []), end]);
  }
  for (const group of faces.values()) {
    const box = boxes.get(group[0].item)!;
    const across = group[0].side === "left" || group[0].side === "right";
    const center = (id: string) => {
      const b = boxes.get(id)!;
      return across ? b.y + b.h / 2 : b.x + b.w / 2;
    };
    group.sort((a, b) => center(a.other) - center(b.other));
    const step = Math.min(SPREAD, (across ? box.h : box.w) / (group.length + 1));
    group.forEach((end, i) => offsets.set(end, (i - (group.length - 1) / 2) * step));
  }

  const routes = new Map<string, Point[]>();
  drawn.forEach((edge, i) => {
    const [a, b] = ends[i];
    const start = anchor(boxes.get(edge.from)!, a.side, offsets.get(a));
    const end = anchor(boxes.get(edge.to)!, b.side, offsets.get(b));
    const others = obstacles.filter((id) => id !== edge.from && id !== edge.to && boxes.has(id)).map((id) => boxes.get(id)!);
    routes.set(edge.id, routePath(start, end, a.side, others));
  });
  return routes;
}
