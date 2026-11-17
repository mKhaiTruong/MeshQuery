"use client";
import { useEffect, useState } from "react";
import type { DomainId, User } from "@/lib/contract";

export type DomainChoice = "all" | DomainId;
const KEY = "mq_domain_choice";

/** "Tất cả" = mọi domain được cấp (D8). Lựa chọn nhớ trong localStorage (chỉ là tiện ích, lỗi thì bỏ qua). */
export function useDomainSelection(user: User | null) {
  const [choice, setChoice] = useState<DomainChoice>("all");

  useEffect(() => {
    try {
      const v = localStorage.getItem(KEY) as DomainChoice | null;
      if (v) setChoice(v);
    } catch {}
  }, []);

  const effective: DomainChoice =
    choice !== "all" && user && !user.allowed_domains.includes(choice) ? "all" : choice;

  const update = (v: DomainChoice) => {
    setChoice(v);
    try {
      localStorage.setItem(KEY, v);
    } catch {}
  };

  const domains: DomainId[] = !user ? [] : effective === "all" ? user.allowed_domains : [effective];
  return { choice: effective, setChoice: update, domains };
}
