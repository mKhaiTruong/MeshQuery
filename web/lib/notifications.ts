"use client";
import { useEffect, useMemo, useSyncExternalStore } from "react";
import type { Role, TicketView } from "./contract";
import type { Tone } from "./copy";
import { domainLabel } from "./copy";
import { managerTicketHref } from "./ticket-selectors";

/**
 * Thông báo ở chuông sidebar, tính hoàn toàn từ danh sách ticket đang có (useTickets), không gọi API mới.
 * "Đã xem" lưu trên trình duyệt theo vai: key `notifications_seen_<vai>` = { ticket_id: dấu trạng thái đã thấy }.
 * Dấu = `status:số câu làm rõ` → ticket đổi trạng thái hoặc có thêm vòng làm rõ thì thành chưa xem lại.
 * Chưa có key (lần đầu chạy) → mọi ticket hiện tại là chưa xem (demo có số). Reset demo: xoá 2 key này trong localStorage.
 */

/** Loại thông báo: quyết định icon, màu (theo trạng thái) và tab. */
export type NotificationKind = "published" | "rejected" | "failed" | "gate1" | "gate2" | "reply";

export type Notification = {
  id: string;
  /** Dấu trạng thái: khác dấu đã lưu → chưa xem. */
  sig: string;
  kind: NotificationKind;
  /** Tab chứa thông báo (ngoài "Tất cả"). */
  tab: string;
  /** Màu theo trạng thái ticket (STATUS_DOT / STATUS_COLORS). */
  tone: Tone;
  title: string;
  question: string;
  /** Mã ngắn hiện trên thẻ (8 ký tự đầu ticket_id). */
  code: string;
  /** Người gửi (Analyst xem ticket của Manager); Manager xem ticket của mình → không có. */
  sender?: string;
  domains?: string;
  /** ISO-8601 lúc ticket vào trạng thái hiện tại (updated_at), mới nhất trước. */
  time: string;
  /** Nhãn nút trong thẻ (chỉ điều hướng). */
  action: string;
  href: string;
};

export type NotificationItem = Notification & { seen: boolean };

/** Tab của drawer theo vai ("all" luôn đứng đầu). */
export const NOTIFICATION_TABS: Record<Role, { id: string; label: string }[]> = {
  manager: [
    { id: "all", label: "Tất cả" },
    { id: "result", label: "Kết quả" },
    { id: "update", label: "Cập nhật" },
  ],
  analyst: [
    { id: "all", label: "Tất cả" },
    { id: "plan", label: "Chờ duyệt kế hoạch" },
    { id: "report", label: "Chờ duyệt báo cáo" },
    { id: "reply", label: "Manager phản hồi" },
  ],
};

/** Footer drawer: "Mở toàn bộ ticket". */
export const ALL_TICKETS_HREF: Record<Role, string> = { manager: "/tickets", analyst: "/queue" };

const key = (role: Role) => `notifications_seen_${role}`;
type Seen = Record<string, string>;

const read = (role: Role): Seen => {
  try {
    return JSON.parse(localStorage.getItem(key(role)) ?? "{}");
  } catch {
    return {};
  }
};
const EMPTY: Seen = {};
let state: Partial<Record<Role, Seen>> = {};
const listeners = new Set<() => void>();
const snapshot = (role: Role) => {
  if (typeof window === "undefined") return EMPTY;
  return (state[role] ??= read(role));
};

function syncSeen(event: StorageEvent) {
  if (event.storageArea !== window.localStorage) return;
  const roles = (["manager", "analyst"] as const).filter((role) => event.key === null || event.key === key(role));
  if (!roles.length) return;
  for (const role of roles) state[role] = read(role);
  listeners.forEach((listener) => listener());
}

function subscribe(listener: () => void) {
  if (!listeners.size) window.addEventListener("storage", syncSeen);
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
    if (!listeners.size) window.removeEventListener("storage", syncSeen);
  };
}

/** Đánh dấu đã xem (ghi đè dấu hiện tại của từng ticket). */
export function markSeen(role: Role, items: Pick<Notification, "id" | "sig">[]) {
  if (!items.length) return;
  const next = { ...read(role) }; // tab khác có thể vừa ghi
  for (const n of items) next[n.id] = n.sig;
  state = { ...state, [role]: next };
  try {
    localStorage.setItem(key(role), JSON.stringify(next));
  } catch {}
  listeners.forEach((l) => l());
}

const sigOf = (v: TicketView) => `${v.ticket.status}:${v.clarifications?.length ?? 0}`;
const base = (v: TicketView) => ({
  id: v.ticket.ticket_id,
  sig: sigOf(v),
  question: v.ticket.question,
  code: v.ticket.ticket_id.slice(0, 8).toUpperCase(),
  time: v.ticket.updated_at || v.ticket.created_at,
  domains: v.plan?.domains?.length ? v.plan.domains.map(domainLabel).join(", ") : undefined,
});

/** Manager: ticket của mình có kết quả / bị từ chối / lỗi (không báo "cần làm rõ": Manager xử lý ngay ở màn gửi). */
const MANAGER: Partial<Record<TicketView["ticket"]["status"], Pick<Notification, "kind" | "tab" | "tone" | "title" | "action">>> = {
  published: { kind: "published", tab: "result", tone: "published", title: "Báo cáo đã sẵn sàng", action: "Xem báo cáo" },
  rejected: { kind: "rejected", tab: "update", tone: "closed", title: "Analyst đã từ chối", action: "Xem chi tiết" },
  failed: { kind: "failed", tab: "update", tone: "failed", title: "Xử lý lỗi", action: "Xem chi tiết" },
};

export function managerNotifications(xs: TicketView[]): Notification[] {
  return xs.flatMap((v) => {
    const m = MANAGER[v.ticket.status];
    const href = managerTicketHref(v.ticket);
    return m && href ? [{ ...base(v), ...m, href }] : [];
  });
}

/** Analyst: ticket vào Gate 1 (mới, hoặc Manager vừa trả lời làm rõ / xác nhận đề xuất) và Gate 2. */
export function analystNotifications(xs: TicketView[]): Notification[] {
  return xs.flatMap((v): Notification[] => {
    const b = { ...base(v), sender: v.ticket.created_by, action: "Mở để duyệt", href: `/queue/${v.ticket.ticket_id}` };
    if (v.ticket.status === "awaiting_report_review") return [{ ...b, kind: "gate2", tab: "report", tone: "gate2", title: "Báo cáo chờ duyệt" }];
    if (v.ticket.status !== "awaiting_plan_approval") return [];
    const cs = v.clarifications ?? [];
    const last = cs[cs.length - 1];
    if (!last) return [{ ...b, kind: "gate1", tab: "plan", tone: "gate1", title: "Ticket mới chờ duyệt kế hoạch" }];
    const title = last.startsWith("Xác nhận:") ? "Manager đã xác nhận đề xuất" : "Manager đã trả lời làm rõ";
    return [{ ...b, kind: "reply", tab: "reply", tone: "gate1", title }];
  });
}

/**
 * Mọi thông báo của vai kèm cờ đã xem (mới nhất trước); badge đếm mục `!seen`.
 * Ticket đang mở (`currentId`) → tự đánh dấu đã xem, nên mở ticket từ sidebar hay từ thông báo đều tính là đã xem.
 */
export function useNotifications(role: Role, all: Notification[], currentId?: string): NotificationItem[] {
  const seen = useSyncExternalStore(
    subscribe,
    () => snapshot(role),
    () => EMPTY,
  );
  const items = useMemo(
    () =>
      all
        .map((n) => ({ ...n, seen: seen[n.id] === n.sig }))
        .sort((a, b) => (Date.parse(b.time) || 0) - (Date.parse(a.time) || 0) || b.id.localeCompare(a.id)),
    [all, seen],
  );
  const open = currentId ? items.find((n) => n.id === currentId && !n.seen) : undefined;
  const openId = open?.id;
  const openSig = open?.sig;
  useEffect(() => {
    if (openId && openSig) markSeen(role, [{ id: openId, sig: openSig }]);
  }, [role, openId, openSig]);
  return items;
}

/* ───────────── Thời gian tương đối ───────────── */

const MIN = 60_000;
const HOUR = 60 * MIN;
const DAY = 24 * HOUR;

/** Khoảng thời gian gọn: "5 phút", "2 giờ 15 phút", "3 ngày 4 giờ". */
function span(ms: number): string {
  if (ms < HOUR) return `${Math.max(1, Math.floor(ms / MIN))} phút`;
  if (ms < DAY) {
    const h = Math.floor(ms / HOUR);
    const m = Math.floor((ms % HOUR) / MIN);
    return m ? `${h} giờ ${m} phút` : `${h} giờ`;
  }
  const d = Math.floor(ms / DAY);
  const h = Math.floor((ms % DAY) / HOUR);
  return h ? `${d} ngày ${h} giờ` : `${d} ngày`;
}

/** Manager: "Vừa xong" / "5 phút trước" / "2 giờ trước" / "3 ngày trước". */
export function timeAgo(iso: string, now: number): string {
  const ms = now - Date.parse(iso);
  if (!Number.isFinite(ms)) return iso;
  if (ms < MIN) return "Vừa xong";
  if (ms < HOUR) return `${Math.floor(ms / MIN)} phút trước`;
  if (ms < DAY) return `${Math.floor(ms / HOUR)} giờ trước`;
  return `${Math.floor(ms / DAY)} ngày trước`;
}

/** Analyst: "Đã chờ 2 giờ 15 phút" (từ lúc ticket vào trạng thái hiện tại). */
export function waitedFor(iso: string, now: number): string {
  const ms = now - Date.parse(iso);
  if (!Number.isFinite(ms)) return iso;
  return ms < MIN ? "Vừa vào hàng đợi" : `Đã chờ ${span(ms)}`;
}
