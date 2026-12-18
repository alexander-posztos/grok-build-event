import { THEME } from "./theme.ts";
import type { BoardItem, SketchShape } from "./types";

// Local-coordinate bounding box of a sketch's shapes.
export function shapeBounds(shapes: SketchShape[]) {
  let minX = Infinity;
  let minY = Infinity;
  let maxX = -Infinity;
  let maxY = -Infinity;
  const grow = (x: number, y: number) => {
    minX = Math.min(minX, x);
    minY = Math.min(minY, y);
    maxX = Math.max(maxX, x);
    maxY = Math.max(maxY, y);
  };
  for (const s of shapes) {
    if ("x1" in s) {
      grow(s.x1, s.y1);
      grow(s.x2, s.y2);
    } else if (s.type === "text") {
      grow(s.x, s.y);
      grow(s.x + s.text.length * 9, s.y + 24);
    } else {
      grow(s.x, s.y);
      grow(s.x + s.width, s.y + s.height);
    }
  }
  if (minX === Infinity) {
    minX = minY = 0;
    maxX = maxY = 100;
  }
  return { minX, minY, maxX, maxY };
}

// Older sessions contain generated captions such as "Circle 1" and "Connection".
const placeholder = /^(circle|ellipse|oval|rectangle|square|diamond|cylinder|arrow|line|connection|shape)(?:\s*#?\d+)?$/i;

export function isShapeCaption(title: string) {
  return placeholder.test(title.trim());
}

export function sketchSkeletons(item: BoardItem, ox: number, oy: number, bounds = shapeBounds(item.shapes)) {
  const out: Record<string, any>[] = [];
  // The drawing itself carries the version. Renaming it in the list preserves local edits.
  const customData = { boardItemId: item.id, sketchSource: JSON.stringify(item.shapes) };
  ox -= bounds.minX;
  oy -= bounds.minY;

  item.shapes.forEach((s, i) => {
    const id = `sketch-${item.id}-${i}`;
    // Shapes stay unfilled like the user's own, so one drawn over another never hides it.
    const base = {
      id, customData, strokeColor: THEME.ink, strokeWidth: THEME.strokeWidth, roughness: THEME.roughness,
      fillStyle: THEME.fillStyle, backgroundColor: "transparent",
    };
    const font = { fontFamily: THEME.fontFamily };
    if (s.type === "text") {
      out.push({ ...base, ...font, type: "text", x: ox + s.x, y: oy + s.y, text: s.text, fontSize: 15 });
      return;
    }
    const name = s.label?.trim();
    const label = name && (s.show_label || !isShapeCaption(name)) ? name : undefined;
    if ("x1" in s) {
      out.push({
        ...base, type: s.type, x: ox + s.x1, y: oy + s.y1,
        ...(s.type === "arrow" ? { strokeWidth: THEME.thinStrokeWidth } : {}),
        points: [[0, 0], [s.x2 - s.x1, s.y2 - s.y1]],
        ...(label && s.type === "arrow" ? { label: { ...font, text: label, fontSize: 13 } } : {}),
      });
      return;
    }
    const x = ox + s.x, y = oy + s.y;
    const { width, height } = s;
    // Older voice calls represented a cylinder as a rectangle captioned "Cylinder".
    if (s.type === "cylinder" || (s.type === "rectangle" && !s.show_label && name?.toLowerCase() === "cylinder")) {
      // A full top rim and a continuous outline with a half-ellipse at the base.
      const rim = Math.min(height / 5, width / 7);
      const group = { ...base, groupIds: [id + "-group"] };
      const arc = Array.from({ length: 25 }, (_, j) => {
        const angle = j * Math.PI / 24;
        return [width * (1 - Math.cos(angle)) / 2, height - 2 * rim + rim * Math.sin(angle)];
      });
      out.push(
        { ...group, type: "ellipse", x, y, width, height: 2 * rim },
        { ...group, id: id + "-body", type: "line", x, y: y + rim, points: [[0, 0], ...arc, [width, 0]] },
      );
      if (label) out.push({
        ...group, ...font, id: id + "-label", type: "text", text: label, fontSize: 14,
        textAlign: "center", x: x + width / 2, y: y + (height + rim) / 2 - 9,
      });
      return;
    }
    out.push({
      ...base, type: s.type, x, y, width, height,
      ...(s.type === "rectangle" ? { roundness: THEME.roundness } : {}),
      ...(label ? { label: { ...font, text: label, fontSize: 14 } } : {}),
    });
  });
  return out;
}
