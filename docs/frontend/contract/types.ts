/**
 * MeshQuery AI — hợp đồng dữ liệu Frontend ↔ Backend (v0.1, 2026-11-16).
 *
 * - Nguồn chuẩn cho type phía frontend: copy file này vào `web/lib/contract.ts`.
 * - Backend (FastAPI/Pydantic) phải trả JSON đúng các shape dưới đây (snake_case).
 * - Mock trong ./mocks/*.json tuân theo đúng file này.
 * - Giải thích luồng: ../api-contract.md và ../state-machine.md.
 */

/* ───────────────────────── Domain & người dùng ───────────────────────── */

export type DomainId = "car_sales" | "ride_hailing";

export const DOMAINS: Record<DomainId, { label: string; engine: "mysql" | "postgres" }> = {
  car_sales: { label: "Bán ô tô", engine: "mysql" },
  ride_hailing: { label: "Dịch vụ gọi xe", engine: "postgres" },
};

export type Role = "business_manager" | "analyst" | "domain_owner";

export interface User {
  id: string;
  name: string;
  initials: string;
  role: Role;
  role_label: string; // "Business Manager", "Data Analyst", "Domain Owner"
  allowed_domains: DomainId[]; // được truy vấn (RBAC)
  owned_domains: DomainId[]; // chỉ khác rỗng với domain_owner → hiện menu 07
}

export interface DomainStatus {
  domain: DomainId;
  status: "ok" | "degraded" | "down";
  checked_at: string; // ISO 8601
  message?: string;
}

/* ───────────────────────── Tiến trình (stepper) ───────────────────────── */

export type StepId = "intent" | "catalog" | "plan" | "precheck" | "execute" | "merge" | "write";
export type StepStatus = "pending" | "running" | "done" | "failed" | "skipped";

export const STEPS: { id: StepId; label: string; phase: "before_approval" | "after_approval" }[] = [
  { id: "intent", label: "Phân tích câu hỏi", phase: "before_approval" },
  { id: "catalog", label: "Tra cứu danh mục dữ liệu", phase: "before_approval" },
  { id: "plan", label: "Lập kế hoạch truy vấn", phase: "before_approval" },
  { id: "precheck", label: "Kiểm tra quyền & ngân sách", phase: "before_approval" },
  { id: "execute", label: "Chạy truy vấn", phase: "after_approval" },
  { id: "merge", label: "Kiểm tra & ghép dữ liệu", phase: "after_approval" },
  { id: "write", label: "Viết & đối chiếu câu trả lời", phase: "after_approval" },
];

/** ADR-002 (2b): số câu con được chạy. Dùng cho nhãn nút "Chỉ chạy phần được phép (1/2)". */
export const runnableSubQueries = (plan: QueryPlan): SubQuery[] => plan.sub_queries.filter((q) => !q.blocked);

export interface Step {
  id: StepId;
  status: StepStatus;
  detail?: string; // vd "Tìm thấy 2 data product: car_sales.orders, ride_hailing.trips"
  started_at?: string;
  ended_at?: string;
}

/* ───────────────────────── Kế hoạch (02b) ───────────────────────── */

export interface Filter {
  field: string; // "order_date"
  op: "=" | "!=" | ">" | ">=" | "<" | "<=" | "in" | "between";
  value: string | number | (string | number)[];
  label: string; // hiển thị: "Quý II/2026 (01/04 – 30/06)"
}

export interface MetricRef {
  id: string; // "car_sales.revenue"
  label: string; // "Doanh thu bán ô tô"
  definition: string; // lấy từ semantic layer YAML
}

export interface SubQuery {
  id: string; // "sq1"
  domain: DomainId;
  description: string; // "Doanh thu bán ô tô theo tháng × khu vực"
  metrics: MetricRef[];
  filters: Filter[];
  tables: string[]; // ["car_sales.orders", "car_sales.dealers"]
  group_by: string[]; // ["month", "region_code"]
  sql?: string; // OPTIONAL — chỉ có nếu backend sinh SQL trước HITL
  read_only: true;
  /**
   * ADR-002 (2b): có nếu RBAC pre-check chặn câu con này. Câu con bị chặn KHÔNG được chạy khi Approve.
   * Backend không gửi `sql`, và gửi `tables: []`, `filters: []` cho câu con bị chặn (không lộ chi tiết domain chưa được cấp).
   */
  blocked?: SubQueryBlock;
}

export interface SubQueryBlock {
  reason: "forbidden";
  message: string; // "Bạn chưa được cấp quyền domain Bán ô tô"
  audit_id: string; // bản ghi audit "bị từ chối" tạo lúc pre-check
  owner: { domain: DomainId; name: string }; // Domain Owner để liên hệ
}

export interface Budget {
  used: number; // số câu con SẼ CHẠY (không tính câu con bị chặn)
  limit: number; // N
}

export interface QueryPlan {
  plan_id: string;
  version: number; // 1 = bản đầu, mỗi lần Sửa +1 (tối đa 4)
  sub_queries: SubQuery[];
  // null nếu chỉ 1 domain. Nếu còn < 2 domain KHÔNG bị chặn thì join vẫn giữ theo plan gốc,
  // nhưng UI hiện "Không ghép: chỉ còn 1 domain được phép" và backend không join.
  join: { keys: ["month", "region_code"]; type: "full" | "inner" } | null;
  budget: Budget;
  feedback_applied?: string; // góp ý đã dùng để lập bản này
  created_at: string;
}

export const MAX_PLAN_EDITS = 3;

/* ───────────────────────── Kết quả (03) ───────────────────────── */

export interface Column {
  key: string;
  label: string;
  type: "string" | "number" | "date";
  unit?: string; // "tỷ VND"
  domain?: DomainId; // cột thuộc domain nào (để tô màu)
}

export type CellValue = string | number | null;

export interface ResultTable {
  columns: Column[];
  rows: Record<string, CellValue>[];
}

export interface ChartSpec {
  type: "bar" | "line";
  x: string; // key cột trục X
  series: { key: string; label: string; domain?: DomainId }[];
  y_unit?: string;
}

export interface SourceRef {
  domain: DomainId;
  table: string; // "car_sales.orders" → link /catalog?table=car_sales.orders
  label: string;
}

export interface ExecutedQuery {
  sub_query_id: string;
  domain: DomainId;
  sql: string;
  row_count: number;
  duration_ms: number;
}

export interface Highlight {
  label: string;
  value: string; // đã format sẵn: "1.047,1 tỷ"
  domain?: DomainId;
}

export interface Answer {
  text: string; // markdown ngắn; mọi con số đã qua Number check
  highlights: Highlight[];
  chart?: ChartSpec;
  table: ResultTable;
  sources: SourceRef[];
  metric_definitions: MetricRef[];
  queries: ExecutedQuery[];
  data_as_of: string; // thời điểm lấy dữ liệu
  from_cache: boolean;
  warnings?: string[]; // vd Data quality: "Khu vực DN chỉ có dữ liệu ở 1 domain"
  skipped_domains?: DomainId[]; // ADR-002 (2b): domain bị pre-check chặn, đã bỏ qua khi chạy → banner ở 03
}

/* ───────────────────────── Lỗi (04) ───────────────────────── */

export interface Suggestion {
  label: string; // text trên chip
  prompt: string; // câu hỏi gửi đi khi bấm chip
}

export interface RawResult {
  domain: DomainId;
  table: ResultTable;
  sql: string;
  source: SourceRef;
}

export type TurnError =
  | { kind: "unsafe_request"; message: string }
  | { kind: "clarify"; message: string; options: Suggestion[] }
  | { kind: "out_of_scope"; message: string; supported_domains: DomainId[]; suggestions: Suggestion[] }
  | { kind: "too_broad"; message: string; budget: Budget; suggestions: Suggestion[] }
  | {
      kind: "forbidden";
      message: string;
      forbidden_domains: DomainId[];
      audit_id: string;
      owners: { domain: DomainId; name: string }[];
    }
  | { kind: "source_unavailable"; message: string; unavailable_domains: DomainId[]; partial_results: RawResult[] }
  | { kind: "grain_check_failed"; message: string; attempts: number; raw_results: RawResult[] }
  | { kind: "number_check_failed"; message: string; raw_results: RawResult[] }
  | { kind: "internal"; message: string; trace_id?: string };

export type ErrorKind = TurnError["kind"];

/* ───────────────────────── Lượt hỏi & hội thoại ───────────────────────── */

export type TurnStatus = "processing" | "awaiting_approval" | "running" | "done" | "cancelled" | "error";

export interface Turn {
  turn_id: string;
  session_id: string;
  question: string;
  domains: DomainId[]; // domain user chọn ở dropdown (đã quy đổi "Tất cả")
  status: TurnStatus;
  steps: Step[]; // luôn đủ 7 phần tử, đúng thứ tự STEPS
  plan?: QueryPlan; // có từ awaiting_approval trở đi (nếu đã lập được)
  decision?: { action: PlanAction; feedback?: string; at: string }; // quyết định cuối cùng
  edits_used: number; // 0..MAX_PLAN_EDITS
  answer?: Answer; // status = done
  error?: TurnError; // status = error
  feedback?: { rating: "up" | "down"; comment?: string };
  created_at: string;
  updated_at: string;
}

export interface Conversation {
  session_id: string;
  title: string;
  turns: Turn[];
  created_at: string;
  updated_at: string;
}

export interface ConversationSummary {
  session_id: string;
  title: string;
  last_status: TurnStatus; // "awaiting_approval" → badge "Chờ duyệt" ở sidebar
  updated_at: string;
}

/* ───────────────────────── Request / Response ───────────────────────── */

export interface ChatRequest {
  message: string; // 1..5000 ký tự
  session_id?: string; // bỏ trống → backend tạo session mới
  domains: DomainId[];
}

export type PlanAction = "approve" | "edit" | "reject";

export interface ResumeRequest {
  session_id: string;
  turn_id: string;
  plan_id: string;
  plan_version: number; // chống duyệt nhầm bản cũ → 409 plan_stale
  action: PlanAction;
  feedback?: string; // bắt buộc khi action = "edit", ≤ 500 ký tự
}

export interface FeedbackRequest {
  rating: "up" | "down";
  comment?: string;
}

/** Response của POST /chat và POST /chat/resume (chế độ không stream) = snapshot Turn. */
export type ChatResponse = Turn;

/** Sự kiện SSE (chế độ stream). Luồng luôn kết thúc bằng 1 sự kiện "turn". */
export type AgentEvent =
  | { type: "step"; turn_id: string; step: Step }
  | { type: "turn"; turn: Turn };

export type ApiErrorCode =
  | "plan_stale" // 409 — plan_id/version không khớp hoặc state đã mất
  | "turn_not_awaiting" // 409 — resume khi turn không ở awaiting_approval
  | "edit_limit_reached" // 422 — quá MAX_PLAN_EDITS
  | "validation" // 422
  | "unauthorized" // 401
  | "internal"; // 500

export interface ApiError {
  error: { code: ApiErrorCode; message: string };
}
