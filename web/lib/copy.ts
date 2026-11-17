import type { ErrorKind } from "./contract";

export type Tone = "info" | "danger" | "muted" | "warning";

export const ERROR_UI: Record<ErrorKind, { title: string; tone: Tone }> = {
  clarify: { title: "Bạn muốn xem cụ thể hơn?", tone: "info" },
  unsafe_request: { title: "Chỉ hỗ trợ truy vấn đọc", tone: "danger" },
  out_of_scope: { title: "Ngoài phạm vi dữ liệu", tone: "muted" },
  too_broad: { title: "Câu hỏi quá rộng", tone: "warning" },
  forbidden: { title: "Không có quyền truy cập", tone: "danger" },
  source_unavailable: { title: "Nguồn dữ liệu không sẵn sàng", tone: "warning" },
  grain_check_failed: { title: "Không ghép được dữ liệu", tone: "warning" },
  number_check_failed: { title: "Chưa diễn giải được", tone: "warning" },
  internal: { title: "Đã có lỗi hệ thống", tone: "danger" },
};

export const TONE_CLASS: Record<Tone, { box: string; icon: string }> = {
  info: { box: "border-info/25 bg-info-soft", icon: "text-info" },
  danger: { box: "border-danger/25 bg-danger-soft", icon: "text-danger" },
  muted: { box: "border-border bg-divider", icon: "text-fg-muted" },
  warning: { box: "border-warning/25 bg-warning-soft", icon: "text-warning" },
};

export const LOCK_HINT = {
  awaiting_approval: "Duyệt hoặc hủy kế hoạch trước khi hỏi tiếp",
  busy: "MeshQuery đang xử lý câu hỏi trước…",
};
