import type { BoardItem, ItemKind, ItemStatus } from "./types";

// The whiteboard's one look. Renderers, sketches, diagrams, arrows, icons, freehand strokes and
// Excalidraw's own drawing defaults (THEME_APP_STATE) take their line style, font and colors from here.

// Muted pastel hues. Each pairs an outline with a fill of the same hue.
export const PALETTE = {
  slate: { stroke: "#94a3b8", fill: "#f8fafc" },
  amber: { stroke: "#d97706", fill: "#fef3c7" },
  green: { stroke: "#059669", fill: "#ecfdf5" },
  orange: { stroke: "#ea580c", fill: "#ffedd5" },
  yellow: { stroke: "#fcd34d", fill: "#fffbeb" },
} as const;

export const THEME = {
  roughness: 1,
  // Excalidraw's Helvetica, which needs no font load, so text never measures or clips wrong.
  fontFamily: 2,
  // Shapes, sketch primitives and freehand strokes.
  strokeWidth: 2,
  // Arrows, connectors, dividers and the small strokes of icons.
  thinStrokeWidth: 1.5,
  fillStyle: "solid",
  roundness: { type: 3 },
  // Text, sketch and diagram lines.
  ink: "#1e293b",
  // Small captions and icon strokes.
  inkMuted: "#475569",
  // A flagged item's reason.
  inkWarn: "#9a3412",
  // Dependency arrows. Other arrows take the slate outline.
  edge: "#64748b",
} as const;

// Each status's colors. Assumed items read as tentative and flagged ones as a warning,
// so both are dashed.
export const STATUS_STYLE: Record<
  ItemStatus,
  {
    strokeColor: string;
    backgroundColor: string;
    strokeStyle: "solid" | "dashed";
    opacity: number;
  }
> = {
  assumed: { strokeColor: PALETTE.slate.stroke, backgroundColor: PALETTE.slate.fill, strokeStyle: "dashed", opacity: 85 },
  open: { strokeColor: PALETTE.amber.stroke, backgroundColor: PALETTE.amber.fill, strokeStyle: "solid", opacity: 100 },
  settled: { strokeColor: PALETTE.green.stroke, backgroundColor: PALETTE.green.fill, strokeStyle: "solid", opacity: 100 },
  flagged: { strokeColor: PALETTE.orange.stroke, backgroundColor: PALETTE.orange.fill, strokeStyle: "dashed", opacity: 100 },
};

// The kinds that draw a filled shape, so the only ones a fill applies to (FILL_KINDS in backend/board.py).
export const FILL_KINDS: ReadonlySet<ItemKind> = new Set(["rectangle", "ellipse", "diamond", "note", "option"]);

// An item's colors. Its fill, set by the agent or the canvas background picker, replaces only
// the background, so the status still shows in the outline and opacity.
export const statusStyle = (item: Pick<BoardItem, "status" | "fill">) => {
  const style = STATUS_STYLE[item.status] ?? STATUS_STYLE.assumed;
  return item.fill ? { ...style, backgroundColor: item.fill } : style;
};

// Excalidraw's defaults for what the user draws, so their shapes match the agent's.
export const THEME_APP_STATE = {
  currentItemRoughness: THEME.roughness,
  currentItemFontFamily: THEME.fontFamily,
  currentItemStrokeWidth: THEME.strokeWidth,
  currentItemFillStyle: THEME.fillStyle,
  currentItemStrokeColor: THEME.ink,
} as const;
