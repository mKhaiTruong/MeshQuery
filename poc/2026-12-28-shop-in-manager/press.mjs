// One door (/manager): shop_01 brings two files, asks, the Analyst approves, the shop's own numbers come back; mgr_01 sees nothing new. Real mouse, $0.
// App: python poc/2026-12-28-shop-page/open_app.py --ai fake     Usage: node press.mjs <folder of chat_files.py> <big shop folder> <screenshots> <shops folder on disk>   (~70 s)
import { spawn } from "node:child_process";
import { createHash } from "node:crypto";
import { existsSync, mkdirSync, readFileSync, readdirSync, writeFileSync } from "node:fs";
import { closeEdge, newProfile } from "../../web/scripts/edge-profile.mjs";
const [, , CHAT, BIG, OUT, DISK] = process.argv, BASE = `http://localhost:${process.env.PORT ?? 3017}`;
mkdirSync(OUT, { recursive: true });
const want = JSON.parse(readFileSync(`${CHAT}/expected.json`, "utf8"))["10/2026"], sleep = (t) => new Promise((r) => setTimeout(r, t));
const T0 = Date.now(), sec = (t = T0) => ((Date.now() - t) / 1000).toFixed(1) + "s";
let bad = 0;
const check = (name, ok, extra = "") => { if (!ok) bad++; console.log(ok ? "OK  " : "SAI ", name, extra); };
const P = newProfile();
const edge = spawn("C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe", ["--headless=new", "--remote-debugging-port=0", `--user-data-dir=${P}`, "--no-first-run", "--disable-extensions", "about:blank"]);
let port; for (let i = 0; i < 80 && !port; i++) { try { port = readFileSync(`${P}/DevToolsActivePort`, "utf8").split("\n")[0]; } catch { await sleep(100); } }
const api = async (who, path, init = {}) => { const t = (await (await fetch(`${BASE}/api/v1/auth/login`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ username: who, password: "demo123" }) })).json()).access_token; return fetch(BASE + "/api/v1" + path, { ...init, headers: { authorization: `Bearer ${t}` } }); };
const clean = async () => { await api("shop_01", "/shop", { method: "DELETE" }); for (const v of await (await api("mgr_01", "/tickets")).json()) await api("mgr_01", "/tickets/" + v.ticket.ticket_id, { method: "DELETE" }); }; // this app is only used by this script
const done = async () => { await clean(); await closeEdge(edge, P, () => tabs[0]?.send("Browser.close")); process.exit(bad ? 1 : 0); };
setTimeout(async () => { check("QUÁ 110s", false); for (const t of tabs) await t.snap("quagio"); await done(); }, 110000).unref();
const tabs = [];

async function tab(name) {
  const t = await (await fetch(`http://127.0.0.1:${port}/json/new?about:blank`, { method: "PUT" })).json();
  const ws = new WebSocket(t.webSocketDebuggerUrl); if (ws.readyState !== 1) await new Promise((r) => ws.addEventListener("open", r));
  let n = 0; const wait = new Map(), calls = [];
  ws.addEventListener("message", (e) => { const m = JSON.parse(e.data);
    if (m.method === "Page.javascriptDialogOpening") { dialogs.push(m.params.message); void send("Page.handleJavaScriptDialog", { accept: true }); }
    if (m.method === "Runtime.exceptionThrown") check(`${name}: không có exception`, false, m.params.exceptionDetails.exception?.description?.slice(0, 300));
    if (m.method === "Network.responseReceived" && m.params.response.url.includes("/api/v1/")) calls.push(m.params.response.status);
    wait.get(m.id)?.(m); });
  const send = (method, params = {}) => new Promise((r) => { wait.set(++n, r); ws.send(JSON.stringify({ id: n, method, params })); });
  const ev = async (x) => { const r = (await send("Runtime.evaluate", { expression: x, returnByValue: true, awaitPromise: true })).result; if (r?.exceptionDetails) console.log("JS LỖI", name, x.slice(0, 120), r.exceptionDetails.exception?.description?.slice(0, 200)); return r?.result?.value; };
  const snap = async (k) => writeFileSync(`${OUT}/${name}-${k}.png`, Buffer.from((await send("Page.captureScreenshot")).result.data, "base64"));
  const has = (s) => ev(`document.body.innerText.includes(${JSON.stringify(s)})`);
  const until = async (x, ms = 15000) => { const a = Date.now(); while (Date.now() - a < ms) { if (await ev(x)) return true; await sleep(80); } return false; };
  const need = async (x, ms) => { if (await until(x, ms)) return; await snap("HETGIO"); check(`${name}: hết giờ chờ`, false, `${x} | ${await ev("location.pathname + ' ' + document.body.innerText.replace(/\\s+/g, ' ').slice(0, 300)")}`); await done(); };
  const press = (type, p) => send("Input.dispatchMouseEvent", { type, x: p.x, y: p.y, button: "left", clickCount: 1, buttons: type === "mousePressed" ? 1 : 0 });
  const click = async (x) => { await need(`!!${x}`); let p; for (let i = 0; i < 40; i++) { p = JSON.parse(await ev(`(() => { const b = ${x}; if (!b) return '{}'; const r = b.getBoundingClientRect(), X = r.x + r.width / 2, Y = Math.max(r.y, 0) + (Math.min(r.bottom, innerHeight) - Math.max(r.y, 0)) / 2, h = document.elementFromPoint(X, Y); return JSON.stringify({ x: X, y: Y, hit: !b.disabled && (h === b || b.contains(h)), over: b.disabled ? 'nút đang tắt' : h?.className }); })()`)); if (p.hit) break; await sleep(80); }
    if (!p.hit) check(`${name}: bấm trúng ${x.slice(-70)}`, false, String(p.over)); await send("Input.dispatchMouseEvent", { type: "mouseMoved", x: p.x, y: p.y }); await press("mousePressed", p); await press("mouseReleased", p); };
  const type = (text) => send("Input.insertText", { text });
  await send("Runtime.enable"); await send("Page.enable"); await send("Page.addScriptToEvaluateOnNewDocument", { source: `const f = window.fetch; window.fetch = async (...a) => { const r = await f(...a); if ((a[1]?.method ?? a[0]?.method) === "POST" && /\\/api\\/v1\\/tickets$/.test(String(a[0]?.url ?? a[0]))) r.clone().json().then((v) => sessionStorage.setItem("made", (sessionStorage.getItem("made") ?? "") + " " + v.ticket.ticket_id)).catch(() => {}); return r; };` }); await send("Network.enable"); await send("Emulation.setDeviceMetricsOverride", { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });
  const self = { name, send, ev, snap, has, until, need, click, type, calls, path: () => ev("location.pathname"), front: () => send("Page.bringToFront"), go: (p) => send("Page.navigate", { url: BASE + p }) };
  tabs.push(self); return self;
}

const dialogs = [];
const btn = (t) => `[...document.querySelectorAll('main button, main a')].find((b) => (b.getAttribute("aria-label") ?? b.innerText).trim().startsWith(${JSON.stringify(t)}))`;
const hang = (q) => `[...document.querySelectorAll('[class*=desk_peg__]:not([data-picked]) [class*=desk_hang__]')].find((b) => b.innerText.includes(${JSON.stringify(q)}))`;
const arrives = async (q, what) => { await A.front(); const a = Date.now(), ok = await A.until(`!!${hang(q)}`, 25000); check(what, ok, ok ? `sau ${sec(a)}` : (await A.ev("document.body.innerText.replace(/\\s+/g,' ').slice(0,200)"))); if (!ok) await done(); };
const okAll = async () => { const m = await A.ev(`document.querySelectorAll('[class*=cards_slots__] [class*=cards_judge__]').length`); for (let i = 0; i < m; i++) await A.click(`document.querySelectorAll('[class*=cards_slots__] [class*=cards_judge__] button:first-child')[${i}]`); await sleep(450); };
const flat = (x) => (x ?? "").replace(/\s+/g, " ");
const turn = (i) => `[...document.querySelectorAll('[class*=orbit_turn__]')].at(${i})`;
const says = (i) => `(${turn(i)}?.querySelector('[class*=orbit_morphIn__]')?.innerText ?? "")`;
const openChat = async (T) => { await T.need(`!!document.querySelector('button[aria-label^="Chat,"]')`, 60000);
  await T.need(`(() => { if (document.querySelector('main')?.dataset.open === "true") return true; document.querySelector('button[aria-label^="Chat,"]')?.click(); return false; })()`); await sleep(1100); };
const nav = (T) => T.ev(`[...document.querySelectorAll('nav[aria-label=Sections] button')].map((b) => b.textContent.trim()).join(" ")`);
const section = (t) => `[...document.querySelectorAll('nav[aria-label=Sections] button')].find((b) => b.textContent.trim() === ${JSON.stringify(t)})`;
const inShop = (t) => `[...document.querySelectorAll('[data-shop] button')].find((b) => b.innerText.trim() === ${JSON.stringify(t)})`;
const drop = async (label, files) => { const p = JSON.parse(await S.ev(`(() => { const r = document.querySelector('[data-shop] input[aria-label="${label}"]').parentElement.getBoundingClientRect(); return JSON.stringify({ x: r.x + r.width / 2, y: r.y + r.height / 2 }); })()`)); for (const type of ["dragEnter", "dragOver", "drop"]) await S.send("Input.dispatchDragEvent", { type, ...p, data: { items: [], files, dragOperationsMask: 1 } }); };
const ask = async (T, q) => { await T.front(); const before = await T.ev(`document.querySelectorAll('[class*=orbit_turn__]').length`); await T.ev(`document.querySelector('textarea[aria-label=Question]').focus()`); await T.type(q); await T.click(`document.querySelector('button[aria-label=Send]')`); await T.need(`document.querySelectorAll('[class*=orbit_turn__]').length > ${before}`); };
const hears = async (T, words, what) => { const ok = await T.until(`${says(-1)}.replace(/\\s+/g, " ").includes(${JSON.stringify(words)})`, 25000); check(what, ok, flat(await T.ev(says(-1))).slice(0, 260)); return ok; };
const report = async (T) => { await T.front(); await T.until(`!!${says(-1)} && !/Gate [12]/.test(${says(-1)})`, 15000); await sleep(700); return flat(await T.ev(says(-1))); };
const approve = async (q, gate = 1) => { await A.front(); await A.click(`[...document.querySelectorAll('button')].find((b) => (b.getAttribute('aria-label') ?? b.textContent).trim().match(/^(G${gate}|Gate ${gate})/))`); await arrives(q, `Analyst thấy câu ở Gate ${gate}`);
  await A.click(hang(q)); await A.need(`document.querySelector('[class*=cards_ticketFace__]')?.innerText.includes(${JSON.stringify(q)})`); await sleep(1500);
  if (gate === 1) { await okAll(); await A.click(btn("Approve & run")); } await A.need(`!!${btn("Send to the Manager")}`, 25000); await sleep(900); const desk = flat(await A.ev(`document.querySelector('main').innerText`)); await A.snap(`desk-${++desks}`); await A.click(btn("Send to the Manager")); await A.need(`document.body.innerText.includes("Sent to the Manager by")`); return desk; };
let desks = 0;
const million = (n) => `${n.toLocaleString("de-DE")} VND`, SPEND = "chi phí quảng cáo tháng 10/2026", ROAS = "roas đối soát tháng 10/2026", SOLD = "doanh thu đối soát tháng 10/2026";
const settle = async () => { for (let i = 0; i < 6; i++) { await S.need(`!!document.querySelector("article") || !!${inShop("Choose other files")}`, 60000); if (await S.ev(`!!document.querySelector("article")`)) return; const q = await S.ev(`document.querySelector("[data-shop] h1").innerText`); console.log("     hỏi:", q); const pick = ["Giờ quốc tế (UTC)", "Shopee"].find((t) => q.includes(t === "Shopee" ? "của kênh nào" : "giờ quốc tế")); await S.click(pick ? inShop(pick) : `document.querySelector("[data-shop] button")`); await sleep(300); } };

await clean();
const S = await tab("shop"), A = await tab("analyst"), C = await tab("company");
await A.front(); await A.go("/analyst"); await A.need(`!!document.querySelector('[class*=desk_rail__]')`, 40000);
await S.front(); await S.go("/manager?as=shop_01"); await openChat(S);
console.log("── 1. chưa có data → chỗ thả file nằm ngay chỗ của chat");
await S.need(`!!${inShop("Read files")}`); check("không có ô hỏi, không có mục Shop", !(await S.ev(`!!document.querySelector('textarea[aria-label=Question]')`)) && !(await nav(S)).includes("Shop"), await nav(S)); await S.snap("1-empty");
await drop("Ads report", [`${CHAT}/ads.csv`]); await drop("Order list", [`${CHAT}/orders.csv`]); await S.snap("2-filled"); await S.click(inShop("Read files")); await settle();
await sleep(1200); check("đọc xong có thêm mục Shop", (await nav(S)) === "Chat History Shop", await nav(S)); await S.snap("3-shop");
const rows = flat(await S.ev(`document.querySelector("article").innerText`)); for (const [name, roas] of Object.entries(want.roas)) check(`trang Shop: ROAS thật ${name}`, rows.includes(name) && rows.includes(roas.replace(".", ",")), roas);
console.log("── 2. hỏi thẳng như Manager thường, trên data của shop");
await S.click(section("Chat")); await S.need(`!!document.querySelector('textarea[aria-label=Question]')`); await sleep(1200); await S.snap("4-chat");
await ask(S, SPEND); await hears(S, "Gate 1", "câu đã tới Analyst"); await approve(SPEND); let said = await report(S); check("chi phí = tính từ CSV, không phải 1 tỉ của công ty", said.includes(million(want.spend)) && !said.includes("1.000.000.000"), `${million(want.spend)} | ${said.slice(0, 220)}`); await S.snap("5-spend");
await ask(S, ROAS); await approve(ROAS); said = await report(S); for (const [name, roas] of Object.entries(want.roas)) check(`ROAS đối soát ${name}`, said.includes(name) && said.replaceAll(",", ".").includes(String(+roas)), `${roas}`); console.log("     ", said.slice(0, 260)); await S.snap("6-roas");
console.log("── 3. công ty: y như cũ, số của công ty");
await C.front(); await C.go("/manager"); await openChat(C); check("chỉ có Chat + History, có ô hỏi", (await nav(C)) === "Chat History" && (await C.ev(`!!document.querySelector('textarea[aria-label=Question]') && !document.querySelector("[data-shop]")`)), await nav(C)); await C.snap("7-company");
await ask(C, SPEND); await approve(SPEND); said = await report(C); check("cùng câu hỏi, công ty nhận 1 tỉ", said.includes("1.000.000.000") && !said.includes(million(want.spend)), said.slice(0, 200));
console.log("── 4. thay bằng shop lớn: đơn không ghi chiến dịch");
await S.front(); await S.click(section("Shop")); await S.click(inShop("Replace files")); await S.need(`!!${inShop("Read files")}`); await sleep(900); await drop("Ads report", [`${BIG}/bao_cao_ads.csv`]); await drop("Order list", [`${BIG}/don_hang_seller_center.csv`]); await S.click(inShop("Read files")); await S.need(`!document.querySelector("article")`); await settle(); await sleep(1000); await S.snap("8-big");
await S.click(section("Chat")); await sleep(1200); await ask(S, SOLD); await hears(S, "Your order list doesn’t say which campaign", "doanh thu đối soát → từ chối, nói lý do bằng tiếng Anh"); await sleep(900); await S.snap("9-refused");
await ask(S, "chi phí quảng cáo facebook tháng 10/2026"); await hears(S, "Shopee", "kênh shop không có → nói shop có kênh nào");
await ask(S, SPEND); await hears(S, "Gate 2", "hỏi lại câu đã duyệt: số mới → Analyst xem trước"); await approve(SPEND, 2); said = await report(S); check("số của file mới, không phải file cũ", said.includes("362.834.676") && !said.includes(million(want.spend)), said.slice(0, 220)); await S.snap("10-new-files");
console.log("── 5. xoá");
await S.send("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 2, mobile: true }); await S.click(section("Shop")); await sleep(1300); check("điện thoại không tràn ngang", await S.ev(`document.documentElement.scrollWidth <= innerWidth && document.querySelector("[data-shop]").scrollWidth <= document.querySelector("[data-shop]").clientWidth`)); await S.snap("13-phone"); await S.send("Emulation.setDeviceMetricsOverride", { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false }); await sleep(300);
await S.click(section("History")); await sleep(1300); await S.snap("11-history"); await S.click(section("Shop")); await S.click(inShop("Delete data")); await S.need(`!!${inShop("Read files")}`); await sleep(1200);
check("có hỏi lại trước khi xoá", dialogs.length === 1, dialogs[0]); check("hết file trên đĩa", !existsSync(DISK) || !readdirSync(DISK).some((name) => name.startsWith(createHash("sha256").update("shop_01").digest("hex").slice(0, 32)))); check("mục Shop biến mất", (await nav(S)) === "Chat History", await nav(S)); await S.snap("12-deleted");
const left = await (await api("ana_all", "/tickets")).json(); check("câu hỏi của shop mất theo, của công ty còn", left.length === 1 && left[0].ticket.created_by === "mgr_01", left.map((v) => v.ticket.created_by).join());
const bads = [...S.calls, ...A.calls, ...C.calls].filter((s) => s >= 400); check("không có lỗi API", bads.length === 0, bads.join(" ")); console.log("xong", sec()); await done();
