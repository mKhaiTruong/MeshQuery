import { QueuePanel } from "@/components/analyst/QueuePanel";

/** Analyst 2 cột: hàng đợi trái (không remount khi đổi ticket) + Gate phải. */
export default function QueueLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex min-h-0 flex-1">
      <QueuePanel />
      <section className="relative flex min-w-0 flex-1 flex-col overflow-y-auto">{children}</section>
    </div>
  );
}
