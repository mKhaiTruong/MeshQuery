"use client";
import type { ReactNode } from "react";
import { useDemoUser } from "@/hooks/useDemoUser";
import { LoginScreen } from "./LoginScreen";

/**
 * Chưa đăng nhập → màn đăng nhập toàn trang thay cả khung app (sidebar), để Tab không lọt vào
 * phần tử bị che. Chưa đọc xong sessionStorage/cookie (`ready = false`) → giữ khung, RoleGuard hiện skeleton.
 */
export function LoginGate({ children }: { children: ReactNode }) {
  const { user, ready } = useDemoUser();
  if (ready && !user) return <LoginScreen />;
  return <>{children}</>;
}
