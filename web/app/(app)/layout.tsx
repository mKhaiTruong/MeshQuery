import { Sidebar } from "@/components/shell/Sidebar";
import { TopBar } from "@/components/shell/TopBar";
import { DevPanel } from "@/components/shell/DevPanel";
import { RoleGuard } from "@/components/shell/RoleGuard";

export default function AppLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex h-screen overflow-hidden">
      {/* Skip link: phần tử Tab đầu tiên, ẩn tới khi được focus → nhảy qua sidebar vào nội dung chính. */}
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:fixed focus:top-4 focus:left-4 focus:z-[110] focus:rounded-[var(--radius-md)] focus:bg-surface focus:px-4 focus:py-2 focus:text-sm focus:font-semibold focus:text-fg focus:shadow-lg"
      >
        Bỏ qua tới nội dung chính
      </a>
      <Sidebar />
      <div className="flex min-w-0 flex-1 flex-col">
        <TopBar />
        {/* tabIndex -1: nhận focus từ skip link (không vào thứ tự Tab); không vẽ viền quanh cả vùng nội dung. */}
        <main id="main" tabIndex={-1} className="flex min-h-0 flex-1 flex-col outline-none">
          <RoleGuard>{children}</RoleGuard>
        </main>
      </div>
      {process.env.NEXT_PUBLIC_USE_MOCK !== "0" && <DevPanel />}
    </div>
  );
}
