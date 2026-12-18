import type { BoardItem } from "../types";
import { frameBox, type SceneContext } from "./shared";

// A frame around the items it spans, drawn once they are placed. Excalidraw draws frames in
// one fixed style, so a frame shows no status.
export default function frame(item: BoardItem, ctx: SceneContext) {
  return () => {
    const box = frameBox(item.spans.map((id) => ctx.placed.get(id)));
    if (!box) return;
    const frameId = `item-${item.id}`;
    ctx.skeletons.push({
      type: "frame",
      id: frameId,
      name: item.title,
      children: [],
      customData: { boardItemId: item.id },
    });
    ctx.frameBoxes.set(frameId, box);
    ctx.placed.set(item.id, box);
    for (const id of item.spans) ctx.frameOf.set(id, frameId);
  };
}
