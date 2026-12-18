import { useCallback, useEffect, useRef, useState, type Dispatch, type SetStateAction } from "react";
import { buildSceneElements } from "./excalidrawBridge";
import { diagramsReady, loadConverter, prepareDiagrams } from "./diagram";
import { CAMERA_FIT, NO_BURST, cameraTargets, joinBurst, moveCamera } from "./autoZoom";
import { mergeTools, type DebugEvent } from "./logEvents";
import type { EdgeRef } from "./excalidrawBridge";
import type { Gesture } from "./gestures";
import { checkLayout, reportFor, visibleScene, type LayoutReport } from "./layoutCheck";
import type { BoardState, ToolLogEntry } from "./types";

// How long after its render a tool call's report may wait for the camera, under the backend's 1.5 s timeout.
const REPORT_DEADLINE = 1000;

type Callbacks = {
  record: (kind: "session" | "agent", message: string, error?: boolean) => void;
  receiveLogs: (logs?: ToolLogEntry[]) => void;
  setEvents: Dispatch<SetStateAction<DebugEvent[]>>;
  setNotice: Dispatch<SetStateAction<string | null>>;
  setErrorMsg: Dispatch<SetStateAction<string | null>>;
};

// The board session: creates it on load, follows board_sync over the WebSocket, draws every
// board change into Excalidraw and moves the camera to what the agent just touched, or where zoom_board asks.
// The steps of one rearrangement are framed and checked as a group (joinBurst in autoZoom.ts).
export function useBoardSync(excalidrawAPI: any, canvasReady: boolean, { record, receiveLogs, setEvents, setNotice, setErrorMsg }: Callbacks) {
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [board, setBoard] = useState<BoardState | null>(null);
  const wsRef = useRef<WebSocket | null>(null);
  const initializedRef = useRef(false);
  // Items the agent's current rearrangement touched.
  const burstRef = useRef(NO_BURST);
  // Set by a cleared result (clear_board or delete_items "all"), so the next scene also drops the user's own drawings.
  const wipeRef = useRef(false);
  // Syncs not drawn yet, each with the board it carried, so a render only takes the syncs it shows.
  const syncsRef = useRef<{ board: BoardState; logId?: number; ids: string[] }[]>([]);
  // Drawn tool calls whose report the backend waits for (see layoutCheck.ts), by log id with the items
  // each touched and when it was drawn. All are reported together once the camera settles.
  const renderedRef = useRef(new Map<number, { ids: string[]; at: number }>());
  const reportTimerRef = useRef(0);
  // When the latest camera fit finishes animating.
  const settleRef = useRef(0);
  // Bumped when Mermaid sources finish parsing, so the board is drawn with its diagrams.
  const [diagramsParsed, setDiagramsParsed] = useState(0);
  // The WebSocket handler outlives renders, so it reads the canvas API through this ref.
  const apiRef = useRef(excalidrawAPI);
  apiRef.current = excalidrawAPI;

  useEffect(() => {
    if (!board || !excalidrawAPI || !canvasReady) return;
    if (!diagramsReady(board.items)) {
      prepareDiagrams(board.items).then(() => setDiagramsParsed((n) => n + 1));
      return;
    }
    const nudged: string[] = [];
    const merged = buildSceneElements(
      board.items,
      board.edges,
      wipeRef.current ? [] : excalidrawAPI.getSceneElements(),
      (id) => nudged.push(id),
      board.strokes,
    );
    excalidrawAPI.updateScene({ elements: merged });
    wipeRef.current = false;

    // Syncs arriving between React's commit and this effect wait for their own render.
    const shown = syncsRef.current.map((sync) => sync.board).lastIndexOf(board) + 1;
    const drawn = syncsRef.current.splice(0, shown);
    const now = performance.now();
    for (const { logId, ids } of drawn) if (logId !== undefined) renderedRef.current.set(logId, { ids, at: now });

    // Items pushed aside by a placement join the group, which is framed whole after every agent change.
    if (drawn.some((sync) => sync.ids.length)) {
      const burst = burstRef.current;
      burstRef.current = { ...burst, ids: [...new Set([...burst.ids, ...nudged])] };
      const targets = cameraTargets(burstRef.current.ids, merged);
      if (targets.length) {
        excalidrawAPI.scrollToContent(targets, CAMERA_FIT);
        settleRef.current = now + CAMERA_FIT.duration;
      }
    }

    // Report what landed on screen once the last camera move has settled, but never keep a drawn
    // call waiting past REPORT_DEADLINE, since the backend gives up on it at 1.5 s.
    if (!renderedRef.current.size) return;
    const group = burstRef.current.ids;
    const kinds = new Map(board.items.map((item) => [item.id, item.kind]));
    const titles = new Map(board.items.map((item) => [item.id, item.title]));
    const edgeEnds = new Map(board.edges.map((edge) => [edge.id, [edge.from_id, edge.to_id] as const]));
    // A newer render reschedules this, and the reports it sends then include these log ids.
    const settling = settleRef.current - now;
    const oldest = Math.min(...[...renderedRef.current.values()].map((call) => call.at));
    const delay = Math.min(settling > 0 ? settling + 50 : 0, Math.max(0, oldest + REPORT_DEADLINE - now));
    window.clearTimeout(reportTimerRef.current);
    reportTimerRef.current = window.setTimeout(() => {
      const rendered = [...renderedRef.current];
      renderedRef.current.clear();
      const report = checkLayout(
        excalidrawAPI.getSceneElements(),
        kinds,
        visibleScene(excalidrawAPI.getAppState()),
        [...new Set([...group, ...rendered.flatMap(([, call]) => call.ids)])],
        edgeEnds,
      );
      for (const [logId, call] of rendered) {
        if (wsRef.current?.readyState === WebSocket.OPEN) {
          wsRef.current.send(JSON.stringify({ type: "layout_report", log_id: logId, ...reportFor(report, call.ids) }));
        }
      }
      if (report.failed.length) setNotice("That diagram could not be drawn.");
      const problems = describeProblems(report, (id) => titles.get(id) ?? id);
      record("session", problems || "Rendered cleanly", Boolean(problems));
    }, delay);
  }, [board, excalidrawAPI, canvasReady, record, setNotice, diagramsParsed]);

  const connectWebSocket = useCallback((sid: string) => {
    if (wsRef.current) {
      wsRef.current.close();
    }
    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    const ws = new WebSocket(`${proto}//${window.location.host}/ws/${sid}`);
    ws.onopen = () => {
      if (ws === wsRef.current) record("session", "Board connected");
    };
    ws.onclose = (event) => {
      if (ws === wsRef.current) record("session", "Board disconnected", !event.wasClean);
    };
    ws.onmessage = (event) => {
      if (ws !== wsRef.current) return;
      const msg = JSON.parse(event.data);
      if (msg.type === "board_sync") {
        // Only a live tool result carries a notice. Never replay errors from history.
        const latest = msg.logs?.[0] as ToolLogEntry | undefined;
        const message = latest?.result?.notice;
        if (latest?.is_error && typeof message === "string") setNotice(message);
        else if (msg.affected_ids?.length) setNotice(null);
        // Queued until a render shows this board, so a sync arriving while diagrams parse still frames and reports.
        const ids: string[] = msg.affected_ids || [];
        burstRef.current = joinBurst(burstRef.current, ids, performance.now());
        if (latest?.result?.cleared && !latest.is_error) wipeRef.current = true;
        syncsRef.current.push({ board: msg.board, logId: typeof msg.log_id === "number" ? msg.log_id : undefined, ids });
        setBoard(msg.board);
        receiveLogs(msg.logs);
      } else if (msg.type === "viewport" && apiRef.current) {
        // An explicit camera move ends the group, so nothing it leaves out counts as off screen.
        burstRef.current = NO_BURST;
        moveCamera(apiRef.current, msg);
      }
    };
    wsRef.current = ws;
  }, [receiveLogs, record, setNotice]);

  const ensureSession = useCallback(
    async (connectVoice: boolean) => {
      setErrorMsg(null);
      const res = await fetch("/api/sessions", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ title: "Whiteboard session", connect_voice: connectVoice }),
      });
      if (!res.ok) {
        throw new Error(`Failed to create session (${res.status})`);
      }
      const data = await res.json();
      const sid = data.session.id as string;
      setSessionId(sid);
      setBoard(data.board);
      setEvents(mergeTools([], data.logs || []));
      connectWebSocket(sid);
      return data;
    },
    [connectWebSocket, setErrorMsg, setEvents],
  );

  // Start a local board session on load so the whiteboard, sample flow, and audit log work immediately.
  // Passing ?session=<id> attaches directly to an existing session (used by evals and trace replays).
  useEffect(() => {
    if (initializedRef.current) return;
    initializedRef.current = true;
    loadConverter().catch(() => {});
    const preset = new URLSearchParams(window.location.search).get("session");
    if (preset) {
      fetch(`/api/sessions/${encodeURIComponent(preset)}`)
        .then((res) => (res.ok ? res.json() : Promise.reject(new Error(`Failed to load session (${res.status})`))))
        .then((data) => {
          setSessionId(preset);
          setBoard(data.board);
          setEvents(mergeTools([], data.logs || []));
          connectWebSocket(preset);
        })
        .catch((err) => setErrorMsg(err.message));
      return;
    }
    ensureSession(false).catch((err) => setErrorMsg(err.message));
  }, [connectWebSocket, ensureSession, setErrorMsg]);

  useEffect(() => {
    return () => {
      if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
        wsRef.current.close();
      }
    };
  }, []);

  // Tells the backend which board items and arrows the user has selected, for inspect_board.
  const sendSelection = useCallback((ids: string[], edges: EdgeRef[]) => {
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: "selection_changed", selected_ids: ids, selected_edges: edges }));
    }
  }, []);

  // Tells the backend about a pen gesture the user finished on an item, so the agent reacts.
  const sendGesture = useCallback((gesture: Gesture) => {
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: "gesture", gesture: gesture.gesture, item_id: gesture.itemId }));
    }
  }, []);

  return { sessionId, board, setBoard, ensureSession, sendSelection, sendGesture };
}

// One debug line for the layout defects of a render, empty when it is clean.
function describeProblems(report: LayoutReport, title: (id: string) => string) {
  return [
    ...report.overlaps.map(([a, b]) => `${title(a)} overlaps ${title(b)}`),
    ...report.crossings.map(([from, to, crossed]) => `${title(from)} → ${title(to)} arrow crosses ${title(crossed)}`),
    ...report.clipped.map((id) => `${title(id)} text is clipped`),
    ...report.off_screen.map((id) => `${title(id)} is off screen`),
    ...report.failed.map(([id, error]) => `${title(id)} failed to draw: ${error}`),
  ].join("; ");
}
