import { useCallback, useEffect, useRef, useState } from "react";
import { Excalidraw } from "@excalidraw/excalidraw";
import "@excalidraw/excalidraw/index.css";
import { buildSceneElements, extractSelectedBoardIds } from "./excalidrawBridge";
import { CAMERA_FIT, cameraTargets } from "./autoZoom";
import { LiveKitCall, screenShareFailureMessage } from "./livekitCall";
import type { ScreenShareSurface } from "./livekitCall";
import { DebugLogs } from "./DebugLogs";
import { Icon } from "./icons";
import { displayDetail, HISTORY_LIMIT, mergeTools, type DebugEvent } from "./logEvents";
import type { BoardState, ToolLogEntry } from "./types";

type DrawerTab = "none" | "items" | "logs";

const STATUS_LABEL: Record<string, string> = {
  assumed: "ASSUMED",
  open: "OPEN",
  settled: "DECIDED",
  flagged: "REVIEW",
  struck: "STRUCK",
};

const SHARE_LABEL: Record<ScreenShareSurface, string> = {
  monitor: "Stop sharing screen",
  window: "Stop sharing window",
  browser: "Stop sharing tab",
  unknown: "Stop sharing",
};

// Icon-only toolbar buttons carry their name as tooltip and accessible label.
const tip = (label: string) => ({ title: label, "aria-label": label });

export default function App() {
  const [excalidrawAPI, setExcalidrawAPI] = useState<any>(null);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [board, setBoard] = useState<BoardState | null>(null);
  const [events, setEvents] = useState<DebugEvent[]>([]);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [callStatus, setCallStatus] = useState<"idle" | "connecting" | "connected" | "error">("idle");
  const [micEnabled, setMicEnabled] = useState(false);
  const [paused, setPaused] = useState(false);
  const [canvasReady, setCanvasReady] = useState(false);
  const [shareSurface, setShareSurface] = useState<ScreenShareSurface | null>(null);
  const [sharePrompting, setSharePrompting] = useState(false);
  const [shareError, setShareError] = useState<string | null>(null);
  const [drawer, setDrawer] = useState<DrawerTab>("none");
  const [exportMarkdown, setExportMarkdown] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const wsRef = useRef<WebSocket | null>(null);
  const callRef = useRef<LiveKitCall>(new LiveKitCall());
  const lastSelectionKey = useRef<string>("");
  const initializedRef = useRef(false);
  const exportCloseRef = useRef<HTMLButtonElement | null>(null);
  const sharePromptingRef = useRef(false);
  // Item ids the latest agent tool call touched, framed once the scene is applied.
  const focusIdsRef = useRef<string[]>([]);

  useEffect(() => {
    if (!board || !excalidrawAPI || !canvasReady) return;
    const nudged: string[] = [];
    const merged = buildSceneElements(
      board.items,
      board.edges,
      excalidrawAPI.getSceneElements(),
      (id) => nudged.push(id),
      board.strokes,
    );
    excalidrawAPI.updateScene({ elements: merged });

    // Items pushed aside by a placement are framed with the ones the call touched.
    const focus = focusIdsRef.current;
    const targets = cameraTargets(focus.length ? [...focus, ...nudged] : [], merged);
    focusIdsRef.current = [];
    if (targets.length) excalidrawAPI.scrollToContent(targets, CAMERA_FIT);
  }, [board, excalidrawAPI, canvasReady]);

  const eventId = useRef(0);
  const record = useCallback((kind: "session" | "agent", message: string, error = false) => {
    const event = { id: String(++eventId.current), time: Date.now() / 1000, kind, message, error };
    setEvents(previous => [event, ...previous].slice(0, HISTORY_LIMIT));
  }, []);

  const receiveLogs = useCallback((logs: ToolLogEntry[] = []) => {
    setEvents(previous => mergeTools(previous, logs));
  }, []);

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
        setBoard(msg.board);
        receiveLogs(msg.logs);
      }
    };
    wsRef.current = ws;
  }, [receiveLogs, record]);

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
    [connectWebSocket],
  );

  // Start a local board session on load so the whiteboard, sample flow, and audit log work immediately.
  useEffect(() => {
    if (initializedRef.current) return;
    initializedRef.current = true;
    ensureSession(false).catch((err) => setErrorMsg(err.message));
  }, [ensureSession]);

  useEffect(() => {
    return () => {
      if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
        wsRef.current.close();
      }
      callRef.current.disconnect();
    };
  }, []);

  useEffect(() => {
    if (exportMarkdown !== null) {
      exportCloseRef.current?.focus();
      const onKey = (e: KeyboardEvent) => {
        if (e.key === "Escape") setExportMarkdown(null);
      };
      window.addEventListener("keydown", onKey);
      return () => window.removeEventListener("keydown", onKey);
    }
  }, [exportMarkdown]);

  useEffect(() => {
    if (errorMsg) record("session", errorMsg, true);
  }, [errorMsg, record]);

  useEffect(() => {
    if (!notice) return;
    const timer = window.setTimeout(() => setNotice(null), 5500);
    return () => window.clearTimeout(timer);
  }, [notice]);

  useEffect(() => {
    if (callStatus === "connecting") record("session", "Connecting voice…");
    if (callStatus === "connected") record("session", "Voice connected");
  }, [callStatus, record]);

  const handleStartCall = async () => {
    let activeSid = sessionId;
    try {
      setErrorMsg(null);
      setShareError(null);
      setCallStatus("connecting");
      if (!activeSid) {
        const created = await ensureSession(false);
        activeSid = created.session.id as string;
      }
      const res = await fetch(`/api/sessions/${activeSid}/voice`, { method: "POST" });
      if (!res.ok) {
        throw new Error(`Failed to start voice (${res.status})`);
      }
      const data = await res.json();
      if (!data.voice_ready || !data.user_token || !data.livekit_url) {
        setCallStatus("error");
        setErrorMsg(data.voice_error || "Voice credentials missing in backend.");
        return;
      }
      await callRef.current.connect(data.livekit_url, data.user_token, {
        onStatusChange: (status, err) => {
          setCallStatus(status);
          if (err) setErrorMsg(err);
          if (status === "idle") {
            setPaused(false);
            setShareError(null);
          }
          if (status === "idle" && activeSid) {
            record("session", "Voice disconnected");
            fetch(`/api/sessions/${activeSid}/stop`, { method: "POST" }).catch(() => {});
          }
        },
        onScreenShareChange: (surface) => {
          setShareSurface(surface);
          if (surface) setShareError(null);
        },
        onAgentMessage: text => record("agent", text),
        onMicChange: setMicEnabled,
      });
      await startScreenShare(true);
    } catch (err) {
      if (activeSid) {
        fetch(`/api/sessions/${activeSid}/stop`, { method: "POST" }).catch(() => {});
      }
      setCallStatus("error");
      setErrorMsg(err instanceof Error ? err.message : String(err));
    }
  };

  const handleHangUp = async () => {
    await callRef.current.disconnect();
    if (sessionId) {
      await fetch(`/api/sessions/${sessionId}/stop`, { method: "POST" });
    }
    setCallStatus("idle");
    setMicEnabled(false);
    setPaused(false);
    setShareSurface(null);
    setShareError(null);
  };

  const handleToggleMic = async () => {
    const next = !micEnabled;
    await callRef.current.toggleMic(next);
    setMicEnabled(next);
  };

  // Mute All. Both audio directions are muted in the browser first, then the backend
  // keeps Percept-1 from talking into the silence.
  const handleTogglePause = async () => {
    const next = !paused;
    setPaused(next);
    setMicEnabled(await callRef.current.setPaused(next));
    if (!sessionId) return;
    const res = await fetch(`/api/sessions/${sessionId}/pause`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ paused: next }),
    }).catch(() => null);
    if (!res?.ok) setErrorMsg(next ? "Could not pause the agent" : "Could not resume the agent");
  };

  const startScreenShare = async (autoPrompt: boolean) => {
    if (sharePromptingRef.current) return;
    sharePromptingRef.current = true;
    setSharePrompting(true);
    setShareError(null);
    try {
      await callRef.current.toggleScreenShare(true);
    } catch (err) {
      const reason = screenShareFailureMessage(err, autoPrompt);
      const detail = err instanceof Error ? `${err.name}: ${err.message}` : String(err);
      record("session", `Screen share not started (${detail})`, reason !== null);
      setShareError(reason);
    } finally {
      sharePromptingRef.current = false;
      setSharePrompting(false);
    }
  };

  const handleToggleShare = async () => {
    if (shareSurface) {
      try {
        await callRef.current.toggleScreenShare(false);
      } catch (err) {
        setErrorMsg(err instanceof Error ? err.message : "Could not stop screen share");
      }
      return;
    }
    await startScreenShare(false);
  };

  const handleBoardChange = useCallback(
    (elements: readonly any[], appState: any) => {
      if (appState.openSidebar && drawer === "logs") setDrawer("none");

      // Excalidraw emits its first change after loading its initial scene.
      if (!canvasReady) setCanvasReady(true);

      const nextIds = extractSelectedBoardIds(elements, appState.selectedElementIds || {});
      const key = nextIds.join(",");
      if (key !== lastSelectionKey.current) {
        lastSelectionKey.current = key;
        setSelectedIds(nextIds);
        if (wsRef.current?.readyState === WebSocket.OPEN) {
          wsRef.current.send(JSON.stringify({ type: "selection_changed", selected_ids: nextIds }));
        }
      }
    },
    [canvasReady, drawer],
  );

  const sendCrossOut = async (itemId: string) => {
    if (!sessionId) return;
    setErrorMsg(null);
    const res = await fetch(`/api/sessions/${sessionId}/tools/strike_item`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ args: { item_id: itemId, reason: "Crossed out on board" } }),
    });
    if (res.ok) {
      const data = await res.json();
      setBoard(data.board);
      receiveLogs(data.logs);
    }
  };

  const sendSettle = async (itemId: string) => {
    if (!sessionId) return;
    setErrorMsg(null);
    const res = await fetch(`/api/sessions/${sessionId}/tools/update_item`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ args: { item_id: itemId, status: "settled" } }),
    });
    if (res.ok) {
      const data = await res.json();
      setBoard(data.board);
      receiveLogs(data.logs);
    }
  };

  const handleLoadSample = async () => {
    if (!sessionId) return;
    setErrorMsg(null);
    const post = (tool: string, args: Record<string, unknown>) =>
      fetch(`/api/sessions/${sessionId}/tools/${tool}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ args }),
      }).then((r) => r.json());

    const n1 = (
      await post("add_item", {
        title: "Live group vote",
        body: "Team votes openly at the end",
        status: "assumed",
      })
    ).result.item.id;

    const n2 = (
      await post("add_item", {
        title: "30-min voting block",
        body: "Scheduled at 16:30",
        status: "assumed",
        near_id: n1,
        depends_on: [n1],
      })
    ).result.item.id;

    await post("add_item", {
      title: "Final decision rule",
      status: "open",
      recommendation: "Top-ranked item ships first",
      flip_condition: "founders want veto power",
      near_id: n2,
      depends_on: [n2],
    });

    const last = await post("add_item", {
      title: "Book room for Tuesday",
      body: "Confirmed with ops",
      status: "settled",
    });
    setBoard(last.board);
    receiveLogs(last.logs);
    setDrawer("items");
    setTimeout(() => {
      excalidrawAPI?.scrollToContent(undefined, { fitToViewport: true, viewportZoomFactor: 0.85 });
    }, 80);
  };

  const handleExport = async () => {
    if (!sessionId) return;
    const res = await fetch(`/api/sessions/${sessionId}/export`);
    if (res.ok) {
      setExportMarkdown(await res.text());
    }
  };

  const handleDownloadExport = () => {
    if (!exportMarkdown || !sessionId) return;
    const blob = new Blob([exportMarkdown], { type: "text/markdown" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `decision-summary-${sessionId}.md`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const items = board?.items || [];
  const activeItems = items.filter(item => item.status !== "struck");
  const crossedOut = items.filter(item => item.status === "struck");
  const selectedItem = selectedIds.length === 1 ? items.find((i) => i.id === selectedIds[0]) : null;

  return (
    <div className="app-shell">
      <div className="canvas-wrap">
        <Excalidraw
          excalidrawAPI={(api) => setExcalidrawAPI(api)}
          onChange={handleBoardChange}
          renderTopRightUI={(_, { openSidebar }) => (
            <button
              type="button"
              className={`sidebar-trigger debug-toggle${drawer === "logs" ? " active" : ""}`}
              title="Debug logs"
              aria-label="Debug logs"
              aria-expanded={drawer === "logs"}
              onKeyDown={event => { if (event.key === " ") event.stopPropagation(); }}
              onClick={() => {
                if (openSidebar) excalidrawAPI?.toggleSidebar({ name: openSidebar.name, force: false });
                setDrawer(current => current === "logs" ? "none" : "logs");
              }}
            >
              <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor"
                strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <path d="M9 7V6a3 3 0 0 1 6 0v1M6 13H2m20 0h-4M7 9 4 7V5m13 4 3-2V5M7 17l-3 2v2m13-4 3 2v2" />
                <rect x="6" y="7" width="12" height="14" rx="6" />
                <path d="M12 13v8" />
              </svg>
            </button>
          )}
          UIOptions={{
            canvasActions: {
              loadScene: false,
              export: false,
            },
            tools: { image: false },
          }}
        />
      </div>

      {(selectedItem || (callStatus === "connected" && !shareSurface && !sharePrompting)) && (
        <div className="bottom-stack">
          {selectedItem && (
            <div className="selection-pill">
              <span>Selected {selectedItem.id}</span>
              {selectedItem.status !== "settled" && selectedItem.status !== "struck" && (
                <button className="btn btn-active" onClick={() => sendSettle(selectedItem.id)}>
                  Settle
                </button>
              )}
              {selectedItem.status !== "struck" && (
                <button className="btn btn-danger" onClick={() => sendCrossOut(selectedItem.id)}>
                  Cross Out
                </button>
              )}
            </div>
          )}
          {callStatus === "connected" && !shareSurface && !sharePrompting && (
            <div className="share-banner" role="status">
              <span>
                {shareError
                  ? `Agent can't see the whiteboard. ${shareError}`
                  : "Agent can't see the whiteboard until you share your screen."}
              </span>
              <button
                type="button"
                className="btn share-banner-btn"
                onClick={() => startScreenShare(false)}
              >
                Share screen
              </button>
            </div>
          )}
        </div>
      )}

      <div className="control-rail" role="toolbar" aria-label="Session controls">
        <span className={`status-dot ${callStatus}`} title={`Voice: ${callStatus}`} />
        {callStatus === "connected" ? (
          <>
            <button
              className={`btn btn-icon ${micEnabled ? "btn-active" : "btn-muted"}`}
              onClick={handleToggleMic}
              disabled={paused}
              {...tip(micEnabled ? "Mute microphone" : "Unmute microphone")}
            >
              <Icon name={micEnabled ? "mic" : "micOff"} />
            </button>
            <button
              className={`btn btn-icon ${paused ? "btn-paused" : ""}`}
              onClick={handleTogglePause}
              aria-pressed={paused}
              {...tip(paused ? "Resume" : "Mute all")}
            >
              <Icon name={paused ? "play" : "pause"} />
            </button>
            <button
              className={`btn btn-icon ${shareSurface ? "btn-active" : ""}`}
              onClick={handleToggleShare}
              {...tip(shareSurface ? SHARE_LABEL[shareSurface] : "Share screen")}
            >
              <Icon name="screen" />
            </button>
            <button className="btn btn-icon btn-danger btn-hangup" onClick={handleHangUp} {...tip("Hang up")}>
              <Icon name="phone" />
            </button>
          </>
        ) : (
          <button
            className="btn btn-icon btn-primary"
            onClick={handleStartCall}
            disabled={callStatus === "connecting"}
            {...tip(callStatus === "connecting" ? "Connecting" : "Start call")}
          >
            <Icon name="phone" />
          </button>
        )}

        {items.length === 0 && (
          <button className="btn btn-icon" onClick={handleLoadSample} {...tip("Load sample board")}>
            <Icon name="sample" />
          </button>
        )}

        <button
          className={`btn btn-icon ${drawer === "items" ? "btn-active" : ""}`}
          onClick={() => setDrawer(drawer === "items" ? "none" : "items")}
          aria-expanded={drawer === "items"}
          {...tip(`Board items (${activeItems.length})`)}
        >
          <Icon name="list" />
        </button>

        <button className="btn btn-icon" onClick={handleExport} disabled={!sessionId} {...tip("Export Markdown")}>
          <Icon name="download" />
        </button>
      </div>

      {drawer === "items" && (
        <aside className="side-drawer" aria-label="Board items">
          <div className="drawer-header">
            <span>Board Items ({activeItems.length})</span>
            <button className="btn" onClick={() => setDrawer("none")}>
              Close
            </button>
          </div>
          <div className="drawer-body">
            {items.length === 0 ? (
              <span className="item-meta">No items yet. Start a call or load the sample board.</span>
            ) : (
              activeItems.map((item) => (
                <div className="board-list-item" key={item.id}>
                  <div className="board-list-top">
                    <span>
                      {item.id} · {item.title}
                    </span>
                    <span className={`badge badge-${item.status}`}>
                      {STATUS_LABEL[item.status] || item.status}
                    </span>
                  </div>
                  {item.recommendation && (
                    <div className="item-meta">
                      Pick: {item.recommendation}
                      {item.flip_condition ? ` (flips if ${item.flip_condition})` : ""}
                    </div>
                  )}
                  {item.flag_reason && <div className="item-meta">{item.flag_reason}</div>}
                  <div className="item-actions">
                    {item.status !== "settled" && item.status !== "struck" && (
                      <button className="btn" onClick={() => sendSettle(item.id)}>
                        Settle
                      </button>
                    )}
                    {item.status !== "struck" && (
                      <button className="btn" onClick={() => sendCrossOut(item.id)}>
                        Cross Out
                      </button>
                    )}
                  </div>
                </div>
              ))
            )}
            {crossedOut.length > 0 && (
              <details className="crossed-out">
                <summary>Crossed out ({crossedOut.length})</summary>
                {crossedOut.map(item => (
                  <div className="board-list-item" key={item.id}>
                    <s>{item.id} · {item.title}</s>
                    {item.flag_reason && <div className="item-meta">{item.flag_reason}</div>}
                  </div>
                ))}
              </details>
            )}
          </div>
        </aside>
      )}

      <DebugLogs key={sessionId} open={drawer === "logs"} events={events} onClose={() => setDrawer("none")} />

      {exportMarkdown !== null && (
        <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="Export decision summary">
          <div className="modal-card">
            <div className="drawer-header">
              <span>Decision Summary (Markdown)</span>
              <div className="item-actions">
                <button className="btn btn-primary" onClick={handleDownloadExport}>
                  Download .md
                </button>
                <button
                  ref={exportCloseRef}
                  className="btn"
                  onClick={() => setExportMarkdown(null)}
                >
                  Close
                </button>
              </div>
            </div>
            <pre className="modal-pre">{exportMarkdown}</pre>
          </div>
        </div>
      )}

      {notice && !errorMsg && (
        <div className="toast-error board-notice" role="status">
          {notice}
          <button type="button" aria-label="Dismiss" onClick={() => setNotice(null)}>×</button>
        </div>
      )}
      {errorMsg && (
        <div className="toast-error" role="alert">
          {displayDetail(errorMsg)}
        </div>
      )}
    </div>
  );
}
