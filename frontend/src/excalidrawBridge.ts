import { layoutCard } from "./cardLayout";
import { convertToExcalidrawElements, getCommonBounds } from "@excalidraw/excalidraw";
import type { BoardEdge, BoardItem, ItemStatus, SketchShape } from "./types";

const STATUS_STYLE: Record<
  ItemStatus,
  {
    strokeColor: string;
    backgroundColor: string;
    strokeStyle: "solid" | "dashed";
    opacity: number;
    badge: string;
  }
> = {
  assumed: {
    strokeColor: "#94a3b8",
    backgroundColor: "#f8fafc",
    strokeStyle: "dashed",
    opacity: 85,
    badge: "ASSUMED",
  },
  open: {
    strokeColor: "#d97706",
    backgroundColor: "#fef3c7",
    strokeStyle: "solid",
    opacity: 100,
    badge: "OPEN",
  },
  settled: {
    strokeColor: "#059669",
    backgroundColor: "#ecfdf5",
    strokeStyle: "solid",
    opacity: 100,
    badge: "DECIDED",
  },
  flagged: {
    strokeColor: "#ea580c",
    backgroundColor: "#ffedd5",
    strokeStyle: "dashed",
    opacity: 100,
    badge: "REVIEW",
  },
  struck: {
    strokeColor: "#e11d48",
    backgroundColor: "#fff1f2",
    strokeStyle: "dashed",
    opacity: 55,
    badge: "STRUCK",
  },
};

const CARD_W = 264;
const CARD_H = 128;
const GAP_X = 68;
const GAP_Y = 54;

const SKETCH_TITLE_OFFSET = 30;
const SKETCH_STROKE = "#1e293b";

// Local-coordinate bounding box of a sketch's shapes.
function shapeBounds(shapes: SketchShape[]) {
  let minX = Infinity;
  let minY = Infinity;
  let maxX = -Infinity;
  let maxY = -Infinity;
  const grow = (x: number, y: number) => {
    minX = Math.min(minX, x);
    minY = Math.min(minY, y);
    maxX = Math.max(maxX, x);
    maxY = Math.max(maxY, y);
  };
  for (const s of shapes) {
    if ("x1" in s) {
      grow(s.x1, s.y1);
      grow(s.x2, s.y2);
    } else if (s.type === "text") {
      grow(s.x, s.y);
      grow(s.x + s.text.length * 9, s.y + 24);
    } else {
      grow(s.x, s.y);
      grow(s.x + s.width, s.y + s.height);
    }
  }
  if (minX === Infinity) {
    minX = minY = 0;
    maxX = maxY = 100;
  }
  return { minX, minY, maxX, maxY };
}

// Skeleton elements for one sketch: a small title line plus the agent's shapes,
// all tagged with the item id and version so sync can tell them apart later.
function sketchSkeletons(item: BoardItem, ox: number, oy: number, bounds: ReturnType<typeof shapeBounds>) {
  const tag = { boardItemId: item.id };
  const out: Record<string, any>[] = [
    {
      type: "text",
      id: `sketch-${item.id}-title`,
      x: ox,
      y: oy,
      text: `${item.id} · ${item.title}`,
      fontSize: 13,
      fontFamily: 2,
      strokeColor: "#64748b",
      customData: { ...tag, sketchSource: JSON.stringify([item.title, item.shapes]) },
    },
  ];
  // Normalize so the drawing starts at the item origin even if the agent used
  // coordinates that do not start at 0,0.
  ox -= bounds.minX;
  const sy = oy + SKETCH_TITLE_OFFSET - bounds.minY;
  item.shapes.forEach((s, i) => {
    const id = `sketch-${item.id}-${i}`;
    if ("x1" in s) {
      out.push({
        type: s.type,
        id,
        x: ox + s.x1,
        y: sy + s.y1,
        points: [
          [0, 0],
          [s.x2 - s.x1, s.y2 - s.y1],
        ],
        strokeColor: SKETCH_STROKE,
        strokeWidth: 1.5,
        customData: tag,
        // Excalidraw skeletons only support labels on arrows, not plain lines.
        ...(s.label && s.type === "arrow" ? { label: { text: s.label, fontSize: 13 } } : {}),
      });
    } else if (s.type === "text") {
      out.push({
        type: "text",
        id,
        x: ox + s.x,
        y: sy + s.y,
        text: s.text,
        fontSize: 15,
        fontFamily: 2,
        strokeColor: SKETCH_STROKE,
        customData: tag,
      });
    } else {
      out.push({
        type: s.type,
        id,
        x: ox + s.x,
        y: sy + s.y,
        width: s.width,
        height: s.height,
        strokeColor: SKETCH_STROKE,
        backgroundColor: "transparent",
        strokeWidth: 1.5,
        roughness: 1,
        customData: tag,
        ...(s.label ? { label: { text: s.label, fontSize: 14 } } : {}),
      });
    }
  });
  return out;
}

/**
 * Merges canonical backend board items/edges into Excalidraw elements while preserving
 * user-drawn freehand shapes and any positions the user already dragged on the canvas.
 */
export function buildSceneElements(
  items: BoardItem[],
  edges: BoardEdge[],
  existingElements: readonly Record<string, any>[],
) {
  const userElements = existingElements.filter((el) => {
    const cd = el.customData as Record<string, unknown> | undefined;
    return !el.isDeleted && !cd?.boardItemId && !cd?.boardEdgeId;
  });

  const existingPos = new Map<string, { x: number; y: number }>();
  const generatedByItem = new Map<string, Record<string, any>[]>();
  for (const el of existingElements) {
    if (el.isDeleted) continue;
    const cd = el.customData as Record<string, unknown> | undefined;
    if (!cd?.boardItemId) continue;
    const itemId = String(cd.boardItemId);
    if (el.type === "rectangle") {
      existingPos.set(itemId, { x: el.x, y: el.y });
    }
    const group = generatedByItem.get(itemId) || [];
    group.push(el);
    generatedByItem.set(itemId, group);
  }

  // Keep local sketch edits through status changes and unrelated board updates.
  const preservedSketch: Record<string, any>[] = [];

  const placed = new Map<string, { x: number; y: number; w: number; h: number }>();
  const skeletons: Record<string, any>[] = [];

  const overlapsExisting = (x: number, y: number, w: number, h: number) => {
    for (const box of placed.values()) {
      const horiz = x < box.x + box.w + 20 && x + w + 20 > box.x;
      const vert = y < box.y + box.h + 20 && y + h + 20 > box.y;
      if (horiz && vert) return true;
    }
    return false;
  };

  items.forEach((item, index) => {
    const style = STATUS_STYLE[item.status] ?? STATUS_STYLE.assumed;

    if (item.kind === "sketch" && item.shapes && item.shapes.length > 0) {
      const b = shapeBounds(item.shapes);
      let w = b.maxX - b.minX;
      let h = b.maxY - b.minY + SKETCH_TITLE_OFFSET;
      const prior = (generatedByItem.get(item.id) || []).filter((el) => !el.customData?.isStrikeOverlay);
      const title = prior.find((el) => el.id === `sketch-${item.id}-title`);
      const sameVersion = title?.customData?.sketchSource === JSON.stringify([item.title, item.shapes]);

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

    const { height, blocks, padding } = layoutCard(item, CARD_W, style.badge);
    const groupIds = [`card-${item.id}`];
    const note = item.kind === "note";
    const sticky = note && item.status === "assumed";

    let x: number;
    let y: number;
    const saved = existingPos.get(item.id);
    if (saved) {
      x = saved.x;
      y = saved.y;
    } else if (item.near_id && placed.has(item.near_id)) {
      const anchor = placed.get(item.near_id)!;
      x = anchor.x + anchor.w + GAP_X;
      y = anchor.y;
      while (overlapsExisting(x, y, CARD_W, height)) {
        y += height + GAP_Y;
      }
    } else {
      const col = index % 3;
      const row = Math.floor(index / 3);
      x = 80 + col * (CARD_W + GAP_X);
      y = 90 + row * (CARD_H + GAP_Y + 40);
      while (overlapsExisting(x, y, CARD_W, height)) {
        y += height + GAP_Y;
      }
    }

    placed.set(item.id, { x, y, w: CARD_W, h: height });

    skeletons.push({
      type: "rectangle",
      id: `item-${item.id}`,
      x,
      y,
      width: CARD_W,
      height,
      strokeColor: sticky ? "#fde68a" : style.strokeColor,
      backgroundColor: sticky ? "#fffbeb" : style.backgroundColor,
      fillStyle: "solid",
      strokeStyle: sticky ? "solid" : style.strokeStyle,
      strokeWidth: item.status === "open" || item.status === "flagged" ? 2.5 : note ? 1 : 1.5,
      roughness: item.kind === "sketch" ? 2 : 1,
      opacity: style.opacity,
      roundness: note ? null : { type: 3 },
      customData: { boardItemId: item.id },
      groupIds,
    });

    blocks.forEach(({ y: offset, ...block }, i) => {
      skeletons.push({
        type: "text",
        id: `text-${item.id}-${i}`,
        x: x + padding,
        y: y + offset,
        ...block,
        fontFamily: 2,
        lineHeight: 1.3,
        opacity: style.opacity,
        groupIds,
        customData: { boardItemId: item.id },
      });
    });

    if (item.status === "struck") {
      skeletons.push({
        type: "line",
        id: `strike-${item.id}`,
        groupIds,
        x: x + 10,
        y: y + 10,
        points: [
          [0, 0],
          [CARD_W - 20, height - 20],
        ],
        strokeColor: "#e11d48",
        strokeWidth: 3,
        roughness: 2,
        customData: { boardItemId: item.id, isStrikeOverlay: true },
      });
    }
  });

  for (const edge of edges) {
    const from = placed.get(edge.from_id);
    const to = placed.get(edge.to_id);
    if (!from || !to) continue;
    // Attach to facing sides, including connections to earlier cards and other rows.
    const cx = from.x + from.w / 2;
    const cy = from.y + from.h / 2;
    const tx = to.x + to.w / 2;
    const ty = to.y + to.h / 2;
    const horizontal = Math.abs(tx - cx) >= (from.w + to.w) / 2;
    const sx = horizontal ? Math.sign(tx - cx) : 0;
    const sy = horizontal ? 0 : Math.sign(ty - cy);
    const startX = cx + sx * (from.w / 2 + 5);
    const startY = cy + sy * (from.h / 2 + 5);
    const dx = tx - sx * (to.w / 2 + 5) - startX;
    const dy = ty - sy * (to.h / 2 + 5) - startY;

    skeletons.push({
      type: "arrow",
      id: `edge-${edge.id}`,
      x: startX,
      y: startY,
      points: [
        [0, 0],
        [dx, dy],
      ],
      strokeColor: edge.is_dependency ? "#64748b" : "#94a3b8",
      strokeStyle: edge.is_dependency ? "solid" : "dashed",
      strokeWidth: 1.5,
      customData: { boardEdgeId: edge.id },
      ...(edge.label ? { label: { text: edge.label, fontSize: 12 } } : {}),
    });
  }

  const converted = convertToExcalidrawElements(skeletons as any, {
    regenerateIds: false,
  });

  // Bound labels belong to the same item or edge as their container.
  const tags = new Map(skeletons.map((el) => [el.id, el.customData]));
  const tagged = converted.map((el) => {
    if (el.type !== "text" || !el.containerId) return el;
    return { ...el, customData: tags.get(el.containerId) };
  });

  // Keep preserved sketches and user freehand strokes above generated cards so
  // drawings, circles, and cross-outs stay visible.
  return [...tagged, ...preservedSketch, ...userElements];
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
