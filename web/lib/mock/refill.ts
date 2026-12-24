/** Mock: hàng Gate 1 trống thì treo bộ câu mới, để chơi thử /analyst bao nhiêu vòng cũng được (Khuê 2026-12-24: "ko có nên ko
 *  check đc"). Mỗi câu ra 1 kiểu bàn khác nhau; câu đầu là câu có nhận định AI ở Gate 2. */
import type { DemoUser, TicketCreate } from "../contract";
import { engine, pickScenario } from "./engine";

const MANAGER: DemoUser = { id: "mgr_01", role: "manager", label: "", domains: [] };
export const QUESTIONS: TicketCreate[] = [
  { question: "Tháng 10/2026, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp?", priority: "high" }, // 4 thẻ + nhận định AI
  { question: "ROAS tháng 11/2026 theo campaign, chỉ tính đơn từ 500k trở lên" }, // AI viết SQL
  { question: "ROAS tháng 11/2026 so với tháng 10/2026 theo campaign" },
  { question: "Xu hướng chi phí quảng cáo từ tháng 8 đến tháng 11/2026" },
  { question: "Top 3 campaign có ROAS cao nhất tháng 11/2026" },
  { question: "Lọc chiến dịch có chi phí từ 250 triệu trong tháng 10/2026" },
];

export function refillGate1(user: DemoUser | null): void {
  if (user?.role !== "analyst" || engine.listTickets(user, "awaiting_plan_approval").length) return;
  try {
    for (const q of QUESTIONS) engine.createTicket(MANAGER, q, pickScenario(q.question)); // chỉ rõ kịch bản = luôn qua Gate 1, kể cả câu đã duyệt
  } catch {
    // Dev panel đang giả lập hết lượt LLM → để hàng trống.
  }
}
