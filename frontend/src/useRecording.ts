import { useCallback, useEffect, useRef, useState } from "react";
import type { ExcalidrawImperativeAPI } from "@excalidraw/excalidraw/types";
import { displayDetail, type DebugEvent } from "./logEvents";

// Capture the visible whiteboard layers only, even when the user shares a whole monitor.
function screenshot() {
  const layers = document.querySelectorAll<HTMLCanvasElement>(".canvas-wrap canvas.excalidraw__canvas");
  const base = layers[0];
  if (!base?.width || !base.height) throw new Error("Missing canvas");
  const canvas = document.createElement("canvas");
  const scale = Math.min(1, 1920 / base.width, 1200 / base.height);
  canvas.width = Math.round(base.width * scale);
  canvas.height = Math.round(base.height * scale);
  const ctx = canvas.getContext("2d")!;
  ctx.fillStyle = "white";
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  layers.forEach(layer => ctx.drawImage(layer, 0, 0, canvas.width, canvas.height));
  return canvas.toDataURL("image/png").split(",")[1];
}

type VoiceState = { callStatus: string; micEnabled: boolean; paused: boolean; shareSurface: string | null };

export function useRecording(
  api: ExcalidrawImperativeAPI | null, voice: VoiceState,
  setError: (message: string | null) => void, setNotice: (message: string) => void,
) {
  const [status, setStatus] = useState<"idle" | "starting" | "recording" | "saving">("idle");
  const active = useRef<WebSocket | null>(null);
  const stop = useRef<() => void>(() => {});
  const { callStatus, micEnabled, paused, shareSurface } = voice;
  const sendEvent = useCallback((event: DebugEvent) => {
    const ws = active.current;
    if (ws?.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ type: event.kind, ...event }));
  }, []);

  useEffect(() => {
    if (status === "recording") {
      const state = { callStatus, micEnabled, paused, shareSurface };
      active.current?.send(JSON.stringify({ type: "voice", state }));
    }
  }, [status, callStatus, micEnabled, paused, shareSurface]);

  useEffect(() => {
    const close = () => active.current?.close();
    window.addEventListener("pagehide", close);
    return () => {
      window.removeEventListener("pagehide", close);
      close();
    };
  }, []);

  const toggle = (sid: string) => {
    if (active.current) return stop.current();
    if (!api) return;
    setError(null);
    setStatus("starting");
    const protocol = location.protocol === "https:" ? "wss:" : "ws:";
    const ws = new WebSocket(`${protocol}//${location.host}/ws/${sid}/record`);
    active.current = ws;
    let interval: number;
    let previous = "";
    let saved = false;
    let idle = 0;
    const capture = () => {
      try {
        const { scrollX, scrollY, zoom, selectedElementIds, width, height } = api.getAppState();
        const viewport = { scrollX, scrollY, zoom: zoom.value, selectedElementIds, width, height };
        const elements = api.getSceneElements();
        const key = JSON.stringify([viewport, elements.map(e => [e.id, e.version])]);
        if (previous === key) {
          if (++idle % 10 === 0) ws.send('{"type":"ping"}');
          return;
        }
        // Never send pixels when recognizable credentials are on the board.
        const sensitive = elements.some(e => e.type === "text" && [e.text, e.originalText].some(t => displayDetail(t) === "[redacted]"));
        const png = sensitive ? null : screenshot();
        ws.send(JSON.stringify({ type: "frame", viewport, png }));
        previous = key;
      } catch {
        ws.close(4000, "Capture failed");
      }
    };
    stop.current = () => {
      window.clearInterval(interval);
      setStatus("saving");
      capture();
      if (ws.readyState === WebSocket.OPEN) ws.send('{"type":"stop"}');
    };
    ws.onmessage = event => {
      const msg = JSON.parse(event.data);
      if (msg.type === "started") {
        setStatus("recording");
        capture();
        interval = window.setInterval(capture, 500);
      } else if (msg.type === "saved") {
        saved = true;
        setNotice(`Saved to logs/${msg.run}`);
      }
    };
    ws.onclose = event => {
      window.clearInterval(interval);
      active.current = null;
      setStatus("idle");
      if (!saved) setError(event.code === 4409 ? "This board is already being recorded." : "Recording interrupted. Check logs for partial files.");
    };
  };

  return { toggle, status, sendEvent };
}
