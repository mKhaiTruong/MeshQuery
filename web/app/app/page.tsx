"use client";
/** Cửa vào từ trang giới thiệu: chưa đăng nhập → màn đăng nhập, xong → màn của vai đó (/manager hoặc /analyst). */
import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { LoginGate } from "@/components/auth/LoginGate";
import { useDemoUser } from "@/hooks/useDemoUser";
import { homePath } from "@/lib/demo-users";

export default function AppEntry() {
  return (
    <LoginGate>
      <GoHome />
    </LoginGate>
  );
}

function GoHome() {
  const { user } = useDemoUser();
  const router = useRouter();
  useEffect(() => {
    if (user) router.replace(homePath(user));
  }, [user, router]);
  return null;
}
