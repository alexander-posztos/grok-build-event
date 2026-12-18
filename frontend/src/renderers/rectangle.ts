import { layoutText } from "../cardLayout";
import type { BoardItem } from "../types";
import { CARD_W, PAD, outline, statusStyle, strikeLine, textElements, type SceneContext } from "./shared";

// Also draws legacy "card" items and any kind without a renderer of its own.
export default function rectangle(item: BoardItem, ctx: SceneContext) {
  const text = layoutText(item, CARD_W - 2 * PAD);
  const w = CARD_W;
  const h = text.height + 2 * PAD;
  const { x, y } = ctx.place(w, h);
  const groupIds = [`card-${item.id}`];
  ctx.skeletons.push({
    type: "rectangle",
    id: `item-${item.id}`,
    x,
    y,
    width: w,
    height: h,
    backgroundColor: statusStyle(item).backgroundColor,
    fillStyle: "solid",
    roughness: 1,
    roundness: { type: 3 },
    groupIds,
    ...outline(item),
  });
  ctx.skeletons.push(...textElements(item, text.blocks, x + PAD, y + (h - text.height) / 2, false, groupIds));
  if (item.status === "struck") ctx.skeletons.push(strikeLine(item.id, x + 10, y + 10, w - 20, h - 20, groupIds));
}
