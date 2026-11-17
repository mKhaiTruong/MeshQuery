"use client";
import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import type { User } from "@/lib/contract";
import { getDemoUser, getDemoUserId, setDemoUserId } from "@/lib/demo-users";
import { chatStore } from "@/lib/chat-store";

interface Ctx {
  user: User | null; // null cho tới khi đọc cookie ở client (tránh lệch hydration)
  switchUser(id: string): void;
}

const CurrentUserContext = createContext<Ctx>({ user: null, switchUser: () => {} });

export function CurrentUserProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const qc = useQueryClient();
  const router = useRouter();

  useEffect(() => {
    setUser(getDemoUser(getDemoUserId()));
  }, []);

  const switchUser = useCallback(
    (id: string) => {
      setDemoUserId(id);
      setUser(getDemoUser(id));
      chatStore.clear();
      qc.clear();
      router.push("/");
    },
    [qc, router],
  );

  return <CurrentUserContext.Provider value={{ user, switchUser }}>{children}</CurrentUserContext.Provider>;
}

export const useCurrentUser = () => useContext(CurrentUserContext);
