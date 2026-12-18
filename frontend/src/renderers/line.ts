import type { BoardItem } from "../types";
import { CARD_W, connector, outline, strikeLine, type SceneContext } from "./shared";

// A line between the two items it spans, drawn once they are placed, or a free divider.
export default function line(item: BoardItem, ctx: SceneContext) {
  if (item.spans.length === 2) {
    return () => {
      const boxes = item.spans.map((id) => ctx.placed.get(id)).filter((box) => box !== undefined);
      if (boxes.length !== 2) return;
      const c = connector(boxes[0], boxes[1]);
      ctx.skeletons.push({
        type: "line",
        id: `item-${item.id}`,
        x: c.x,
        y: c.y,
        points: [
          [0, 0],
          [c.dx, c.dy],
        ],
        ...outline(item),
      });
      ctx.placed.set(item.id, {
        x: Math.min(c.x, c.x + c.dx),
        y: Math.min(c.y, c.y + c.dy),
        w: Math.abs(c.dx),
        h: Math.abs(c.dy),
      });
      if (item.status === "struck") {
        ctx.skeletons.push(strikeLine(item.id, c.x + c.dx / 2 - 12, c.y + c.dy / 2 - 12, 24, 24));
      }
    };
  }

  const { x, y } = ctx.place(CARD_W, 0);
  ctx.skeletons.push({
    type: "line",
    id: `item-${item.id}`,
    x,
    y,
    points: [
      [0, 0],
      [CARD_W, 0],
    ],
    ...outline(item),
  });
  if (item.status === "struck") ctx.skeletons.push(strikeLine(item.id, x + CARD_W / 2 - 12, y - 12, 24, 24));
}
