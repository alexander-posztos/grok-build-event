import { useState } from "react";
import { displayDetail, filterEvents, type DebugEvent, type EventKind } from "./logEvents";

const categories = [
  ["tool", "Tool calls"],
  ["agent", "Agent"],
  ["user", "User"],
  ["session", "Session"],
] as const;

export function DebugLogs({ events, open, onClose }: {
  events: DebugEvent[];
  open: boolean;
  onClose: () => void;
}) {
  const [kinds, setKinds] = useState<EventKind[]>([]);
  const [errorsOnly, setErrorsOnly] = useState(false);
  if (!open) return null;
  const visible = filterEvents(events, kinds, errorsOnly);

  return (
    <aside className="side-drawer debug-logs" aria-label="Debug logs">
      <div className="drawer-header">
        <span>Debug logs <span className="item-meta">{visible.length} of {events.length}</span></span>
        <button className="btn" onClick={onClose}>Close</button>
      </div>
      <div className="log-filters" role="group" aria-label="Filter events">
        <div className="log-categories">
          {categories.map(([kind, label]) => (
            <button
              key={kind}
              className="btn"
              aria-pressed={kinds.includes(kind)}
              onClick={() => setKinds(kinds.includes(kind) ? kinds.filter(k => k !== kind) : [...kinds, kind])}
            >
              {label}
            </button>
          ))}
        </div>
        <label>
          <input type="checkbox" checked={errorsOnly} onChange={e => setErrorsOnly(e.target.checked)} />
          Errors only
        </label>
        <button className="btn" disabled={!kinds.length && !errorsOnly}
          onClick={() => { setKinds([]); setErrorsOnly(false); }}>
          Reset
        </button>
      </div>
      <div className="drawer-body">
        {!visible.length && (
          <span className="item-meta">{events.length ? "No matching events." : "Waiting for events…"}</span>
        )}
        {visible.map(event => <LogRow key={event.id} event={event} />)}
      </div>
    </aside>
  );
}

function LogRow({ event }: { event: DebugEvent }) {
  const [expanded, setExpanded] = useState(false);
  const { tool, error, message } = event;
  const date = new Date(event.time * 1000);
  const time = <time dateTime={date.toISOString()}>{date.toLocaleTimeString()}</time>;
  if (!tool) {
    return (
      <div className="log-row">
        <div className="log-row-head">
          {event.kind === "agent" ? "Agent" : event.kind === "user" ? "User" : "Session"}
          {error && <span className="badge badge-error">Error</span>}
          {time}
        </div>
        {displayDetail(message)}
      </div>
    );
  }
  return (
    <details className="log-row" onToggle={e => setExpanded(e.currentTarget.open)}>
      <summary>
        <strong>{displayDetail(tool.tool_name)}</strong>
        <span className={`badge ${error ? "badge-error" : "badge-settled"}`}>{error ? "Error" : "Success"}</span>
        <div className="log-row-head">{time} <span>{tool.latency_ms.toFixed(1)} ms</span></div>
        {displayDetail(tool.result_summary)}
      </summary>
      {expanded && (
        <>
          <strong>Arguments</strong>
          <pre>{displayDetail(tool.args)}</pre>
          <strong>{error ? "Error" : tool.result ? "Result" : "Result summary"}</strong>
          <pre>{displayDetail(tool.result ?? tool.result_summary)}</pre>
        </>
      )}
    </details>
  );
}
