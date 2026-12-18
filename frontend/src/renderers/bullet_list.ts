import { layoutText } from "../cardLayout";
import type { BoardItem } from "../types";
import { CARD_W, statusStyle, strikeLine, textElements, type SceneContext } from "./shared";

// Written straight on the board without an outline, so the title carries the status color.
// layoutText bullets the body of a bullet_list.
export default function bulletList(item: BoardItem, ctx: SceneContext) {
  const text = layoutText(item, CARD_W);
  const { x, y } = ctx.place(text.width, text.height);
  const groupIds = [`card-${item.id}`];
  const titleColor = (i: number) =>
    i === 0 && item.status !== "assumed" ? { strokeColor: statusStyle(item).strokeColor } : {};
  ctx.skeletons.push(...textElements(item, text.blocks, x, y, false, groupIds, titleColor));
  if (item.status === "struck") ctx.skeletons.push(strikeLine(item.id, x, y, text.width, text.height, groupIds));
}
