import type { NextRequest } from "next/server";
import users from "@/lib/mock/data/users.json";

/**
 * BFF: gắn X-Role / X-User theo user demo, giữ nguyên mã HTTP + body.
 * Ưu tiên header `x-demo-user` (user của từng tab), cookie `demo_user` chỉ là dự phòng.
 * X-Role / X-User chỉ có tác dụng khi backend chạy AUTH_MODE=mock (local); shipping AUTH_MODE=jwt bỏ qua chúng và
 * chỉ tin `Authorization: Bearer` (token của tab, lib/auth-token.ts) — BFF chuyển nguyên header đó.
 */
export async function proxy(req: NextRequest, path: string) {
  const id = req.headers.get("x-demo-user") ?? req.cookies.get("demo_user")?.value;
  const user = users.find((u) => u.id === id);
  // File của trang /shop đi nguyên byte: đọc thành chữ sẽ hỏng CSV UTF-16 / Windows-1258.
  const isFile = req.headers.get("content-type") === "application/octet-stream";
  const headers: Record<string, string> = { "content-type": isFile ? "application/octet-stream" : "application/json" };
  const authorization = req.headers.get("authorization");
  if (authorization) headers["authorization"] = authorization;
  const idempotencyKey = req.headers.get("idempotency-key");
  // Có mặt là chuyển (kể cả rỗng): key hỏng phải nhận 422 từ backend, không âm thầm thành request không key.
  if (idempotencyKey !== null) headers["idempotency-key"] = idempotencyKey;
  const held = req.headers.get("if-none-match"); // danh sách tab đang giữ còn đúng thì backend trả 304 rỗng
  if (held) headers["if-none-match"] = held;
  if (user) {
    headers["x-role"] = user.role;
    headers["x-user"] = user.id;
  }
  try {
    const upstream = await fetch(`${process.env.BACKEND_URL ?? "http://localhost:8000"}${path}${req.nextUrl.search}`, {
      method: req.method,
      headers,
      body: req.method === "GET" ? undefined : isFile ? await req.arrayBuffer() : await req.text(),
      cache: "no-store",
      signal: AbortSignal.timeout(60_000),
    });
    const etag = upstream.headers.get("etag");
    return new Response(upstream.body, {
      status: upstream.status,
      headers: {
        ...(etag ? { etag } : {}),
        "content-type": upstream.headers.get("content-type") ?? "application/json",
        ...(upstream.headers.get("idempotent-replayed") ? { "idempotent-replayed": "true" } : {}),
      },
    });
  } catch {
    return Response.json({ code: "bad_gateway", message: "Không kết nối được backend" }, { status: 502 });
  }
}
