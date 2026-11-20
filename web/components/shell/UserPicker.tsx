"use client";
import { useRouter } from "next/navigation";
import { UserRound } from "lucide-react";
import { DEMO_USERS } from "@/lib/demo-users";
import { useDemoUser } from "@/hooks/useDemoUser";

/** Màn chọn user khi chưa đăng nhập giả lập (hoặc sau 401). */
export function UserPicker() {
  const { switchUser } = useDemoUser();
  const router = useRouter();
  return (
    <div className="mx-auto mt-16 w-full max-w-md px-6">
      <h1 className="text-lg font-semibold">Chọn user giả lập</h1>
      <p className="mt-1 text-sm text-fg-muted">
        Demo dùng header <code>X-Role</code> / <code>X-User</code> (mock login). Mỗi tab trình duyệt giữ 1 user — mở 2 tab để thử cả Manager và Analyst.
      </p>
      <div className="mt-5 space-y-2">
        {DEMO_USERS.map((u) => (
          <button
            key={u.id}
            type="button"
            onClick={() => {
              switchUser(u.id);
              router.push(u.role === "manager" ? "/tickets" : "/queue");
            }}
            className="flex w-full items-center gap-3 rounded-[var(--radius-md)] border border-border bg-surface px-4 py-3 text-left hover:border-brand-400 hover:bg-brand-50"
          >
            <UserRound className="size-5 text-fg-muted" aria-hidden />
            <div>
              <div className="text-sm font-semibold">{u.id}</div>
              <div className="text-xs text-fg-muted">{u.label}</div>
            </div>
          </button>
        ))}
      </div>
    </div>
  );
}
