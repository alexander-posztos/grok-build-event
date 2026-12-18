import type { IconName } from "./itemIcons";
import type { Relation } from "./placement";

export type ItemStatus = "assumed" | "open" | "settled" | "flagged";
// "card" is the old name for "rectangle" and still appears on stored boards.
export type ItemKind =
  | "rectangle" | "ellipse" | "diamond" | "text" | "bullet_list" | "note" | "line" | "frame" | "sketch" | "diagram" | "option" | "card";

// Validated by the backend; coordinates are local to the sketch, origin 0,0.
export type SketchShape =
  | {
      type: "rectangle" | "ellipse" | "diamond" | "cylinder";
      x: number;
      y: number;
      width: number;
      height: number;
      label?: string;
      show_label?: boolean;
    }
  | {
      type: "arrow" | "line";
      x1: number;
      y1: number;
      x2: number;
      y2: number;
      label?: string;
      show_label?: boolean;
    }
  | { type: "text"; x: number; y: number; text: string };

export interface BoardItem {
  id: string;
  session_id: string;
  title: string;
  body: string;
  kind: ItemKind;
  status: ItemStatus;
  recommendation: string;
  flip_condition: string;
  near_id: string;
  flag_reason: string;
  shapes: SketchShape[];
  // Item ids a frame groups, or the two a line runs between.
  spans: string[];
  // Where the item goes when it is first laid out, relative to the items in ids. move_item and
  // arrange_items stamp it with at, so the canvas lays the item out again.
  placement: { relation?: Relation; ids?: string[]; at?: number };
  // A built-in symbol drawn on the shape (itemIcons.ts), or "" for none.
  icon?: IconName | "";
  // A custom background hex set by the agent or the canvas picker, or "" for the status fill.
  fill?: string;
  // A diagram's Mermaid source, converted to native shapes in the browser (diagram.ts).
  mermaid?: string;
  created_at: number;
  updated_at: number;
}

export interface BoardEdge {
  id: string;
  session_id: string;
  from_id: string;
  to_id: string;
  label: string;
  is_dependency: boolean;
  created_at: number;
}

// A freehand stroke drawn by the agent. A gesture is drawn around target_id. Raw points
// are canvas coordinates, or offsets from the target's top-left corner when it has one.
export interface BoardStroke {
  id: string;
  gesture: "" | "circle" | "underline" | "pointer_arrow";
  target_id: string;
  points: [number, number][];
  color: string;
  label: string;
}

export interface SessionInfo {
  id: string;
  room_name: string;
  title: string;
  selected_ids: string[];
  selected_edges: { from: string; to: string }[];
  created_at: number;
}

export interface BoardState {
  session: SessionInfo;
  items: BoardItem[];
  edges: BoardEdge[];
  strokes: BoardStroke[];
}

export interface ToolLogEntry {
  id: number;
  session_id: string;
  tool_name: string;
  args: Record<string, unknown>;
  result_summary: string;
  result?: Record<string, unknown>;
  is_error: boolean;
  latency_ms: number;
  created_at: number;
}
