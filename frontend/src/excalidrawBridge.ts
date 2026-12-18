import { layoutText } from "./cardLayout";
import { convertToExcalidrawElements, getCommonBounds } from "@excalidraw/excalidraw";
import type { BoardEdge, BoardItem, ItemStatus, SketchShape } from "./types";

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
    opacity: 75,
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
      text: item.title,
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

  items.forEach((item, index) => {
    const style = STATUS_STYLE[item.status] ?? STATUS_STYLE.assumed;
    placing = item.id;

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
    if (saved) {
      x = saved.x;
      y = saved.y;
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

    if (item.status === "struck" && plain) {
      // Borderless text is struck through its title line, like a strikethrough.
      const title = text.blocks[0];
      skeletons.push(strikeLine(item.id, x, y + title.fontSize * 0.65, title.width, 0, groupIds));
    } else if (item.status === "struck") {
      // Stay inside the outline. A diamond or ellipse does not reach its corners.
      const ix = kind === "diamond" ? w / 4 : kind === "ellipse" ? w * 0.15 : 10;
      const iy = kind === "diamond" ? height / 4 : kind === "ellipse" ? height * 0.15 : 10;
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

  // Keep preserved sketches and user freehand strokes above generated cards so
  // drawings, circles, and cross-outs stay visible.
  return [...converted.map(settle), ...preservedSketch.map(settle), ...userElements];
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
