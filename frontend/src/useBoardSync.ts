import { useCallback, useEffect, useRef, useState, type Dispatch, type SetStateAction } from "react";
import { buildSceneElements } from "./excalidrawBridge";
import { diagramsReady, loadConverter, prepareDiagrams } from "./diagram";
import { CAMERA_FIT, cameraTargets, moveCamera } from "./autoZoom";
import { mergeTools, type DebugEvent } from "./logEvents";
import type { EdgeRef } from "./excalidrawBridge";
import type { Gesture } from "./gestures";
import { checkLayout, visibleScene, type LayoutReport } from "./layoutCheck";
import type { BoardState, ToolLogEntry } from "./types";

type Callbacks = {
  record: (kind: "session" | "agent", message: string, error?: boolean) => void;
  receiveLogs: (logs?: ToolLogEntry[]) => void;
  setEvents: Dispatch<SetStateAction<DebugEvent[]>>;
  setNotice: Dispatch<SetStateAction<string | null>>;
  setErrorMsg: Dispatch<SetStateAction<string | null>>;
};

// The board session: creates it on load, follows board_sync over the WebSocket, draws every
// board change into Excalidraw and moves the camera to what the agent just touched, or where zoom_board asks.
export function useBoardSync(excalidrawAPI: any, canvasReady: boolean, { record, receiveLogs, setEvents, setNotice, setErrorMsg }: Callbacks) {
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [board, setBoard] = useState<BoardState | null>(null);
  const wsRef = useRef<WebSocket | null>(null);
  const initializedRef = useRef(false);
  // Item ids the agent tool calls since the last render touched, framed once the scene is applied.
  const focusIdsRef = useRef<string[]>([]);
  // Set by a cleared result (clear_board or delete_items "all"), so the next scene also drops the user's own drawings.
  const wipeRef = useRef(false);
  // Tool calls whose render the backend waits to hear about, see layoutCheck.ts. Parallel calls
  // can sync faster than React renders, so every one queued here gets a report.
  const reportLogIdsRef = useRef<number[]>([]);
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

    // Items pushed aside by a placement are framed with the ones the call touched.
    const focus = focusIdsRef.current;
    const targets = cameraTargets(focus.length ? [...focus, ...nudged] : [], merged);
    focusIdsRef.current = [];
    if (targets.length) excalidrawAPI.scrollToContent(targets, CAMERA_FIT);

    // Report what landed on screen once the camera has settled.
    const logIds = reportLogIdsRef.current;
    reportLogIdsRef.current = [];
    if (!logIds.length) return;
    const kinds = new Map(board.items.map((item) => [item.id, item.kind]));
    const titles = new Map(board.items.map((item) => [item.id, item.title]));
    const edgeEnds = new Map(board.edges.map((edge) => [edge.id, [edge.from_id, edge.to_id] as const]));
    // Not cancelled by a newer sync: the backend is waiting on these log ids either way.
    window.setTimeout(() => {
      const report = checkLayout(
        excalidrawAPI.getSceneElements(),
        kinds,
        visibleScene(excalidrawAPI.getAppState()),
        focus,
        edgeEnds,
      );
      for (const logId of logIds) {
        if (wsRef.current?.readyState === WebSocket.OPEN) {
          wsRef.current.send(JSON.stringify({ type: "layout_report", log_id: logId, ...report }));
        }
      }
      if (report.failed.length) setNotice("That diagram could not be drawn.");
      const problems = describeProblems(report, (id) => titles.get(id) ?? id);
      record("session", problems || "Rendered cleanly", Boolean(problems));
    }, targets.length ? CAMERA_FIT.duration + 50 : 0);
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
        // Kept until a render frames them, so a sync arriving while diagrams parse adds to them.
        focusIdsRef.current = [...new Set([...focusIdsRef.current, ...(msg.affected_ids || [])])];
        if (latest?.result?.cleared && !latest.is_error) wipeRef.current = true;
        if (typeof msg.log_id === "number") reportLogIdsRef.current.push(msg.log_id);
        setBoard(msg.board);
        receiveLogs(msg.logs);
      } else if (msg.type === "viewport" && apiRef.current) {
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
