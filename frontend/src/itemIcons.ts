// Sketched symbols drawn on items as native Excalidraw shapes in a square slot. An item's icon
// field names one of the built-in ones (VALID_ICONS in backend/board.py). Options without one
// get iconFor's pick from their name, so two choices read apart at a glance.

import { THEME } from "./theme.ts";

export type IconName =
  | "database" | "server" | "user" | "cloud" | "browser" | "mobile" | "check"
  | "warning" | "lock" | "api" | "queue" | "clock" | "gear" | "doc"
  | "bolt" | "money" | "monogram";

// First match wins, so "Postgres on AWS" is a database and "Self-hosted" a server, not a cloud.
const KEYWORDS: [IconName, RegExp][] = [
  ["doc", /\b(sqlite|duckdb|files?|json|csv|spreadsheets?|excel|markdown|local storage)\b/i],
  ["database", /\b(postgres(ql)?|mysql|mariadb|mongo(db)?|redis|dynamo(db)?|supabase|firestore|firebase|databases?|db|oracle|cockroach(db)?|planetscale|neon|sql server)\b/i],
  ["mobile", /\b(mobile|phones?|ios|android|flutter|react native|native apps?)\b/i],
  ["browser", /\b(web|browsers?|websites?|web ?apps?|frontend|react|vue|svelte|next(\.js)?|pwa|html)\b/i],
  ["server", /\b(servers?|vps|self-?host(ed)?|docker|kubernetes|k8s|on-?prem(ise)?|bare metal|backend|ec2)\b/i],
  ["cloud", /\b(cloud|aws|gcp|azure|vercel|netlify|heroku|fly(\.io)?|render|cloudflare|serverless|hosted|managed|saas)\b/i],
  ["user", /\b(team|users?|hire|hiring|human|manual|person|people|contractors?|freelancers?|in-?house|agency)\b/i],
  ["bolt", /\b(fast|faster|speed|real-?time|cache|caching|performance|instant)\b/i],
  ["money", /(\$|€|\b(cost|cheap|cheaper|budget|price|pricing|paid|free|money)\b)/i],
  ["lock", /\b(security|secure|auth|login|private|encryption|password)\b/i],
];

export function iconFor(name: string): IconName {
  return KEYWORDS.find(([, pattern]) => pattern.test(name))?.[0] ?? "monogram";
}

type Point = [number, number];

// Points along a circular arc, angles in degrees with y pointing down (90 is straight below).
function arc(cx: number, cy: number, r: number, from: number, to: number, steps = 8): Point[] {
  return Array.from({ length: steps + 1 }, (_, i) => {
    const a = ((from + ((to - from) * i) / steps) * Math.PI) / 180;
    return [cx + r * Math.cos(a), cy + r * Math.sin(a)];
  });
}

// The parts of a symbol, in a 40x40 box at the origin.
type Part =
  | { box: "rectangle" | "ellipse"; x: number; y: number; w: number; h: number; round?: boolean; fill?: boolean }
  | { path: Point[] }
  | { text: string; x: number; y: number; size: number };

function parts(icon: IconName, name: string): Part[] {
  switch (icon) {
    case "database":
      return [
        { box: "ellipse", x: 6, y: 2, w: 28, h: 9 },
        { path: [[6, 6.5], [6, 33], ...arc(20, 33, 14, 180, 0).map(([x, y]): Point => [x, 33 + (y - 33) * 0.32]), [34, 6.5]] },
        { path: arc(20, 19, 14, 180, 0).map(([x, y]): Point => [x, 19 + (y - 19) * 0.32]) },
      ];
    case "doc":
      return [
        { path: [[8, 2], [24, 2], [33, 11], [33, 38], [8, 38], [8, 2]] },
        { path: [[24, 2], [24, 11], [33, 11]] },
        { path: [[13, 20], [28, 20]] },
        { path: [[13, 27], [28, 27]] },
      ];
    case "cloud":
      return [
        {
          path: [
            [8, 32],
            ...arc(9, 24, 8, 90, 250, 6),
            ...arc(20, 18, 10, 200, 340, 8),
            ...arc(31, 24, 8, 290, 450, 6),
            [8, 32],
          ],
        },
      ];
    case "server":
      return [0, 13, 26].flatMap((y): Part[] => [
        { box: "rectangle", x: 3, y: y + 1, w: 34, h: 10, round: true },
        { box: "ellipse", x: 29, y: y + 4.5, w: 3, h: 3, fill: true },
      ]);
    case "mobile":
      return [
        { box: "rectangle", x: 10, y: 1, w: 20, h: 38, round: true },
        { path: [[16, 34], [24, 34]] },
      ];
    case "browser":
      return [
        { box: "rectangle", x: 2, y: 5, w: 36, h: 30, round: true },
        { path: [[2, 13], [38, 13]] },
        { box: "ellipse", x: 8, y: 8, w: 2.5, h: 2.5, fill: true },
        { box: "ellipse", x: 13, y: 8, w: 2.5, h: 2.5, fill: true },
      ];
    case "user":
      return [
        { box: "ellipse", x: 13, y: 3, w: 14, h: 14 },
        { path: [[6, 38], ...arc(20, 38, 14, 180, 360, 10)] },
      ];
    case "check":
      return [
        { box: "ellipse", x: 3, y: 3, w: 34, h: 34 },
        { path: [[11, 21], [17, 27], [29, 13]] },
      ];
    case "warning":
      return [
        { path: [[20, 3], [38, 36], [2, 36], [20, 3]] },
        { path: [[20, 15], [20, 25]] },
        { box: "ellipse", x: 18.5, y: 29, w: 3, h: 3, fill: true },
      ];
    case "api":
      return [
        { path: [[13, 11], [4, 20], [13, 29]] },
        { path: [[27, 11], [36, 20], [27, 29]] },
        { path: [[23, 8], [17, 32]] },
      ];
    case "queue":
      return [
        ...[1, 11, 21].map((x): Part => ({ box: "rectangle", x, y: 12, w: 8, h: 16 })),
        { path: [[31, 20], [39, 20]] },
        { path: [[35, 16], [39, 20], [35, 24]] },
      ];
    case "clock":
      return [
        { box: "ellipse", x: 3, y: 3, w: 34, h: 34 },
        { path: [[20, 10], [20, 20], [27, 25]] },
      ];
    case "gear":
      return [
        { box: "ellipse", x: 8, y: 8, w: 24, h: 24 },
        { box: "ellipse", x: 15, y: 15, w: 10, h: 10 },
        // Eight teeth, each a short spoke from the rim outwards.
        ...[0, 45, 90, 135, 180, 225, 270, 315].map((deg): Part => ({
          path: [arc(20, 20, 12, deg, deg, 1)[0], arc(20, 20, 18, deg, deg, 1)[0]],
        })),
      ];
    case "bolt":
      return [{ path: [[22, 1], [8, 23], [19, 23], [15, 39], [32, 15], [21, 15], [26, 1], [22, 1]] }];
    case "money":
      return [
        { box: "ellipse", x: 3, y: 3, w: 34, h: 34 },
        { text: "$", x: 20, y: 8, size: 22 },
      ];
    case "lock":
      return [
        { box: "rectangle", x: 8, y: 19, w: 24, h: 19, round: true },
        { path: [[14, 19], ...arc(20, 11, 6, 180, 360, 8), [26, 19]] },
        { path: [[20, 26], [20, 31]] },
      ];
    default:
      return [
        { box: "ellipse", x: 2, y: 2, w: 36, h: 36 },
        { text: (name.trim()[0] ?? "?").toUpperCase(), x: 20, y: 9, size: 20 },
      ];
  }
}

// Native element skeletons for an icon drawn at (x, y). `base` carries ids, groups and
// customData, and every part gets its own id from `idPrefix`.
export function iconSkeletons(
  icon: IconName,
  name: string,
  x: number,
  y: number,
  color: string,
  idPrefix: string,
  base: Record<string, unknown>,
) {
  const style = {
    ...base, strokeColor: color, strokeWidth: THEME.thinStrokeWidth, roughness: THEME.roughness, backgroundColor: "transparent",
  };
  return parts(icon, name).map((part, i): Record<string, unknown> => {
    const id = `${idPrefix}-${i}`;
    if ("box" in part) {
      return {
        ...style,
        id,
        type: part.box,
        x: x + part.x,
        y: y + part.y,
        width: part.w,
        height: part.h,
        roundness: part.round ? THEME.roundness : null,
        ...(part.fill ? { backgroundColor: color, fillStyle: THEME.fillStyle } : {}),
      };
    }
    if ("path" in part) {
      const [ox, oy] = part.path[0];
      return {
        ...style,
        id,
        type: "line",
        x: x + ox,
        y: y + oy,
        points: part.path.map(([px, py]) => [px - ox, py - oy]),
      };
    }
    return {
      ...style,
      id,
      type: "text",
      text: part.text,
      fontSize: part.size,
      fontFamily: THEME.fontFamily,
      textAlign: "center",
      x: x + part.x,
      y: y + part.y,
    };
  });
}
