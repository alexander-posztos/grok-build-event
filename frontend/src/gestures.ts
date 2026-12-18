// Pen gestures the user draws on the canvas: a loop around one item picks it, a stroke through
// one rejects it. classifyStroke is the hit test. watchGestures runs it on every Excalidraw change
// and removes a gesture stroke again once the item it marked has left the board.

import { densify, type Box, type Point } from "./freehand.ts";

export type { Box, Point };
export type Target = { id: string; box: Box };
export type Gesture = { gesture: "circle" | "strike"; itemId: string };

// A loop turns at least this far around its own middle. A C-shaped arc stays below it.
const LOOP_TURN = 1.7 * Math.PI;
// A strike runs fairly straight: its path is at most this much longer than start to end.
const STRIKE_WIGGLE = 1.4;

function bounds(points: Point[]): Box {
  const xs = points.map(([x]) => x);
  const ys = points.map(([, y]) => y);
  const x = Math.min(...xs);
  const y = Math.min(...ys);
  return { x, y, w: Math.max(...xs) - x, h: Math.max(...ys) - y };
}

// Total angle the stroke sweeps around the middle of its bounds.
function turning(points: Point[], box: Box) {
  const cx = box.x + box.w / 2;
  const cy = box.y + box.h / 2;
  let total = 0;
  let prev = Math.atan2(points[0][1] - cy, points[0][0] - cx);
  for (const [x, y] of points.slice(1)) {
    const angle = Math.atan2(y - cy, x - cx);
    let step = angle - prev;
    if (step > Math.PI) step -= 2 * Math.PI;
    if (step < -Math.PI) step += 2 * Math.PI;
    total += step;
    prev = angle;
  }
  return Math.abs(total);
}

// Nonzero winding test against the stroke closed back onto its start. A loop that overshoots
// its start covers that stretch twice, which still counts as inside.
function inside([px, py]: Point, polygon: Point[]) {
  let winding = 0;
  for (let i = 0, j = polygon.length - 1; i < polygon.length; j = i++) {
    const [xa, ya] = polygon[j];
    const [xb, yb] = polygon[i];
    const side = (xb - xa) * (py - ya) - (px - xa) * (yb - ya);
    if (ya <= py && yb > py && side > 0) winding++;
    else if (ya > py && yb <= py && side < 0) winding--;
  }
  return winding !== 0;
}

// A hand-drawn loop often cuts an item's corners, so it encloses the item when it holds the
// middle and the middle of every side.
function encloses(loop: Point[], { x, y, w, h }: Box) {
  const probes: Point[] = [
    [x + w / 2, y + h / 2],
    [x + w / 2, y],
    [x + w / 2, y + h],
    [x, y + h / 2],
    [x + w, y + h / 2],
  ];
  return probes.every((p) => inside(p, loop));
}

// How much of a straight stroke lies on the item: the share of its points, and how far across
// the item's width those points reach.
function crossing(points: Point[], { x, y, w, h }: Box) {
  // Only the ends may overshoot the sides. A line just above or below is an underline, not a strike.
  const pad = 8;
  const on = points.filter(([px, py]) => px >= x - pad && px <= x + w + pad && py >= y && py <= y + h);
  if (on.length === 0) return { share: 0, reach: 0 };
  const xs = on.map(([px]) => Math.max(x, Math.min(x + w, px)));
  return { share: on.length / points.length, reach: (Math.max(...xs) - Math.min(...xs)) / w };
}

// The gesture a finished pen stroke makes on the board, or null for ordinary drawing.
// A loop around exactly one item is a circle, and one holding the middle of several picks none. A fairly straight stroke mostly on one item and
// across most of its width is a strike.
export function classifyStroke(points: Point[], targets: Target[]): Gesture | null {
  if (points.length < 2) return null;
  // Even spacing, so the share of a stroke on an item does not depend on how fast it was drawn.
  points = densify(points);
  const box = bounds(points);
  if (Math.max(box.w, box.h) < 24) return null;

  if (turning(points, box) >= LOOP_TURN) {
    const held = targets.filter(({ box }) => inside([box.x + box.w / 2, box.y + box.h / 2], points));
    return held.length === 1 && encloses(points, held[0].box) ? { gesture: "circle", itemId: held[0].id } : null;
  }

  let length = 0;
  for (let i = 1; i < points.length; i++) {
    length += Math.hypot(points[i][0] - points[i - 1][0], points[i][1] - points[i - 1][1]);
  }
  const [first, last] = [points[0], points[points.length - 1]];
  if (length > STRIKE_WIGGLE * Math.hypot(last[0] - first[0], last[1] - first[1])) return null;
  const struck = targets
    .map((t) => ({ t, ...crossing(points, t.box) }))
    .filter((c) => c.share >= 0.6 && c.reach >= 0.6)
    .sort((a, b) => b.share - a.share);
  return struck.length ? { gesture: "strike", itemId: struck[0].t.id } : null;
}

type Element = Record<string, any>;
// Lines and frames follow other items, so they are never what a gesture marks.
const SKIPPED_ANCHORS = new Set(["line", "arrow", "frame"]);

// The bounds of every board item on the canvas, from the elements that carry its id.
export function itemTargets(elements: readonly Element[]): Target[] {
  const boxes = new Map<string, Box>();
  const skipped = new Set<string>();
  for (const el of elements) {
    const id = el.customData?.boardItemId;
    if (el.isDeleted || !id || el.customData?.isStrikeOverlay) continue;
    if (el.id === `item-${id}` && SKIPPED_ANCHORS.has(el.type)) skipped.add(id);
    const box = { x: el.x, y: el.y, w: el.width, h: el.height };
    const prev = boxes.get(id);
    if (!prev) {
      boxes.set(id, box);
      continue;
    }
    const x = Math.min(prev.x, box.x);
    const y = Math.min(prev.y, box.y);
    boxes.set(id, {
      x,
      y,
      w: Math.max(prev.x + prev.w, box.x + box.w) - x,
      h: Math.max(prev.y + prev.h, box.y + box.h) - y,
    });
  }
  return [...boxes].filter(([id]) => !skipped.has(id)).map(([id, box]) => ({ id, box }));
}

// A user pen stroke is a freedraw element without the boardStrokeId the agent's strokes carry.
const isUserStroke = (el: Element) => el.type === "freedraw" && !el.isDeleted && !el.customData?.boardStrokeId;

// Returns the onChange handler for one session. Each finished user stroke is classified once,
// a gesture is passed to send, and its stroke is deleted once the marked item is gone, as
// happens when a decision is settled.
export function watchGestures(send: (gesture: Gesture) => void) {
  const seen = new Set<string>();
  const marks = new Map<string, string>();
  return (api: any, elements: readonly Element[], appState: Record<string, any>) => {
    const drawing = appState.newElement?.id;
    const targets = itemTargets(elements);
    for (const el of elements) {
      if (!isUserStroke(el) || el.id === drawing || seen.has(el.id)) continue;
      seen.add(el.id);
      const points = (el.points as Point[]).map(([x, y]): Point => [el.x + x, el.y + y]);
      const gesture = classifyStroke(points, targets);
      if (!gesture) continue;
      marks.set(el.id, gesture.itemId);
      send(gesture);
    }

    const present = new Set(targets.map((t) => t.id));
    const orphaned = [...marks].filter(([, itemId]) => !present.has(itemId)).map(([strokeId]) => strokeId);
    if (orphaned.length === 0) return;
    orphaned.forEach((id) => marks.delete(id));
    api?.updateScene({
      elements: elements.map((el) => (orphaned.includes(el.id) ? { ...el, isDeleted: true, version: el.version + 1 } : el)),
    });
  };
}
