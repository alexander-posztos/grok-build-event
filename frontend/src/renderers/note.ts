import { layoutText } from "../cardLayout";
import { PALETTE, THEME } from "../theme";
import type { BoardItem } from "../types";
import { CARD_W, ICON, ICON_GAP, PAD, iconElements, outline, statusStyle, textElements, type SceneContext } from "./shared";

// A sticky note. An assumed note without a fill keeps the yellow sticky look, others take their colors.
// An icon sits left of the text.
export default function note(item: BoardItem, ctx: SceneContext) {
  const inset = item.icon ? ICON + ICON_GAP : 0;
  const text = layoutText(item, CARD_W - 2 * PAD - inset);
  const w = CARD_W;
  const h = Math.max(item.icon ? ICON : 0, text.height) + 2 * PAD;
  const { x, y } = ctx.place(w, h);
  const groupIds = [`card-${item.id}`];
  const sticky = item.status === "assumed" && !item.fill;
  ctx.skeletons.push({
    type: "rectangle",
    id: `item-${item.id}`,
    x,
    y,
    width: w,
    height: h,
    backgroundColor: sticky ? PALETTE.yellow.fill : statusStyle(item).backgroundColor,
    fillStyle: THEME.fillStyle,
    roundness: THEME.roundness,
    groupIds,
    ...outline(item),
    ...(sticky ? { strokeColor: PALETTE.yellow.stroke, strokeStyle: "solid" } : {}),
  });
  if (item.icon) ctx.skeletons.push(...iconElements(item, item.icon, x + PAD, y + (h - ICON) / 2, groupIds));
  ctx.skeletons.push(
    ...textElements(item, text.blocks, x + PAD + inset, y + (h - text.height) / 2, false, groupIds),
  );
}
