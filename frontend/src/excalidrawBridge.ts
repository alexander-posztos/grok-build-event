import { convertToExcalidrawElements } from "@excalidraw/excalidraw";
import type { BoardEdge, BoardItem, ItemStatus } from "./types";

const STATUS_STYLE: Record<
  ItemStatus,
  {
    strokeColor: string;
    backgroundColor: string;
    strokeStyle: "solid" | "dashed";
    opacity: number;
    badge: string;
  }
> = {
  assumed: {
    strokeColor: "#94a3b8",
    backgroundColor: "#f8fafc",
    strokeStyle: "dashed",
    opacity: 85,
    badge: "ASSUMED",
  },
  open: {
    strokeColor: "#d97706",
    backgroundColor: "#fef3c7",
    strokeStyle: "solid",
    opacity: 100,
    badge: "OPEN",
  },
  settled: {
    strokeColor: "#059669",
    backgroundColor: "#ecfdf5",
    strokeStyle: "solid",
    opacity: 100,
    badge: "DECIDED",
  },
  flagged: {
    strokeColor: "#ea580c",
    backgroundColor: "#ffedd5",
    strokeStyle: "dashed",
    opacity: 100,
    badge: "REVIEW",
  },
  struck: {
    strokeColor: "#e11d48",
    backgroundColor: "#fff1f2",
    strokeStyle: "dashed",
    opacity: 55,
    badge: "STRUCK",
  },
};

const CARD_W = 264;
const CARD_H = 128;
const GAP_X = 68;
const GAP_Y = 54;

function wrapLine(line: string, maxChars = 25): string[] {
  if (line.length <= maxChars) return [line];
  const words = line.split(" ");
  const out: string[] = [];
  let current = "";
  for (const word of words) {
    if (!current) {
      current = word;
    } else if (current.length + 1 + word.length <= maxChars) {
      current += " " + word;
    } else {
      out.push(current);
      current = word;
    }
  }
  if (current) out.push(current);
  return out;
}

function formatCardText(item: BoardItem): string {
  const style = STATUS_STYLE[item.status] ?? STATUS_STYLE.assumed;
  const raw = [`[${item.id} · ${style.badge}]`, item.title];
  if (item.body) {
    raw.push(item.body);
  }
  if (item.recommendation) {
    raw.push(`Pick: ${item.recommendation}`);
  }
  if (item.flip_condition) {
    raw.push(`Flips if: ${item.flip_condition}`);
  }
  if (item.flag_reason) {
    raw.push(`! ${item.flag_reason}`);
  }
  return raw.flatMap((l) => wrapLine(l, 25)).join("\n");
}

function estimateHeight(text: string): number {
  const lineCount = text.split("\n").length;
  return Math.max(CARD_H, 36 + lineCount * 21);
}

/**
 * Merges canonical backend board items/edges into Excalidraw elements while preserving
 * user-drawn freehand shapes and any positions the user already dragged on the canvas.
 */
export function buildSceneElements(
  items: BoardItem[],
  edges: BoardEdge[],
  existingElements: readonly Record<string, any>[],
) {
  const userElements = existingElements.filter((el) => {
    const cd = el.customData as Record<string, unknown> | undefined;
    return !cd?.boardItemId && !cd?.boardEdgeId;
  });

  const existingPos = new Map<string, { x: number; y: number }>();
  for (const el of existingElements) {
    const cd = el.customData as Record<string, unknown> | undefined;
    if (cd?.boardItemId && el.type === "rectangle") {
      existingPos.set(String(cd.boardItemId), { x: el.x, y: el.y });
    }
  }

  const placed = new Map<string, { x: number; y: number; w: number; h: number }>();
  const skeletons: Record<string, any>[] = [];

  const overlapsExisting = (x: number, y: number, w: number, h: number) => {
    for (const box of placed.values()) {
      const horiz = x < box.x + box.w + 20 && x + w + 20 > box.x;
      const vert = y < box.y + box.h + 20 && y + h + 20 > box.y;
      if (horiz && vert) return true;
    }
    return false;
  };

  items.forEach((item, index) => {
    const style = STATUS_STYLE[item.status] ?? STATUS_STYLE.assumed;
    const text = formatCardText(item);
    const height = estimateHeight(text);

    let x: number;
    let y: number;
    const saved = existingPos.get(item.id);
    if (saved) {
      x = saved.x;
      y = saved.y;
    } else if (item.near_id && placed.has(item.near_id)) {
      const anchor = placed.get(item.near_id)!;
      x = anchor.x + anchor.w + GAP_X;
      y = anchor.y;
      while (overlapsExisting(x, y, CARD_W, height)) {
        y += height + GAP_Y;
      }
    } else {
      const col = index % 3;
      const row = Math.floor(index / 3);
      x = 80 + col * (CARD_W + GAP_X);
      y = 90 + row * (CARD_H + GAP_Y + 40);
      while (overlapsExisting(x, y, CARD_W, height)) {
        y += height + GAP_Y;
      }
    }

    placed.set(item.id, { x, y, w: CARD_W, h: height });

    skeletons.push({
      type: "rectangle",
      id: `item-${item.id}`,
      x,
      y,
      width: CARD_W,
      height,
      strokeColor: style.strokeColor,
      backgroundColor: style.backgroundColor,
      fillStyle: "solid",
      strokeStyle: style.strokeStyle,
      strokeWidth: item.status === "open" || item.status === "flagged" ? 2.5 : 1.5,
      roughness: item.kind === "sketch" ? 2 : 1,
      opacity: style.opacity,
      roundness: { type: 3 },
      customData: { boardItemId: item.id },
      label: {
        text,
        fontSize: 14,
        fontFamily: 2,
        strokeColor: "#0f172a",
        textAlign: "left",
        verticalAlign: "top",
      },
    });

    if (item.status === "struck") {
      skeletons.push({
        type: "line",
        id: `strike-${item.id}`,
        x: x + 10,
        y: y + 10,
        points: [
          [0, 0],
          [CARD_W - 20, height - 20],
        ],
        strokeColor: "#e11d48",
        strokeWidth: 3,
        roughness: 2,
        customData: { boardItemId: item.id, isStrikeOverlay: true },
      });
    }
  });

  for (const edge of edges) {
    const from = placed.get(edge.from_id);
    const to = placed.get(edge.to_id);
    if (!from || !to) continue;
    const startX = from.x + from.w;
    const startY = from.y + from.h / 2;
    const endX = to.x;
    const endY = to.y + to.h / 2;
    const dx = endX - startX;
    const dy = endY - startY;

    skeletons.push({
      type: "arrow",
      id: `edge-${edge.id}`,
      x: startX,
      y: startY,
      points: [
        [0, 0],
        [dx, dy],
      ],
      strokeColor: edge.is_dependency ? "#64748b" : "#94a3b8",
      strokeStyle: edge.is_dependency ? "solid" : "dashed",
      strokeWidth: 1.5,
      customData: { boardEdgeId: edge.id },
      ...(edge.label ? { label: { text: edge.label, fontSize: 12 } } : {}),
    });
  }

  const converted = convertToExcalidrawElements(skeletons as any, {
    regenerateIds: false,
  });

  // Tag bound text elements on both cards and arrows so they are replaced cleanly on re-sync.
  const rectById = new Map<string, string>();
  for (const item of items) {
    rectById.set(`item-${item.id}`, item.id);
  }
  const edgeById = new Map<string, string>();
  for (const edge of edges) {
    edgeById.set(`edge-${edge.id}`, edge.id);
  }
  const tagged = converted.map((el: any) => {
    if (el.containerId && rectById.has(el.containerId)) {
      return {
        ...el,
        customData: { ...(el.customData || {}), boardItemId: rectById.get(el.containerId) },
      };
    }
    if (el.containerId && edgeById.has(el.containerId)) {
      return {
        ...el,
        customData: { ...(el.customData || {}), boardEdgeId: edgeById.get(el.containerId) },
      };
    }
    return el;
  });

  // Keep user freehand strokes above generated cards so circles and cross-outs stay visible.
  return [...tagged, ...userElements];
}

export function extractSelectedBoardIds(
  elements: readonly Record<string, any>[],
  selectedElementIds: Record<string, boolean>,
): string[] {
  const ids = new Set<string>();
  for (const el of elements) {
    if (!selectedElementIds[el.id]) continue;
    const boardId = el.customData?.boardItemId;
    if (boardId) ids.add(String(boardId));
  }
  return Array.from(ids);
}
