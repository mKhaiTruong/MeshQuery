import type { NextRequest } from "next/server";
import { proxy } from "../_lib/proxy";

export const dynamic = "force-dynamic";

export function GET(req: NextRequest) {
  return proxy(req, "/health");
}
