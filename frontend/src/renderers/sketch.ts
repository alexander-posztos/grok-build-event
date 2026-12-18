import { shapeBounds, sketchSkeletons } from "../sketch";
import type { BoardItem } from "../types";
import { placeDrawing, type SceneContext } from "./shared";

// Native shapes from the agent's sketch. An unchanged sketch keeps the user's local edits,
// and a changed one is redrawn where the old one stood. A moved sketch takes both along.
export default function sketch(item: BoardItem, ctx: SceneContext) {
  if (!item.shapes?.length) return;
  const b = shapeBounds(item.shapes);
  const sameVersion = ctx.prior[0]?.customData?.sketchSource === JSON.stringify(item.shapes);
  placeDrawing(item, ctx, sameVersion, b.maxX - b.minX, b.maxY - b.minY, (x, y) => sketchSkeletons(item, x, y, b));
}
