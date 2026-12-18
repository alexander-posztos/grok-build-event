// Camera framing for agent tool calls. Each board_sync names the items and freehand
// strokes the call touched, and App frames exactly those after applying the new scene.
// The zoom_board tool moves the camera explicitly through moveCamera.

// Leaves room for the drawing toolbar and the call controls, and never zooms in
// past 100% so a single small card keeps its natural size.
export const CAMERA_FIT = {
  fitToViewport: true,
  viewportZoomFactor: 0.8,
  maxZoom: 1,
  canvasOffsets: { top: 80, bottom: 88, left: 16, right: 16 },
  animate: true,
  duration: 400,
} as const;

// Elements the camera should frame. An empty result means the camera stays put,
// which covers the initial load, user edits and items that were deleted.
export function cameraTargets<T extends { isDeleted?: boolean; customData?: Record<string, unknown> }>(
  affectedIds: readonly string[] | undefined,
  elements: readonly T[],
): T[] {
  if (!affectedIds?.length) return [];
  const ids = new Set(affectedIds);
  const tagged = (el: T) => String(el.customData?.boardItemId ?? el.customData?.boardStrokeId ?? "");
  return elements.filter((el) => !el.isDeleted && ids.has(tagged(el)));
}

// An explicit camera move from the agent's zoom_board tool, sent as a WebSocket "viewport" message.
export type ViewportCommand = { action: "in" | "out" | "fit" | "focus"; item_ids: string[]; step: number };

export const ZOOM_BOUNDS = { min: 0.2, max: 3 } as const;
// Fitting the whole board never zooms out past ZOOM_BOUNDS.min.
export const CAMERA_FIT_ALL = { ...CAMERA_FIT, minZoom: ZOOM_BOUNDS.min } as const;
// Focusing is an explicit ask to look closer, so it may zoom in past 100%.
export const CAMERA_FOCUS = { ...CAMERA_FIT_ALL, maxZoom: 2 } as const;

type View = { scrollX: number; scrollY: number; width: number; height: number; zoom: { value: number } };

// The scroll and zoom that show the same screen center at a new zoom level, clamped to ZOOM_BOUNDS.
export function zoomedView(app: View, zoom: number) {
  const value = Math.min(ZOOM_BOUNDS.max, Math.max(ZOOM_BOUNDS.min, zoom));
  const centerX = app.width / (2 * app.zoom.value) - app.scrollX;
  const centerY = app.height / (2 * app.zoom.value) - app.scrollY;
  return { zoom: { value }, scrollX: app.width / (2 * value) - centerX, scrollY: app.height / (2 * value) - centerY };
}

let zoomFrame = 0;
// The zoom an unfinished in/out animation is heading for, so a quick second step builds on it.
let zoomTarget: number | null = null;

// Applies a viewport command to the Excalidraw API. Zooming in or out eases around the screen
// center over CAMERA_FIT.duration. Focus without any item on the canvas fits the whole board.
export function moveCamera(api: any, { action, item_ids, step }: ViewportCommand) {
  cancelAnimationFrame(zoomFrame);
  const base = zoomTarget;
  zoomTarget = null;
  if (action === "in" || action === "out") {
    const from = api.getAppState().zoom.value as number;
    const level = base ?? from;
    const to = zoomedView(api.getAppState(), action === "in" ? level * step : level / step).zoom.value;
    zoomTarget = to;
    const start = performance.now();
    const frame = (now: number) => {
      const t = Math.min(1, (now - start) / CAMERA_FIT.duration);
      const eased = 1 - (1 - t) ** 3;
      api.updateScene({ appState: zoomedView(api.getAppState(), from * (to / from) ** eased) });
      if (t < 1) zoomFrame = requestAnimationFrame(frame);
      else zoomTarget = null;
    };
    zoomFrame = requestAnimationFrame(frame);
    return;
  }
  const elements = api.getSceneElements();
  const targets = action === "focus" ? cameraTargets(item_ids, elements) : [];
  if (targets.length) api.scrollToContent(targets, CAMERA_FOCUS);
  else if (elements.length) api.scrollToContent(elements, CAMERA_FIT_ALL);
}
