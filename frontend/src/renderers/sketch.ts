import { getCommonBounds } from "@excalidraw/excalidraw";
import { shapeBounds, sketchSkeletons } from "../sketch";
import type { BoardItem } from "../types";
import type { SceneContext } from "./shared";

// Native shapes from the agent's sketch. An unchanged sketch keeps the user's local edits,
// and a changed one is redrawn where the old one stood. A moved sketch takes both along.
export default function sketch(item: BoardItem, ctx: SceneContext) {
  if (!item.shapes?.length) return;
  const b = shapeBounds(item.shapes);
  let w = b.maxX - b.minX;
  let h = b.maxY - b.minY;
  const prior = ctx.prior.filter((el) => !el.customData?.isStrikeOverlay);
  const sameVersion = prior[0]?.customData?.sketchSource === JSON.stringify(item.shapes);

  let ox = 0;
  let oy = 0;
  if (prior.length > 0) {
    const [left, top, right, bottom] = getCommonBounds(prior as any);
    ox = left;
    oy = top;
    if (sameVersion) {
      w = right - left;
      h = bottom - top;
    }
  }
  const from = { x: ox, y: oy };
  if (prior.length === 0 || ctx.moved) ({ x: ox, y: oy } = ctx.place(w, h));

  if (sameVersion) {
    ctx.preserved.push(...prior.map((el) => ({ ...el, x: el.x + ox - from.x, y: el.y + oy - from.y })));
  } else {
    ctx.skeletons.push(...sketchSkeletons(item, ox, oy, b));
  }
  ctx.placed.set(item.id, { x: ox, y: oy, w, h });

  if (item.status === "struck") {
    ctx.skeletons.push({
      type: "line",
      id: `strike-${item.id}`,
      x: ox,
      y: oy,
      points: [
        [0, 0],
        [w, h],
      ],
      strokeColor: "#e11d48",
      strokeWidth: 3,
      roughness: 2,
      customData: { boardItemId: item.id, isStrikeOverlay: true },
    });
  }
}
