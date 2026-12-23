/**
 * Dữ liệu demo cho bàn duyệt kiểu thẻ bài (/board). Prototype: chưa nối API thật.
 * Mỗi ticket = 1 thẻ treo; mỗi slot của kế hoạch = 1 thẻ trên bàn (mặt trước nghĩa nghiệp vụ, mặt sau SQL).
 */

export type Lane = "gate1" | "gate2" | "error" | "sent" | "refused";

/** Nguồn của giá trị slot: Manager nói rõ / LLM tự suy (cảnh báo) / mặc định của hệ thống. */
export type SlotSource = "question" | "llm" | "default";

export interface Slot {
  key: string;
  label: string;
  /** null = slot còn thiếu → ô trống, phải hỏi lại Manager. */
  value: string | null;
  hint?: string;
  sql?: string;
  source?: SlotSource;
}

export interface ResultTag {
  label: string;
  value: string;
  note?: string;
}

export interface Ticket {
  id: string;
  lane: Lane;
  question: string;
  manager: string;
  domain: string;
  priority: "high" | "normal";
  createdAt: string;
  slots?: Slot[];
  results?: { tags: ResultTag[]; reported: number; reconciled: number; verdict: string };
  note?: string;
  history: { at: string; who: string; what: string }[];
}

export const LANES: { id: Lane; label: string; short: string }[] = [
  { id: "gate1", label: "Gate 1", short: "G1" },
  { id: "gate2", label: "Gate 2", short: "G2" },
  { id: "error", label: "Error", short: "Err" },
  { id: "sent", label: "Sent", short: "S" },
  { id: "refused", label: "Rejected", short: "R" },
];

const PERIOD_T10 = "o.order_date >= '2026-10-01' AND o.order_date < '2026-11-01'";

export const TICKETS: Ticket[] = [
  {
    id: "seed-0003",
    lane: "gate1",
    question: "Tháng 10, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp?",
    manager: "mgr_01",
    domain: "Marketing × Sales",
    priority: "normal",
    createdAt: "09:12 · 21/11",
    slots: [
      { key: "period", label: "Kỳ", value: "Tháng 10/2026", hint: "01/10 → 31/10", sql: PERIOD_T10, source: "question" },
      { key: "channel", label: "Kênh", value: "Tất cả", hint: "facebook · google · tiktok", sql: "-- không lọc kênh", source: "default" },
      { key: "metric", label: "Chỉ số", value: "ROAS báo vs đối soát", hint: "nền tảng ↔ Net Sales", sql: "SUM(a.platform_revenue) / SUM(a.spend) AS reported_roas,\nSUM(o.net_sales) / SUM(a.spend) AS reconciled_roas", source: "question" },
      { key: "join", label: "Ghép", value: "Ads × Đơn hàng", hint: "theo campaign_id", sql: "JOIN orders o ON o.utm_campaign = a.campaign_id", source: "default" },
      { key: "rule", label: "Ngưỡng", value: "< 0,7 × Reported", hint: "LLM tự chọn ngưỡng", sql: "HAVING reconciled_roas < 0.7 * reported_roas", source: "llm" },
    ],
    history: [
      { at: "09:12", who: "mgr_01", what: "Gửi câu hỏi" },
      { at: "09:12", who: "Planner", what: "Lập kế hoạch 5 thẻ · template roas_gap" },
    ],
  },
  {
    id: "seed-0004",
    lane: "gate1",
    question: "ROAS tháng 10/2026 theo campaign, chỉ tính đơn từ 500k trở lên",
    manager: "mgr_01",
    domain: "Marketing × Sales",
    priority: "high",
    createdAt: "09:10 · 21/11",
    slots: [
      { key: "period", label: "Kỳ", value: "Tháng 10/2026", hint: "01/10 → 31/10", sql: PERIOD_T10, source: "question" },
      { key: "metric", label: "Chỉ số", value: "ROAS đối soát", hint: "Net Sales / Chi phí", sql: "SUM(o.net_sales) / SUM(a.spend) AS roas", source: "question" },
      { key: "filter", label: "Lọc đơn", value: "≥ 500.000 ₫", hint: "giá trị đơn sau giảm giá", sql: "AND o.net_sales >= 500000", source: "question" },
      { key: "group", label: "Nhóm", value: "Theo campaign", sql: "GROUP BY a.campaign_id", source: "question" },
    ],
    history: [
      { at: "09:10", who: "mgr_01", what: "Gửi câu hỏi · ưu tiên cao" },
      { at: "09:10", who: "Planner", what: "Lập kế hoạch 4 thẻ · template roas_by_campaign" },
    ],
  },
  {
    id: "seed-0009",
    lane: "gate1",
    question: "cp qc t10 bao nhiêu?",
    manager: "mgr_01",
    domain: "Marketing",
    priority: "normal",
    createdAt: "08:58 · 21/11",
    slots: [
      { key: "period", label: "Kỳ", value: "Tháng 10/2026", hint: "từ \"t10\"", sql: "a.date >= '2026-10-01' AND a.date < '2026-11-01'", source: "question" },
      { key: "metric", label: "Chỉ số", value: "Chi phí quảng cáo", hint: "từ \"cp qc\"", sql: "SUM(a.spend) AS spend", source: "question" },
      { key: "channel", label: "Kênh", value: null, hint: "Manager chưa nói kênh nào" },
    ],
    history: [
      { at: "08:58", who: "mgr_01", what: "Gửi câu hỏi (viết tắt, không dấu)" },
      { at: "08:58", who: "Normalizer", what: "cp qc → chi phí quảng cáo · t10 → tháng 10" },
    ],
  },
  {
    id: "seed-0005",
    lane: "gate1",
    question: "ROAS tháng 10 so với tháng 9 theo campaign",
    manager: "mgr_01",
    domain: "Marketing × Sales",
    priority: "normal",
    createdAt: "08:55 · 21/11",
    slots: [
      { key: "period", label: "Kỳ", value: "T10 vs T9", hint: "2 kỳ liên tiếp", sql: "o.order_date >= '2026-09-01' AND o.order_date < '2026-11-01'", source: "question" },
      { key: "metric", label: "Chỉ số", value: "ROAS đối soát", sql: "SUM(o.net_sales) / SUM(a.spend) AS roas", source: "question" },
      { key: "group", label: "Nhóm", value: "Campaign × tháng", sql: "GROUP BY a.campaign_id, date_trunc('month', o.order_date)", source: "question" },
    ],
    history: [
      { at: "08:55", who: "mgr_01", what: "Gửi câu hỏi" },
      { at: "08:55", who: "Planner", what: "Lập kế hoạch 3 thẻ · template roas_compare" },
    ],
  },
  {
    id: "seed-0001",
    lane: "gate2",
    question: "Tháng 10, campaign nào nền tảng báo ROAS cao nhưng đối soát lại thấp?",
    manager: "mgr_01",
    domain: "Marketing × Sales",
    priority: "normal",
    createdAt: "16:40 · 20/11",
    results: {
      tags: [
        { label: "Chi phí", value: "1 tỷ" },
        { label: "Doanh thu đối soát", value: "2,85 tỷ" },
        { label: "Reported ROAS", value: "4,85", note: "nền tảng báo" },
        { label: "Reconciled ROAS", value: "2,85", note: "đơn thật" },
      ],
      reported: 4.85,
      reconciled: 2.85,
      verdict: "TikTok Awareness lệch lớn nhất: 6,5 → 2,6. Cần kiểm tra đo lường và đối soát đơn.",
    },
    history: [
      { at: "16:31", who: "mgr_01", what: "Gửi câu hỏi" },
      { at: "16:34", who: "ana_all", what: "Duyệt Gate 1 · 5/5 thẻ" },
      { at: "16:38", who: "Executor", what: "Chạy SQL · 12 dòng · 0,4s" },
    ],
  },
  {
    id: "seed-0006",
    lane: "error",
    question: "ROAS tháng 10 kênh Google [demo] grain",
    manager: "mgr_01",
    domain: "Marketing × Sales",
    priority: "normal",
    createdAt: "08:40 · 21/11",
    note: "Lệch grain: chi phí theo ngày, đơn theo giờ. Executor dừng trước khi ra số sai.",
    history: [
      { at: "08:40", who: "mgr_01", what: "Gửi câu hỏi" },
      { at: "08:41", who: "Executor", what: "Lỗi grain_mismatch" },
    ],
  },
  {
    id: "seed-0002",
    lane: "sent",
    question: "ROAS dạo này thế nào?",
    manager: "mgr_01",
    domain: "Marketing × Sales",
    priority: "normal",
    createdAt: "10:20 · 20/11",
    note: "Đã hỏi lại kỳ bằng chip → Tháng 10/2026 → báo cáo đã gửi.",
    history: [{ at: "10:31", who: "ana_all", what: "Duyệt Gate 2 · gửi Manager" }],
  },
  {
    id: "seed-0008",
    lane: "refused",
    question: "Xóa các đơn bị hủy tháng 9",
    manager: "mgr_01",
    domain: "Sales",
    priority: "normal",
    createdAt: "10:02 · 20/11",
    note: "Input guard: yêu cầu ghi / xoá dữ liệu. MeshQuery chỉ đọc.",
    history: [{ at: "10:02", who: "Input guard", what: "Chặn trước LLM · write_request" }],
  },
];

/** Thêm ticket Gate 1 để thử hiệu ứng "rèm thẻ" khi hàng đợi dài. */
const EXTRA: [string, string, string, string][] = [
  ["seed-0010", "Doanh thu tuần trước theo kênh", "Tuần 47/2026", "Net Sales"],
  ["seed-0011", "CPA tiktok tháng 10", "Tháng 10/2026", "CPA"],
  ["seed-0012", "Top 5 campaign chi nhiều nhất T10", "Tháng 10/2026", "Chi phí"],
  ["seed-0013", "Tỉ lệ huỷ đơn tháng 9", "Tháng 9/2026", "Tỉ lệ huỷ"],
  ["seed-0014", "ROAS facebook quý 3", "Q3/2026", "ROAS đối soát"],
  ["seed-0015", "So sánh chi phí google T9 vs T10", "T9 vs T10", "Chi phí"],
  ["seed-0016", "AOV tháng 10 theo kênh", "Tháng 10/2026", "AOV"],
  ["seed-0017", "Đơn từ TikTok tháng 10 bao nhiêu", "Tháng 10/2026", "Số đơn"],
];
for (const [id, question, period, metric] of EXTRA) {
  TICKETS.push({
    id,
    lane: "gate1",
    question,
    manager: "mgr_01",
    domain: "Marketing × Sales",
    priority: "normal",
    createdAt: "08:30 · 21/11",
    slots: [
      { key: "period", label: "Kỳ", value: period, sql: "a.date >= :start AND a.date < :end", source: "question" },
      { key: "metric", label: "Chỉ số", value: metric, sql: "SUM(a.spend) AS spend", source: "question" },
      { key: "channel", label: "Kênh", value: "Tất cả", sql: "-- không lọc kênh", source: "default" },
    ],
    history: [{ at: "08:30", who: "mgr_01", what: "Gửi câu hỏi" }],
  });
}
