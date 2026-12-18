import { layoutText } from "../cardLayout";
import { THEME } from "../theme";
import type { BoardItem } from "../types";
import { CARD_W, ICON, PAD, iconElements, outline, statusStyle, textElements, type SceneContext } from "./shared";

// Grows taller until the centered text, and the icon above it, fit inside the curve.
export default function ellipse(item: BoardItem, ctx: SceneContext) {
  const text = layoutText(item, 168);
  const head = item.icon ? ICON + 8 : 0;
  const contentW = Math.max(text.width, head && ICON);
  const contentH = text.height + head;
  const w = CARD_W;
  const h = Math.max(110, (contentH + PAD) / Math.sqrt(1 - ((contentW + PAD) / w) ** 2));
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
    fillStyle: THEME.fillStyle,
    roundness: null,
    groupIds,
    ...outline(item),
  });
  // Excalidraw reads x as the middle of center-aligned text.
  const top = y + (h - contentH) / 2;
  if (item.icon) ctx.skeletons.push(...iconElements(item, item.icon, x + (w - ICON) / 2, top, groupIds));
  ctx.skeletons.push(...textElements(item, text.blocks, x + w / 2, top + head, true, groupIds));
  // Stay inside the outline, which does not reach the corners.
  const ix = w * 0.15;
  const iy = h * 0.15;
}
