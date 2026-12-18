export type ItemStatus = "assumed" | "open" | "settled" | "struck" | "flagged";
export type ItemKind = "card" | "note" | "bullet_list" | "sketch";

// Validated by the backend; coordinates are local to the sketch, origin 0,0.
export type SketchShape =
  | {
      type: "rectangle" | "ellipse" | "diamond";
      x: number;
      y: number;
      width: number;
      height: number;
      label?: string;
    }
  | {
      type: "arrow" | "line";
      x1: number;
      y1: number;
      x2: number;
      y2: number;
      label?: string;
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

export interface SessionInfo {
  id: string;
  room_name: string;
  title: string;
  selected_ids: string[];
  created_at: number;
}

export interface BoardState {
  session: SessionInfo;
  items: BoardItem[];
  edges: BoardEdge[];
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
