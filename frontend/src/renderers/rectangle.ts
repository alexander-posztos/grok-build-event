import { layoutText } from "../cardLayout";
import { THEME } from "../theme";
import type { BoardItem } from "../types";
import { CARD_W, ICON, ICON_GAP, PAD, iconElements, outline, statusStyle, textElements, type SceneContext } from "./shared";

// Also draws legacy "card" items and any kind without a renderer of its own. An icon sits left of the text.
export default function rectangle(item: BoardItem, ctx: SceneContext) {
  const inset = item.icon ? ICON + ICON_GAP : 0;
  const text = layoutText(item, CARD_W - 2 * PAD - inset);
  const w = CARD_W;
  const h = Math.max(item.icon ? ICON : 0, text.height) + 2 * PAD;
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
    fillStyle: THEME.fillStyle,
    roundness: THEME.roundness,
    groupIds,
    ...outline(item),
  });
  if (item.icon) ctx.skeletons.push(...iconElements(item, item.icon, x + PAD, y + (h - ICON) / 2, groupIds));
  ctx.skeletons.push(
    ...textElements(item, text.blocks, x + PAD + inset, y + (h - text.height) / 2, false, groupIds),
  );
}
