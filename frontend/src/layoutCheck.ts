// Post-render layout check for the agent's draw and verify loop. After a board_sync is drawn,
// useBoardSync runs this over the live Excalidraw scene and sends the result back over the
// WebSocket, so the tool result Percept-1 gets describes what actually landed on screen.

type Box = { x: number; y: number; w: number; h: number };
type SceneElement = {
  id: string;
  type?: string;
  x: number;
  y: number;
  width: number;
  height: number;
  isDeleted?: boolean;
  containerId?: string | null;
  points?: readonly (readonly [number, number])[];
  customData?: Record<string, unknown>;
};

export type LayoutReport = {
  boxes: Record<string, [number, number, number, number]>;
  overlaps: [string, string][];
  // [from_id, to_id, crossed_id]: an arrow running through an item that is neither of its ends.
  crossings: [string, string, string][];
  clipped: string[];
  off_screen: string[];
  // [item_id, error]: a diagram whose Mermaid could not be drawn (renderers/diagram.ts).
  failed: [string, string][];
};

// Frames and lines are drawn across other items by design, so they never count as overlaps.
const CONTAINER_KINDS = new Set(["frame", "line"]);
// Shapes may touch or share an edge. Only a real intrusion is a defect.
const TOLERANCE = 6;
const MAX_OVERLAPS = 6;

const boxOf = (el: SceneElement): Box => ({ x: el.x, y: el.y, w: el.width, h: el.height });
const union = (a: Box, b: Box): Box => {
  const x = Math.min(a.x, b.x);
  const y = Math.min(a.y, b.y);
  return { x, y, w: Math.max(a.x + a.w, b.x + b.w) - x, h: Math.max(a.y + a.h, b.y + b.h) - y };
};
const intersects = (a: Box, b: Box) =>
  Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x) > TOLERANCE &&
  Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y) > TOLERANCE;
const inside = (inner: Box, outer: Box, slack = 1) =>
  inner.x >= outer.x - slack &&
  inner.y >= outer.y - slack &&
  inner.x + inner.w <= outer.x + outer.w + slack &&
  inner.y + inner.h <= outer.y + outer.h + slack;

// True when the segment a-b passes through the inside of box (shrunk by TOLERANCE).
function crosses(a: readonly [number, number], b: readonly [number, number], box: Box) {
  const steps = Math.max(2, Math.ceil(Math.hypot(b[0] - a[0], b[1] - a[1]) / 4));
  for (let i = 0; i <= steps; i++) {
    const x = a[0] + ((b[0] - a[0]) * i) / steps;
    const y = a[1] + ((b[1] - a[1]) * i) / steps;
    if (x > box.x + TOLERANCE && x < box.x + box.w - TOLERANCE && y > box.y + TOLERANCE && y < box.y + box.h - TOLERANCE) {
      return true;
    }
  }
  return false;
}

// Bounding boxes per board item, overlapping item pairs, arrows running through other items,
// items whose label spills out of its shape, diagrams that failed to draw, and touched items
// that are not fully inside the visible viewport (scene coordinates). edgeEnds maps each board edge id to its two item ids.
export function checkLayout(
  elements: readonly SceneElement[],
  kinds: ReadonlyMap<string, string>,
  viewport: Box,
  affectedIds: readonly string[] = [],
  edgeEnds: ReadonlyMap<string, readonly [string, string]> = new Map(),
): LayoutReport {
  const live = elements.filter((el) => !el.isDeleted);
  const byId = new Map(live.map((el) => [el.id, el]));
  const boxes = new Map<string, Box>();
  const clipped = new Set<string>();
  const failed: [string, string][] = [];
  for (const el of live) {
    const itemId = el.customData?.boardItemId;
    if (typeof itemId !== "string" || !kinds.has(itemId)) continue;
    if (typeof el.customData?.diagramError === "string") failed.push([itemId, el.customData.diagramError]);
    const prev = boxes.get(itemId);
    boxes.set(itemId, prev ? union(prev, boxOf(el)) : boxOf(el));
    const container = el.type === "text" && el.containerId ? byId.get(el.containerId) : undefined;
    // An arrow's label sits on the arrow, not inside its box.
    if (container && container.type !== "arrow" && !inside(boxOf(el), boxOf(container))) clipped.add(itemId);
  }

  const solid = [...boxes].filter(([id]) => !CONTAINER_KINDS.has(kinds.get(id) ?? ""));
  const overlaps: [string, string][] = [];
  for (let i = 0; i < solid.length && overlaps.length < MAX_OVERLAPS; i++) {
    for (let j = i + 1; j < solid.length && overlaps.length < MAX_OVERLAPS; j++) {
      if (intersects(solid[i][1], solid[j][1])) overlaps.push([solid[i][0], solid[j][0]]);
    }
  }

  const crossings: [string, string, string][] = [];
  for (const el of live) {
    const ends = edgeEnds.get(String(el.customData?.boardEdgeId ?? ""));
    if (!ends || el.type !== "arrow" || !el.points) continue;
    const pts = el.points.map(([px, py]) => [el.x + px, el.y + py] as const);
    for (const [id, box] of solid) {
      if (ends.includes(id) || crossings.length >= MAX_OVERLAPS) continue;
      if (pts.some((p, i) => i > 0 && crosses(pts[i - 1], p, box))) crossings.push([ends[0], ends[1], id]);
    }
  }

  const affected = affectedIds.filter((id) => boxes.has(id));
  return {
    boxes: Object.fromEntries(
      affected.map((id) => {
        const b = boxes.get(id)!;
        return [id, [b.x, b.y, b.w, b.h].map(Math.round) as [number, number, number, number]];
      }),
    ),
    overlaps,
    crossings,
    clipped: [...clipped],
    off_screen: affected.filter((id) => !inside(boxes.get(id)!, viewport, 0)),
    failed,
  };
}

// The report for one tool call in a group checked together: boxes only for the call's own items,
// every defect group-wide, so a call touching two items cannot clear a warning about a third.
export function reportFor(report: LayoutReport, ids: readonly string[]): LayoutReport {
  return { ...report, boxes: Object.fromEntries(ids.filter((id) => id in report.boxes).map((id) => [id, report.boxes[id]])) };
}

// The visible scene rectangle for Excalidraw's appState.
export function visibleScene(app: { scrollX: number; scrollY: number; width: number; height: number; zoom: { value: number } }): Box {
  const z = app.zoom.value;
  return { x: -app.scrollX, y: -app.scrollY, w: app.width / z, h: app.height / z };
}
