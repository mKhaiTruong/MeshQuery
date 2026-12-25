"use client";
import { useCallback, useLayoutEffect, useState, type ReactNode } from "react";
import { usePathname } from "next/navigation";
import { useDemoUser } from "@/hooks/useDemoUser";
import { AUTO_LOGIN } from "@/lib/auth-token";
import { demoIdFor } from "@/lib/demo-users";
import { AutoLogin } from "./AutoLogin";
import { LoginScreen } from "./LoginScreen";
import { IntroSplash } from "./IntroSplash";

/**
 * Chưa đăng nhập → màn đăng nhập toàn trang thay cả khung app (sidebar), để Tab không lọt vào
 * phần tử bị che. Chưa đọc xong sessionStorage/cookie (`ready = false`) → giữ khung, RoleGuard hiện skeleton.
 * AUTO_LOGIN (chạy thử trên máy) → tự đăng nhập, không hiện màn nào.
 * Mỗi lần màn đăng nhập hiện (tải trang / F5 / đăng xuất): intro logo phủ lên LoginScreen (đã mount sẵn), xong thì gỡ.
 */
export function LoginGate({ children }: { children: ReactNode }) {
  const { user, ready } = useDemoUser();
  const path = usePathname();
  const login = ready && !user;
  const [intro, setIntro] = useState(false);
  const endIntro = useCallback(() => setIntro(false), []);

  // Trước khi vẽ → không nháy màn đăng nhập rồi mới phủ intro. Giảm chuyển động → bỏ qua.
  useLayoutEffect(() => {
    if (login && !AUTO_LOGIN && !window.matchMedia("(prefers-reduced-motion: reduce)").matches) setIntro(true);
  }, [login]);

  if (login && AUTO_LOGIN) return <AutoLogin userId={demoIdFor(path)} />;
  if (login)
    return (
      <>
        <LoginScreen />
        {intro && <IntroSplash onDone={endIntro} />}
      </>
    );
  return <>{children}</>;
}
