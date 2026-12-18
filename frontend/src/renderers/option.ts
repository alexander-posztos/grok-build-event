import { layoutText } from "../cardLayout";
import { iconFor, iconSkeletons } from "../optionIcons";
import type { BoardItem } from "../types";
import { CARD_W, PAD, outline, statusStyle, strikeLine, textElements, type SceneContext } from "./shared";

const ICON = 40;
const ICON_GAP = 14;

// One choice of an open decision: a card with a sketched symbol picked from its name left of the text.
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
    fillStyle: "solid",
    roughness: 1,
    roundness: { type: 3 },
    groupIds,
    ...outline(item),
  });
  const icon = iconFor(`${item.title} ${item.body}`);
  ctx.skeletons.push(
    ...iconSkeletons(icon, item.title, x + PAD, y + (h - ICON) / 2, "#334155", `icon-${item.id}`, {
      groupIds,
      opacity: style.opacity,
      customData: { boardItemId: item.id },
    }),
  );
  ctx.skeletons.push(
    ...textElements(item, text.blocks, x + PAD + ICON + ICON_GAP, y + (h - text.height) / 2, false, groupIds),
  );
  if (item.status === "struck") ctx.skeletons.push(strikeLine(item.id, x + 10, y + 10, w - 20, h - 20, groupIds));
}
