import { LayoutGrid } from "lucide-react";
import { EmptyState } from "@/components/common/EmptyState";

export default async function CatalogPage({ searchParams }: { searchParams: Promise<{ table?: string }> }) {
  const { table } = await searchParams;
  return (
    <EmptyState
      icon={LayoutGrid}
      title="05 · Khám phá dữ liệu"
      description="Data Catalog: bảng, cột và định nghĩa chỉ số của từng domain."
      note={table ? `Sẽ mở sẵn bảng: ${table}` : undefined}
    />
  );
}
