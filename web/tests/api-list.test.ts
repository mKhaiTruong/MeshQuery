/** Danh sách ticket hỏi 3 giây một lần: không đổi thì server trả 304 rỗng và app giữ đúng mảng đang có. */
import assert from "node:assert/strict";
import test from "node:test";
import { httpApi } from "../lib/api";

const asked: (string | undefined)[] = [];
const next: { status: number; body: string | null; etag?: string; wait?: Promise<void> }[] = [];
globalThis.fetch = (async (_url: string, init?: RequestInit) => {
  asked.push((init?.headers as Record<string, string>)["if-none-match"]);
  const { status, body, etag, wait } = next.shift()!;
  await wait;
  return new Response(body, { status, headers: etag ? { etag } : {} });
}) as typeof fetch;
const list = (...ids: string[]) => JSON.stringify(ids.map((ticket_id) => ({ ticket: { ticket_id } })));
const ids = (views: { ticket: { ticket_id: string } }[]) => views.map((v) => v.ticket.ticket_id);

test("304 → đúng mảng cũ (cùng 1 object); đổi thì nhận danh sách mới và dấu mới", async () => {
  next.push({ status: 200, body: list("a"), etag: '"1"' }, { status: 304, body: null, etag: '"1"' }, { status: 200, body: list("b", "a"), etag: '"2"' }, { status: 304, body: null });
  const first = await httpApi.listTickets();
  assert.equal(await httpApi.listTickets(), first);
  const second = await httpApi.listTickets();
  assert.deepEqual(ids(second), ["b", "a"]);
  assert.equal(await httpApi.listTickets(), second);
  assert.deepEqual(asked.splice(0), [undefined, '"1"', '"1"', '"2"']);
});

test("lọc theo trạng thái là danh sách khác: không gửi dấu của danh sách kia", async () => {
  next.push({ status: 200, body: list("c"), etag: '"3"' });
  await httpApi.listTickets("published");
  assert.deepEqual(asked.splice(0), [undefined]);
});

test("2 lượt hỏi chồng nhau: lượt nhận 304 trả danh sách của chính dấu nó đã gửi", async () => {
  next.push({ status: 200, body: list("old"), etag: '"4"' });
  await httpApi.listTickets();
  let release = () => {};
  next.push({ status: 304, body: null, wait: new Promise((r) => (release = r)) }, { status: 200, body: list("new"), etag: '"5"' });
  const slow = httpApi.listTickets();
  assert.deepEqual(ids(await httpApi.listTickets()), ["new"]);
  release();
  assert.deepEqual(ids(await slow), ["old"]);
});

test("server không gửi dấu (bản cũ) → tải cả danh sách như trước; lỗi vẫn là lỗi", async () => {
  next.push({ status: 200, body: list("x") }, { status: 200, body: list("y") }, { status: 500, body: "{}" });
  await httpApi.listTickets();
  asked.length = 0;
  assert.deepEqual(ids(await httpApi.listTickets()), ["y"]);
  assert.deepEqual(asked, [undefined]);
  await assert.rejects(httpApi.listTickets());
});
