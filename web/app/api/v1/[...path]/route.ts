import type { NextRequest } from "next/server";
import { proxy } from "../../_lib/proxy";

export const dynamic = "force-dynamic";

async function handler(req: NextRequest, { params }: { params: Promise<{ path: string[] }> }) {
  const { path } = await params;
  return proxy(req, `/api/v1/${path.join("/")}`);
}

export { handler as GET, handler as POST, handler as DELETE };
