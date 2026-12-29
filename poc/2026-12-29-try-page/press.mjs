// The public page /try as a stranger meets it: no login, no backend, a phone on slow 4G. Every number is added up again here, straight from the CSV text. Real mouse, $0.
//   python scripts/sample_shops.py --files <csv folder>
//   cd web && NEXT_PUBLIC_USE_MOCK=0 npx next build && BACKEND_URL=http://127.0.0.1:9 npx next start -p 3017
//   node poc/2026-12-29-try-page/press.mjs <csv folder> <screenshots>      (~25 s)
import { spawn } from "node:child_process";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { closeEdge, newProfile } from "../../web/scripts/edge-profile.mjs";

const [, , CSV, OUT] = process.argv, URL_ = `http://localhost:${process.env.PORT ?? 3017}/try`;
mkdirSync(OUT, { recursive: true });
const sleep = (t) => new Promise((r) => setTimeout(r, t));
let bad = 0;
const check = (name, ok, extra = "") => { if (!ok) bad++; console.log(ok ? "OK  " : "SAI ", name, extra); };

// ── what the screen must say
const rows = (file) => { const [head, ...lines] = readFileSync(`${CSV}/${file}`, "utf8").replace(/^\ufeff/, "").trim().split("\n").map((line) => line.split(",")); return lines.map((line) => Object.fromEntries(head.map((name, i) => [name, line[i]]))); };
const monthOf = (day) => `${day.slice(5, 7)}/${day.slice(0, 4)}`, round = (n, d) => String(+n.toFixed(d)).replace(".", ",");
const say = (n) => (n >= 1e9 ? `${round(n / 1e9, 2)} tỉ` : `${round(n / 1e6, 1)} triệu`);
const span = (a, b) => (say(a) === say(b) ? say(a) : `${say(a).split(" ")[0]} – ${say(b)}`);
const ratio = (roas) => roas.toFixed(2).replace(".", ",");
const sum = (list, pick) => list.reduce((all, row) => all + pick(row), 0);
const expected = {
  web(month, margin) {
    const ads = rows("web_quang_cao.csv").filter((r) => monthOf(r["Ngày"]) === month), orders = rows("web_don_hang.csv").filter((r) => monthOf(r["Ngày đặt"]) === month && r["Trạng thái"] === "Hoàn thành");
    const lines = [...new Set(ads.map((r) => r["Mã chiến dịch"]))].map((id) => { const mine = ads.filter((r) => r["Mã chiến dịch"] === id);
      return { name: mine[0]["Tên chiến dịch"], spend: sum(mine, (r) => +r["Chi phí"]), said: sum(mine, (r) => +r["Doanh thu"]), real: sum(orders.filter((r) => r["Chiến dịch"] === id), (r) => r["Tổng tiền hàng"] - r["Giảm giá"] - r["Tiền hoàn"]) }; });
    const loss = (l) => Math.max(0, l.spend - margin * l.real), all = sum(lines, loss);
    return { head: [say(sum(lines, (l) => l.said)), say(sum(lines, (l) => l.real))], mids: [say(sum(lines, (l) => l.spend))], big: all ? say(all) : "0", rows: lines.map((l) => [l.name, ratio(l.said / l.spend), ratio(l.real / l.spend), loss(l) ? `${say(loss(l))}lỗ` : "0có lãi"]) };
  },
  shopee(month, margin) {
    const ads = rows("shopee_quang_cao.csv").filter((r) => monthOf(r["Ngày"]) === month), orders = rows("shopee_don_hang.csv").filter((r) => monthOf(r["Ngày đặt hàng"]) === month);
    const sold = (state) => sum(orders.filter((r) => r["Trạng thái đơn hàng"] === state), (r) => r["Tổng tiền hàng"] - r["Giảm giá"]), low = sold("Hoàn thành"), high = low + sold("Trả hàng");
    const lines = [...new Set(ads.map((r) => r["Tên chiến dịch"]))].map((name) => ({ name, spend: sum(ads.filter((r) => r["Tên chiến dịch"] === name), (r) => +r["Chi phí"]), said: sum(ads.filter((r) => r["Tên chiến dịch"] === name), (r) => +r["Doanh thu"]) }));
    const loss = (l) => Math.max(0, l.spend - margin * l.said), least = Math.max(sum(lines, loss), sum(lines, (l) => l.spend) - margin * high, 0);
    return { head: [say(sum(lines, (l) => l.said))], mids: [span(low, high), say(sum(lines, (l) => l.spend))], big: least ? `ít nhất ${say(least)}` : "chưa kết luận được", rows: lines.map((l) => [l.name, ratio(l.said / l.spend), null, loss(l) ? `${say(loss(l))}lỗ ít nhất` : "?chưa kết luận được"]) };
  },
};

// ── the browser
const P = newProfile(), edge = spawn("C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe", ["--headless=new", "--remote-debugging-port=0", `--user-data-dir=${P}`, "--no-first-run", "--disable-extensions", "about:blank"]);
let port; for (let i = 0; i < 80 && !port; i++) { try { port = readFileSync(`${P}/DevToolsActivePort`, "utf8").split("\n")[0]; } catch { await sleep(100); } }
const info = await (await fetch(`http://127.0.0.1:${port}/json/new?about:blank`, { method: "PUT" })).json(), ws = new WebSocket(info.webSocketDebuggerUrl);
await new Promise((r) => ws.addEventListener("open", r));
let n = 0; const wait = new Map(), asked = [], broken = [];
ws.addEventListener("message", (e) => { const m = JSON.parse(e.data); if (m.method === "Network.requestWillBeSent") asked.push(m.params.request.url); if (m.method === "Runtime.exceptionThrown") broken.push(m.params.exceptionDetails.exception?.description?.slice(0, 200)); wait.get(m.id)?.(m); });
const send = (method, params = {}) => new Promise((r) => { wait.set(++n, r); ws.send(JSON.stringify({ id: n, method, params })); });
const ev = async (x) => { const r = (await send("Runtime.evaluate", { expression: x, returnByValue: true, awaitPromise: true })).result; if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description); return r.result.value; };
const snap = async (name) => writeFileSync(`${OUT}/${name}.png`, Buffer.from((await send("Page.captureScreenshot")).result.data, "base64"));
const until = async (x) => { for (let i = 0; i < 150; i++) { if (await ev(x)) return true; await sleep(100); } return false; };
const click = async (x) => { const p = JSON.parse(await ev(`(() => { const r = ${x}.getBoundingClientRect(); return JSON.stringify({ x: r.x + r.width / 2, y: r.y + r.height / 2 }); })()`)); for (const type of ["mousePressed", "mouseReleased"]) await send("Input.dispatchMouseEvent", { type, ...p, button: "left", clickCount: 1 }); await sleep(250); };
const end = async () => { await closeEdge(edge, P, () => send("Browser.close")); process.exit(bad ? 1 : 0); };
setTimeout(async () => { check("QUÁ 80s", false); await end(); }, 80000).unref();
for (const domain of ["Runtime", "Page", "Network"]) await send(`${domain}.enable`);
const size = (width, height, mobile) => send("Emulation.setDeviceMetricsOverride", { width, height, deviceScaleFactor: mobile ? 2 : 1, mobile });
const tab = (label) => `[...document.querySelectorAll("header button")].find((b) => b.innerText === ${JSON.stringify(label)})`;

console.log("── điện thoại, 4G chậm, CPU chậm 4 lần, chưa có gì trong máy (3 lần)");
await size(390, 844, true); await send("Emulation.setCPUThrottlingRate", { rate: 4 });
await send("Network.emulateNetworkConditions", { offline: false, latency: 150, downloadThroughput: 1.6e6 / 8, uploadThroughput: 750e3 / 8 });
await send("Page.addScriptToEvaluateOnNewDocument", { source: `new PerformanceObserver((list) => { for (const e of list.getEntries()) window.__lcp = { at: Math.round(e.startTime), tag: e.element?.tagName, text: e.element?.innerText?.slice(0, 40) }; }).observe({ type: "largest-contentful-paint", buffered: true });` });
const times = [];
for (let i = 0; i < 3; i++) { await send("Network.clearBrowserCache"); await send("Page.navigate", { url: URL_ }); await sleep(300); await until(`document.readyState === "complete" && !!document.querySelector("h1") && !!window.__lcp`); await sleep(600); times.push(await ev(`window.__lcp`)); }
const slowest = Math.max(...times.map((t) => t.at)); check("đọc được tiêu đề ≤ 2,5 giây", slowest <= 2500, JSON.stringify(times));
const kb = await ev(`Math.round(performance.getEntriesByType("resource").reduce((s, r) => s + r.transferSize, 0) / 1024)`); console.log("     tải về", kb, "KB");
await send("Emulation.setCPUThrottlingRate", { rate: 1 }); await send("Network.emulateNetworkConditions", { offline: false, latency: 0, downloadThroughput: -1, uploadThroughput: -1 });
for (const [key, label] of [["web", "Shop có web riêng"], ["shopee", "Shop trên Shopee"]]) {
  await click(tab(label)); check(`390 px, ${key}: không tràn ngang`, await ev(`document.documentElement.scrollWidth <= innerWidth && document.querySelector("main").scrollWidth <= innerWidth`));
  check(`390 px, ${key}: tiêu đề + số tiền lỗ + chữ "số bịa" ở màn đầu`, await ev(`scrollY === 0 && [document.querySelector("h1"), document.querySelector("[data-loss]"), [...document.querySelectorAll("header span")].find((x) => x.innerText.includes("số bịa"))].every((x) => x && x.getBoundingClientRect().bottom <= innerHeight)`), await ev(`Math.round(document.querySelector("[data-loss]").getBoundingClientRect().bottom) + " / 844"`));
  await snap(`phone-${key}`);
}

console.log("── máy tính: từng số so với tính lại từ CSV");
await size(1440, 900, false); await sleep(300);
let compared = 0;
for (const [key, label] of [["web", "Shop có web riêng"], ["shopee", "Shop trên Shopee"]]) {
  await click(tab(label)); await snap(`desk-${key}`);
  for (const month of ["09/2026", "10/2026", "11/2026"]) for (const percent of [30, 55]) {
    await ev(`(() => { const set = (x, proto, value, type) => { Object.getOwnPropertyDescriptor(proto.prototype, "value").set.call(x, value); x.dispatchEvent(new Event(type, { bubbles: true })); }; set(document.querySelector("article select"), HTMLSelectElement, ${JSON.stringify(month)}, "change"); set(document.querySelector("article input[type=range]"), HTMLInputElement, "${percent}", "input"); document.querySelectorAll("details").forEach((d) => (d.open = true)); })()`); await sleep(120);
    const want = expected[key](month, percent / 100), got = JSON.parse(await ev(`JSON.stringify({ head: [...document.querySelectorAll("h1 b")].map((b) => b.innerText), mids: [...document.querySelectorAll("[class*=hero] [class*=mid]")].map((x) => x.innerText), big: document.querySelector("[data-loss]").innerText.replace(/\\s+/g, " "), rows: [...document.querySelectorAll("[data-state]")].map((r) => [r.querySelector("b").innerText, ...[...r.querySelectorAll("span")].map((x) => x.innerText), r.lastElementChild.textContent]) })`));
    const wrong = [];
    if (String(got.head) !== String(want.head)) wrong.push(`tiêu đề ${got.head} ≠ ${want.head}`);
    if (String(got.mids) !== String(want.mids)) wrong.push(`số phụ ${got.mids} ≠ ${want.mids}`);
    if (got.big !== want.big) wrong.push(`số to ${got.big} ≠ ${want.big}`);
    if (got.rows.length !== want.rows.length) wrong.push(`${got.rows.length} dòng ≠ ${want.rows.length}`);
    for (const row of want.rows) { const line = row.filter((x) => x !== null), seen = got.rows.find((r) => r[0] === line[0]); if (String(seen) !== String(line)) wrong.push(`${seen} ≠ ${line}`); compared += line.length - 1; }
    compared += 1 + want.head.length + want.mids.length; check(`${key} ${month} lãi gộp ${percent}`, wrong.length === 0, wrong.slice(0, 3).join(" | "));
    if (key === "shopee") check(`shopee ${month} ${percent}: không dòng nào nói "có lãi", có nói thiếu gì`, !got.rows.some((r) => r.join().includes("có lãi")) && (await ev(`document.querySelector("article").innerText.includes("File đơn không có cột chiến dịch")`)));
  }
}
console.log("     đã so", compared, "số");
check("không gọi /api, không lỗi", !asked.some((u) => u.includes("/api/")) && !broken.length, [...asked.filter((u) => u.includes("/api/")), ...broken].join(" "));
await end();
