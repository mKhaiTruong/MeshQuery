import type { Metadata } from "next";

export const metadata: Metadata = { title: "Hàng đợi duyệt" };

/** Analyst: hàng đợi nằm trong sidebar trái (QueuePanel trong Sidebar, không remount khi đổi ticket); vùng này chỉ còn màn Gate. */
export default function QueueLayout({ children }: { children: React.ReactNode }) {
  return <section className="relative flex min-h-0 min-w-0 flex-1 flex-col overflow-y-auto" aria-label="Hàng đợi duyệt">{children}</section>;
}
