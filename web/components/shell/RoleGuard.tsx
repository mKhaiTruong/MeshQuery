"use client";
import { useEffect, type ReactNode } from "react";
import { usePathname, useRouter } from "next/navigation";
import { useDemoUser } from "@/hooks/useDemoUser";
import { UserPicker } from "./UserPicker";
import { Skeleton } from "@/components/ui";

/** Guard vai phía client (tiện ích UI — quyền thật do backend: 403 sai role, 404 ticket người khác). */
export function RoleGuard({ children }: { children: ReactNode }) {
  const { user, ready } = useDemoUser();
  const path = usePathname();
  const router = useRouter();

  const home = user?.role === "manager" ? "/tickets" : "/queue";
  const wrongArea =
    !!user && ((user.role === "manager" && path.startsWith("/queue")) || (user.role === "analyst" && path.startsWith("/tickets")));

  useEffect(() => {
    if (user && (path === "/" || wrongArea)) router.replace(home);
  }, [user, path, wrongArea, home, router]);

  if (!ready)
    return (
      <div className="p-6">
        <Skeleton className="h-8 w-64" />
      </div>
    );
  if (!user) return <UserPicker />;
  if (path === "/" || wrongArea) return null;
  return <>{children}</>;
}
