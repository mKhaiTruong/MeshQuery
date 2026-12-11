import type { Side } from "driver.js";

export type TourRole = "manager" | "analyst";

/**
 * Một bước tour: trỏ vào phần tử có `data-tour="<target>"`.
 * - `sidebar`: nằm trong sidebar → bỏ qua khi sidebar đang thu gọn (chuông hiện cả ở rail nên không cần cờ này).
 * - `group`: các bước cùng nhóm thay thế nhau → chỉ lấy bước đầu tiên có trên màn.
 * - `fallback`: chỉ dùng khi các bước chính có trên màn chưa đủ MAX_TOUR_STEPS.
 */
export type TourStep = {
  target: string;
  title: string;
  description: string;
  side?: Side;
  sidebar?: boolean;
  group?: string;
  fallback?: boolean;
};

/** Tối đa số bước mỗi lần chạy. */
export const MAX_TOUR_STEPS = 4;

/**
 * Đã xem xong (Hoàn tất / Bỏ qua / Esc) → "true", không tự chạy lại. Nút "?" ở sidebar vẫn chạy lại được.
 * v2: tour theo sidebar mới (Trạng thái / Gần đây / chuông). v3: Analyst bỏ "Tìm ticket", thêm "Nội dung từng phần".
 * v4: Manager bỏ "Ticket của tôi", thêm "Nội dung từng phần" → người đã xem bản cũ thấy lại 1 lần.
 * v5 (chỉ Manager): thêm "Nghe lời diễn giải". Analyst giữ v4 (tour của Analyst không đổi → không hiện lại).
 */
const TOUR_VERSION: Record<TourRole, number> = { manager: 5, analyst: 4 };
export const tourKey = (role: TourRole) => `has_completed_onboarding_tour_v${TOUR_VERSION[role]}_${role}`;

/**
 * Bước nào chưa có trên màn hiện tại (vd tab báo cáo khi chưa mở báo cáo, Gate 1 khi chưa mở ticket) thì tự bỏ qua
 * → mỗi màn chỉ hiện các bước liên quan.
 */
export const TOUR_STEPS: Record<TourRole, TourStep[]> = {
  manager: [
    // fallback: chỉ lấy khi các bước còn lại chưa đủ 4 → nếu cả 5 cùng có trên màn thì ưu tiên part-tabs + part-content.
    { target: "ask-input", title: "Hỏi bằng ngôn ngữ tự nhiên", description: "Gõ câu hỏi về số liệu, Analyst kiểm duyệt rồi gửi báo cáo cho bạn.", side: "bottom", fallback: true },
    { target: "status-groups", title: "Theo dõi theo trạng thái", description: "Ticket chia theo trạng thái, bấm từng dòng để mở danh sách.", side: "right", sidebar: true },
    { target: "notifications", title: "Thông báo", description: "Báo khi có kết quả hoặc ticket bị từ chối.", side: "right" },
    // Nút Nghe ở "Lời diễn giải" (màn báo cáo đã gửi; chỉ có khi đang rảnh và trình duyệt đọc được).
    {
      target: "read-aloud",
      title: "Nghe lời diễn giải",
      description:
        "Bấm Nghe để AI đọc lời diễn giải: câu đang đọc được tô sáng, biểu đồ liên quan được làm nổi. Chọn được tốc độ, bấm vào một câu để nghe từ câu đó, phím K để nghe / tạm dừng.",
      side: "bottom",
    },
    { target: "part-tabs", title: "Đọc báo cáo theo phần", description: "Chuyển giữa Dashboard, Bảng chi tiết và Toàn bộ.", side: "bottom" },
    // Khung nội dung dưới thanh tab ở màn kết quả (cùng id "part-content" với Analyst).
    { target: "part-content", title: "Nội dung từng phần", description: "Bấm tab ở trên để xem số liệu, biểu đồ và bảng tại đây.", side: "top" },
  ],
  analyst: [
    { target: "status-groups", title: "Hàng đợi theo Gate", description: "Ticket chia theo Gate 1, Gate 2, Lỗi…, bấm để mở.", side: "right", sidebar: true },
    // Gate 1 có tóm tắt kế hoạch → dùng nó; màn khác (Gate 2) → tab phần.
    { target: "plan-summary", title: "Tóm tắt kế hoạch", description: "Đọc nhanh hệ thống định truy vấn gì trước khi cho chạy.", side: "bottom", group: "gate-overview" },
    { target: "part-tabs", title: "Duyệt từng phần", description: "Chuyển giữa các phần của Gate để kiểm từng phần một.", side: "bottom", group: "gate-overview" },
    // Khung nội dung dưới thanh tab (Gate 1 / Gate 2), thường cao gần hết màn → popover phía trên, driver tự cuộn tới.
    { target: "part-content", title: "Nội dung từng phần", description: "Bấm tab ở trên để xem chi tiết từng phần tại đây trước khi duyệt.", side: "top" },
    { target: "gate-actions", title: "Quyết định của bạn", description: "Duyệt, Yêu cầu sửa kèm góp ý, hoặc Từ chối kèm lý do.", side: "top" },
  ],
};
