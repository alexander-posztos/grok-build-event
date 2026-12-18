import type { BoardItem } from "./types";

const measure = document.createElement("canvas").getContext("2d")!;
const padding = 16;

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

// Stacks a card's text blocks top to bottom. Status is shown by the card styling, not by text.
export function layoutCard(item: BoardItem, width: number) {
  const inner = width - 2 * padding;
  const blocks: { text: string; fontSize: number; strokeColor: string; y: number }[] = [];
  let y = padding;
  function add(text: string, size: number, color: string, gap: number, list = false) {
    if (!text) return;
    const value = list ? bullets(text, inner) : wrap(text, inner, size).join("\n");
    if (!value) return;
    y += gap;
    blocks.push({ text: value, fontSize: size, strokeColor: color, y });
    y += Math.ceil(value.split("\n").length * size * 1.3);
  }

  add(item.title, 19, "#0f172a", 0);
  add(item.body, 15, "#1e293b", 8, item.kind === "bullet_list");
  if (item.recommendation) {
    add("RECOMMENDATION", 12, "#475569", 14);
    add(item.recommendation, 15, "#0f172a", 3);
  }
  if (item.flip_condition) {
    add("RECONSIDER IF", 12, "#475569", 12);
    add(item.flip_condition, 15, "#1e293b", 3);
  }
  add(item.flag_reason, 15, "#9a3412", 12);

  return { height: y + padding, blocks, padding };
}
