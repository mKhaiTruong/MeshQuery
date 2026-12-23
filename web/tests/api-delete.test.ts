/** Xoá ticket với backend thật: 204 rỗng không được đem đi đọc JSON; ticket đã xoá ở tab khác (404) coi như xong. */
import assert from "node:assert/strict";
import test from "node:test";
import { ApiRequestError } from "../lib/api-error";
import { httpApi } from "../lib/api";

const calls: [string, string | undefined][] = [];
const reply = (status: number, body: string | null) => {
  globalThis.fetch = (async (url: string, init?: RequestInit) => {
    calls.push([url, init?.method]);
    return new Response(body, { status });
  }) as typeof fetch;
};

test("204 → xong, gọi đúng DELETE /tickets/{id}", async () => {
  reply(204, null);
  assert.equal(await httpApi.deleteTicket("t_1"), undefined);
  assert.deepEqual(calls.at(-1), ["/api/v1/tickets/t_1", "DELETE"]);
});

test("404 → coi như đã xoá; lỗi khác vẫn báo để dòng hiện lại", async () => {
  reply(404, JSON.stringify({ code: "not_found", message: "Không tìm thấy ticket" }));
  await httpApi.deleteTicket("t_1");
  reply(500, JSON.stringify({ code: "internal", message: "Lỗi" }));
  await assert.rejects(httpApi.deleteTicket("t_1"), (e) => e instanceof ApiRequestError && e.status === 500);
});
