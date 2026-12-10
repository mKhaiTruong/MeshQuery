import type { Side } from "driver.js";

export type TourRole = "manager" | "analyst";

/** Một bước tour: trỏ vào phần tử có `data-tour="<target>"`. `sidebar`: nằm trong sidebar → bỏ qua khi sidebar đang thu gọn. */
export type TourStep = {
  target: string;
  title: string;
  description: string;
  side?: Side;
  sidebar?: boolean;
};

/** Đã xem xong (Hoàn tất / Bỏ qua / Esc) → "true", không tự chạy lại. Nút "?" ở sidebar vẫn chạy lại được. */
export const tourKey = (role: TourRole) => `has_completed_onboarding_tour_${role}`;

/**
 * Bước nào chưa có trên màn hiện tại (vd tab báo cáo khi chưa mở báo cáo, Gate 1 khi chưa mở ticket) thì tự bỏ qua
 * → mỗi màn chỉ hiện các bước liên quan.
 */
export const TOUR_STEPS: Record<TourRole, TourStep[]> = {
  manager: [
    { target: "ask-input", title: "Hỏi bằng ngôn ngữ tự nhiên", description: "Gõ câu hỏi về số liệu, Analyst kiểm duyệt rồi gửi báo cáo cho bạn.", side: "bottom" },
    { target: "recent-groups", title: "Theo dõi theo trạng thái", description: "Ticket gần đây được chia nhóm theo tiến độ, bấm để mở ngay.", side: "right", sidebar: true },
    { target: "my-tickets", title: "Ticket của tôi", description: "Bảng mọi câu hỏi đã gửi, kèm ghi chú của Analyst và báo cáo đã duyệt.", side: "right" },
    { target: "part-tabs", title: "Đọc báo cáo theo phần", description: "Chuyển giữa Dashboard, Bảng chi tiết và Toàn bộ.", side: "bottom" },
  ],
  analyst: [
    { target: "queue-list", title: "Hàng đợi chờ duyệt", description: "Ticket cần xử lý chia theo Gate 1, Gate 2, Lỗi…, tìm và lọc ngay phía trên.", side: "right", sidebar: true },
    { target: "plan-summary", title: "Tóm tắt kế hoạch", description: "Đọc nhanh hệ thống định truy vấn gì trước khi cho chạy.", side: "bottom" },
    { target: "part-tabs", title: "Duyệt từng phần", description: "Chuyển giữa các phần của Gate để kiểm từng phần một.", side: "bottom" },
    { target: "gate-actions", title: "Quyết định của bạn", description: "Duyệt, Yêu cầu sửa kèm góp ý, hoặc Từ chối kèm lý do.", side: "top" },
  ],
};
