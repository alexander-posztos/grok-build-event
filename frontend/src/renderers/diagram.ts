import { diagramSkeletons, parsedDiagram } from "../diagram";
import { THEME } from "../theme";
import type { BoardItem } from "../types";
import { CARD_H, CARD_W, STATUS_STYLE, outline, placeDrawing, type SceneContext } from "./shared";

// The agent's Mermaid diagram as native shapes, kept and moved like a sketch. Mermaid that
// fails to convert draws an empty box in the flagged style, and its error goes to the layout report.
export default function diagram(item: BoardItem, ctx: SceneContext) {
  const parsed = parsedDiagram(item.mermaid ?? "");
  if (!parsed) return;
  if ("error" in parsed) {
    const { x, y } = ctx.place(CARD_W, CARD_H);
    ctx.skeletons.push({
      type: "rectangle",
      id: `item-${item.id}`,
      x,
      y,
      width: CARD_W,
      height: CARD_H,
      backgroundColor: STATUS_STYLE.flagged.backgroundColor,
      fillStyle: THEME.fillStyle,
      roundness: THEME.roundness,
      ...outline({ ...item, status: "flagged" }),
      customData: { boardItemId: item.id, diagramError: parsed.error },
    });
    return;
  }
  const sameVersion = ctx.prior[0]?.customData?.diagramSource === item.mermaid;
  placeDrawing(item, ctx, sameVersion, parsed.w, parsed.h, (x, y) => diagramSkeletons(item, parsed, x, y));
}
