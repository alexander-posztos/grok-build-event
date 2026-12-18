import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Excalidraw } from "@excalidraw/excalidraw";
import "@excalidraw/excalidraw/index.css";
import { extractSelection, pickedFills } from "./excalidrawBridge";
import { watchGestures } from "./gestures";
import { LiveKitCall, screenShareFailureMessage } from "./livekitCall";
import type { ScreenShareSurface } from "./livekitCall";
import { ControlRail } from "./ControlRail";
import { DebugLogs } from "./DebugLogs";
import { displayDetail, HISTORY_LIMIT, mergeTools, type DebugEvent } from "./logEvents";
import type { ToolLogEntry } from "./types";
import { useRecording } from "./useRecording";
import { useBoardSync } from "./useBoardSync";
import { THEME_APP_STATE } from "./theme";

type DrawerTab = "none" | "items" | "logs";

const STATUS_LABEL: Record<string, string> = {
  assumed: "ASSUMED",
  open: "OPEN",
  settled: "DECIDED",
  flagged: "REVIEW",
};

export default function App() {
  const [excalidrawAPI, setExcalidrawAPI] = useState<any>(null);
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

  const callRef = useRef<LiveKitCall>(new LiveKitCall());
  const lastSelectionKey = useRef<string>("");
  // The fill last sent per item until the board saves it, so the picker saves each colour once.
  const sentFills = useRef(new Map<string, string>());
  const fillTimer = useRef(0);
  const exportCloseRef = useRef<HTMLButtonElement | null>(null);
  const sharePromptingRef = useRef(false);

  const { toggle, status: recording, sendEvent } = useRecording(
    excalidrawAPI, { callStatus, micEnabled, paused, shareSurface }, setErrorMsg, setNotice,
  );
  const eventId = useRef(0);
  const record = useCallback((kind: "session" | "agent" | "user", message: string, error = false, segmentId?: string) => {
    const event = { id: String(++eventId.current), time: Date.now() / 1000, kind, message, error, segmentId };
    sendEvent(event);
    setEvents(previous => [event, ...previous].slice(0, HISTORY_LIMIT));
  }, [sendEvent]);

  const receiveLogs = useCallback((logs: ToolLogEntry[] = []) => {
    setEvents(previous => mergeTools(previous, logs));
  }, []);

  const { sessionId, board, setBoard, ensureSession, sendSelection, sendGesture } = useBoardSync(excalidrawAPI, canvasReady, {
    record,
    receiveLogs,
    setEvents,
    setNotice,
    setErrorMsg,
  });

  const onGestureChange = useMemo(() => watchGestures(sendGesture), [sendGesture]);

  useEffect(() => {
    return () => {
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
        onTranscript: (speaker, text, id) => record(speaker, text, false, id),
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

      onGestureChange(excalidrawAPI, elements, appState);

      const selection = extractSelection(elements, appState.selectedElementIds || {});
      const key = JSON.stringify(selection);
      if (key !== lastSelectionKey.current) {
        lastSelectionKey.current = key;
        setSelectedIds(selection.ids);
        sendSelection(selection.ids, selection.edges);
      }

      // A background picked in Excalidraw's style panel is saved as the item's fill, so it
      // survives re-renders and the agent sees it. It waits for the picker to settle, so
      // eyedropper previews and half-typed hex values are not saved.
      window.clearTimeout(fillTimer.current);
      fillTimer.current = window.setTimeout(() => {
        if (!sessionId || !excalidrawAPI) return;
        for (const [itemId, { fill, saved }] of pickedFills(excalidrawAPI.getSceneElements())) {
          if (saved === sentFills.current.get(itemId)) sentFills.current.delete(itemId);
          if (fill === (sentFills.current.get(itemId) ?? saved)) continue;
          sentFills.current.set(itemId, fill);
          fetch(`/api/sessions/${sessionId}/tools/update_item`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ args: { item_id: itemId, fill } }),
          });
        }
      }, 300);
    },
    [canvasReady, drawer, sendSelection, onGestureChange, excalidrawAPI, sessionId],
  );

  const sendDelete = async (itemId: string) => {
    if (!sessionId) return;
    setErrorMsg(null);
    const res = await fetch(`/api/sessions/${sessionId}/tools/delete_items`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ args: { item_ids: [itemId] } }),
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

  const recordingLabel = recording === "recording" ? "Stop recording" : "Record session";
  const items = board?.items || [];
  const selectedItem = selectedIds.length === 1 ? items.find((i) => i.id === selectedIds[0]) : null;

  return (
    <div className="app-shell">
      <div className="canvas-wrap">
        <Excalidraw
          initialData={{ appState: THEME_APP_STATE }}
          excalidrawAPI={(api) => setExcalidrawAPI(api)}
          onChange={handleBoardChange}
          renderTopRightUI={(_, { openSidebar }) => (
            <div className="debug-controls">
              <button
                type="button"
                className="sidebar-trigger record-toggle"
                title={recordingLabel}
                aria-label={recordingLabel}
                aria-pressed={recording === "recording"}
                disabled={!sessionId || !canvasReady || recording === "starting" || recording === "saving"}
                onKeyDown={event => { if (event.key === " ") event.stopPropagation(); }}
                onClick={() => sessionId && toggle(sessionId)}
              >
                <svg aria-hidden="true" viewBox="0 0 24 24" fill="currentColor">
                  <circle cx="12" cy="12" r="9" stroke="currentColor" strokeWidth="2" fill="none" />
                  {recording === "recording" ? <rect x="8" y="8" width="8" height="8" rx="1" /> : <circle cx="12" cy="12" r="5" />}
                </svg>
              </button>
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
            </div>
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
              {selectedItem.status !== "settled" && (
                <button className="btn btn-active" onClick={() => sendSettle(selectedItem.id)}>
                  Settle
                </button>
              )}
              <button className="btn btn-danger" onClick={() => sendDelete(selectedItem.id)}>
                Delete
              </button>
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

      <ControlRail
        callStatus={callStatus}
        micEnabled={micEnabled}
        paused={paused}
        shareSurface={shareSurface}
        activeCount={items.length}
        boardEmpty={items.length === 0}
        itemsOpen={drawer === "items"}
        canExport={!!sessionId}
        onStartCall={handleStartCall}
        onToggleMic={handleToggleMic}
        onTogglePause={handleTogglePause}
        onToggleShare={handleToggleShare}
        onHangUp={handleHangUp}
        onLoadSample={handleLoadSample}
        onToggleItems={() => setDrawer(drawer === "items" ? "none" : "items")}
        onExport={handleExport}
      />

      {drawer === "items" && (
        <aside className="side-drawer" aria-label="Board items">
          <div className="drawer-header">
            <span>Board Items ({items.length})</span>
            <button className="btn" onClick={() => setDrawer("none")}>
              Close
            </button>
          </div>
          <div className="drawer-body">
            {items.length === 0 ? (
              <span className="item-meta">No items yet. Start a call or load the sample board.</span>
            ) : (
              items.map((item) => (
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
                    {item.status !== "settled" && (
                      <button className="btn" onClick={() => sendSettle(item.id)}>
                        Settle
                      </button>
                    )}
                    <button className="btn" onClick={() => sendDelete(item.id)}>
                      Delete
                    </button>
                  </div>
                </div>
              ))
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
        <div className={`toast-error board-notice${notice.startsWith("Saved to logs/") ? " saved" : ""}`} role="status">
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
