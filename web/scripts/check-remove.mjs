// Kiểm xoá ticket ở History bằng CHUỘT THẬT (CDP), không phải element.click(): click bằng code vẫn chạy khi nút bị lớp khác
// che, nên từng để lọt lỗi "bấm nút xoá không ăn" (2026-12-23). Cần `npm run dev` (mock). Sai → exit 1.
// Usage: node scripts/check-remove.mjs [dark]
import { spawn } from "node:child_process";
import { closeEdge, newProfile } from "./edge-profile.mjs";
const dark = process.argv[2] === "dark";
let bad = 0;
const check = (name, ok, extra = "") => { if (!ok) bad++; console.log(ok ? "OK  " : "SAI ", name, extra); };
const P = newProfile(), PORT = (dark ? 9700 : 9750) + Math.floor(Math.random() * 45), sleep = (t) => new Promise((r) => setTimeout(r, t));
const edge = spawn("C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe", ["--headless=new", `--remote-debugging-port=${PORT}`, `--user-data-dir=${P}`, "--no-first-run", "--disable-extensions", "about:blank"]);
let t; for (let i = 0; i < 50 && !t; i++) { try { t = (await (await fetch(`http://127.0.0.1:${PORT}/json`)).json()).find((x) => x.type === "page"); } catch {} await sleep(150); }
const ws = new WebSocket(t.webSocketDebuggerUrl); if (ws.readyState !== 1) await new Promise((r) => ws.addEventListener("open", r));
let n = 0; const wait = new Map(); ws.addEventListener("message", (e) => { const m = JSON.parse(e.data); if (m.method === "Runtime.exceptionThrown") check("không có exception", false, m.params.exceptionDetails.exception?.description); if (m.method === "Runtime.consoleAPICalled" && m.params.type === "error") console.log("ERR", m.params.args.map((a) => a.value ?? a.description).join(" ").slice(0, 300)); wait.get(m.id)?.(m); });
const send = (method, params = {}) => new Promise((r) => { wait.set(++n, r); ws.send(JSON.stringify({ id: n, method, params })); });
const ev = async (x) => (await send("Runtime.evaluate", { expression: x, returnByValue: true })).result.result?.value;
const until = async (x) => { for (let i = 0; i < 80; i++) { if (await ev(x)) return; await sleep(120); } throw new Error("hết giờ " + x); };
await send("Runtime.enable"); await send("Page.enable"); await send("Emulation.setDeviceMetricsOverride", { width: 1440, height: 1000, deviceScaleFactor: 1, mobile: false });
await send("Page.navigate", { url: "http://localhost:3000/manager" }); await until(`!!document.querySelector('button[aria-label^="Chat,"]')`);
if (dark) { await ev(`localStorage.setItem("mq.manager.inverted","1")`); await send("Page.reload"); await sleep(500); await until(`!!document.querySelector('button[aria-label^="Chat,"]')`); }
await until(`(() => { const m = document.querySelector('main'); if (m?.dataset.open === "true") return true; document.querySelector('button[aria-label^="Chat,"]')?.click(); return false; })()`);
await sleep(1000); await ev(`document.querySelector('button[aria-label="History"]').click()`); await until(`document.querySelectorAll('li[data-status]').length > 5`); await sleep(2500);
const pos = async (x) => JSON.parse(await ev(`(() => { const b = ${x}; b.scrollIntoView({ block: "center" }); const r = b.getBoundingClientRect(), X = r.x + r.width / 2, Y = r.y + r.height / 2, h = document.elementFromPoint(X, Y); return JSON.stringify({ x: X, y: Y, trúng: h === b || b.contains(h), đè: h?.className }); })()`));
const mouse = async (x) => { const p = await pos(x); await send("Input.dispatchMouseEvent", { type: "mouseMoved", x: p.x, y: p.y }); for (const type of ["mousePressed", "mouseReleased"]) await send("Input.dispatchMouseEvent", { type, x: p.x, y: p.y, button: "left", clickCount: 1 }); return p; };
const row = (st) => `document.querySelector('li[data-status=${st}][data-gone=false]')`;
const count = () => ev(`document.querySelectorAll('li[data-gone=false]').length`);
const armed = (st) => ev(`${row(st)}?.querySelector('[data-armed]').dataset.armed`);
const slash = (st) => `${row(st)}.querySelector('button')`;

// Bấm vào dòng vẫn mở được (nút xoá không được chiếm chỗ của ticket).
// Mọi trạng thái đều hạ màn sang trang ticket, rồi "← History" quay về.
for (const st of ["failed", "awaiting_plan_approval", "published"]) {
  const q = await ev(`${row(st)}.querySelector('p').textContent`);
  await mouse(`${row(st)}.querySelector('p')`); await sleep(2200);
  check(`bấm dòng ${st} → mở trang ticket`, (await ev(`document.querySelector('h2[class*=focusTitle]')?.textContent`)) === q);
  await mouse(`[...document.querySelectorAll('button')].find((b) => /panels_back/.test(b.className))`); await sleep(2200);
}

// Xoá nhanh ("\" 2 lần) rồi restore.
const n0 = await count();
await mouse(slash("awaiting_plan_approval")); await sleep(250); await mouse(slash("awaiting_plan_approval")); await sleep(1200);
check("bấm \\ 2 lần → dòng biến mất", (await count()) === n0 - 1);
const undo = await mouse(`[...document.querySelectorAll('button')].find((b) => /undoBtn/.test(b.className))`); await sleep(900);
check("bấm restore? → dòng quay lại", undo["trúng"] && (await count()) === n0, undo["trúng"] ? "" : `bị che bởi ${undo["đè"]}`);

// Bấm đúp TẠI CHỖ: "\" trượt đi, "remove?" mọc lên dưới con trỏ → vẫn phải khôi phục được.
{
  const p = await mouse(slash("published")); await sleep(450);
  for (const type of ["mousePressed", "mouseReleased"]) await send("Input.dispatchMouseEvent", { type, x: p.x, y: p.y, button: "left", clickCount: 1 });
  await sleep(700);
  const gone = await count();
  await mouse(`[...document.querySelectorAll('button')].find((b) => /undoBtn/.test(b.className))`); await sleep(900);
  check("bấm đúp tại chỗ → xoá, restore? lấy lại được", gone === n0 - 1 && (await count()) === n0);
}

// Xoá thường ("\" → "remove?") trên từng loại ticket.
for (const st of ["needs_clarification", "awaiting_plan_approval", "failed", "published"]) {
  const late = st === "published"; // quá 2 giây = xoá luôn, không còn "restore?"
  if (late) await sleep(5000); // "restore?" của dòng xoá trước tắt hẳn
  const n = await count(), a = await mouse(slash(st)); await sleep(600);
  check(`${st}: bấm \\ → hiện remove?`, a["trúng"] && (await armed(st)) === "true", a["trúng"] ? "" : `bị che bởi ${a["đè"]}`);
  if (!a["trúng"]) continue;
  const side = JSON.parse(await ev(`(() => { const [s, c] = [...${row(st)}.querySelectorAll('button')].map((b) => b.getBoundingClientRect()), d = ${row(st)}.querySelector('[class*=dongson]')?.getBoundingClientRect(); return JSON.stringify([d?.right ?? 0, s.left, s.right, c.left]); })()`));
  check(`${st}: thứ tự trống · \\ · remove? không đè nhau`, side[0] <= side[1] && side[2] <= side[3], side.map(Math.round).join(" "));
  if (late) await sleep(1800);
  const b = await mouse(`${row(st)}.querySelectorAll('button')[1]`); await sleep(900);
  const undoable = await ev(`document.querySelector('[class*=undo][data-show]').dataset.show === "true"`);
  check(`${st}: bấm remove? → mất dòng, ${late ? "không còn" : "có"} restore?`, b["trúng"] && (await count()) === n - 1 && undoable === !late);
}
await closeEdge(edge, P, () => send("Browser.close"));
process.exit(bad ? 1 : 0);
