"use client";
import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import type { DemoUser } from "@/lib/contract";
import { getDemoUser, setDemoUserId, findUser } from "@/lib/demo-users";
import { LOGOUT_EVENT } from "@/lib/auth-token";

interface Ctx {
  user: DemoUser | null;
  ready: boolean; // đã đọc sessionStorage/cookie (tránh nháy màn chọn user lúc SSR)
  switchUser(id: string | null): void;
}

const DemoUserContext = createContext<Ctx>({ user: null, ready: false, switchUser: () => {} });

export function DemoUserProvider({ children }: { children: ReactNode }) {
  const qc = useQueryClient();
  const [user, setUser] = useState<DemoUser | null>(null);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    setUser(getDemoUser());
    setReady(true);
    // lib/api.ts phát sự kiện này khi backend trả 401 (token hết hạn) → về màn đăng nhập.
    const onLogout = () => {
      qc.clear();
      setUser(null);
    };
    window.addEventListener(LOGOUT_EVENT, onLogout);
    return () => window.removeEventListener(LOGOUT_EVENT, onLogout);
  }, [qc]);

  const switchUser = useCallback(
    (id: string | null) => {
      setDemoUserId(id);
      qc.clear();
      setUser(findUser(id));
    },
    [qc],
  );

  return <DemoUserContext.Provider value={{ user, ready, switchUser }}>{children}</DemoUserContext.Provider>;
}

export const useDemoUser = () => useContext(DemoUserContext);
