// Đo menu-div → chat-div (OPEN) và chat → menu (CLOSE) trên /manager bằng CDP (Edge headless, 1440x900 @2x).
// Cần dev server chạy ở :3000. Usage: node web/scripts/trace-manager-open.mjs --rounds 5 --label before [--css "<CSS chèn vào để tắt 1 nghi phạm>"]
import { spawn } from "node:child_process";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const arg = (k, d) => {
  const i = process.argv.indexOf(`--${k}`);
  return i > 0 ? process.argv[i + 1] : d;
};
const ROUNDS = +arg("rounds", 4);
const LABEL = arg("label", "run");
const URL = arg("url", "http://localhost:3000/manager");
const PORT = 9333 + Math.floor(Math.random() * 500);
const EDGE = "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe";

const edge = spawn(EDGE, [
  "--headless=new", `--remote-debugging-port=${PORT}`, `--user-data-dir=${mkdtempSync(join(tmpdir(), "edge-"))}`,
  "--window-size=1440,900", "--force-device-scale-factor=2", "--no-first-run", "--disable-extensions", "about:blank",
]);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let ws;
for (let i = 0; i < 50; i++) {
  try {
    const list = await (await fetch(`http://127.0.0.1:${PORT}/json/list`)).json();
    const page = list.find((t) => t.type === "page");
    if (page) { ws = new WebSocket(page.webSocketDebuggerUrl); break; }
  } catch {}
  await sleep(200);
}
await new Promise((r) => ws.addEventListener("open", r));
let id = 0;
const pending = new Map();
const listeners = [];
ws.addEventListener("message", (e) => {
  const m = JSON.parse(e.data);
  if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id); }
  else listeners.forEach((f) => f(m));
});
const send = (method, params = {}) => new Promise((r) => { const i = ++id; pending.set(i, r); ws.send(JSON.stringify({ id: i, method, params })); });
const evalJs = async (expr) => (await send("Runtime.evaluate", { expression: expr, awaitPromise: true, returnByValue: true })).result?.result?.value;

await send("Emulation.setDeviceMetricsOverride", { width: 1440, height: 900, deviceScaleFactor: 2, mobile: false });
await send("Page.enable");
await send("Page.navigate", { url: URL });
await sleep(6000); // compile + hydrate + ảnh
const CSS = arg("css", "");
if (CSS) await evalJs(`(() => { const st = document.createElement("style"); st.textContent = ${JSON.stringify(CSS)}; document.head.append(st); })()`);

const CATS = ["devtools.timeline", "disabled-by-default-devtools.timeline", "disabled-by-default-devtools.timeline.frame"].join(",");
async function traced(action) {
  const events = [];
  const onData = (m) => { if (m.method === "Tracing.dataCollected") events.push(...m.params.value); };
  listeners.push(onData);
  let done;
  const complete = new Promise((r) => (done = r));
  const onDone = (m) => { if (m.method === "Tracing.tracingComplete") done(); };
  listeners.push(onDone);
  await send("Tracing.start", { categories: CATS, transferMode: "ReportEvents" });
  await evalJs(`(() => { window.__f = []; const loop = (t) => { window.__f.push(t); if (window.__f.length < 400) requestAnimationFrame(loop); }; requestAnimationFrame(loop); })()`);
  await evalJs(action);
  await sleep(1400);
  const frames = await evalJs(`window.__f`);
  await send("Tracing.end");
  await complete;
  listeners.splice(listeners.indexOf(onData), 1);
  listeners.splice(listeners.indexOf(onDone), 1);
  const sum = (names) => events.filter((e) => names.includes(e.name) && e.ph === "X").reduce((a, e) => a + (e.dur || 0), 0) / 1000;
  const maxOf = (names) => Math.max(0, ...events.filter((e) => names.includes(e.name) && e.ph === "X").map((e) => (e.dur || 0) / 1000));
  const gaps = frames.slice(1).map((t, i) => t - frames[i]).filter((g) => g < 1000);
  gaps.sort((a, b) => a - b);
  const q = (p) => gaps[Math.min(gaps.length - 1, Math.floor(p * gaps.length))] ?? 0;
  return {
    paint: sum(["Paint"]), raster: sum(["RasterTask"]), layout: sum(["Layout"]), layers: sum(["UpdateLayerTree", "UpdateLayer"]),
    commit: sum(["Commit"]), maxTask: maxOf(["RunTask"]), p95: q(0.95), worst: gaps.at(-1) ?? 0, long: gaps.filter((g) => g > 25).length,
  };
}

const OPEN = `document.querySelector('button[aria-label^="Chat,"]').click()`;
const CLOSE = `document.querySelector('[aria-label="Back to start"]').click()`;
const rows = { open: [], close: [] };
for (let r = 0; r < ROUNDS; r++) {
  rows.open.push(await traced(OPEN));
  await sleep(300);
  rows.close.push(await traced(CLOSE));
  await sleep(300);
}
const avg = (arr, k) => arr.reduce((a, x) => a + x[k], 0) / arr.length;
const keys = ["paint", "raster", "layout", "layers", "commit", "maxTask", "p95", "worst", "long"];
console.log(`\n== ${LABEL} (${ROUNDS} vòng, 1440x900 @2x, ms; long = số frame > 25ms) ==`);
console.log(["dir", ...keys].map((k) => k.padStart(8)).join(""));
for (const dir of ["open", "close"]) console.log([dir, ...keys.map((k) => avg(rows[dir], k).toFixed(1))].map((v) => String(v).padStart(8)).join(""));
ws.close();
edge.kill();
process.exit(0);
