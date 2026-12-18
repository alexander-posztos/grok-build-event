import { layoutText } from "../cardLayout";
import type { BoardItem } from "../types";
import { CARD_W, PAD, outline, statusStyle, strikeLine, textElements, type SceneContext } from "./shared";

// Grows taller until the centered text fits inside the curve.
export default function ellipse(item: BoardItem, ctx: SceneContext) {
  const text = layoutText(item, 168);
  const w = CARD_W;
  const h = Math.max(110, (text.height + PAD) / Math.sqrt(1 - ((text.width + PAD) / w) ** 2));
  const { x, y } = ctx.place(w, h);
  const groupIds = [`card-${item.id}`];
  ctx.skeletons.push({
    type: "ellipse",
    id: `item-${item.id}`,
    x,
    y,
    width: w,
    height: h,
    backgroundColor: statusStyle(item).backgroundColor,
    fillStyle: "solid",
    roughness: 1,
    roundness: null,
    groupIds,
    ...outline(item),
  });
  // Excalidraw reads x as the middle of center-aligned text.
  ctx.skeletons.push(...textElements(item, text.blocks, x + w / 2, y + (h - text.height) / 2, true, groupIds));
  // Stay inside the outline, which does not reach the corners.
  const ix = w * 0.15;
  const iy = h * 0.15;
  if (item.status === "struck") ctx.skeletons.push(strikeLine(item.id, x + ix, y + iy, w - 2 * ix, h - 2 * iy, groupIds));
}
