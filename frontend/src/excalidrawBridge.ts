import { layoutText } from "./cardLayout";
import { placeRelative } from "./placement";
import { convertToExcalidrawElements, getCommonBounds, restoreElements } from "@excalidraw/excalidraw";
import { arrowEnds, arrowPoints, circlePoints, densify, pointBounds, underlinePoints, type Point } from "./freehand";
import { shapeBounds, sketchSkeletons } from "./sketch";
import type { BoardEdge, BoardItem, BoardStroke, ItemStatus } from "./types";

const STATUS_STYLE: Record<
  ItemStatus,
  {
    strokeColor: string;
    backgroundColor: string;
    strokeStyle: "solid" | "dashed";
    opacity: number;
  }
> = {
  assumed: {
    strokeColor: "#94a3b8",
    backgroundColor: "#f8fafc",
    strokeStyle: "dashed",
    opacity: 85,
  },
  open: {
    strokeColor: "#d97706",
    backgroundColor: "#fef3c7",
    strokeStyle: "solid",
    opacity: 100,
  },
  settled: {
    strokeColor: "#059669",
    backgroundColor: "#ecfdf5",
    strokeStyle: "solid",
    opacity: 100,
  },
  flagged: {
    strokeColor: "#ea580c",
    backgroundColor: "#ffedd5",
    strokeStyle: "dashed",
    opacity: 100,
  },
  struck: {
    strokeColor: "#e11d48",
    backgroundColor: "#fff1f2",
    strokeStyle: "dashed",
    opacity: 55,
  },
};

const CARD_W = 264;
const CARD_H = 128;
// Wide enough that a connector label between two cards leaves the line visible on both sides.
const GAP_X = 120;
const GAP_Y = 54;

const PAD = 16;
const DIAMOND_W = 300;
const FRAME_PAD = 28;

type Box = { x: number; y: number; w: number; h: number };

// A straight connector between the facing sides of two boxes, used for arrows and lines.
function connector(from: Box, to: Box) {
  const cx = from.x + from.w / 2;
  const cy = from.y + from.h / 2;
  const tx = to.x + to.w / 2;
  const ty = to.y + to.h / 2;
  const horizontal = Math.abs(tx - cx) >= (from.w + to.w) / 2;
  const sx = horizontal ? Math.sign(tx - cx) : 0;
  const sy = horizontal ? 0 : Math.sign(ty - cy);
  const x = cx + sx * (from.w / 2 + 5);
  const y = cy + sy * (from.h / 2 + 5);
  return { x, y, dx: tx - sx * (to.w / 2 + 5) - x, dy: ty - sy * (to.h / 2 + 5) - y };
}

// The padded box a frame draws around its placed members.
function frameBox(members: (Box | undefined)[]): Box | undefined {
  const boxes = members.filter((box) => box !== undefined);
  if (boxes.length === 0) return undefined;
  const x = Math.min(...boxes.map((b) => b.x)) - FRAME_PAD;
  const y = Math.min(...boxes.map((b) => b.y)) - FRAME_PAD;
  return {
    x,
    y,
    w: Math.max(...boxes.map((b) => b.x + b.w)) + FRAME_PAD - x,
    h: Math.max(...boxes.map((b) => b.y + b.h)) + FRAME_PAD - y,
  };
}

// The red cross-out stroke drawn over a struck item.
function strikeLine(itemId: string, x: number, y: number, w: number, h: number, groupIds: string[] = []) {
  return {
    type: "line",
    id: `strike-${itemId}`,
    groupIds,
    x,
    y,
    points: [
      [0, 0],
      [w, h],
    ],
    strokeColor: "#e11d48",
    strokeWidth: 2.5,
    roughness: 1,
    customData: { boardItemId: itemId, isStrikeOverlay: true },
  };
}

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
  // Frames and lines between items are laid out after the items they span.
  const spanning: BoardItem[] = [];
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

  items.forEach((item, index) => {
    const style = STATUS_STYLE[item.status] ?? STATUS_STYLE.assumed;
    placing = item.id;

    if (item.kind === "sketch" && item.shapes && item.shapes.length > 0) {
      const b = shapeBounds(item.shapes);
      let w = b.maxX - b.minX;
      let h = b.maxY - b.minY;
      const prior = (generatedByItem.get(item.id) || []).filter((el) => !el.customData?.isStrikeOverlay);
      const sameVersion = prior[0]?.customData?.sketchSource === JSON.stringify(item.shapes);

      let ox: number;
      let oy: number;
      if (prior.length > 0) {
        const [left, top, right, bottom] = getCommonBounds(prior as any);
        ox = left;
        oy = top;
        if (sameVersion) {
          w = right - left;
          h = bottom - top;
        }
      } else {
        const col = index % 3;
        const row = Math.floor(index / 3);
        ox = 80 + col * (CARD_W + GAP_X);
        oy = 90 + row * (CARD_H + GAP_Y + 40);
        while (overlapsExisting(ox, oy, w, h)) {
          oy += h + GAP_Y;
        }
      }

      if (sameVersion) {
        preservedSketch.push(...prior);
      } else {
        skeletons.push(...sketchSkeletons(item, ox, oy, b));
      }
      placed.set(item.id, { x: ox, y: oy, w, h });

      if (item.status === "struck") {
        skeletons.push({
          type: "line",
          id: `strike-${item.id}`,
          x: ox,
          y: oy,
          points: [
            [0, 0],
            [w, h],
          ],
          strokeColor: "#e11d48",
          strokeWidth: 3,
          roughness: 2,
          customData: { boardItemId: item.id, isStrikeOverlay: true },
        });
      }
      return;
    }

    if (item.kind === "frame" || (item.kind === "line" && item.spans.length === 2)) {
      spanning.push(item);
      return;
    }

    // Size the shape around its text. Ellipses and diamonds grow until the text fits inside.
    const kind = item.kind;
    const plain = borderless.has(item.id);
    const centered = kind === "ellipse" || kind === "diamond";
    const text = layoutText(item, plain ? CARD_W : kind === "diamond" ? 140 : kind === "ellipse" ? 168 : CARD_W - 2 * PAD);
    let w = CARD_W;
    let height = text.height + 2 * PAD;
    if (kind === "ellipse") {
      height = Math.max(110, (text.height + PAD) / Math.sqrt(1 - ((text.width + PAD) / w) ** 2));
    } else if (kind === "diamond") {
      w = DIAMOND_W;
      height = Math.max(120, (text.height + PAD) / (1 - (text.width + PAD) / w));
    } else if (kind === "line") {
      height = 0;
    } else if (plain) {
      w = text.width;
      height = text.height;
    }

    const groupIds = [`card-${item.id}`];
    const note = kind === "note";
    const sticky = note && item.status === "assumed";

    let x: number;
    let y: number;
    const saved = existingPos.get(item.id);
    const relative =
      !saved && item.placement?.relation
        ? placeRelative({ w, h: height }, item.placement.relation, item.placement.ids ?? [], placed, { x: GAP_X, y: GAP_Y })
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
      while (overlapsExisting(x, y, w, height)) {
        y += height + GAP_Y;
      }
    } else {
      const col = index % 3;
      const row = Math.floor(index / 3);
      x = 80 + col * (CARD_W + GAP_X);
      y = 90 + row * (CARD_H + GAP_Y + 40);
      while (overlapsExisting(x, y, w, height)) {
        y += height + GAP_Y;
      }
    }

    placed.set(item.id, { x, y, w, h: height });

    const stroke = {
      strokeColor: sticky ? "#fcd34d" : style.strokeColor,
      strokeStyle: sticky ? "solid" : style.strokeStyle,
      strokeWidth: item.status === "open" || item.status === "flagged" ? 2.5 : note ? 1 : 1.5,
      opacity: style.opacity,
      customData: { boardItemId: item.id },
    };

    if (kind === "line") {
      skeletons.push({
        type: "line",
        id: `item-${item.id}`,
        x,
        y,
        points: [
          [0, 0],
          [w, 0],
        ],
        ...stroke,
      });
      if (item.status === "struck") skeletons.push(strikeLine(item.id, x + w / 2 - 12, y - 12, 24, 24));
      return;
    }

    if (!plain) {
      skeletons.push({
        type: centered ? kind : "rectangle",
        id: `item-${item.id}`,
        x,
        y,
        width: w,
        height,
        backgroundColor: sticky ? "#fffbeb" : style.backgroundColor,
        fillStyle: "solid",
        roughness: 1,
        roundness: note || centered ? null : { type: 3 },
        groupIds,
        ...stroke,
      });
    }

    const top = plain ? y : y + (height - text.height) / 2;
    text.blocks.forEach(({ y: offset, width: _, ...block }, i) => {
      skeletons.push({
        type: "text",
        id: `text-${item.id}-${i}`,
        // Excalidraw reads x as the middle of center-aligned text.
        x: centered ? x + w / 2 : plain ? x : x + PAD,
        y: top + offset,
        ...block,
        // Borderless text has no outline, so its title carries the status color.
        ...(plain && i === 0 && item.status !== "assumed" ? { strokeColor: style.strokeColor } : {}),
        textAlign: centered ? "center" : "left",
        fontFamily: 2,
        lineHeight: 1.3,
        opacity: style.opacity,
        groupIds,
        customData: { boardItemId: item.id },
      });
    });

    if (item.status === "struck") {
      // Stay inside the outline. A diamond or ellipse does not reach its corners.
      const ix = plain ? 0 : kind === "diamond" ? w / 4 : kind === "ellipse" ? w * 0.15 : 10;
      const iy = plain ? 0 : kind === "diamond" ? height / 4 : kind === "ellipse" ? height * 0.15 : 10;
      skeletons.push(strikeLine(item.id, x + ix, y + iy, w - 2 * ix, height - 2 * iy, groupIds));
    }
  });

  for (const item of spanning) {
    const style = STATUS_STYLE[item.status] ?? STATUS_STYLE.assumed;
    const boxes = item.spans.map((id) => placed.get(id)).filter((box) => box !== undefined);
    if (item.kind === "line") {
      if (boxes.length !== 2) continue;
      const c = connector(boxes[0], boxes[1]);
      skeletons.push({
        type: "line",
        id: `item-${item.id}`,
        x: c.x,
        y: c.y,
        points: [
          [0, 0],
          [c.dx, c.dy],
        ],
        strokeColor: style.strokeColor,
        strokeStyle: style.strokeStyle,
        strokeWidth: item.status === "open" || item.status === "flagged" ? 2.5 : 1.5,
        opacity: style.opacity,
        customData: { boardItemId: item.id },
      });
      placed.set(item.id, {
        x: Math.min(c.x, c.x + c.dx),
        y: Math.min(c.y, c.y + c.dy),
        w: Math.abs(c.dx),
        h: Math.abs(c.dy),
      });
      if (item.status === "struck") {
        skeletons.push(strikeLine(item.id, c.x + c.dx / 2 - 12, c.y + c.dy / 2 - 12, 24, 24));
      }
      continue;
    }

    const box = frameBox(boxes);
    if (!box) continue;
    const frameId = `item-${item.id}`;
    // Excalidraw draws frames in one fixed style, so a frame shows no status besides the cross-out.
    skeletons.push({
      type: "frame",
      id: frameId,
      name: item.title,
      children: [],
      customData: { boardItemId: item.id },
    });
    frameBoxes.set(frameId, box);
    placed.set(item.id, box);
    for (const id of item.spans) frameOf.set(id, frameId);
    if (item.status === "struck") skeletons.push(strikeLine(item.id, box.x, box.y, box.w, box.h));
  }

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
      customData: { boardEdgeId: edge.id },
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

export function extractSelectedBoardIds(
  elements: readonly Record<string, any>[],
  selectedElementIds: Record<string, boolean>,
): string[] {
  const ids = new Set<string>();
  for (const el of elements) {
    if (!selectedElementIds[el.id]) continue;
    const boardId = el.customData?.boardItemId;
    if (boardId) ids.add(String(boardId));
  }
  return Array.from(ids);
}
