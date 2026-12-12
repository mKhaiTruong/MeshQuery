"use client";
import { useEffect, useId, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { ChevronsUp, Lock, RefreshCw, Search, X } from "lucide-react";
import type { TicketStatus, TicketView } from "@/lib/contract";
import type { Tone } from "@/lib/copy";
import { useTickets } from "@/hooks/tickets";
import { useDemoUser } from "@/hooks/useDemoUser";
import { useForbidden } from "@/lib/forbidden";
import { normalizeVi } from "@/lib/format";
import { reachedAnalyst } from "@/lib/ticket-selectors";
import { cn } from "@/lib/cn";
import { Skeleton } from "@/components/ui";
import { useTicketTip } from "@/components/shell/SidebarTicket";
import { RailTooltip } from "@/components/shell/RailTooltip";
import { NotificationBell } from "@/components/shell/NotificationBell";
import {
  FOCUS_IN,
  RailDivider,
  RailStatusButton,
  SectionDivider,
  SectionLabel,
  StatusAccordion,
  StatusIcon,
  newestFirst,
  statusLayout,
  ticketRowClass,
  useStatusAccordion,
  type StatusGroup,
} from "@/components/shell/StatusSections";
import { analystNotifications, useNotifications } from "@/lib/notifications";
import { QueueSearch } from "./QueueSearch";
import { STATUS_DOT } from "@/lib/status-colors";

/**
 * Nhóm hàng đợi Analyst (theo `ticket.status`), theo thứ tự hiện. Icon / màu chung với Manager và thẻ thông báo
 * (STATUS_ICON / STATUS_COLORS theo tone): Gate 1 ClipboardList · Gate 2 FileSearch · Lỗi AlertTriangle · Đã gửi FileCheck2 · Từ chối XCircle.
 */
type Group = "gate1" | "gate2" | "failed" | "sent" | "rejected";
const GROUPS: { id: Group; label: string; status: TicketStatus; tone: Tone }[] = [
  { id: "gate1", label: "Gate 1", status: "awaiting_plan_approval", tone: "gate1" },
  { id: "gate2", label: "Gate 2", status: "awaiting_report_review", tone: "gate2" },
  { id: "failed", label: "Lỗi", status: "failed", tone: "failed" },
  { id: "sent", label: "Đã gửi", status: "published", tone: "published" },
  { id: "rejected", label: "Từ chối", status: "rejected", tone: "closed" },
];
const GROUP_IDS = GROUPS.map((g) => g.id);
/** Các dòng accordion đang mở (riêng Analyst). */
const OPEN_KEY = "queue_open_groups";

const groupOf = (v: TicketView) => GROUPS.find((g) => g.status === v.ticket.status);
const toGroups = (xs: TicketView[]): StatusGroup<Group>[] => GROUPS.map((g) => ({ ...g, items: xs.filter((v) => g.status === v.ticket.status) }));

/** Đích đặc biệt của `onOpen` / `scrollTo` (khác id nhóm): bấm icon kính lúp ở cột thu gọn. */
const RAIL_SEARCH = "__search";
const RAIL_TOOL =
  "relative flex size-10 items-center justify-center rounded-lg text-sidebar-muted transition-[background-color,transform] duration-200 ease-out-soft hover:bg-sidebar-hover hover:text-sidebar-fg active:scale-95";

/** Chuông Analyst: ticket mới vào Gate 1 / Gate 2, Manager vừa trả lời làm rõ / xác nhận; ticket đang mở → tự tính đã xem. */
function useAnalystNotes(data: TicketView[] | undefined, activeId: string | undefined) {
  const all = useMemo(() => analystNotifications((data ?? []).filter(reachedAnalyst)), [data]);
  return useNotifications("analyst", all, activeId);
}

/**
 * Sidebar Analyst thu gọn: kính lúp (ô tìm) · chuông · vạch ngăn · 5 icon trạng thái (tooltip "Tên · số").
 * Bấm kính lúp / icon trạng thái → `onOpen(đích)`: nơi gọi mở rộng rồi QueuePanel focus ô tìm / mở đúng dòng + cuộn tới.
 */
export function QueueRail({ onOpen, onExpand }: { onOpen(target: string): void; onExpand(): void }) {
  const q = useTickets();
  const path = usePathname();
  const activeId = path.split("/")[2];
  const groups = toGroups(newestFirst((q.data ?? []).filter(reachedAnalyst)));
  const notes = useAnalystNotes(q.data, activeId);
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      {/* Bấm vùng trống quanh các icon → mở rộng (như vùng trống của cột).
          Rail 64px gồm cả viền phải 1px → bên trong chỉ 63px: không dùng px-3 (12 + 40 + 12 = 64 tràn 1px → hiện thanh cuộn ngang),
          căn giữa bằng items-center; overflow-x-hidden chặn hẳn cuộn ngang, scrollbar-sidebar cho thanh dọc mảnh. */}
      <ul className="scrollbar-sidebar flex min-h-0 flex-1 cursor-pointer flex-col items-center gap-1 overflow-x-hidden overflow-y-auto pt-5 pb-5" onClick={(e) => e.target === e.currentTarget && onExpand()}>
        <li>
          <RailTooltip enabled label="Tìm ticket">
            <button type="button" aria-label="Tìm ticket" onClick={() => onOpen(RAIL_SEARCH)} className={cn(RAIL_TOOL, FOCUS_IN)}>
              <Search className="size-4" aria-hidden />
            </button>
          </RailTooltip>
        </li>
        {/* Chuông: bấm → mở drawer thông báo (không cần mở rộng sidebar). */}
        <li>
          <NotificationBell variant="rail" role="analyst" items={notes} />
        </li>
        <RailDivider />
        {groups.map((g) => (
          <RailStatusButton key={g.id} group={g} current={g.items.some((v) => v.ticket.ticket_id === activeId)} onClick={() => onOpen(g.id)} />
        ))}
      </ul>
    </div>
  );
}

/**
 * Hàng đợi Analyst trong sidebar, cùng bố cục phần giữa sidebar Manager:
 * ô tìm (gợi ý tức thì) · khu "Trạng thái" (accordion 5 nhóm, chuông bên phải nhãn) · vạch ngăn · khu "Gần đây" (mọi ticket, mới nhất trên).
 * Tìm kiếm lọc cả 2 khu theo câu hỏi + mã người gửi; đang tìm thì mọi nhóm có kết quả tự mở (không ghi vào localStorage).
 */
export function QueuePanel({ scrollTo, onScrolled }: { scrollTo?: string | null; onScrolled?(): void } = {}) {
  const q = useTickets();
  const { user } = useDemoUser();
  const forbidden = useForbidden(user?.id);
  const path = usePathname();
  const activeId = path.split("/")[2];
  const [search, setSearch] = useState("");
  const searchInput = useRef<HTMLInputElement>(null);
  const statusId = useId();
  const recentId = useId();

  const all = newestFirst((q.data ?? []).filter(reachedAnalyst));
  const notes = useAnalystNotes(q.data, activeId);
  const term = normalizeVi(search.trim());
  // Tìm theo câu hỏi + mã người gửi (bỏ dấu, không phân biệt hoa thường), phía client.
  const matches = (v: TicketView) => !term || normalizeVi(`${v.ticket.question} ${v.ticket.created_by}`).includes(term);
  const shown = all.filter(matches);
  const groups = toGroups(shown);
  const current = all.find((v) => v.ticket.ticket_id === activeId);
  const acc = useStatusAccordion({ storageKey: OPEN_KEY, ids: GROUP_IDS, currentId: current?.ticket.ticket_id, currentGroup: current && groupOf(current)?.id, collapsed: false, onExpand: () => {} });
  const { tipProps, onScroll, tip } = useTicketTip(all, "analyst");

  // Mở từ cột thu gọn: kính lúp → focus ô tìm; icon trạng thái → bỏ tìm kiếm, mở đúng dòng + cuộn tới.
  const { reveal } = acc;
  useEffect(() => {
    if (!scrollTo) return;
    if (scrollTo === RAIL_SEARCH) searchInput.current?.focus();
    else if ((GROUP_IDS as string[]).includes(scrollTo)) {
      setSearch("");
      reveal(scrollTo as Group);
    }
    onScrolled?.();
  }, [scrollTo, onScrolled, reveal]);

  const row = (v: TicketView, recent: boolean, unread = false) => (
    <QueueRow
      key={v.ticket.ticket_id}
      view={v}
      active={v.ticket.ticket_id === activeId}
      unread={unread && v.ticket.ticket_id !== activeId}
      locked={forbidden.includes(v.ticket.ticket_id)}
      showStatus={recent}
      tipProps={tipProps(v.ticket.ticket_id)}
    />
  );

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div data-tour="queue-search" className="px-4">
        {/* Tìm kiếm (gợi ý tức thì theo câu hỏi), nút xoá / làm mới nằm trong ô */}
        <QueueSearch
          value={search}
          onChange={setSearch}
          tickets={all}
          dotOf={(v) => STATUS_DOT[groupOf(v)?.tone ?? "closed"]}
          inputRef={searchInput}
          trailing={
            <>
              {search && (
                <button type="button" aria-label="Xoá tìm kiếm" onClick={() => setSearch("")} className={ICON_BTN}>
                  <X className="size-3.5" aria-hidden />
                </button>
              )}
              <button
                type="button"
                aria-label="Làm mới hàng đợi"
                title="Làm mới (tự làm mới mỗi 10 giây)"
                onClick={() => q.refetch()}
                disabled={q.isFetching}
                className={ICON_BTN}
              >
                <RefreshCw className={cn("size-3.5", q.isFetching && !q.isLoading && "animate-spin")} aria-hidden />
              </button>
            </>
          }
        />
        <p className="sr-only" aria-live="polite">
          {q.data && term && `Tìm thấy ${shown.length} ticket`}
        </p>
      </div>

      {/* Như sidebar Manager: khung không cuộn (size container); thiếu chỗ nhả theo thứ tự "Gần đây" còn tiêu đề
          → ô nhóm đang mở 6 → 2 → 1 ticket → khu "Trạng thái" tự cuộn. */}
      {/* mt-3 + pt-2 trong khu "Trạng thái" = 20px như cũ: đệm nằm trong vùng cuộn để badge chuông không bị cắt. */}
      <div className="mt-3 flex min-h-0 flex-1 flex-col overflow-hidden px-3 pb-4 [container-type:size]">
        {q.isLoading ? (
          <div className="space-y-2 px-1">
            {[0, 1, 2, 3].map((i) => (
              <Skeleton key={i} className="h-11 w-full bg-sidebar-line!" />
            ))}
          </div>
        ) : q.isError ? (
          <p className="px-3 py-3 text-xs text-sidebar-muted">
            Không tải được hàng đợi.{" "}
            <button type="button" onClick={() => q.refetch()} className="text-sidebar-accent underline">
              Thử lại
            </button>
          </p>
        ) : term && shown.length === 0 ? (
          <div className="py-6 text-center">
            <p className="text-xs text-sidebar-muted">Không tìm thấy ticket</p>
            <button
              type="button"
              onClick={() => setSearch("")}
              className="mt-2 rounded-[var(--radius-sm)] border border-sidebar-line-strong px-2.5 py-1 text-xs text-sidebar-fg hover:bg-sidebar-card focus-visible:outline-2 focus-visible:outline-sidebar-accent"
            >
              Xoá tìm kiếm
            </button>
          </div>
        ) : (
          <>
            <section
              data-tour="status-groups"
              aria-labelledby={statusId}
              onScroll={onScroll}
              style={{ minHeight: statusLayout(groups, (g) => !!term || acc.expanded.includes(g.id)).minHeight }} className="scrollbar-sidebar -mx-3 flex min-h-0 flex-initial flex-col gap-2 overflow-x-hidden overflow-y-auto overscroll-contain px-3 pt-2 transition-[min-height] duration-200 ease-out-soft motion-reduce:transition-none">
              <SectionLabel id={statusId} trailing={<NotificationBell role="analyst" items={notes} className="-mr-1.5" />}>
                Trạng thái
              </SectionLabel>
              <StatusAccordion
                idPrefix={acc.idPrefix}
                groups={groups}
                expanded={acc.expanded}
                flash={acc.flash}
                notifications={notes}
                onToggle={acc.setGroupOpen}
                // Đang tìm: mọi nhóm có kết quả tự mở (không lưu).
                isOpen={term ? () => true : undefined}
                renderRow={(v, unread) => row(v, false, unread)}
                onScroll={onScroll}
              />
            </section>

            <SectionDivider />

            <section aria-labelledby={recentId} className="flex min-h-6 flex-1 flex-col gap-2">
              <SectionLabel id={recentId}>Gần đây</SectionLabel>
              {shown.length === 0 ? (
                <p className="mx-1 rounded-lg border border-dashed border-sidebar-line px-4 py-6 text-center text-sm leading-relaxed text-sidebar-muted">
                  Chưa có ticket nào trong hàng đợi.
                </p>
              ) : (
                <ul onScroll={onScroll} className="scrollbar-sidebar -mx-3 flex min-h-0 flex-1 flex-col gap-0.5 overflow-x-hidden overflow-y-auto overscroll-contain px-3">
                  {shown.map((v) => row(v, true))}
                </ul>
              )}
            </section>
          </>
        )}
      </div>
      {tip}
    </div>
  );
}

/** Nút icon trong ô tìm kiếm. */
const ICON_BTN =
  "inline-flex size-7 shrink-0 items-center justify-center rounded-full hover:bg-sidebar hover:text-sidebar-fg focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-sidebar-accent disabled:opacity-60";

/**
 * Mục ticket Analyst (cùng khung với Manager, cao ~46px): câu hỏi 1 dòng (text-fade) + icon ưu tiên cao / khoá quyền,
 * thêm icon trạng thái 12px ở "Gần đây" (`showStatus`). Người gửi, trạng thái, giờ xem ở thẻ nổi.
 */
function QueueRow({
  view,
  active,
  unread,
  locked,
  showStatus,
  tipProps,
}: {
  view: TicketView;
  active: boolean;
  unread: boolean;
  locked: boolean;
  showStatus: boolean;
  tipProps: ReturnType<ReturnType<typeof useTicketTip>["tipProps"]>;
}) {
  const t = view.ticket;
  const group = groupOf(view);
  return (
    <li className="flex flex-col">
      <Link href={`/queue/${t.ticket_id}`} aria-current={active ? "page" : undefined} {...tipProps} className={ticketRowClass({ current: active, inline: true })}>
        <span className={cn("text-fade block min-w-0 flex-1 text-sidebar-fg", unread ? "font-bold" : active ? "font-semibold" : "font-medium")}>
          {t.question}
          <span className="sr-only">, {group?.label ?? t.status}{unread && ", chưa xem"}</span>
        </span>
        {t.priority === "high" && (
          <span title="Ưu tiên cao" className="shrink-0 text-brand-accent">
            <ChevronsUp className="size-3.5" aria-hidden />
            <span className="sr-only">Ưu tiên cao</span>
          </span>
        )}
        {locked && (
          <span title="Bạn chưa được cấp đủ domain cho ticket này" className="shrink-0 text-sidebar-muted">
            <Lock className="size-3" aria-label="Không có quyền" />
          </span>
        )}
        {showStatus && group && <StatusIcon tone={group.tone} className="size-3" />}
      </Link>
    </li>
  );
}
