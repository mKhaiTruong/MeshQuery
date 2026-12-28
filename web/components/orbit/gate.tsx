"use client";
/**
 * Cổng vào /manager và /analyst. Mock: vào thẳng vai demo. Backend thật: phải đăng nhập (chạy thử trên máy thì AutoLogin tự làm,
 * còn lại là màn LoginGate có sẵn, "login chung theme" làm sau); tự đổi vai như mock thì không có token → 401 → đăng xuất → lại đổi vai, lặp mãi.
 */
import { useEffect, type ReactNode } from "react";
import { useRouter } from "next/navigation";
import { AutoLogin } from "@/components/auth/AutoLogin";
import { LoginGate } from "@/components/auth/LoginGate";
import { useDemoUser } from "@/hooks/useDemoUser";
import { USE_MOCK } from "@/lib/api";
import { AUTO_LOGIN } from "@/lib/auth-token";
import { demoIdFor, homePath } from "@/lib/demo-users";
import type { Role } from "@/lib/contract";
import { AnalystDesk } from "@/components/desk/AnalystDesk";
import { ManagerOrbit } from "./ManagerOrbit";
import { Opening } from "./Opening";

export const ManagerGate = () => (
  <RoleGate role="manager" demoId="mgr_01">
    <ManagerOrbit />
  </RoleGate>
);
export const AnalystGate = () => (
  <RoleGate role="analyst" demoId="ana_all">
    <AnalystDesk />
  </RoleGate>
);

function RoleGate({ role, demoId, children }: { role: Role; demoId: string; children: ReactNode }) {
  const { user, ready, switchUser } = useDemoUser();
  const router = useRouter();
  useEffect(() => {
    if (!ready || user?.role === role) return;
    if (USE_MOCK) switchUser(demoId);
    else if (user && !AUTO_LOGIN) router.replace(homePath(user)); // vai kia đăng nhập ở đây → về màn của họ
  }, [ready, user, role, demoId, switchUser, router]);

  const screen = user?.role === role ? children : <Opening />;
  if (USE_MOCK) return screen;
  const wanted = role === "manager" ? demoIdFor("/manager") : demoId;
  if (AUTO_LOGIN && user && user.id !== wanted) return <AutoLogin userId={wanted} />; // cùng tab, mở màn của người khác → đổi người
  return <LoginGate>{screen}</LoginGate>;
}
