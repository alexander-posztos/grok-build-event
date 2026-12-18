#!/usr/bin/env node
// Drives a running app headlessly for an issue thread. Uses the Playwright that ships with playwright-cli.
//   drive.mjs seed <app-url>                     fill a new session with seed.json, remember it for shot
//   drive.mjs tool <app-url> <name> [json-args]  run one board tool on the seeded session
//   drive.mjs shot <app-url> <out.png> [flags]   screenshot the seeded board at 1440x900
//       --mobile          390x844 viewport
//       --empty           a fresh empty board instead of the seeded one
//       --keep-camera     skip zoom to fit
//       --click <sel>     click a selector (these four repeat and run in the order given)
//       --hover <sel>     hover a selector and keep the pointer there for the shot
//       --wait <sel>      wait for a selector
//       --tool "<name> <json-args>"   run a board tool while the page is open, so the camera move
//                         and the failure notice show. A failing call is reported, not fatal.
//   drive.mjs compare <before.png> <after.png> <out.png> <region>...
//       region is x,y,w,h in the pixels of the original screenshot and marks both halves.
//       b:x,y,w,h marks only the before half, a:x,y,w,h only the after half.
import { execSync } from "node:child_process";
import { mkdirSync, readFileSync, realpathSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const die = (message) => { console.error(message); process.exit(1); };

async function launch(viewport) {
  const cli = realpathSync(execSync("command -v playwright-cli", { encoding: "utf8" }).trim());
  const { chromium } = createRequire(cli)("playwright");
  const browser = await chromium.launch();
  return [browser, await browser.newPage({ viewport })];
}

// The seeded session id is kept per app port, so shot finds it without being told.
const sessionFile = (url) => `/tmp/hackathon-seed-${new URL(url).port}.session`;

async function post(url, path, body) {
  const res = await fetch(new URL(path, url), {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  return [res.ok, await res.json()];
}

async function mustPost(url, path, body) {
  const [ok, data] = await post(url, path, body);
  if (!ok) die(`${path} ${JSON.stringify(body)} failed: ${JSON.stringify(data)}`);
  return data;
}

function seededSession(url) {
  try { return readFileSync(sessionFile(url), "utf8"); } catch { die(`no seeded session for ${url}, run seed first`); }
}

async function seed(url) {
  if (!url) die("usage: drive.mjs seed <app-url>");
  const sid = (await mustPost(url, "/api/sessions", { title: "Seeded board", connect_voice: false })).session.id;
  for (const [tool, args] of JSON.parse(readFileSync(join(here, "seed.json"), "utf8"))) {
    await mustPost(url, `/api/sessions/${sid}/tools/${tool}`, { args });
  }
  writeFileSync(sessionFile(url), sid);
  console.log(`session ${sid}`);
}

async function tool(url, name, args = "{}") {
  if (!url || !name) die("usage: drive.mjs tool <app-url> <name> [json-args]");
  const data = await mustPost(url, `/api/sessions/${seededSession(url)}/tools/${name}`, { args: JSON.parse(args) });
  console.log(JSON.stringify(data.result));
}

// Resolves once two screenshots in a row are identical, so the canvas has finished drawing.
async function settled(page) {
  let last = null;
  for (let i = 0; i < 25; i++) {
    await page.waitForTimeout(300);
    const frame = await page.screenshot();
    if (last && frame.equals(last)) return frame;
    last = frame;
  }
  return last;
}

async function shot(url, out, flags) {
  if (!url || !out) die("usage: drive.mjs shot <app-url> <out.png> [--mobile] [--empty] [--keep-camera] [--click sel] [--hover sel] [--wait sel] [--tool call]");
  const steps = [];
  const on = new Set();
  for (let i = 0; i < flags.length; i++) {
    if (["--click", "--hover", "--wait", "--tool"].includes(flags[i])) {
      if (i + 1 >= flags.length) die(`missing value for ${flags[i]}`);
      steps.push([flags[i], flags[++i]]);
    } else if (["--mobile", "--empty", "--keep-camera"].includes(flags[i])) {
      on.add(flags[i]);
    } else {
      die(`unknown flag ${flags[i]}`);
    }
  }

  // The app opens a new session on every load. Answer that request with the seeded session instead.
  let sid;
  let seededData = null;
  if (!on.has("--empty")) {
    sid = seededSession(url);
    const res = await fetch(new URL(`/api/sessions/${sid}`, url));
    if (!res.ok) die(`seeded session ${sid} is gone, run seed again`);
    seededData = await res.json();
  }

  const [browser, page] = await launch(on.has("--mobile") ? { width: 390, height: 844 } : { width: 1440, height: 900 });
  const created = on.has("--empty")
    ? page.waitForResponse((res) => res.url().endsWith("/api/sessions") && res.request().method() === "POST")
    : null;
  if (seededData) {
    await page.route("**/api/sessions", (route) => route.request().method() === "POST"
      ? route.fulfill({ json: { ...seededData, session: seededData.board.session, livekit_url: "", user_token: null, voice_ready: false, voice_error: null } })
      : route.continue());
  }

  await page.goto(url);
  if (created) {
    const res = await created;
    if (!res.ok()) die(`POST /api/sessions failed: ${res.status()}`);
    sid = (await res.json()).session.id;
  }
  await page.waitForSelector(".excalidraw canvas");
  await settled(page);
  if (!on.has("--keep-camera")) {
    await page.locator(".excalidraw").first().focus();
    await page.keyboard.press("Shift+1");
    // Fit ignores the toolbars, one step out keeps the board clear of them.
    const zoomOut = page.getByLabel("Zoom out");
    if (await zoomOut.count()) await zoomOut.first().click();
  }
  for (const [kind, value] of steps) {
    if (kind === "--click") await page.locator(value).first().click();
    else if (kind === "--hover") await page.locator(value).first().hover();
    else if (kind === "--wait") await page.waitForSelector(value);
    else {
      const [, name, args] = value.match(/^(\S+)\s*(.*)$/s);
      const [ok, data] = await post(url, `/api/sessions/${sid}/tools/${name}`, { args: JSON.parse(args || "{}") });
      if (!ok) console.log(`${name} failed: ${JSON.stringify(data)}`);
    }
  }
  if (!steps.some(([kind]) => kind === "--hover")) await page.mouse.move(0, 0);
  mkdirSync(dirname(resolve(out)), { recursive: true });
  writeFileSync(out, await settled(page));
  await browser.close();
  console.log(resolve(out));
}

// One red ellipse around the region, and an arrow pointing at it from the side that is
// inside the image and farthest from the other marked regions.
function marker([x, y, w, h], others, offset, size) {
  const cx = x + w / 2, cy = y + h / 2, rx = w / Math.SQRT2 + 8, ry = h / Math.SQRT2 + 8;
  let best = null;
  for (let k = 0; k < 8; k++) {
    const dx = Math.cos(k * Math.PI / 4), dy = Math.sin(k * Math.PI / 4);
    const edge = 1 / Math.hypot(dx / rx, dy / ry);
    const tail = [cx + dx * (edge + 100), cy + dy * (edge + 100)];
    const inside = tail[0] > 10 && tail[1] > 10 && tail[0] < size.width - 10 && tail[1] < size.height - 10;
    const room = Math.min(...others.map(([ox, oy, ow, oh]) => Math.hypot(tail[0] - ox - ow / 2, tail[1] - oy - oh / 2)), 1e6);
    const score = inside ? room : -1 / room;
    if (!best || score > best.score) best = { score, tail, tip: [cx + dx * (edge + 10), cy + dy * (edge + 10)] };
  }
  return `<ellipse cx="${offset + cx}" cy="${cy}" rx="${rx}" ry="${ry}"/>`
    + `<path d="M${offset + best.tail[0]},${best.tail[1]} L${offset + best.tip[0]},${best.tip[1]}" marker-end="url(#head)"/>`;
}

async function compare(before, after, out, specs) {
  if (!before || !after || !out || !specs.length) die("usage: drive.mjs compare <before.png> <after.png> <out.png> <region>...");
  const regions = specs.map((spec) => {
    const [, side, numbers] = spec.match(/^(?:([ab]):)?([\d.]+(?:,[\d.]+){3})$/) || die(`bad region ${spec}, expected x,y,w,h with an optional b: or a: prefix`);
    return { side, box: numbers.split(",").map(Number) };
  });
  const uri = (path) => `data:image/png;base64,${readFileSync(path).toString("base64")}`;
  const beforeUri = uri(before), afterUri = uri(after);
  const [browser, page] = await launch({ width: 800, height: 600 });
  const gap = 24;
  await page.setContent(`<body style="margin:0;background:#e2e8f0;display:flex;gap:${gap}px;align-items:flex-start;position:relative"><img src="${beforeUri}"><img src="${afterUri}"></body>`);
  const [b, a] = await page.evaluate(() => [...document.images].map((img) => ({ width: img.naturalWidth, height: img.naturalHeight })));

  // The after half starts right of the before image plus the gap. Regions never carry that offset.
  const width = b.width + gap + a.width, height = Math.max(b.height, a.height);
  const on = (half) => regions.filter(({ side }) => side !== half).map(({ box }) => box);
  const half = (boxes, offset, size) => boxes.map((box) => marker(box, boxes.filter((other) => other !== box), offset, size)).join("");
  const marks = `<g clip-path="url(#clip-b)">${half(on("a"), 0, b)}</g><g clip-path="url(#clip-a)">${half(on("b"), b.width + gap, a)}</g>`;
  await page.setViewportSize({ width, height });
  await page.evaluate((html) => document.body.insertAdjacentHTML("beforeend", html), `<svg width="${width}" height="${height}" style="position:absolute;left:0;top:0" fill="none" stroke="#e11d48" stroke-width="5" stroke-linecap="round">
    <defs>
      <marker id="head" markerWidth="5" markerHeight="5" refX="4" refY="2.5" orient="auto"><path d="M0.5,0.5 L4.5,2.5 L0.5,4.5" stroke-width="1" stroke-linejoin="round"/></marker>
      <clipPath id="clip-b"><rect x="0" y="0" width="${b.width}" height="${b.height}"/></clipPath>
      <clipPath id="clip-a"><rect x="${b.width + gap}" y="0" width="${a.width}" height="${a.height}"/></clipPath>
    </defs>${marks}</svg>`);
  mkdirSync(dirname(resolve(out)), { recursive: true });
  await page.screenshot({ path: out });
  await browser.close();
  console.log(resolve(out));
}

const [command, ...args] = process.argv.slice(2);
if (command === "seed") await seed(args[0]);
else if (command === "tool") await tool(args[0], args[1], args[2]);
else if (command === "shot") await shot(args[0], args[1], args.slice(2));
else if (command === "compare") await compare(args[0], args[1], args[2], args.slice(3));
else die("usage: drive.mjs seed|tool|shot|compare ... (see the header of this file)");
