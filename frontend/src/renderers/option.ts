import { layoutText } from "../cardLayout";
import { iconFor } from "../itemIcons";
import { THEME } from "../theme";
import type { BoardItem } from "../types";
import { CARD_W, ICON, ICON_GAP, PAD, iconElements, outline, statusStyle, textElements, type SceneContext } from "./shared";

// One choice of an open decision: a card with its icon, or a symbol picked from its name, left of the text.
export default function option(item: BoardItem, ctx: SceneContext) {
  const text = layoutText(item, CARD_W - 2 * PAD - ICON - ICON_GAP);
  const w = CARD_W;
  const h = Math.max(ICON + 2 * PAD, text.height + 2 * PAD);
  const { x, y } = ctx.place(w, h);
  const groupIds = [`card-${item.id}`];
  const style = statusStyle(item);
  ctx.skeletons.push({
    type: "rectangle",
    id: `item-${item.id}`,
    x,
    y,
    width: w,
    height: h,
    backgroundColor: style.backgroundColor,
    fillStyle: THEME.fillStyle,
    roundness: THEME.roundness,
    groupIds,
    ...outline(item),
  });
  const icon = item.icon || iconFor(`${item.title} ${item.body}`);
  ctx.skeletons.push(...iconElements(item, icon, x + PAD, y + (h - ICON) / 2, groupIds));
  ctx.skeletons.push(
    ...textElements(item, text.blocks, x + PAD + ICON + ICON_GAP, y + (h - text.height) / 2, false, groupIds),
  );
}
