// Chụp t9 (/manager → History → 1 ticket Ready): mặt card + Overview mở, cho nhiều loại báo cáo CÙNG LÚC (~12s).
// 1 Edge headless (CDP), mỗi loại 1 browser context nên localStorage của mock tách riêng. In ra nhãn nào bị cắt "…".
// Cần `npm run dev` đang chạy (mock). Usage: node scripts/shot-t9.mjs <thư mục ảnh> [tiền tố] [rộng] [cao]
import { spawn } from "node:child_process";
import { mkdirSync, mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
const OUT = process.argv[2];
if (!OUT) { console.error("Thiếu thư mục ảnh: node scripts/shot-t9.mjs <thư mục ảnh> [tiền tố] [rộng] [cao]"); process.exit(1); }
const NAME = process.argv[3] ?? "t9";
const W = +(process.argv[4] ?? 1440), H = +(process.argv[5] ?? 900);
mkdirSync(OUT, { recursive: true });
const PORT = 9333 + Math.floor(Math.random() * 500);
const JOBS = [
  { key: "uc03", ask: null, id: "seed-0001" },
  { key: "uc03dark", ask: null, id: "seed-0001", invert: true },
  { key: "compare", ask: null, id: "seed-0005" },
  { key: "uc03low", ask: null, id: "seed-0001", h: 740 },
  { key: "rank", ask: "Xếp hạng top 3 campaign theo Reconciled ROAS tháng 10" },
  { key: "trend", ask: "Xu hướng chi phí quảng cáo 3 tháng gần nhất" },
  { key: "query", ask: "Tổng chi phí quảng cáo tháng 10/2026" },
];
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const edge = spawn("C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe", ["--headless=new", `--remote-debugging-port=${PORT}`,
  `--user-data-dir=${mkdtempSync(join(tmpdir(), "edge-"))}`, "--no-first-run", "--disable-extensions", "about:blank"]);
let info;
for (let i = 0; i < 50 && !info; i++) { try { info = await (await fetch(`http://127.0.0.1:${PORT}/json/version`)).json(); } catch {} if (!info) await sleep(150); }
const ws = new WebSocket(info.webSocketDebuggerUrl);
if (ws.readyState !== 1) await new Promise((r) => ws.addEventListener("open", r));
let n = 0; const pending = new Map(); const logs = [];
ws.addEventListener("message", (e) => { const m = JSON.parse(e.data);
  if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id); }
  else if (m.method === "Runtime.exceptionThrown") logs.push("EXC " + m.params.exceptionDetails.exception?.description);
  else if (m.method === "Runtime.consoleAPICalled" && m.params.type === "error") logs.push("ERR " + m.params.args.map((a) => a.value ?? a.description).join(" ").slice(0, 300)); });
const call = (method, params = {}, sessionId) => new Promise((r) => { const i = ++n; pending.set(i, r); ws.send(JSON.stringify({ id: i, method, params, sessionId })); });

async function job(j) {
  const { result: { browserContextId } } = await call("Target.createBrowserContext");
  const { result: { targetId } } = await call("Target.createTarget", { url: "about:blank", browserContextId, width: W, height: H });
  const { result: { sessionId } } = await call("Target.attachToTarget", { targetId, flatten: true });
  const send = (m, p) => call(m, p, sessionId);
  const ev = async (x) => (await send("Runtime.evaluate", { expression: x, awaitPromise: true, returnByValue: true })).result?.result?.value;
  const until = async (x, ms = 8000) => { const t = Date.now(); while (Date.now() - t < ms) { if (await ev(x)) return true; await sleep(120); } throw new Error(`hết giờ chờ ${x.slice(0, 90)}`); };
  const shot = async (k) => writeFileSync(join(OUT, `${NAME}-${j.key}-${k}.png`), Buffer.from((await send("Page.captureScreenshot", { format: "png" })).result.data, "base64"));
  await send("Emulation.setDeviceMetricsOverride", { width: W, height: j.h ?? H, deviceScaleFactor: 1, mobile: false });
  await send("Runtime.enable"); await send("Page.enable");
  const load = async () => { await send("Page.navigate", { url: "http://localhost:3000/manager" }); await until(`!!document.querySelector('button[aria-label^="Chat,"]')`); await sleep(700); };
  const toHistory = async () => {
    await until(`(() => { const m = document.querySelector('main'); if (m?.dataset.open === "true") return true; document.querySelector('button[aria-label^="Chat,"]')?.click(); return false; })()`); await sleep(900); // bấm lại tới khi React đã hydrate
    await ev(`document.querySelector('button[aria-label="History"]').click()`);
    await until(`!!window.__mqMock && document.querySelectorAll('li[data-status]').length > 0`); // mock chỉ nạp khi gọi API lần đầu
  };
  await load(); await toHistory();
  let id = j.id;
  if (j.ask) id = await ev(`(() => { const u = { id: "mgr_01", role: "manager", label: "", domains: [] }; const v = window.__mqMock.createTicket(u, { question: ${JSON.stringify(j.ask)} }); return v.ticket.ticket_id; })()`);
  const st = await ev(`window.__mqMock.devPublish(${JSON.stringify(id)})`);
  if (j.invert) await ev(`localStorage.setItem("mq.manager.inverted","1")`);
  await load();
  await toHistory();
  await until(`document.querySelectorAll('[data-status="published"] [role=button]').length > 0`);
  await sleep(1300);
  const q = await ev(`window.__mqMock ? JSON.parse(localStorage.getItem("meshquery_mock_store_v1")).tickets.find((t) => t.ticket.ticket_id === ${JSON.stringify(id)})?.ticket.question : null`);
  await ev(`[...document.querySelectorAll('[data-status="published"] [role=button]')].find((e) => e.textContent.includes(${JSON.stringify(q ?? "")}))?.click()`);
  await until(`!!document.querySelector('[aria-label="Open overview"]')`);
  await sleep(1500);
  await shot("face");
  const cut = await ev(`[...document.querySelectorAll('[aria-label="Open overview"] span')].filter((e) => e.children.length === 0 && e.scrollWidth > e.clientWidth + 1).map((e) => e.textContent + " " + e.scrollWidth + ">" + e.clientWidth)`);
  await ev(`document.querySelector('[aria-label="Open overview"]').click()`);
  await until(`!!document.querySelector('[role=dialog][data-phase="open"]')`);
  await sleep(600);
  await shot("open");
  const fit = await ev(`(() => { const b = document.querySelector('[role=dialog]').children[1]; return b.scrollHeight + "/" + b.clientHeight; })()`);
  console.log(`${j.key}: ${st} · nhãn bị cắt: ${JSON.stringify(cut)} · nội dung/khung: ${fit}`);
}
const t0 = Date.now();
await Promise.all(JOBS.map((j) => job(j).catch((e) => logs.push(`${j.key}: ${e.message}`))));
console.log(logs.join("\n") || "no errors", `· ${((Date.now() - t0) / 1000).toFixed(1)}s`);
ws.close(); edge.kill(); process.exit(0);
