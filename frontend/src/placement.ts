// Relative placement for board items. Pure geometry, shared by every tool that
// positions an item next to others.

export type Box = { x: number; y: number; w: number; h: number };
export type Relation = "between" | "left_of" | "right_of" | "above" | "below";

// Clearance kept across the push direction, so a pushed row does not drag its neighbours along.
const SIDE_GAP = 20;

/**
 * Positions an item of `size` relative to its anchors, which are ids in `boxes`.
 * `between` takes two anchors and widens the space between them when the item does
 * not fit. The other relations take one. Returns the item's position and the new box
 * of every item that had to move aside, or undefined when an anchor is not on the canvas.
 * To move an existing item, leave its own box out of `boxes`.
 */
export function placeRelative(
  size: { w: number; h: number },
  relation: Relation,
  anchorIds: readonly string[],
  boxes: ReadonlyMap<string, Box>,
  gap: { x: number; y: number },
): { x: number; y: number; moved: Map<string, Box> } | undefined {
  const anchors = anchorIds.map((id) => boxes.get(id));
  const [a, b] = anchors;
  if (!a || (relation === "between" && !b)) return undefined;

  const moved = new Map<string, Box>();
  const at = (id: string) => moved.get(id) ?? boxes.get(id)!;
  const centre = (box: Box) => ({ x: box.x + box.w / 2, y: box.y + box.h / 2 });

  // Work along one axis. `pos`/`len` are the fields on it, `sign` is the push direction.
  let horizontal = relation === "left_of" || relation === "right_of";
  let sign = relation === "left_of" || relation === "above" ? -1 : 1;
  if (relation === "between") {
    const d = { x: centre(b!).x - centre(a).x, y: centre(b!).y - centre(a).y };
    horizontal = Math.abs(d.x) >= Math.abs(d.y);
    sign = 1;
  }
  const pos = horizontal ? "x" : "y";
  const len = horizontal ? "w" : "h";
  const side = horizontal ? "y" : "x";
  const sideLen = horizontal ? "h" : "w";
  const space = gap[pos];

  // Pushes everything `pusher` crowds further along the axis, then whatever those crowd.
  const push = (pusher: Box, fixed: readonly (Box | undefined)[], pusherId = "") => {
    const queue = [{ id: pusherId, from: pusher }];
    while (queue.length) {
      const { id: fromId, from } = queue.shift()!;
      // Skip an entry whose item was pushed again since it was queued.
      if (fromId && at(fromId) !== from) continue;
      for (const id of boxes.keys()) {
        const box = at(id);
        if (id === fromId || fixed.includes(boxes.get(id))) continue;
        const beside = box[side] < from[side] + from[sideLen] + SIDE_GAP && box[side] + box[sideLen] + SIDE_GAP > from[side];
        // Only what overlaps the pusher or sits in the gap ahead of it. Items behind stay.
        const crowded =
          sign > 0
            ? box[pos] < from[pos] + from[len] + space && box[pos] + box[len] > from[pos]
            : box[pos] + box[len] > from[pos] - space && box[pos] < from[pos] + from[len];
        if (!beside || !crowded) continue;
        const next = { ...box, [pos]: sign > 0 ? from[pos] + from[len] + space : from[pos] - space - box[len] };
        moved.set(id, next);
        queue.push({ id, from: next });
      }
    }
  };

  const target = { x: 0, y: 0, ...size };
  if (relation === "between") {
    const [first, secondId] = a[pos] <= b![pos] ? [a, anchorIds[1]] : [b!, anchorIds[0]];
    const start = first[pos] + first[len];
    const short = size[len] + 2 * space - (at(secondId)[pos] - start);
    if (short > 0) {
      const second = { ...at(secondId), [pos]: at(secondId)[pos] + short };
      moved.set(secondId, second);
      push(second, [first], secondId);
    }
    target[pos] = (start + at(secondId)[pos] - size[len]) / 2;
    target[side] = (centre(a)[side] + centre(b!)[side] - size[sideLen]) / 2;
    push(target, [first]);
  } else {
    target[pos] = sign > 0 ? a[pos] + a[len] + space : a[pos] - space - size[len];
    target[side] = centre(a)[side] - size[sideLen] / 2;
    push(target, [a]);
  }
  return { x: target.x, y: target.y, moved };
}
