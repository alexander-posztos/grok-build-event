import type { ToolLogEntry } from "./types";

export type EventKind = "tool" | "agent" | "user" | "session";

export interface DebugEvent {
  id: string;
  time: number;
  kind: EventKind;
  message: string;
  error: boolean;
  tool?: ToolLogEntry;
  segmentId?: string;
}

export const HISTORY_LIMIT = 100;

// HTTP and WebSocket snapshots overlap. A later summary must never replace a live output.
export function mergeTools(events: DebugEvent[], logs: ToolLogEntry[]) {
  const timeline = new Map(events.map(event => [event.id, event]));
  for (const tool of logs) {
    const id = `tool-${tool.id}`;
    if (!timeline.has(id) || tool.result !== undefined) {
      timeline.set(id, {
        id, time: tool.created_at, kind: "tool", message: tool.tool_name, error: tool.is_error, tool,
      });
    }
  }
  return [...timeline.values()].sort((a, b) => b.time - a.time).slice(0, HISTORY_LIMIT);
}

// Hide the whole field if free text holds a secret shape: a keyword assignment like `token: x` or a known
// credential value. Plain mentions like "Auth Service" or "session token" stay visible.
const secretKey = /token|passw(?:or)?d|secret|credential|(?:api|access|private)[-_ ]?key|authorization|cookie|^auth$/i;
const secretAssignment = /(?:token|passw(?:or)?d|secret|credentials?|(?:api|access|private)[-_ ]?key|authorization|cookie|auth)["']?\s*[:=]\s*\S/i;
const secretValue = /\b(?:bearer|basic)\s+\S+|:\/\/[^\s/]+@|\b(?:eyJ[\w-]+\.[\w-]+\.|sk-|gh[pousr]_|github_pat_|AKIA)[\w-]+|BEGIN [\w ]*PRIVATE KEY/i;

export function displayDetail(value: unknown): string {
  const clean = (key: string, field: unknown) =>
    secretKey.test(key) || (typeof field === "string" && (secretAssignment.test(field) || secretValue.test(field)))
      ? "[redacted]" : field;
  return typeof value === "string" ? String(clean("", value)) : JSON.stringify(value, clean, 2);
}

export function filterEvents(events: DebugEvent[], kinds: EventKind[], errorsOnly: boolean) {
  return events.filter(event =>
    (!kinds.length || kinds.includes(event.kind)) && (!errorsOnly || event.error)
  );
}
