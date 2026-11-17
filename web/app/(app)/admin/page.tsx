"use client";
import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { ShieldCheck } from "lucide-react";
import { EmptyState } from "@/components/common/EmptyState";
import { useCurrentUser } from "@/hooks/useCurrentUser";

export default function AdminPage() {
  const { user } = useCurrentUser();
  const router = useRouter();
  useEffect(() => {
    if (user && user.owned_domains.length === 0) router.replace("/");
  }, [user, router]);
  if (!user || user.owned_domains.length === 0) return null;
  return (
    <EmptyState
      icon={ShieldCheck}
      title="07 · Quản trị domain"
      description="Catalog & định nghĩa chỉ số, Access policy, Audit log (chỉ xem; thay đổi qua PR sửa YAML)."
      note={`Domain của bạn: ${user.owned_domains.join(", ")}`}
    />
  );
}
