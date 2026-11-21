import { Sidebar } from "@/components/shell/Sidebar";
import { TopBar } from "@/components/shell/TopBar";
import { DevPanel } from "@/components/shell/DevPanel";
import { RoleGuard } from "@/components/shell/RoleGuard";

export default function AppLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex h-screen overflow-hidden">
      <Sidebar />
      <div className="flex min-w-0 flex-1 flex-col">
        <TopBar />
        <main className="flex min-h-0 flex-1 flex-col">
          <RoleGuard>{children}</RoleGuard>
        </main>
      </div>
      {process.env.NEXT_PUBLIC_USE_MOCK !== "0" && <DevPanel />}
    </div>
  );
}
