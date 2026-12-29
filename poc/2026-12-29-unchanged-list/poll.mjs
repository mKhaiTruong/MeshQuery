// One tab left alone: what each poll of the ticket list costs it. One JSON line per CPU speed.
// Usage: PORT=3018 POLL=1000 node poll.mjs <ana_all|mgr_01> <polls> <slow,slow>        (run.py calls it)
import { spawn } from "node:child_process";
import { readFileSync, writeFileSync } from "node:fs";
import { closeEdge, newProfile } from "../../web/scripts/edge-profile.mjs";

const [who, polls, slows] = [process.argv[2], Number(process.argv[3]), process.argv[4].split(",").map(Number)];
const BASE = `http://localhost:${process.env.PORT}`, POLL = Number(process.env.POLL);
const sleep = (t) => new Promise((r) => setTimeout(r, t));
const login = await (await fetch(`${BASE}/api/v1/auth/login`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ username: who, password: "demo123" }) })).json();
const profile = newProfile();
const edge = spawn("C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe", ["--headless=new", "--remote-debugging-port=0", `--user-data-dir=${profile}`, "--no-first-run", "--disable-extensions", "about:blank"]);
let port;
for (let i = 0; i < 100 && !port; i++) try { port = readFileSync(`${profile}/DevToolsActivePort`, "utf8").split("\n")[0]; } catch { await sleep(100); }
const target = await (await fetch(`http://127.0.0.1:${port}/json/new?about:blank`, { method: "PUT" })).json();
const ws = new WebSocket(target.webSocketDebuggerUrl);
await new Promise((r) => ws.addEventListener("open", r));
let n = 0, lists = [];
const wait = new Map(), asked = new Map();
ws.addEventListener("message", (e) => {
  const m = JSON.parse(e.data), p = m.params;
  if (m.method === "Network.responseReceived" && /\/api\/v1\/tickets$/.test(p.response.url)) asked.set(p.requestId, p.response.status);
  if (m.method === "Network.loadingFinished" && asked.has(p.requestId)) lists.push({ status: asked.get(p.requestId), kb: p.encodedDataLength / 1024 });
  wait.get(m.id)?.(m.result);
});
const send = (method, params = {}) => new Promise((r) => (wait.set(++n, r), ws.send(JSON.stringify({ id: n, method, params }))));
const ev = async (expression) => (await send("Runtime.evaluate", { expression, returnByValue: true, awaitPromise: true })).result?.value;
const until = async (x) => { for (let i = 0; i < 300; i++) { if (await ev(x)) return; await sleep(100); } console.error("never:", x, await ev("location.href + ' ' + document.body.innerText.slice(0, 300)")); await stop(1); };
const stop = async (code) => { await closeEdge(edge, profile, () => send("Browser.close")); process.exit(code); };
const busy = async () => Object.fromEntries((await send("Performance.getMetrics")).metrics.map((m) => [m.name, m.value]));

await send("Page.enable"); await send("Network.enable"); await send("Performance.enable");
await send("Emulation.setDeviceMetricsOverride", { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });
await send("Page.addScriptToEvaluateOnNewDocument", { source: `sessionStorage.setItem("mq_token", ${JSON.stringify(login.access_token)}); sessionStorage.setItem("demo_user", ${JSON.stringify(who)});
  window.long = []; new PerformanceObserver((l) => l.getEntries().forEach((e) => window.long.push(e.duration))).observe({ type: "longtask", buffered: true });` });
await send("Page.navigate", { url: `${BASE}/${who === "mgr_01" ? "manager" : "analyst"}` });
if (who === "mgr_01") {
  await until(`!!document.querySelector('button[aria-label^="Chat,"]')`);
  await sleep(800);
  await ev(`document.querySelector('button[aria-label^="Chat,"]').click()`);
  await sleep(1500);
  await ev(`document.querySelector('button[aria-label="History"]').click()`);
  await until(`document.querySelectorAll('[class*=panels_item__]').length > 0`);
} else {
  await until(`!!document.querySelector('button[aria-label^="Done"]')`);
  await until(`!document.querySelector('button[aria-label="Done · 0"]')`);
  await ev(`document.querySelector('button[aria-label^="Done"]').click()`);
  await until(`document.querySelectorAll('[class*=desk_peg__]').length > 0`);
}
await sleep(2000);
if (process.env.SHOT) writeFileSync(process.env.SHOT, Buffer.from((await send("Page.captureScreenshot")).data, "base64"));
for (const slow of slows) {
  await send("Emulation.setCPUThrottlingRate", { rate: slow });
  await sleep(1000);
  await ev("window.long.length = 0");
  lists = [];
  const a = await busy();
  await sleep(polls * POLL);
  const b = await busy(), long = await ev("window.long"), each = (x) => Math.round((x / lists.length) * 10) / 10;
  console.log(JSON.stringify({
    slow, polls: lists.length, statuses: [...new Set(lists.map((l) => l.status))].join(","), kb_per_poll: each(lists.reduce((s, l) => s + l.kb, 0)),
    busy_ms_per_poll: each((b.TaskDuration - a.TaskDuration) * 1000), script_ms_per_poll: each((b.ScriptDuration - a.ScriptDuration) * 1000),
    longest_ms: Math.round(Math.max(0, ...long)), long_tasks: long.length, heap_mb: Math.round(b.JSHeapUsedSize / 1e6),
  }));
}
await stop(0);
