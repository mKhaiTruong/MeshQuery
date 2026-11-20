import { ListChecks } from "lucide-react";
import { EmptyState } from "@/components/ui";

export default function QueueIndex() {
  return (
    <EmptyState icon={<ListChecks className="size-8" />} title="Chọn một ticket bên trái để duyệt.">
      Gate 1 duyệt kế hoạch + SQL trước khi chạy · Gate 2 duyệt kết quả trước khi gửi Manager.
    </EmptyState>
  );
}
