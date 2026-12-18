import { layoutText } from "../cardLayout";
import type { BoardItem } from "../types";
import { PAD, outline, statusStyle, strikeLine, textElements, type SceneContext } from "./shared";

const DIAMOND_W = 300;

// Grows taller until the centered text fits inside the diamond.
export default function diamond(item: BoardItem, ctx: SceneContext) {
  const text = layoutText(item, 140);
  const w = DIAMOND_W;
  const h = Math.max(120, (text.height + PAD) / (1 - (text.width + PAD) / w));
  const { x, y } = ctx.place(w, h);
  const groupIds = [`card-${item.id}`];
  ctx.skeletons.push({
    type: "diamond",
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
  if (item.status === "struck") ctx.skeletons.push(strikeLine(item.id, x + w / 4, y + h / 4, w / 2, h / 2, groupIds));
}
