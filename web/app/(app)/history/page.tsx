import { History } from "lucide-react";
import { EmptyState } from "@/components/common/EmptyState";

export default function HistoryPage() {
  return (
    <EmptyState
      icon={History}
      title="06 · Lịch sử truy vấn"
      description="Danh sách câu hỏi đã hỏi, mở lại hoặc chạy lại (qua cache, tính vào query budget). Tạm thời dùng mục GẦN ĐÂY ở sidebar."
    />
  );
}
