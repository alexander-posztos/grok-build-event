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

// Excalidraw's defaults for what the user draws, so their shapes match the agent's.
export const THEME_APP_STATE = {
  currentItemRoughness: THEME.roughness,
  currentItemFontFamily: THEME.fontFamily,
  currentItemStrokeWidth: THEME.strokeWidth,
  currentItemFillStyle: THEME.fillStyle,
  currentItemStrokeColor: THEME.ink,
} as const;
