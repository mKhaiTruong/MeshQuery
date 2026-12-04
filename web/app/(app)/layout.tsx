import { Sidebar } from "@/components/shell/Sidebar";
import { DevPanel } from "@/components/shell/DevPanel";
import { RoleGuard } from "@/components/shell/RoleGuard";
import { LoginGate } from "@/components/auth/LoginGate";

export default function AppLayout({ children }: { children: React.ReactNode }) {
  return (
    // Chưa đăng nhập → LoginGate hiện màn đăng nhập toàn trang thay cả khung app.
    <LoginGate>
      {/* clip (không phải hidden): scrollIntoView bên trong không đẩy lệch được cả khung app */}
      <div className="flex h-screen overflow-clip">
        {/* Skip link: phần tử Tab đầu tiên, ẩn tới khi được focus → nhảy qua sidebar vào nội dung chính. */}
        <a
          href="#main"
          className="sr-only focus:not-sr-only focus:fixed focus:top-4 focus:left-4 focus:z-[110] focus:rounded-[var(--radius-md)] focus:bg-surface focus:px-4 focus:py-2 focus:text-sm focus:font-semibold focus:text-fg focus:shadow-lg"
        >
          Bỏ qua tới nội dung chính
        </a>
        <Sidebar />
        {/* tabIndex -1: nhận focus từ skip link (không vào thứ tự Tab); không vẽ viền quanh cả vùng nội dung. */}
        <main id="main" tabIndex={-1} className="flex min-h-0 min-w-0 flex-1 flex-col outline-none">
          <RoleGuard>{children}</RoleGuard>
        </main>
        {process.env.NEXT_PUBLIC_USE_MOCK !== "0" && <DevPanel />}
      </div>
    </LoginGate>
  );
}
