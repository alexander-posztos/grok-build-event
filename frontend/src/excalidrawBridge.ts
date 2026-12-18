/// <reference types="vite/client" />
import { placeRelative } from "./placement";
import { convertToExcalidrawElements, restoreElements } from "@excalidraw/excalidraw";
import { arrowEnds, arrowPoints, circlePoints, densify, pointBounds, underlinePoints, type Point } from "./freehand";
import { roundCorners, routeArrows } from "./arrowRouting";
import type { BoardEdge, BoardItem, BoardStroke } from "./types";
import { FILL_KINDS, PALETTE, THEME } from "./theme";
import { CARD_H, CARD_W, GAP_X, GAP_Y, frameBox, type Box, type Renderer, type SceneContext } from "./renderers/shared";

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
      strokeWidth: THEME.strokeWidth,
      roughness: THEME.roughness,
      groupIds,
      customData,
    });
    if (stroke.label) {
      labels.push({
        type: "text",
        id: `${id}-label`,
        text: stroke.label,
        fontSize: 18,
        fontFamily: THEME.fontFamily,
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
  // The top-left of everything an item drew, where it stays after its kind changed.
  const corner = new Map<string, { x: number; y: number }>();
  // The placement stamp each item was drawn with. See movedItem.
  const drawnAt = new Map<string, unknown>();
  const generatedByItem = new Map<string, Record<string, any>[]>();
  for (const el of existingElements) {
    if (el.isDeleted) continue;
    const cd = el.customData as Record<string, unknown> | undefined;
    if (!cd?.boardItemId) continue;
    const itemId = String(cd.boardItemId);
    // The shape anchors an item. Borderless text is anchored by its first block, unless it
    // was a shape until now, so a shape turned into text keeps the shape's corner.
    const firstBlock = el.id === `text-${itemId}-0` && borderless.has(itemId) && !existingPos.has(itemId);
    if (el.id === `item-${itemId}` || firstBlock) {
      existingPos.set(itemId, { x: el.x, y: el.y });
    }
    const c = corner.get(itemId);
    corner.set(itemId, { x: Math.min(c?.x ?? el.x, el.x), y: Math.min(c?.y ?? el.y, el.y) });
    drawnAt.set(itemId, cd.placedAt);
    const group = generatedByItem.get(itemId) || [];
    group.push(el);
    generatedByItem.set(itemId, group);
  }

  // move_item and arrange_items give an item a new placement stamp. Until it is drawn with
  // that stamp, the spot it was drawn at no longer counts and its placement lays it out again.
  const movedItem = (item: BoardItem) => item.placement?.at !== undefined && drawnAt.get(item.id) !== item.placement.at;
  const savedSpot = (item: BoardItem) => (movedItem(item) ? undefined : existingPos.get(item.id) ?? corner.get(item.id));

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
    const saved = savedSpot(item);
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
  const unplaced = new Set(items.map((item) => item.id));
  const render = ({ item, index }: { item: BoardItem; index: number }) => {
    placing = item.id;
    unplaced.delete(item.id);
    const ctx: SceneContext = {
      placed,
      skeletons,
      preserved: preservedSketch,
      prior: generatedByItem.get(item.id) || [],
      moved: movedItem(item),
      place: (w, h) => place(item, index, w, h),
      frameBoxes,
      frameOf,
    };
    const later = (RENDERERS[item.kind] ?? RENDERERS.rectangle)(item, ctx);
    if (later) spanning.push(later);
  };
  // Items that keep their spot are laid out first, so a new or moved item makes room among
  // all of them. One laid out relative to items not drawn yet waits for them, so a moved item
  // can sit next to one added after it. Only a cycle leaves everything waiting, then board order wins.
  const waits = (item: BoardItem) => !savedSpot(item) && (item.placement?.ids ?? []).some((id) => unplaced.has(id));
  const entries = items.map((item, index) => ({ item, index }));
  let queue = [...entries.filter(({ item }) => savedSpot(item)), ...entries.filter(({ item }) => !savedSpot(item))];
  while (queue.length) {
    const blocked: typeof queue = [];
    for (const entry of queue) {
      if (waits(entry.item)) blocked.push(entry);
      else render(entry);
    }
    if (blocked.length === queue.length) render(blocked.shift()!);
    queue = blocked;
  }
  for (const draw of spanning) draw();

  // Arrows attach to facing sides and bend around every shape and frame between their two
  // items. A frame holding one of the two ends is not in the way.
  const obstacles = items.filter((item) => item.kind !== "line").map((item) => item.id);
  const routes = routeArrows(
    edges.map((edge) => ({ id: edge.id, from: edge.from_id, to: edge.to_id })),
    placed,
    obstacles,
  );
  for (const edge of edges) {
    const route = routes.get(edge.id);
    if (!route) continue;
    const [[x, y]] = route;
    skeletons.push({
      type: "arrow",
      id: `edge-${edge.id}`,
      x,
      y,
      points: roundCorners(route).map(([px, py]) => [px - x, py - y]),
      strokeColor: edge.is_dependency ? THEME.edge : PALETTE.slate.stroke,
      strokeStyle: edge.is_dependency ? "solid" : "dashed",
      strokeWidth: THEME.thinStrokeWidth,
      roughness: THEME.roughness,
      customData: { boardEdgeId: edge.id, from: edge.from_id, to: edge.to_id },
      ...(edge.label ? { label: { text: edge.label, fontSize: 12, fontFamily: THEME.fontFamily } } : {}),
    });
  }

  const freehand = strokeElements(strokes, items, placed, existingElements);
  skeletons.push(...freehand.labels);

  const converted = convertToExcalidrawElements(skeletons as any, {
    regenerateIds: false,
  });

  // Bound labels belong to the same item or edge as their container.
  const tags = new Map(skeletons.map((el) => [el.id, el.customData]));
  const stamps = new Map(items.map((item) => [item.id, item.placement?.at]));
  // A fillable item's saved fill, "none" for the status fill, as update_item takes it.
  const fillable = new Map(items.filter((item) => FILL_KINDS.has(item.kind)).map((item) => [item.id, item.fill || "none"]));
  // Frames are sized around their items here, and every part of a framed item joins the frame.
  // Every element of an item records the placement stamp it was drawn with, and a fillable
  // item's shape the background it was drawn with and its saved fill (see pickedFills).
  const settle = (el: Record<string, any>) => {
    // A preserved label already carries its tag, and its container has no skeleton.
    if (el.type === "text" && tags.has(el.containerId)) el = { ...el, customData: tags.get(el.containerId) };
    const itemId = String(el.customData?.boardItemId ?? "");
    const at = stamps.get(itemId);
    if (at !== undefined && el.customData.placedAt !== at) el = { ...el, customData: { ...el.customData, placedAt: at } };
    if (fillable.has(itemId) && el.id === `item-${itemId}`) {
      el = { ...el, customData: { ...el.customData, drawnFill: el.backgroundColor, savedFill: fillable.get(itemId) } };
    }
    const box = frameBoxes.get(el.id);
    if (box) return { ...el, x: box.x, y: box.y, width: box.w, height: box.h };
    const frameId = frameOf.get(String(el.customData?.boardItemId ?? "")) ?? null;
    return el.frameId === frameId ? el : { ...el, frameId };
  };

  // Keep preserved sketches and agent and user freehand strokes above generated cards so
  // drawings and circles stay visible.
  return [...converted.map(settle), ...preservedSketch.map(settle), ...freehand.strokes, ...userElements];
}

// The fill each fillable item's shape asks for, as update_item takes it, next to the fill saved
// on the board. A shape still at its drawn colour asks for the saved fill. A colour picked with
// the canvas background picker asks for that colour, and transparent for "none". Shorthand hex
// is spelled out, and colours update_item cannot store are skipped.
export function pickedFills(elements: readonly Record<string, any>[]) {
  const picked = new Map<string, { fill: string; saved: string }>();
  for (const el of elements) {
    const cd = el.customData;
    if (el.isDeleted || cd?.drawnFill === undefined || el.id !== `item-${cd.boardItemId}`) continue;
    const bg = String(el.backgroundColor).toLowerCase().replace(/^#(\w)(\w)(\w)$/, "#$1$1$2$2$3$3");
    const fill = el.backgroundColor === cd.drawnFill ? cd.savedFill : bg === "transparent" ? "none" : bg;
    if (/^#[0-9a-f]{6}$|^none$/.test(fill)) picked.set(String(cd.boardItemId), { fill, saved: cd.savedFill });
  }
  return picked;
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
