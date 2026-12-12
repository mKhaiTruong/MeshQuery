import { ListChecks } from "lucide-react";

/** Vùng phải khi chưa chọn ticket: icon trong ô vuông nền brand nhạt + tiêu đề + mô tả Gate 1 / Gate 2, căn giữa. */
export default function QueueIndex() {
  return (
    <div className="flex flex-1 flex-col items-center justify-center gap-3 px-6 py-16 text-center">
      <span className="inline-flex size-14 items-center justify-center rounded-2xl bg-brand-50 text-brand-700">
        <ListChecks className="size-7" aria-hidden />
      </span>
      <h1 className="mt-1 text-base font-semibold text-fg">Chọn một ticket ở thanh bên để duyệt.</h1>
      <p className="max-w-md text-sm text-fg-muted">
        Gate 1 duyệt kế hoạch + SQL trước khi chạy · Gate 2 duyệt kết quả trước khi gửi Manager.
      </p>
    </div>
  );
}
