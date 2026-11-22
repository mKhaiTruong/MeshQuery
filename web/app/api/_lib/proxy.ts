import type { NextRequest } from "next/server";
import users from "@/lib/mock/data/users.json";

/**
 * BFF: gắn X-Role / X-User theo user demo, giữ nguyên mã HTTP + body.
 * Ưu tiên header `x-demo-user` (user của từng tab), cookie `demo_user` chỉ là dự phòng.
 * Auth MOCK của demo (contract mục 1 #11) — không phải cơ chế bảo mật.
 */
export async function proxy(req: NextRequest, path: string) {
  const id = req.headers.get("x-demo-user") ?? req.cookies.get("demo_user")?.value;
  const user = users.find((u) => u.id === id);
  const headers: Record<string, string> = { "content-type": "application/json" };
  if (user) {
    headers["x-role"] = user.role;
    headers["x-user"] = user.id;
  }
  try {
    const upstream = await fetch(`${process.env.BACKEND_URL ?? "http://localhost:8000"}${path}${req.nextUrl.search}`, {
      method: req.method,
      headers,
      body: req.method === "GET" ? undefined : await req.text(),
      cache: "no-store",
      signal: AbortSignal.timeout(60_000),
    });
    return new Response(upstream.body, {
      status: upstream.status,
      headers: { "content-type": upstream.headers.get("content-type") ?? "application/json" },
    });
  } catch {
    return Response.json({ code: "bad_gateway", message: "Không kết nối được backend" }, { status: 502 });
  }
}
