"use client";
import { useEffect, type ReactNode } from "react";
import { usePathname, useRouter } from "next/navigation";
import { useDemoUser } from "@/hooks/useDemoUser";
import { homePath } from "@/lib/demo-users";
import { Skeleton } from "@/components/ui";

/** Guard vai phía client (tiện ích UI — quyền thật do backend: 403 sai role, 404 ticket người khác). */
export function RoleGuard({ children }: { children: ReactNode }) {
  const { user, ready } = useDemoUser();
  const path = usePathname();
  const router = useRouter();

  const wrongArea =
    !!user && ((user.role === "manager" && path.startsWith("/queue")) || (user.role === "analyst" && (path.startsWith("/tickets") || path.startsWith("/ask"))));

  useEffect(() => {
    if (user && (path === "/app" || wrongArea)) router.replace(homePath(user));
  }, [user, path, wrongArea, router]);

  if (!ready)
    return (
      <div className="p-6">
        <Skeleton className="h-8 w-64" />
      </div>
    );
  // Chưa đăng nhập: LoginGate (app/(app)/layout.tsx) đã thay cả khung app bằng màn đăng nhập.
  if (!user) return null;
  if (path === "/app" || wrongArea) return null;
  return <>{children}</>;
}
