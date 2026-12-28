// Presses the whole /shop flow with a real mouse and keyboard. PORT=3017 API=8017 node press.mjs <big shop folder> <folder of expected.py> <screenshot folder> <shops folder on disk>
import { spawn } from "node:child_process";
import { existsSync, mkdirSync, readFileSync, readdirSync, writeFileSync } from "node:fs";
import { closeEdge, newProfile } from "../../web/scripts/edge-profile.mjs";
const [, , BIG, WANT, OUT, DISK] = process.argv, BASE = `http://localhost:${process.env.PORT ?? 3017}`, API = `http://127.0.0.1:${process.env.API ?? 8017}`;
mkdirSync(OUT, { recursive: true });
const want = JSON.parse(readFileSync(`${WANT}/expected.json`, "utf8")), sleep = (t) => new Promise((r) => setTimeout(r, t));
let bad = 0;
const check = (name, ok, extra = "") => { if (!ok) bad++; console.log(ok ? "OK  " : "SAI ", name, extra); };
const P = newProfile();
const edge = spawn("C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe", ["--headless=new", "--remote-debugging-port=0", `--user-data-dir=${P}`, "--no-first-run", "--disable-extensions", "about:blank"]);
let port; for (let i = 0; i < 80 && !port; i++) { try { port = readFileSync(`${P}/DevToolsActivePort`, "utf8").split("\n")[0]; } catch { await sleep(100); } }
const target = await (await fetch(`http://127.0.0.1:${port}/json/new?about:blank`, { method: "PUT" })).json();
const ws = new WebSocket(target.webSocketDebuggerUrl); if (ws.readyState !== 1) await new Promise((r) => ws.addEventListener("open", r));
let n = 0; const wait = new Map(), dialogs = [];
ws.addEventListener("message", (e) => { const m = JSON.parse(e.data);
  if (m.method === "Runtime.exceptionThrown") check("không có exception", false, m.params.exceptionDetails.exception?.description?.slice(0, 300));
  if (m.method === "Page.javascriptDialogOpening") { dialogs.push(m.params.message); void send("Page.handleJavaScriptDialog", { accept: true }); }
  wait.get(m.id)?.(m); });
const send = (method, params = {}) => new Promise((r) => { wait.set(++n, r); ws.send(JSON.stringify({ id: n, method, params })); });
const ev = async (x) => { const r = (await send("Runtime.evaluate", { expression: x, returnByValue: true, awaitPromise: true })).result; if (r?.exceptionDetails) console.log("JS LỖI", x.slice(0, 120), r.exceptionDetails.exception?.description?.slice(0, 200)); return r?.result?.value; };
const snap = async (k) => writeFileSync(`${OUT}/${k}.png`, Buffer.from((await send("Page.captureScreenshot", { captureBeyondViewport: false })).result.data, "base64"));
const done = async () => { await closeEdge(edge, P, () => send("Browser.close")); process.exit(bad ? 1 : 0); };
const until = async (x, ms = 20000) => { const a = Date.now(); while (Date.now() - a < ms) { if (await ev(x)) return true; await sleep(80); } return false; };
const text = () => ev(`document.querySelector("main")?.innerText.replace(/\\s+/g, " ") ?? ""`);
const need = async (x, ms) => { if (await until(x, ms)) return; await snap("HETGIO"); check("hết giờ chờ", false, `${x} | ${(await text()).slice(0, 400)}`); await done(); };
const button = (t) => `[...document.querySelectorAll("main button")].find((b) => b.innerText.trim() === ${JSON.stringify(t)})`;
const spot = async (x) => { await need(`!!${x}`); await ev(`${x}.scrollIntoView({ block: "center" })`); return JSON.parse(await ev(`(() => { const r = ${x}.getBoundingClientRect(); return JSON.stringify({ x: r.x + r.width / 2, y: r.y + r.height / 2 }); })()`)); };
const click = async (x) => { const p = await spot(x); for (const type of ["mouseMoved", "mousePressed", "mouseReleased"]) await send("Input.dispatchMouseEvent", { type, ...p, button: type === "mouseMoved" ? "none" : "left", clickCount: 1 }); };
const drop = async (label, files) => { const p = await spot(`document.querySelector('input[aria-label="${label}"]').parentElement`); for (const type of ["dragEnter", "dragOver", "drop"]) await send("Input.dispatchDragEvent", { type, ...p, data: { items: [], files, dragOperationsMask: 1 } }); };
const key = async (name, code, times = 1) => { for (let i = 0; i < times; i++) for (const type of ["keyDown", "keyUp"]) await send("Input.dispatchKeyEvent", { type, key: name, code: name, windowsVirtualKeyCode: code }); };
const has = async (what, words) => { const all = await text(); check(what, all.includes(words), all.includes(words) ? words : `thiếu "${words}" · ${all.slice(0, 260)}`); };
setTimeout(async () => { check("QUÁ 100s", false); await snap("quagio"); await done(); }, 100000).unref();

await send("Runtime.enable"); await send("Page.enable"); await send("Emulation.setDeviceMetricsOverride", { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });
await send("Page.navigate", { url: `${BASE}/shop` });
await need(`!!${button("Read files")}`, 60000);
check("chưa có file thì nút tắt", await ev(`${button("Read files")}.disabled`)); await snap("1-empty");

// A shop with every column, four ads reports at once
const small = `${WANT}/small`;
await drop("Ads report", want.small.ads.map((name) => `${small}/${name}`)); await drop("Order list", [`${small}/broken.csv`]); await snap("2-filled"); await click(button("Read files"));
for (let i = 0; i < 6; i++) { await need(`!!${button("Choose other files")}`); const options = await ev(`[...document.querySelectorAll("main section button")].map((b) => b.innerText).join("|")`); if (options === "Choose other files") break; await click(button(options.split("|")[0])); await sleep(400); }
await has("file hỏng: nói đọc không được cột nào", "Không đọc được ngày"); await snap("3-broken"); await click(button("Choose other files"));
await drop("Ads report", want.small.ads.map((name) => `${small}/${name}`)); await drop("Order list", [`${small}/orders.csv`]); await click(button("Read files"));
for (let i = 0; i < 6 && !(await until(`!!document.querySelector("article")`, 1500)); i++) { if (await ev(`!!${button("Choose other files")}`)) await click(`document.querySelector("main section button")`); }
await need(`!!document.querySelector("article")`);
await ev(`document.querySelector("select").focus()`); for (let i = 0; i < 6 && (await ev(`document.querySelector("select").value`)) !== "10/2026"; i++) await key("ArrowUp", 38);
const seen = await ev(`[...document.querySelectorAll("article [data-state]")].map((r) => r.innerText.replace(/\\s+/g, " ")).join("\\n")`);
for (const [cid, roas] of Object.entries(want.small.roas)) check(`đủ cột, ROAS thật ${want.small.names[cid]}`, seen.split("\n").some((line) => line.startsWith(want.small.names[cid]) && line.includes(roas)), roas);
await snap("4-small");

// The big shop replaces it
await click(button("Replace files")); await drop("Ads report", [`${BIG}/bao_cao_ads.csv`]); await drop("Order list", [`${BIG}/don_hang_seller_center.csv`]);
let slowest = 0, asking = true; const beat = (async () => { while (asking) { const a = performance.now(); await fetch(`${API}/health`); slowest = Math.max(slowest, performance.now() - a); await sleep(50); } })();
const began = Date.now(); await click(button("Read files")); await need(`document.querySelector("h1")?.innerText.includes("giờ quốc tế")`, 40000); const first = Date.now() - began;
await snap("5-question"); await click(button("Giờ quốc tế (UTC)")); await need(`document.querySelector("h1")?.innerText.includes("của kênh nào")`, 40000);
await click(button("Shopee")); await need(`!!document.querySelector("article")`, 60000); const whole = Date.now() - began; asking = false; await beat;
check("2 file 40 MB → trang", whole <= 20000, `${(whole / 1000).toFixed(1)}s, câu hỏi đầu sau ${(first / 1000).toFixed(1)}s`); check("/health chậm nhất lúc đang đọc", slowest <= 1000, `${slowest.toFixed(0)} ms`);
const same = async (at, what) => { const w = want[at], all = await text(); check(`${what}: mất ít nhất`, all.includes(`ít nhất ${w.least}`) && all.includes(`mất ở ${w.losing} chiến dịch`), `${w.least}, ${w.losing} chiến dịch`); check(`${what}: đã chi`, all.includes(`${w.spend} đã chi`), w.spend);
  const top = (await ev(`document.querySelector("article [data-state]").innerText.replace(/\\s+/g, " ")`)); check(`${what}: dòng đầu`, top.startsWith(w.worst) && top.includes(w.worst_least), `${w.worst} ${w.worst_least}`); };
check("mở đúng tháng đủ ngày mới nhất", (await ev(`document.querySelector("select").value`)) === "10/2026"); await same("10/2026|30", "tháng 10, lãi 30"); await snap("6-big");
await ev(`document.querySelector("select").focus()`); await key("ArrowUp", 38); await same("09/2026|30", "tháng 9, lãi 30");
await ev(`document.querySelector("input[type=range]").focus()`); await key("ArrowRight", 39, 20); await same("09/2026|50", "tháng 9, lãi 50"); await has("nói ngày trống", "20/09"); await snap("7-sept-50");
await click(`document.querySelector("article details summary")`); await ev(`window.scrollTo(0, 500)`); await sleep(200); await snap("8-rest");
await send("Page.reload"); await need(`!!document.querySelector("article")`, 30000); check("tải lại trang vẫn còn", (await text()).includes(want["10/2026|30"].least));
await send("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 2, mobile: true }); await sleep(300); check("điện thoại không tràn ngang", await ev(`document.documentElement.scrollWidth <= innerWidth`)); await snap("9-phone");
await send("Emulation.setDeviceMetricsOverride", { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });
check("trên đĩa có đúng 1 shop", readdirSync(DISK).length === 1);
const PRIVATE = /Khách Test|0900\d{6}|Đường Mẫu|Phường Thử|tắt toàn bộ/, kept = readdirSync(DISK, { recursive: true, withFileTypes: true }).filter((f) => f.isFile()).map((f) => readFileSync(`${f.parentPath}/${f.name}`, "utf8"));
check("mẫu tìm có trong file gốc", PRIVATE.test(readFileSync(`${BIG}/don_hang_seller_center.csv`, "utf8"))); check("không có thông tin khách trên đĩa", kept.length >= 3 && !kept.some((body) => PRIVATE.test(body)), `${kept.length} file`);
 await click(button("Delete data")); await need(`!!${button("Read files")}`);
check("có hỏi lại trước khi xoá", dialogs.length === 1, dialogs[0]); check("xoá là hết file trên đĩa", !existsSync(DISK) || readdirSync(DISK).length === 0);
await done();
