import type { Metadata } from "next";

export const metadata: Metadata = {
  // absolute: không gắn hậu tố "· MeshQuery AI" của template title ở root layout.
  title: { absolute: "MeshQuery AI · Hỏi dữ liệu, nhận báo cáo đã kiểm chứng" },
};

/** Layout trang giới thiệu: không Sidebar / LoginGate / RoleGuard (những thứ đó chỉ ở app/(app)/layout.tsx). */
export default function MarketingLayout({ children }: { children: React.ReactNode }) {
  return <div className="relative min-h-screen overflow-x-clip bg-surface font-sans text-fg">{children}</div>;
}
