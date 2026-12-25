"use client";
import { useEffect, useState } from "react";
import { useDemoUser } from "@/hooks/useDemoUser";
import { loginWithBackend } from "@/lib/auth-token";
import { DEMO_PASSWORDS } from "@/lib/demo-users";
import { Opening } from "@/components/orbit/Opening";
import { LoginScreen } from "./LoginScreen";

/** Giãn giữa 2 lần thử: backend chưa bật xong thì chờ, token vừa cấp đã bị từ chối (401) thì không lặp dồn dập. */
const RETRY_MS = 2500;
let last = 0;

/**
 * Chạy thử trên máy (`AUTO_LOGIN`): đăng nhập thật vào backend bằng user demo của màn đang mở, không hiện màn đăng nhập.
 * Backend từ chối (user demo đổi mật khẩu / bị khoá) → màn đăng nhập thường.
 */
export function AutoLogin({ userId }: { userId: string }) {
  const { switchUser } = useDemoUser();
  const [state, setState] = useState<"trying" | "offline" | "refused">("trying");

  useEffect(() => {
    let gone = false;
    let timer = 0;
    const enter = async () => {
      last = Date.now();
      const r = await loginWithBackend(userId, DEMO_PASSWORDS[userId] ?? "");
      if (gone) return;
      if (r.ok) return switchUser(userId);
      if (r.reason !== "network") return setState("refused");
      setState("offline");
      timer = window.setTimeout(enter, RETRY_MS);
    };
    timer = window.setTimeout(enter, Math.max(0, last + RETRY_MS - Date.now()));
    return () => {
      gone = true;
      window.clearTimeout(timer);
    };
  }, [userId, switchUser]);

  if (state === "refused") return <LoginScreen />;
  return <Opening text={state === "offline" ? "Waiting for the backend…" : undefined} />;
}
