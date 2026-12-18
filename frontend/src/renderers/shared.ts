import { getCommonBounds } from "@excalidraw/excalidraw";
import { anchor, facingSides } from "../arrowRouting";
import { iconSkeletons, type IconName } from "../itemIcons";
import { PALETTE, THEME } from "../theme";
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
  // True when move_item or arrange_items moved the item since its prior elements were drawn.
  moved: boolean;
  // Picks the item's spot (where the user left it, its placement, near_id, or the default
  // grid), records it in placed and returns its top-left corner.
  place: (w: number, h: number) => { x: number; y: number };
  // Frames are sized and filled after conversion: frame element id to box, member item id to frame element id.
  frameBoxes: Map<string, Box>;
  frameOf: Map<string, string>;
};
// Renders one item into ctx. A returned function runs once every item is placed, for kinds
// that follow other items (lines between two items, frames).
export type Renderer = (item: BoardItem, ctx: SceneContext) => void | (() => void);

// Each status's colors. Assumed items read as tentative and flagged ones as a warning,
// so both are dashed.
export const STATUS_STYLE: Record<
  ItemStatus,
  {
    strokeColor: string;
    backgroundColor: string;
    strokeStyle: "solid" | "dashed";
    opacity: number;
  }
> = {
  assumed: { strokeColor: PALETTE.slate.stroke, backgroundColor: PALETTE.slate.fill, strokeStyle: "dashed", opacity: 85 },
  open: { strokeColor: PALETTE.amber.stroke, backgroundColor: PALETTE.amber.fill, strokeStyle: "solid", opacity: 100 },
  settled: { strokeColor: PALETTE.green.stroke, backgroundColor: PALETTE.green.fill, strokeStyle: "solid", opacity: 100 },
  flagged: { strokeColor: PALETTE.orange.stroke, backgroundColor: PALETTE.orange.fill, strokeStyle: "dashed", opacity: 100 },
};

export const statusStyle = (item: BoardItem) => STATUS_STYLE[item.status] ?? STATUS_STYLE.assumed;

export const CARD_W = 264;
export const CARD_H = 128;
// Wide enough that a connector label between two cards leaves the line visible on both sides.
export const GAP_X = 120;
export const GAP_Y = 54;

export const PAD = 16;
const FRAME_PAD = 28;

// A straight connector between the facing sides of two boxes, used for lines between items.
export function connector(from: Box, to: Box) {
  const [fromSide, toSide] = facingSides(from, to);
  const [x, y] = anchor(from, fromSide);
  const [ex, ey] = anchor(to, toSide);
  return { x, y, dx: ex - x, dy: ey - y };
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

// The outline of an item in its status colors, in the theme's line style.
export function outline(item: BoardItem, strokeWidth: number = THEME.strokeWidth) {
  const style = statusStyle(item);
  return {
    strokeColor: style.strokeColor,
    strokeStyle: style.strokeStyle,
    strokeWidth,
    roughness: THEME.roughness,
    opacity: style.opacity,
    customData: { boardItemId: item.id },
  };
}

// An item's icon is an ICON square. Cards put it left of their text, ellipses and diamonds above it.
export const ICON = 40;
export const ICON_GAP = 14;

// The icon's elements with their top-left corner at (x, y), grouped with the item.
export function iconElements(item: BoardItem, icon: IconName, x: number, y: number, groupIds: string[]) {
  return iconSkeletons(icon, item.title, x, y, THEME.inkMuted, `icon-${item.id}`, {
    groupIds,
    opacity: statusStyle(item).opacity,
    customData: { boardItemId: item.id },
  });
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
    fontFamily: THEME.fontFamily,
    lineHeight: 1.3,
    opacity: statusStyle(item).opacity,
    groupIds,
    customData: { boardItemId: item.id },
  }));
}

// Places a drawing made of its own native shapes (a sketch or a diagram). An unchanged drawing
// (sameVersion) keeps the user's local edits, and a changed one is drawn by draw where the old
// one stood. A moved drawing takes both along. w and h are the size of a fresh drawing.
export function placeDrawing(
  item: BoardItem,
  ctx: SceneContext,
  sameVersion: boolean,
  w: number,
  h: number,
  draw: (x: number, y: number) => Skeleton[],
) {
  const { prior } = ctx;
  let ox = 0;
  let oy = 0;
  if (prior.length > 0) {
    const [left, top, right, bottom] = getCommonBounds(prior as any);
    ox = left;
    oy = top;
    if (sameVersion) {
      w = right - left;
      h = bottom - top;
    }
  }
  const from = { x: ox, y: oy };
  if (prior.length === 0 || ctx.moved) ({ x: ox, y: oy } = ctx.place(w, h));

  if (sameVersion) {
    ctx.preserved.push(...prior.map((el) => ({ ...el, x: el.x + ox - from.x, y: el.y + oy - from.y })));
  } else {
    ctx.skeletons.push(...draw(ox, oy));
  }
  ctx.placed.set(item.id, { x: ox, y: oy, w, h });
}
