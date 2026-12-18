import type { BoardItem } from "./types";
import { isShapeCaption } from "./sketch";
import { THEME } from "./theme";

const measure = document.createElement("canvas").getContext("2d")!;

// Measure with the same font as the native Excalidraw text elements.
function wrap(text: string, width: number, size: number) {
  measure.font = `${size}px Helvetica, Arial, sans-serif`;
  const lines: string[] = [];
  for (const paragraph of text.split("\n")) {
    let line = "";
    for (const word of paragraph.trim().split(/\s+/)) {
      const next = line ? `${line} ${word}` : word;
      if (measure.measureText(next).width <= width) {
        line = next;
        continue;
      }
      if (line) lines.push(line);
      line = "";
      for (const char of word) {
        if (measure.measureText(line + char).width > width) {
          lines.push(line);
          line = "";
        }
        line += char;
      }
    }
    lines.push(line);
  }
  return lines;
}

function bullets(body: string, width: number) {
  return body.split(/\r?\n|(?:\\r)?\\n/)
    .map(line => line.trim().replace(/^(?:[-*•]|\d+[.)])\s+/, ""))
    .filter(Boolean)
    .map(line => "•  " + wrap(line, width - 18, 15).join("\n    "))
    .join("\n");
}

// Stacks an item's text blocks top to bottom, wrapped to `width`. Offsets start at 0 and
// `width` in the result is the widest line. Status is shown by styling, not by text.
export function layoutText(item: BoardItem, inner: number) {
  const blocks: { text: string; fontSize: number; strokeColor: string; y: number; width: number }[] = [];
  let y = 0;
  function add(text: string, size: number, color: string, gap: number, list = false) {
    if (!text) return;
    const value = list ? bullets(text, inner) : wrap(text, inner, size).join("\n");
    if (!value) return;
    y += gap;
    measure.font = `${size}px Helvetica, Arial, sans-serif`;
    const width = Math.ceil(Math.max(...value.split("\n").map(line => measure.measureText(line).width)));
    blocks.push({ text: value, fontSize: size, strokeColor: color, y, width });
    y += Math.ceil(value.split("\n").length * size * 1.3);
  }

  const shape = ["ellipse", "rectangle", "diamond"].includes(item.kind);
  if (!shape || !isShapeCaption(item.title)) add(item.title, 19, THEME.ink, 0);
  add(item.body, 15, THEME.ink, blocks.length ? 8 : 0, item.kind === "bullet_list");
  if (item.recommendation) {
    add("RECOMMENDATION", 12, THEME.inkMuted, 14);
    add(item.recommendation, 15, THEME.ink, 3);
  }
  if (item.flip_condition) {
    add("RECONSIDER IF", 12, THEME.inkMuted, 12);
    add(item.flip_condition, 15, THEME.ink, 3);
  }
  add(item.flag_reason, 15, THEME.inkWarn, 12);

  return { height: y, width: Math.max(0, ...blocks.map(block => block.width)), blocks };
}
