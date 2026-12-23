"use client";
/**
 * Cổng vào /manager. Mock: vào thẳng vai Manager demo. Backend thật: phải đăng nhập (màn LoginGate có sẵn, "login chung
 * theme" làm sau); tự đổi vai như mock thì không có token → 401 → đăng xuất → lại đổi vai, lặp mãi.
 */
import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { LoginGate } from "@/components/auth/LoginGate";
import { useDemoUser } from "@/hooks/useDemoUser";
import { USE_MOCK } from "@/lib/api";
import { homePath } from "@/lib/demo-users";
import { ManagerOrbit } from "./ManagerOrbit";

export function ManagerGate() {
  const { user, ready, switchUser } = useDemoUser();
  const router = useRouter();
  useEffect(() => {
    if (!ready || user?.role === "manager") return;
    if (USE_MOCK) switchUser("mgr_01");
    else if (user) router.replace(homePath(user)); // Analyst đăng nhập ở đây → về màn của Analyst
  }, [ready, user, switchUser, router]);

  if (USE_MOCK) return <ManagerOrbit />;
  return <LoginGate>{user?.role === "manager" && <ManagerOrbit />}</LoginGate>;
}
