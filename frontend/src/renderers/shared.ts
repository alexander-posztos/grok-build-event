import type { BoardItem, ItemStatus } from "../types";

// What a renderer in this folder gets for one item. buildSceneElements makes one per item.
export type Box = { x: number; y: number; w: number; h: number };
export type Skeleton = Record<string, any>;
export type SceneContext = {
  // Every item laid out so far, by id. Lines, frames, arrows and strokes attach to these.
  placed: Map<string, Box>;
  // Excalidraw element skeletons, converted after every item is rendered.
  skeletons: Skeleton[];
  // Elements kept exactly as they are on the canvas, such as an unchanged sketch.
  preserved: Skeleton[];
  // This item's elements from the previous sync.
  prior: Skeleton[];
  // Picks the item's spot (where the user left it, its placement, near_id, or the default
  // grid), records it in placed and returns its top-left corner.
  place: (w: number, h: number) => { x: number; y: number };
  // The default grid spot for the item, moved down until it overlaps nothing.
  grid: (w: number, h: number) => { x: number; y: number };
  // Frames are sized and filled after conversion: frame element id to box, member item id to frame element id.
  frameBoxes: Map<string, Box>;
  frameOf: Map<string, string>;
};
// Renders one item into ctx. A returned function runs once every item is placed, for kinds
// that follow other items (lines between two items, frames).
export type Renderer = (item: BoardItem, ctx: SceneContext) => void | (() => void);

export const STATUS_STYLE: Record<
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

export const statusStyle = (item: BoardItem) => STATUS_STYLE[item.status] ?? STATUS_STYLE.assumed;

export const CARD_W = 264;
export const CARD_H = 128;
// Wide enough that a connector label between two cards leaves the line visible on both sides.
export const GAP_X = 120;
export const GAP_Y = 54;

export const PAD = 16;
const FRAME_PAD = 28;

// A straight connector between the facing sides of two boxes, used for arrows and lines.
export function connector(from: Box, to: Box) {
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
export function frameBox(members: (Box | undefined)[]): Box | undefined {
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
export function strikeLine(itemId: string, x: number, y: number, w: number, h: number, groupIds: string[] = []) {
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

// The outline style of a shape item. Open and flagged items draw a heavier line.
export function outline(item: BoardItem, thin = 1.5) {
  const style = statusStyle(item);
  return {
    strokeColor: style.strokeColor,
    strokeStyle: style.strokeStyle,
    strokeWidth: item.status === "open" || item.status === "flagged" ? 2.5 : thin,
    opacity: style.opacity,
    customData: { boardItemId: item.id },
  };
}

// Text elements for an item's laid out blocks. x is the left edge, or the middle when centered.
export function textElements(
  item: BoardItem,
  blocks: { y: number; width: number; [key: string]: unknown }[],
  x: number,
  top: number,
  centered: boolean,
  groupIds: string[],
  extra: (i: number) => Skeleton = () => ({}),
) {
  return blocks.map(({ y: offset, width: _, ...block }, i) => ({
    type: "text",
    id: `text-${item.id}-${i}`,
    x,
    y: top + offset,
    ...block,
    ...extra(i),
    textAlign: centered ? "center" : "left",
    fontFamily: 2,
    lineHeight: 1.3,
    opacity: statusStyle(item).opacity,
    groupIds,
    customData: { boardItemId: item.id },
  }));
}
