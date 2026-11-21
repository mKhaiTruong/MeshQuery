"use client";
import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import type { DemoUser } from "@/lib/contract";
import { getDemoUser, setDemoUserId, findUser } from "@/lib/demo-users";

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
  }, []);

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
