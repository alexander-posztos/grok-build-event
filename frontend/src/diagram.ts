import { THEME } from "./theme.ts";
import type { BoardItem } from "./types";

type Skeleton = Record<string, any>;
// A diagram item's Mermaid source converted to Excalidraw skeletons with their top-left corner
// at 0,0, or the reason it could not be.
export type ParsedDiagram = { skeletons: Skeleton[]; w: number; h: number } | { error: string };

// Parsed sources. Parsing is async and renderers are not, so useBoardSync awaits
// prepareDiagrams before it draws a board and renderers/diagram.ts reads the result here.
const parsed = new Map<string, ParsedDiagram>();
const parsing = new Map<string, Promise<void>>();

export const parsedDiagram = (source: string) => parsed.get(source);

const sources = (items: BoardItem[]) =>
  items.filter((item) => item.kind === "diagram" && item.mermaid).map((item) => item.mermaid!);

export const diagramsReady = (items: BoardItem[]) => sources(items).every((source) => parsed.has(source));

export function prepareDiagrams(items: BoardItem[]) {
  return Promise.all(
    sources(items).map((source) => {
      if (!parsing.has(source)) parsing.set(source, parse(source).then((result) => void parsed.set(source, result)));
      return parsing.get(source);
    }),
  );
}

// The converter and Mermaid are large, so they load in their own chunk. useBoardSync starts
// the load with the session, so the first diagram's render still reports back in time.
let converter: Promise<[typeof import("@excalidraw/mermaid-to-excalidraw"), typeof import("@excalidraw/excalidraw")]>;
export const loadConverter = () =>
  (converter ??= Promise.all([import("@excalidraw/mermaid-to-excalidraw"), import("@excalidraw/excalidraw")]));

async function parse(source: string): Promise<ParsedDiagram> {
  try {
    const [{ parseMermaidToExcalidraw }, { convertToExcalidrawElements }] = await loadConverter();
    const { elements } = await parseMermaidToExcalidraw(source);
    // The converter falls back to an embedded picture for types it cannot draw as shapes.
    if (elements.some((el) => el.type === "image")) throw new Error("This diagram type cannot be drawn as shapes.");
    // The theme's font goes on before measuring, since it sets the size of every text.
    const themed = elements.map((el: Skeleton) => ({
      ...el,
      ...(el.type === "text" ? { fontFamily: THEME.fontFamily } : {}),
      ...(el.label ? { label: { ...el.label, fontFamily: THEME.fontFamily } } : {}),
    }));
    const box = elementBounds(convertToExcalidrawElements(structuredClone(themed) as any) as any);
    const skeletons = themed.map((el: Skeleton) => ({ ...el, x: el.x - box.x, y: el.y - box.y }));
    return { skeletons, w: box.w, h: box.h };
  } catch (err) {
    return { error: err instanceof Error ? err.message : String(err) };
  }
}

// The box around converted elements, counting every point of arrows and lines.
export function elementBounds(elements: readonly Skeleton[]) {
  let minX = Infinity;
  let minY = Infinity;
  let maxX = -Infinity;
  let maxY = -Infinity;
  for (const el of elements) {
    const points: [number, number][] = el.points ?? [[0, 0], [el.width ?? 0, el.height ?? 0]];
    for (const [px, py] of points) {
      minX = Math.min(minX, el.x + px);
      minY = Math.min(minY, el.y + py);
      maxX = Math.max(maxX, el.x + px);
      maxY = Math.max(maxY, el.y + py);
    }
  }
  return minX === Infinity ? { x: 0, y: 0, w: 0, h: 0 } : { x: minX, y: minY, w: maxX - minX, h: maxY - minY };
}

// The diagram's skeletons with their top-left corner at (x, y), drawn in the theme's ink, line
// style and rounded boxes (parse already set its font), and tagged with the item. Element ids
// are the item id and the element's index, since the converter gives parallel edges the same id.
// Arrows stay bound to their nodes by the node's new id.
export function diagramSkeletons(item: BoardItem, diagram: { skeletons: Skeleton[] }, x: number, y: number) {
  const id = (ref: string | number) => `diagram-${item.id}-${ref}`;
  const nodes = new Map<string, string>();
  diagram.skeletons.forEach((el, i) => {
    if (el.id && !el.points && !nodes.has(el.id)) nodes.set(el.id, id(i));
  });
  const customData = { boardItemId: item.id, diagramSource: item.mermaid };
  const end = (ref?: { id?: string }) => (ref?.id && nodes.has(ref.id) ? { id: nodes.get(ref.id) } : undefined);
  return diagram.skeletons.map((el, i) => ({
    ...el,
    id: id(i),
    x: el.x + x,
    y: el.y + y,
    strokeColor: THEME.ink,
    roughness: THEME.roughness,
    strokeWidth: el.type === "arrow" || el.type === "line" ? THEME.thinStrokeWidth : THEME.strokeWidth,
    fillStyle: THEME.fillStyle,
    ...(el.type === "rectangle" ? { roundness: THEME.roundness } : {}),
    groupIds: (el.groupIds ?? []).map(id),
    start: end(el.start),
    end: end(el.end),
    ...(el.label ? { label: { ...el.label, strokeColor: THEME.ink, groupIds: (el.label.groupIds ?? []).map(id) } } : {}),
    customData,
  }));
}
