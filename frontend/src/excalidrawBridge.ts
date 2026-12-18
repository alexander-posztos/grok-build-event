/// <reference types="vite/client" />
import { placeRelative } from "./placement";
import { convertToExcalidrawElements, restoreElements } from "@excalidraw/excalidraw";
import { arrowEnds, arrowPoints, circlePoints, densify, pointBounds, underlinePoints, type Point } from "./freehand";
import type { BoardEdge, BoardItem, BoardStroke } from "./types";
import { CARD_H, CARD_W, GAP_X, GAP_Y, connector, frameBox, type Box, type Renderer, type SceneContext } from "./renderers/shared";

// One renderer per item kind, found by file name: renderers/<kind>.ts. Kinds without one
// (legacy "card" items) draw as rectangles.
const RENDERERS: Record<string, Renderer> = Object.fromEntries(
  Object.entries(
    import.meta.glob<Renderer>(["./renderers/*.ts", "!./renderers/shared.ts"], { eager: true, import: "default" }),
  ).map(([path, render]) => [path.slice("./renderers/".length, -".ts".length), render]),
);

// Directions a pointer arrow can come in from, tried in order until its callout has room.
const ARROW_FROM: Point[] = [
  [1, -0.8],
  [-1, -0.8],
  [1, 0.8],
  [-1, 0.8],
];

// Elements for the agent's freehand strokes: one native freedraw element per stroke plus a
// text skeleton for its callout. Every element carries customData.boardStrokeId, which user
// pen strokes never have. Gestures are redrawn around their target on every sync so they
// follow it. Free strokes keep whatever position the user dragged them to.
function strokeElements(
  strokes: BoardStroke[],
  items: BoardItem[],
  placed: Map<string, Box>,
  existingElements: readonly Record<string, any>[],
) {
  const kinds = new Map(items.map((item) => [item.id, item.kind]));
  const obstacles = [...placed].filter(([id]) => kinds.get(id) !== "frame").map(([, box]) => box);
  const freedraw: Record<string, any>[] = [];
  const kept: Record<string, any>[] = [];
  const labels: Record<string, any>[] = [];

  for (const stroke of strokes) {
    const box = placed.get(stroke.target_id);
    if (stroke.target_id && !box) continue;
    if (!stroke.target_id) {
      const prior = existingElements.filter((el) => !el.isDeleted && el.customData?.boardStrokeId === stroke.id);
      if (prior.length > 0) {
        kept.push(...prior);
        continue;
      }
    }

    const kind = kinds.get(stroke.target_id);
    const outline = kind === "ellipse" || kind === "diamond" ? kind : "box";
    const seed = Number(stroke.id.slice(1)) || 1;
    let points: Point[];
    let label: { x: number; y: number; textAlign: "left" | "right" };
    if (box && stroke.gesture === "circle") {
      points = circlePoints(box, outline, seed);
      const b = pointBounds(points);
      label = { x: b.x + b.w * 0.62, y: b.y - 26, textAlign: "left" };
    } else if (box && stroke.gesture === "underline") {
      points = underlinePoints(box, seed);
      label = { x: box.x, y: box.y + box.h + 18, textAlign: "left" };
    } else if (box && stroke.gesture === "pointer_arrow") {
      const room = ([dx, dy]: Point) => {
        const { tail } = arrowEnds(box, outline, dx, dy);
        const x = dx > 0 ? tail[0] - 10 : tail[0] - 150;
        const y = dy > 0 ? tail[1] : tail[1] - 32;
        return !obstacles.some((o) => x < o.x + o.w && x + 160 > o.x && y < o.y + o.h && y + 32 > o.y);
      };
      const [dx, dy] = ARROW_FROM.find(room) ?? ARROW_FROM[0];
      const { tail, tip } = arrowEnds(box, outline, dx, dy);
      points = arrowPoints(tail, tip, seed);
      label = {
        x: tail[0] + (dx > 0 ? -10 : 10),
        y: dy > 0 ? tail[1] + 6 : tail[1] - 28,
        textAlign: dx > 0 ? "left" : "right",
      };
    } else {
      points = densify(stroke.points.map(([x, y]) => [x + (box?.x ?? 0), y + (box?.y ?? 0)]));
      const b = pointBounds(points);
      label = { x: b.x + b.w + 8, y: b.y - 12, textAlign: "left" };
    }

    const id = `stroke-${stroke.id}`;
    // A gesture joins its target's group so dragging the item takes it along. A free
    // stroke and its callout move as one.
    const groupIds = stroke.target_id ? [`card-${stroke.target_id}`] : stroke.label ? [id] : [];
    const customData = { boardStrokeId: stroke.id, strokeTargetId: stroke.target_id };
    const [ox, oy] = points[0];
    const bounds = pointBounds(points);
    freedraw.push({
      type: "freedraw",
      id,
      x: ox,
      y: oy,
      width: bounds.w,
      height: bounds.h,
      points: points.map(([x, y]) => [x - ox, y - oy]),
      pressures: [],
      simulatePressure: true,
      strokeColor: stroke.color,
      backgroundColor: "transparent",
      strokeWidth: 1,
      groupIds,
      customData,
    });
    if (stroke.label) {
      labels.push({
        type: "text",
        id: `${id}-label`,
        text: stroke.label,
        fontSize: 18,
        strokeColor: stroke.color,
        groupIds,
        customData,
        ...label,
      });
    }
  }

  // Skeleton conversion passes freedraw through untouched, so restore fills in the defaults.
  // It also clears lastCommittedPoint, and without one Excalidraw draws the stroke as still
  // in progress and stops short of its end.
  const restored = restoreElements(freedraw as any, null).map((el: Record<string, any>): Record<string, any> => ({
    ...el,
    lastCommittedPoint: el.points[el.points.length - 1],
  }));
  return { labels, strokes: [...restored, ...kept] };
}
/**
 * Merges canonical backend board items/edges into Excalidraw elements while preserving
 * user-drawn freehand shapes and any positions the user already dragged on the canvas.
 */
export function buildSceneElements(
  items: BoardItem[],
  edges: BoardEdge[],
  existingElements: readonly Record<string, any>[],
  // Called with the id of every item that moved aside for a newly placed one.
  onNudge?: (itemId: string) => void,
  strokes: BoardStroke[] = [],
) {
  const userElements = existingElements.filter((el) => {
    const cd = el.customData as Record<string, unknown> | undefined;
    return !el.isDeleted && !cd?.boardItemId && !cd?.boardEdgeId && !cd?.boardStrokeId;
  });

  const borderless = new Set(
    items.filter((item) => item.kind === "text" || item.kind === "bullet_list").map((item) => item.id),
  );
  const existingPos = new Map<string, { x: number; y: number }>();
  const generatedByItem = new Map<string, Record<string, any>[]>();
  for (const el of existingElements) {
    if (el.isDeleted) continue;
    const cd = el.customData as Record<string, unknown> | undefined;
    if (!cd?.boardItemId) continue;
    const itemId = String(cd.boardItemId);
    // The shape anchors an item. Borderless text is anchored by its first block.
    if (el.id === `item-${itemId}` || (el.id === `text-${itemId}-0` && borderless.has(itemId))) {
      existingPos.set(itemId, { x: el.x, y: el.y });
    }
    const group = generatedByItem.get(itemId) || [];
    group.push(el);
    generatedByItem.set(itemId, group);
  }

  // Keep local sketch edits through status changes and unrelated board updates.
  const preservedSketch: Record<string, any>[] = [];

  const placed = new Map<string, Box>();
  const frameBoxes = new Map<string, Box>();
  const frameOf = new Map<string, string>();
  const skeletons: Record<string, any>[] = [];

  // A newly placed item also stays out of frames it does not belong to.
  const frames = items.filter((item) => item.kind === "frame");
  let placing = "";
  const overlapsExisting = (x: number, y: number, w: number, h: number) => {
    const foreign = frames
      .filter((frame) => !frame.spans.includes(placing))
      .map((frame) => frameBox(frame.spans.map((id) => placed.get(id))))
      .filter((box) => box !== undefined);
    for (const box of [...placed.values(), ...foreign]) {
      const horiz = x < box.x + box.w + 20 && x + w + 20 > box.x;
      const vert = y < box.y + box.h + 20 && y + h + 20 > box.y;
      if (horiz && vert) return true;
    }
    return false;
  };

  // Moves an already laid out item to make room for one placed next to it.
  const nudge = (itemId: string, box: Box) => {
    const from = placed.get(itemId)!;
    const shift = (el: Record<string, any>) =>
      el.customData?.boardItemId === itemId ? { ...el, x: el.x + box.x - from.x, y: el.y + box.y - from.y } : el;
    skeletons.splice(0, skeletons.length, ...skeletons.map(shift));
    preservedSketch.splice(0, preservedSketch.length, ...preservedSketch.map(shift));
    placed.set(itemId, box);
    onNudge?.(itemId);
  };

  // The spot for an item: where the user left it, its placement, next to near_id, or the grid.
  const grid = (index: number, w: number, h: number) => {
    const col = index % 3;
    const row = Math.floor(index / 3);
    const x = 80 + col * (CARD_W + GAP_X);
    let y = 90 + row * (CARD_H + GAP_Y + 40);
    while (overlapsExisting(x, y, w, h)) {
      y += h + GAP_Y;
    }
    return { x, y };
  };
  const place = (item: BoardItem, index: number, w: number, h: number) => {
    let x: number;
    let y: number;
    const saved = existingPos.get(item.id);
    const relative =
      !saved && item.placement?.relation
        ? placeRelative({ w, h }, item.placement.relation, item.placement.ids ?? [], placed, { x: GAP_X, y: GAP_Y })
        : undefined;
    if (saved) {
      x = saved.x;
      y = saved.y;
    } else if (relative) {
      x = relative.x;
      y = relative.y;
      relative.moved.forEach((box, id) => nudge(id, box));
    } else if (item.near_id && placed.has(item.near_id)) {
      const anchor = placed.get(item.near_id)!;
      x = anchor.x + anchor.w + GAP_X;
      y = anchor.y;
      while (overlapsExisting(x, y, w, h)) {
        y += h + GAP_Y;
      }
    } else {
      ({ x, y } = grid(index, w, h));
    }
    placed.set(item.id, { x, y, w, h });
    return { x, y };
  };

  // Lines between items and frames draw after every item is placed.
  const spanning: (() => void)[] = [];
  items.forEach((item, index) => {
    placing = item.id;
    const ctx: SceneContext = {
      placed,
      skeletons,
      preserved: preservedSketch,
      prior: generatedByItem.get(item.id) || [],
      place: (w, h) => place(item, index, w, h),
      grid: (w, h) => grid(index, w, h),
      frameBoxes,
      frameOf,
    };
    const later = (RENDERERS[item.kind] ?? RENDERERS.rectangle)(item, ctx);
    if (later) spanning.push(later);
  });
  for (const draw of spanning) draw();

  for (const edge of edges) {
    const from = placed.get(edge.from_id);
    const to = placed.get(edge.to_id);
    if (!from || !to) continue;
    // Attach to facing sides, including connections to earlier cards and other rows.
    const c = connector(from, to);

    skeletons.push({
      type: "arrow",
      id: `edge-${edge.id}`,
      x: c.x,
      y: c.y,
      points: [
        [0, 0],
        [c.dx, c.dy],
      ],
      strokeColor: edge.is_dependency ? "#64748b" : "#94a3b8",
      strokeStyle: edge.is_dependency ? "solid" : "dashed",
      strokeWidth: 1.5,
      customData: { boardEdgeId: edge.id, from: edge.from_id, to: edge.to_id },
      ...(edge.label ? { label: { text: edge.label, fontSize: 12 } } : {}),
    });
  }

  const freehand = strokeElements(strokes, items, placed, existingElements);
  skeletons.push(...freehand.labels);

  const converted = convertToExcalidrawElements(skeletons as any, {
    regenerateIds: false,
  });

  // Bound labels belong to the same item or edge as their container.
  const tags = new Map(skeletons.map((el) => [el.id, el.customData]));
  // Frames are sized around their items here, and every part of a framed item joins the frame.
  const settle = (el: Record<string, any>) => {
    if (el.type === "text" && el.containerId) el = { ...el, customData: tags.get(el.containerId) };
    const box = frameBoxes.get(el.id);
    if (box) return { ...el, x: box.x, y: box.y, width: box.w, height: box.h };
    const frameId = frameOf.get(String(el.customData?.boardItemId ?? "")) ?? null;
    return el.frameId === frameId ? el : { ...el, frameId };
  };

  // Keep preserved sketches and agent and user freehand strokes above generated cards so
  // drawings, circles, and cross-outs stay visible.
  return [...converted.map(settle), ...preservedSketch.map(settle), ...freehand.strokes, ...userElements];
}

export type EdgeRef = { from: string; to: string };

/** The board items and arrows behind the selected canvas elements. Arrows are named by their two item ids. */
export function extractSelection(
  elements: readonly Record<string, any>[],
  selectedElementIds: Record<string, boolean>,
): { ids: string[]; edges: EdgeRef[] } {
  const ids = new Set<string>();
  const edges = new Map<string, EdgeRef>();
  for (const el of elements) {
    if (!selectedElementIds[el.id]) continue;
    const cd = el.customData;
    const boardId = cd?.boardItemId ?? cd?.boardStrokeId;
    if (boardId) ids.add(String(boardId));
    if (cd?.boardEdgeId && cd.from && cd.to) edges.set(String(cd.boardEdgeId), { from: String(cd.from), to: String(cd.to) });
  }
  return { ids: Array.from(ids), edges: Array.from(edges.values()) };
}
