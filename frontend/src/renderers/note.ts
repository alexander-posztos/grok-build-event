import { layoutText } from "../cardLayout";
import type { BoardItem } from "../types";
import { CARD_W, PAD, outline, statusStyle, strikeLine, textElements, type SceneContext } from "./shared";

// A sticky note. An assumed note keeps the yellow sticky look, other statuses take their colors.
export default function note(item: BoardItem, ctx: SceneContext) {
  const text = layoutText(item, CARD_W - 2 * PAD);
  const w = CARD_W;
  const h = text.height + 2 * PAD;
  const { x, y } = ctx.place(w, h);
  const groupIds = [`card-${item.id}`];
  const sticky = item.status === "assumed";
  ctx.skeletons.push({
    type: "rectangle",
    id: `item-${item.id}`,
    x,
    y,
    width: w,
    height: h,
    backgroundColor: sticky ? "#fffbeb" : statusStyle(item).backgroundColor,
    fillStyle: "solid",
    roughness: 1,
    roundness: null,
    groupIds,
    ...outline(item, 1),
    ...(sticky ? { strokeColor: "#fcd34d", strokeStyle: "solid" } : {}),
  });
  ctx.skeletons.push(...textElements(item, text.blocks, x + PAD, y + (h - text.height) / 2, false, groupIds));
  if (item.status === "struck") ctx.skeletons.push(strikeLine(item.id, x + 10, y + 10, w - 20, h - 20, groupIds));
}
