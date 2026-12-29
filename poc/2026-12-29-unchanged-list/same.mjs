// The list the web app holds (its own lib/api.ts, compiled) against the list the server sends to someone who holds nothing.
// One user id per line on stdin → one JSON line back. BREAK=1 lies "not changed" on one answer in ten: the check must catch it.
import { createRequire } from "node:module";
import { createInterface } from "node:readline";

const BASE = `http://localhost:${process.env.PORT}`, raw = globalThis.fetch, box = new Map();
globalThis.window = globalThis;
globalThis.sessionStorage = { getItem: (k) => box.get(k) ?? null, setItem: (k, v) => box.set(k, v), removeItem: (k) => box.delete(k) };
globalThis.document = { cookie: "" };
let status = 0, n = 0;
globalThis.fetch = async (path, init) => {
  const answer = await raw(BASE + path, init);
  status = answer.status;
  return process.env.BREAK && ++n % 10 === 0 && init.headers["if-none-match"] ? new Response(null, { status: 304 }) : answer;
};
const { httpApi } = createRequire(import.meta.url)("../../web/.next/chart-tests/web/lib/api.js");
const tokens = {};
for await (const who of createInterface({ input: process.stdin })) {
  tokens[who] ??= (await (await raw(`${BASE}/api/v1/auth/login`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ username: who, password: "demo123" }) })).json()).access_token;
  box.set("mq_token", tokens[who]);
  box.set("demo_user", who);
  const held = JSON.stringify(await httpApi.listTickets());
  const fresh = JSON.stringify(await (await raw(`${BASE}/api/v1/tickets`, { headers: { authorization: `Bearer ${tokens[who]}` } })).json());
  console.log(JSON.stringify({ same: held === fresh, status, tickets: JSON.parse(fresh).length }));
}
