// Camera framing for agent tool calls. Each board_sync names the items the call
// touched, and App frames exactly those after applying the new scene.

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
  return elements.filter((el) => !el.isDeleted && ids.has(String(el.customData?.boardItemId ?? "")));
}
