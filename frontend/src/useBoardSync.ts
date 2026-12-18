import { useCallback, useEffect, useRef, useState, type Dispatch, type SetStateAction } from "react";
import { buildSceneElements } from "./excalidrawBridge";
import { CAMERA_FIT, cameraTargets } from "./autoZoom";
import { mergeTools, type DebugEvent } from "./logEvents";
import type { EdgeRef } from "./excalidrawBridge";
import type { Gesture } from "./gestures";
import type { BoardState, ToolLogEntry } from "./types";

type Callbacks = {
  record: (kind: "session" | "agent", message: string, error?: boolean) => void;
  receiveLogs: (logs?: ToolLogEntry[]) => void;
  setEvents: Dispatch<SetStateAction<DebugEvent[]>>;
  setNotice: Dispatch<SetStateAction<string | null>>;
  setErrorMsg: Dispatch<SetStateAction<string | null>>;
};

// The board session: creates it on load, follows board_sync over the WebSocket, draws every
// board change into Excalidraw and moves the camera to what the agent just touched.
export function useBoardSync(excalidrawAPI: any, canvasReady: boolean, { record, receiveLogs, setEvents, setNotice, setErrorMsg }: Callbacks) {
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [board, setBoard] = useState<BoardState | null>(null);
  const wsRef = useRef<WebSocket | null>(null);
  const initializedRef = useRef(false);
  // Item ids the latest agent tool call touched, framed once the scene is applied.
  const focusIdsRef = useRef<string[]>([]);
  // Set by a cleared result (clear_board or delete_items "all"), so the next scene also drops the user's own drawings.
  const wipeRef = useRef(false);

  useEffect(() => {
    if (!board || !excalidrawAPI || !canvasReady) return;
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
  }, [board, excalidrawAPI, canvasReady]);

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
        focusIdsRef.current = msg.affected_ids || [];
        if (latest?.result?.cleared && !latest.is_error) wipeRef.current = true;
        setBoard(msg.board);
        receiveLogs(msg.logs);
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
  useEffect(() => {
    if (initializedRef.current) return;
    initializedRef.current = true;
    ensureSession(false).catch((err) => setErrorMsg(err.message));
  }, [ensureSession, setErrorMsg]);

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
