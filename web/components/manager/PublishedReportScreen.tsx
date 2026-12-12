"use client";
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowLeftRight, BookOpenText, CheckCircle2, Database, FileSearch, Lightbulb, Loader2, Pause, Square, Table2, Volume2 } from "lucide-react";
import type { PublishedReport, TicketView } from "@/lib/contract";
import { useTicket } from "@/hooks/tickets";
import { PIPER_CREDIT, useReportReader, type ReportReader } from "@/hooks/useReportReader";
import { useReportReadingLayout } from "@/hooks/useReportReadingLayout";
import { SummaryText } from "@/components/manager/SummaryText";
import { isTourOpen } from "@/components/onboarding/ProductTour";
import { ApiRequestError } from "@/lib/api-error";
import { formatDateTimeFull } from "@/lib/format";
import { emptyResultCopy, groupByPeriod } from "@/lib/evidence";
import { buildDashboard } from "@/lib/dashboard-rules";
import { linkSentences, refineLinks, type SentenceLink } from "@/lib/sentence-charts";
import { setGatePart, useGatePart } from "@/lib/gate-part";
import { PartTabs, REPORT_TABS } from "@/components/shell/PartTabs";
import { isDeterministicReport } from "@/lib/metric";
import { reportQuickTake, type QuickTake } from "@/lib/report-quick-take";
import { cn } from "@/lib/cn";
import { Banner, Button, DomainChip, EmptyState, Skeleton } from "@/components/ui";
import { ResultSection } from "@/components/report/ResultSection";
import { ComparisonTable, RoasTable, ThresholdSentence, comparisonTitle } from "@/components/report/RoasTable";
import { DashboardCards, DashboardCharts, FlagPill, OutlineBars, ReportBox, periodTitle } from "@/components/report/Dashboard";
import { MetricResult } from "@/components/report/MetricResult";
import { PublishedInsights } from "./PublishedInsights";

/** M2 — Manager đọc PublishedReport. Không SQL, không bảng thô. */
export function PublishedReportScreen({ ticketId }: { ticketId: string }) {
  const q = useTicket(ticketId);
  const router = useRouter();
  const status = q.data?.ticket.status;
  useEffect(() => {
    if (status && status !== "published") router.replace("/tickets");
  }, [status, router]);

  if (q.isLoading)
    return (
      <div className="w-full space-y-4 px-4 py-2">
        <Skeleton className="h-8 w-2/3" />
        <Skeleton className="h-32 w-full" />
        <Skeleton className="h-64 w-full" />
      </div>
    );
  if (q.isError)
    return q.error instanceof ApiRequestError && q.error.status === 404 ? (
      <EmptyState icon={<FileSearch className="size-8" />} title="Không tìm thấy ticket">
        <Link href="/tickets" className="text-brand-600 underline">
          Về danh sách
        </Link>
      </EmptyState>
    ) : (
      <div className="p-6">
        <Banner tone="danger" title="Không tải được ticket" action={<Button size="sm" onClick={() => q.refetch()}>Thử lại</Button>} />
      </div>
    );

  const view = q.data!;
  const r = view.published_report;
  if (!r) return null;
  return <PublishedReportBody key={ticketId} view={view} report={r} />;
}

/** Thẻ trắng bo 16px, viền mảnh, bóng nhẹ (bảng màu v0). */
const CARD =
  "rounded-2xl border border-ink-line bg-report-card shadow-[0_1px_2px_rgb(24_24_27/0.04),0_4px_16px_-8px_rgb(24_24_27/0.10)] dark:border-report-line dark:shadow-[0_6px_20px_-8px_rgb(0_0_0/0.45)]";
const CELL = "flex min-w-0 flex-col gap-3";

/** Nút nhỏ trong hàng tiêu đề "Lời diễn giải". */
const READ_BTN =
  "inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-type-ui font-medium text-report-label hover:bg-report-hover hover:text-report-title focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-report-title";

/** Ghi nguồn giọng đọc (không hiện ra màn hình; nằm trong title của nút Nghe). Piper VAIS1000 là CC BY 4.0 → bắt buộc ghi nguồn. */
function voiceCredit(reader: ReportReader): string {
  if (reader.engine === "viettel") return `Giọng AI: Viettel AI${reader.viettelVoice ? `, ${reader.viettelVoice}` : ""}`;
  if (reader.engine === "piper") return `Giọng AI: ${PIPER_CREDIT}`;
  return "Giọng đọc của trình duyệt";
}

/**
 * Nút nghe lời diễn giải, nằm ở mép phải hàng tiêu đề (ml-auto; nhóm dồn phải, nút đổi khi đọc chỉ nới sang trái).
 * Rảnh: Nghe. Đang đọc: Tạm dừng / Tiếp · Dừng · "Câu i/n" (hoặc tiến độ tải / tạo giọng). Tốc độ cố định (READER_RATE),
 * nguồn giọng ở title của nút Nghe. Không có lời diễn giải hoặc chưa xét xong engine → không hiện gì; giọng trình duyệt không có
 * tiếng Việt → chỉ chú thích nhỏ (sau khi danh sách giọng đã tải, tránh nháy chữ).
 */
function ReadAloud({ reader }: { reader: ReportReader }) {
  if (!reader.total || reader.engine === "checking") return null;
  const group = "ml-auto flex flex-wrap items-center justify-end gap-1";
  if (reader.engine === "browser" && (!reader.supported || !reader.hasVietnameseVoice)) {
    return reader.voicesReady ? <span className={cn(group, "text-type-meta text-report-muted")}>Trình duyệt chưa có giọng tiếng Việt</span> : null;
  }
  if (reader.status === "idle")
    return (
      <div className={group}>
        <button
          type="button"
          data-tour="read-aloud"
          className={READ_BTN}
          onClick={() => reader.play()}
          aria-label="Nghe báo cáo"
          title={`Nghe (phím K) · ${voiceCredit(reader)}`}
          aria-keyshortcuts="K"
        >
          <Volume2 className="size-4" aria-hidden />
          Nghe
        </button>
      </div>
    );
  const downloading = reader.status === "downloading";
  const loading = reader.status === "loading";
  const paused = reader.status === "paused";
  return (
    <div className={group}>
      {downloading ? (
        // Lần đầu: tải model (~60 MB) rồi lưu trên máy; lần sau đọc ngay.
        <span className="inline-flex items-center gap-1.5 px-1.5 py-0.5 text-type-ui font-medium text-report-label" role="status">
          <Loader2 className="size-4 animate-spin" aria-hidden />
          Đang tải giọng đọc…{reader.progress !== null && <span className="tabular-nums">{reader.progress}%</span>}
          {reader.progress !== null && (
            <span className="h-1 w-16 overflow-hidden rounded-full bg-report-line" aria-hidden>
              <span className="block h-full rounded-full bg-report-label transition-[width]" style={{ width: `${reader.progress}%` }} />
            </span>
          )}
        </span>
      ) : loading ? (
        <span className="inline-flex items-center gap-1 px-1.5 py-0.5 text-type-ui font-medium text-report-label" role="status">
          <Loader2 className="size-4 animate-spin" aria-hidden />
          Đang tạo giọng…
        </span>
      ) : (
        <button
          type="button"
          className={READ_BTN}
          onClick={paused ? reader.resume : reader.pause}
          aria-label={paused ? "Tiếp tục nghe báo cáo" : "Tạm dừng nghe báo cáo"}
          title={paused ? "Tiếp (phím K)" : "Tạm dừng (phím K)"}
          aria-keyshortcuts="K"
        >
          {paused ? <Volume2 className="size-4" aria-hidden /> : <Pause className="size-4" aria-hidden />}
          {paused ? "Tiếp" : "Tạm dừng"}
        </button>
      )}
      <button type="button" className={READ_BTN} onClick={reader.stop} aria-label="Dừng nghe báo cáo" title="Dừng (Shift+K)" aria-keyshortcuts="Shift+K">
        <Square className="size-3.5" aria-hidden />
        Dừng
      </button>
      <span className="text-type-meta tabular-nums text-report-muted">
        Câu {reader.index + 1}/{reader.total}
      </span>
    </div>
  );
}

/**
 * Khối "Lời diễn giải": nút điều khiển (ReadAloud) và đoạn văn chia câu (SummaryText: tô câu đang đọc, bấm câu để nghe từ câu đó).
 * Bộ đọc (`reader`) do PublishedReportBody tạo, dùng chung với dashboard (làm nổi biểu đồ của câu đang đọc).
 */
function SummarySection({ text, reader, compact, followActive }: {
  text: string | null;
  reader: ReportReader;
  compact: boolean;
  followActive: boolean;
}) {
  const announce = useReaderAnnouncements(reader);
  return (
    <section className={cn("flex gap-3 rounded-xl border border-report-line bg-report-summary px-5", compact ? "py-2" : "py-4")} aria-labelledby="report-summary">
      <BookOpenText className="mt-0.5 size-5 shrink-0 text-report-title dark:text-report-icon" aria-hidden />
      <div className="min-w-0 text-type-body text-report-body dark:text-report-summary-fg">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <h2 id="report-summary" className="text-type-section font-semibold text-report-title">
            Lời diễn giải
          </h2>
          <ReadAloud reader={reader} />
        </div>
        <SummaryText text={text ?? ""} reader={reader} followActive={followActive} className="mt-1 font-semibold whitespace-pre-line text-report-summary-fg" />
        {/* Thông báo cho trình đọc màn hình: chỉ khi trạng thái đọc đổi, không đọc nội dung câu. */}
        <p className="sr-only" aria-live="polite" aria-atomic="true">
          {announce}
        </p>
      </div>
    </section>
  );
}

export function QuickTakeBar({ take, headingId, reader }: { take: QuickTake; headingId: string; reader?: ReportReader }) {
  return (
    <section
      className={cn(
        "relative flex items-center gap-3.5 overflow-hidden rounded-[14px] border border-[#FED7AA] bg-[#FFF7ED] pr-4 pl-5 before:absolute before:inset-y-0 before:left-0 before:w-1 before:bg-brand-accent sm:pr-5 dark:border-report-line dark:bg-report-card",
        reader ? "items-start px-5 py-6 sm:gap-5 sm:px-8 sm:py-8" : "py-3",
      )}
      aria-labelledby={headingId}
    >
      <span className={cn("flex shrink-0 items-center justify-center rounded-full bg-brand-accent text-white", reader ? "size-10 sm:size-12" : "size-8")} aria-hidden>
        <Lightbulb className={reader ? "size-5 sm:size-6" : "size-4"} />
      </span>
      <div className="min-w-0 flex-1">
        <h2 id={headingId} className="text-type-meta font-semibold tracking-[0.08em] text-[#C2410C] uppercase dark:text-[#FDBA74]">
          Kết luận nhanh
        </h2>
        <p
          className={cn(
            "font-semibold text-[#0B1220] tabular-nums dark:text-[#F1F5FA]",
            reader ? "mt-2 text-lg leading-relaxed sm:text-2xl" : "mt-0.5 line-clamp-2 text-type-body",
          )}
          title={`${take.before}${take.value}${take.after}`}
        >
          {take.before}
          <span className="font-bold text-[#C2410C] dark:text-[#FDBA74]">{take.value}</span>
          {take.after}
        </p>
        {reader && <div className="mt-4"><ReadAloud reader={reader} /></div>}
      </div>
    </section>
  );
}

function QuickTakeFocus({ take, reader }: { take: QuickTake; reader: ReportReader }) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  useLayoutEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    dialog.showModal();
    return () => dialog.close();
  }, []);

  return createPortal(
    <dialog
      ref={dialogRef}
      aria-labelledby="report-take-focus"
      className="m-auto max-h-[calc(100dvh_-_2rem)] w-[calc(100%_-_2rem)] max-w-4xl overflow-y-auto rounded-[14px] bg-transparent p-0 shadow-2xl backdrop:bg-black/35 backdrop:backdrop-blur-md motion-safe:animate-fade-in dark:backdrop:bg-black/55"
      onCancel={(event) => {
        event.preventDefault();
        reader.stop();
      }}
    >
      <QuickTakeBar take={take} headingId="report-take-focus" reader={reader} />
    </dialog>,
    document.body,
  );
}

/**
 * Câu thông báo (aria-live) khi trạng thái bộ đọc đổi — không theo từng câu:
 * bắt đầu tạo giọng (1 lần mỗi lượt) · bắt đầu / tiếp tục đọc · tạm dừng · người dùng dừng · đọc xong · chuyển giọng dự phòng.
 * Cùng câu lặp lại (vd tạm dừng 2 lần) → thêm / bỏ ký tự rỗng để trình đọc màn hình đọc lại.
 */
function useReaderAnnouncements(reader: ReportReader): string {
  const [msg, setMsg] = useState("");
  const say = (text: string) => setMsg((m) => (m.replace(/\u200b$/, "") === text && !m.endsWith("\u200b") ? `${text}\u200b` : text));
  const { status, engine, ended } = reader;
  const prevStatus = useRef(status);
  const saidReading = useRef(false);
  useEffect(() => {
    const prev = prevStatus.current;
    prevStatus.current = status;
    if (prev === status) return;
    if ((status === "loading" || status === "downloading") && (prev === "idle" || prev === "downloading" || prev === "loading")) {
      if (prev === "idle") say("Đang tạo giọng đọc…");
    } else if (status === "playing" && !saidReading.current) {
      saidReading.current = true;
      say("Đang đọc báo cáo");
    } else if (status === "paused") {
      saidReading.current = false;
      say("Đã tạm dừng");
    }
    if (status === "idle") saidReading.current = false;
  }, [status]);
  // Dừng / đọc xong: theo tín hiệu của bộ đọc (dừng nội bộ khi bấm Nghe lại / bấm câu không tính). Chỉ chạy khi có lần kết thúc mới.
  const endN = ended?.n ?? 0;
  useEffect(() => {
    if (ended) say(ended.reason === "finished" ? "Đã đọc xong" : "Đã dừng");
  }, [endN]);
  // Engine đổi trong lúc đang đọc = giọng chính lỗi, đã chuyển sang dự phòng (lúc mới mở trang engine đổi khi đang rảnh → bỏ qua).
  const prevEngine = useRef(engine);
  useEffect(() => {
    const prev = prevEngine.current;
    prevEngine.current = engine;
    if (prev !== engine && prev !== "checking" && status !== "idle") say("Giọng chính lỗi, chuyển sang giọng dự phòng");
  }, [engine]);
  return msg;
}

/** Đang có hộp thoại / menu / tour mở → phím tắt nhường cho nó. */
const overlayOpen = () =>
  isTourOpen() || document.body.classList.contains("driver-active") || document.querySelector('[role="dialog"][aria-modal="true"], [role="menu"]') !== null;

/** Đang gõ trong ô nhập → không bắt phím. */
const typing = (t: EventTarget | null) =>
  t instanceof HTMLElement && (t.isContentEditable || t.closest("input, textarea, select, [contenteditable]:not([contenteditable='false'])") !== null);

/**
 * Phím tắt "Nghe báo cáo" (chỉ màn báo cáo của Manager, khi đọc được): K = Nghe / Tạm dừng / Tiếp, Shift+K = Dừng.
 * Bỏ qua khi đang gõ, giữ Ctrl / Meta / Alt, giữ phím (repeat), đang soạn IME, hoặc có tour / hộp thoại / menu mở.
 * 1 listener cho cả màn; đọc trạng thái mới nhất qua ref (không gắn lại mỗi lần đổi trạng thái).
 */
function useReaderShortcuts(reader: ReportReader, enabled: boolean) {
  const latest = useRef(reader);
  useEffect(() => {
    latest.current = reader;
  });
  useEffect(() => {
    if (!enabled) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.code !== "KeyK" && e.key.toLowerCase() !== "k") return;
      if (e.ctrlKey || e.metaKey || e.altKey || e.repeat || e.isComposing || e.defaultPrevented) return;
      if (typing(e.target) || overlayOpen()) return;
      const r = latest.current;
      if (!r.ready) return;
      e.preventDefault();
      if (e.shiftKey) {
        if (r.status !== "idle") r.stop();
      } else if (r.status === "idle") r.play();
      else if (r.status === "paused") r.resume();
      else if (r.status === "playing") r.pause();
      // downloading / loading: chưa có gì để tạm dừng → bỏ qua (Shift+K vẫn dừng được).
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [enabled]);
}

/**
 * Thân màn báo cáo đã gửi (thanh đầu · Lời diễn giải · dashboard · bảng · Nguồn dữ liệu · Kết luận nhanh), chỉ xem.
 * Dùng ở màn kết quả Manager (M2) và màn Analyst xem ticket "Đã gửi". `audience` chỉ đổi chữ: chip trạng thái,
 * "Gửi bởi" trên thanh đầu (Analyst) và câu báo không có số liệu. Phần đang xem đọc từ store gate-part (thanh tab PartTabs ngay dưới "Lời diễn giải").
 */
export function PublishedReportBody({
  view,
  report: r,
  audience = "manager",
}: {
  view: TicketView;
  report: PublishedReport;
  audience?: "manager" | "analyst";
}) {
  // Phần đang xem: chọn ở thanh tab dưới "Lời diễn giải" (store gate-part). Mặc định: Manager → dashboard (sidebar đặt khi mở ticket),
  // Analyst → "all" (mặc định của store).
  const id = view.ticket.ticket_id;
  const part = useGatePart(id);
  // Analyst: rời ticket → về "Toàn bộ" (Manager do sidebar lo). Layout effect: dọn trước khi ticket mới đặt phần mặc định của nó.
  useLayoutEffect(() => (audience === "analyst" ? () => setGatePart(id, "all") : undefined), [audience, id]);
  const scroller = useRef<HTMLElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const dashboardRef = useRef<HTMLDivElement>(null);
  const footerRef = useRef<HTMLDivElement>(null);
  // Đổi phần: nếu đã cuộn quá đầu phần nội dung thì đưa nó về đầu khung.
  const shown = useRef(part);
  useEffect(() => {
    if (shown.current === part) return;
    shown.current = part;
    const box = scroller.current;
    const panel = panelRef.current;
    if (box && panel && box.scrollTop > panel.offsetTop) box.scrollTop = panel.offsetTop - 8;
  }, [part]);
  const [onlyFlagged, setOnlyFlagged] = useState(false);

  // Memo: giữ nguyên đối tượng biểu đồ khi chỉ trạng thái đọc đổi (khung biểu đồ không vẽ lại).
  const { cards, charts } = useMemo(() => buildDashboard(r, r.chart_choice?.id), [r]);
  const take = useMemo(() => reportQuickTake(r), [r]);
  // "Nghe báo cáo": 1 bộ đọc cho cả màn; mỗi câu nối tới biểu đồ nó nói tới → dashboard làm nổi biểu đồ của câu đang đọc.
  // "Nghe báo cáo" chỉ cho Manager: Analyst → tắt hẳn bộ đọc (không gọi /api/tts, không nút, không bấm câu, không phím tắt).
  const listen = audience === "manager";
  const reader = useReportReader(listen ? r.summary_text : null, {
    disabled: !listen,
    conclusion: listen && take ? `Kết luận nhanh: ${take.before}${take.value}${take.after}` : null,
  });
  useReaderShortcuts(reader, listen);
  const links = useMemo(() => linkSentences(reader.summarySentences, charts), [reader.summarySentences, charts]);
  const reading = reader.status !== "idle";
  // Focus theo VẾ đang đọc: link của câu thu hẹp về đúng điểm / series / ô mà vế nhắc tới (refineLinks).
  // Tạm dừng giữ focus; dừng / đọc xong (idle) → [] (dashboard như thường).
  const { part: readingPart, sentences } = reader;
  const focus: SentenceLink[] = useMemo(() => {
    if (!reading) return [];
    const sentenceLinks = links[reader.index] ?? [];
    if (!readingPart || !sentenceLinks.length) return sentenceLinks;
    const sentence = sentences[readingPart.sentence] ?? "";
    const at = sentence.indexOf(readingPart.source);
    return refineLinks(sentenceLinks, readingPart.source, charts, at > 0 ? sentence.slice(0, at) : "");
  }, [reading, links, reader.index, readingPart, sentences, charts]);
  const deterministic = isDeterministicReport(r);
  // So sánh kỳ 1 domain: backend chỉ gửi lời diễn giải, không gửi số nào.
  const noNumbers = !deterministic && !r.rows.length && !r.comparisons?.length;
  // rows = []: Manager không có plan → số domain lấy từ `sources` (1 SourceRef / domain).
  const empty = emptyResultCopy({ audience, domains: r.sources.map((s) => s.domain) });
  const periods = deterministic ? [] : groupByPeriod(r.rows);
  // Có thể so nhiều chỉ số: mỗi chỉ số một bảng.
  const comparisons = [...new Set(r.comparisons?.map((c) => c.metric))].map((m) => r.comparisons!.filter((c) => c.metric === m));
  const paired = comparisons.length > 0;
  const showDash = part !== "tables";
  const focusCharts = showDash ? focus.map((link) => link.chartId).join("|") : "";
  const { compact, footerHidden } = useReportReadingLayout({
    reading, focusedCharts: focusCharts, sentence: reader.index, scroller, dashboard: dashboardRef, footer: footerRef,
  });

  return (
    // Khung cao full: vùng nội dung cuộn riêng + chân trang "Kết luận nhanh" cố định ngoài vùng cuộn → nội dung không chui dưới thanh.
    <div className="app-bg flex min-h-0 min-w-0 flex-1 flex-col">
      <section ref={scroller} className={cn("relative flex min-h-0 min-w-0 flex-1 flex-col overflow-y-auto", reading && "[overflow-anchor:none]")} aria-label="Báo cáo">
        <div className={cn("@container mx-auto flex w-full max-w-[1600px] flex-col px-4 sm:px-6 lg:px-8", compact ? "gap-2 pb-3" : take ? "gap-5 pb-8" : "gap-5 pb-5 lg:pb-7")}>
          <header className={cn("-mb-1 flex min-w-0 shrink-0 flex-col justify-center gap-x-6 gap-y-1.5 border-b border-ink-line @min-[1040px]:flex-row @min-[1040px]:items-center", compact ? "min-h-11 py-1.5" : "min-h-16 py-2.5")}>
            <div className="flex min-w-0 flex-1 items-start gap-2.5">
              <OutlineBars className="mt-0.5 size-[22px] shrink-0 text-report-icon" />
              <h1 className="min-w-0 text-type-page leading-snug font-semibold tracking-tight whitespace-pre-wrap text-accent-strong [overflow-wrap:anywhere]">
                {view.ticket.question}
              </h1>
            </div>
            <p className="flex shrink-0 flex-wrap items-center gap-x-4 gap-y-1 pl-8 text-type-meta text-ink-muted [overflow-wrap:anywhere] @min-[1040px]:max-w-[46%] @min-[1040px]:justify-end @min-[1040px]:pl-0">
              <span className="inline-flex items-center gap-1 rounded-full bg-[#EAF8EF] px-2.5 py-0.5 font-semibold text-[#15803D] dark:border dark:border-[#4ADE80]/40 dark:bg-[#30D158]/15 dark:text-[#4ADE80]">
                <CheckCircle2 className="size-3.5" aria-hidden />
                {audience === "analyst" ? "Đã gửi" : "Đã có kết quả"}
              </span>
              <span>
                Duyệt bởi <b className="font-semibold text-accent-strong">{r.approved_by}</b>
              </span>
              {audience === "analyst" && (
                <span className="inline-flex items-center gap-4">
                  <span className="text-ink-muted/60" aria-hidden>
                    •
                  </span>
                  <span>
                    Gửi bởi <b className="font-semibold text-accent-strong">{view.ticket.created_by}</b>
                  </span>
                </span>
              )}
              <span className="inline-flex items-center gap-4">
                <span className="text-ink-muted/60" aria-hidden>
                  •
                </span>
                <span className="tabular-nums">
                  <span className="sr-only">Gửi lúc </span>
                  {formatDateTimeFull(r.published_at)}
                </span>
              </span>
            </p>
          </header>

          {/* Lời diễn giải: luôn hiện, mọi tab. */}
          <SummarySection text={r.summary_text} reader={reader} compact={compact} followActive={!focusCharts} />
          <PublishedInsights report={r} />

          {!noNumbers && (
            <div className={compact ? undefined : "mt-4"}>
              <PartTabs ticketId={id} part={part} parts={REPORT_TABS} label="Phần hiển thị của báo cáo" />
            </div>
          )}

          {noNumbers && (
            <div className={cn(CARD, "px-5 py-4 text-type-ui")}>
              <h2 className="font-semibold text-ink">Báo cáo này không kèm số liệu</h2>
              <p className="text-ink-muted">
                Hệ thống chỉ gửi phần diễn giải phía trên nên chưa có thẻ số, biểu đồ và bảng (không có nghĩa là kết quả bằng 0). Bảng thô chỉ có ở bước duyệt của Analyst.
              </p>
            </div>
          )}

          <div ref={panelRef} data-tour="part-content" className={cn("flex flex-col", compact ? "gap-2" : "gap-5")}>
            {/* Nhóm dashboard: thẻ số + biểu đồ xích gần nhau (12px); cách "Lời diễn giải" và bảng 20px để tách nhóm.
                Tab "Bảng chi tiết": ẩn cả nhóm (thẻ số lẫn biểu đồ). */}
            {showDash && (cards.length > 0 || charts.length > 0) && (
              <div ref={dashboardRef} className={cn("flex flex-col", compact ? "gap-1.5" : "gap-3")}>
                <DashboardCards cards={cards} />
                {charts.length > 0 && <DashboardCharts charts={charts} focus={focus} />}
              </div>
            )}

            {/* Các bảng · so sánh kỳ · nguồn dữ liệu: cao theo nội dung. Chỉ ẩn → giữ bộ lọc và bảng đang thu gọn. */}
            <div hidden={part === "dashboard"} className="grid gap-5 @min-[900px]:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
              {!noNumbers && (
                <div className={cn(CELL, !paired && "@min-[900px]:col-span-2")}>
                  {periods.map(([period, rows]) => {
                    const threshold = r.thresholds?.[period];
                    return (
                      <ReportBox
                        key={period}
                        title={`ROAS theo campaign ${periodTitle(period)}`}
                        icon={Table2}
                        action={threshold && <FlagPill on={onlyFlagged} onToggle={() => setOnlyFlagged((v) => !v)} />}
                      >
                        <RoasTable rows={rows} threshold={threshold} onlyFlagged={onlyFlagged && !!threshold} embedded />
                        {threshold && <ThresholdSentence t={threshold} className="space-y-1 border-t border-report-divider bg-report-sub px-4 py-2.5" />}
                      </ReportBox>
                    );
                  })}
                  {periods.length === 0 && (
                    <ReportBox title="Kết quả" icon={Table2} bodyClassName="p-4">
                      {deterministic ? (
                        // INT-02: metric_table / trend_table đóng băng lúc Gate 2 approve (rows = []). Manager không có plan → không có op.
                        <MetricResult metricTable={r.metric_table} trendTable={r.trend_table} />
                      ) : (
                        <ResultSection rows={[]} emptyTitle={empty.title} emptyHint={empty.hint} />
                      )}
                    </ReportBox>
                  )}
                </div>
              )}
              {paired && (
                <div className={CELL}>
                  {comparisons.map((items) => (
                    <ReportBox key={items[0].metric} title="So sánh kỳ" icon={ArrowLeftRight} aside={comparisonTitle(items[0])} bodyClassName="@min-[900px]:[&_table]:min-w-0">
                      <ComparisonTable items={items} rows={r.rows} embedded />
                    </ReportBox>
                  ))}
                </div>
              )}
              <div className={cn(CELL, "@min-[900px]:col-span-2")}>
                <ReportBox title="Nguồn dữ liệu" icon={Database} flat bodyClassName="grid gap-3 p-4 sm:grid-cols-2">
                  {r.sources.map((s) => (
                    <div key={s.domain + s.template_id} className="space-y-1.5 rounded-[10px] border border-report-divider bg-report-sub p-3">
                      <DomainChip domain={s.domain} />
                      <p className="text-type-note text-report-title">{s.metric_definition}</p>
                      <p className="text-type-meta text-report-muted">
                        Bảng: {s.tables.length ? <span className="font-mono text-type-label">{s.tables.join(", ")}</span> : <span className="italic">chưa khai báo</span>}
                      </p>
                      <p className="text-type-meta text-report-muted">
                        Mẫu: <code className="font-mono text-type-label">{s.template_id}</code>
                      </p>
                    </div>
                  ))}
                </ReportBox>
              </div>
            </div>
          </div>

        </div>
      </section>

      {/* Kết luận nhanh cố định ngoài vùng cuộn, dùng chung cho mọi tab.
          Lớp mờ 32px ngay trên chân trang (phủ mép dưới vùng cuộn): nội dung mờ dần về nền trang trước khi tới thanh. */}
      {take && (
        <div
          ref={footerRef}
          aria-hidden={footerHidden || undefined}
          className={cn(
            "relative grid shrink-0 transition-[grid-template-rows] duration-300 ease-in-out motion-reduce:transition-none",
            footerHidden ? "grid-rows-[0fr]" : "grid-rows-[1fr]",
          )}
        >
          <div className={cn("app-bg-fade pointer-events-none absolute inset-x-0 bottom-full h-8 transition-opacity duration-300 motion-reduce:transition-none", footerHidden && "opacity-0")} aria-hidden />
          <div className="min-h-0 overflow-hidden">
            <div className={cn(
              "mx-auto w-full max-w-[1600px] px-4 py-3 transition-[translate,opacity] duration-300 ease-in-out motion-reduce:transition-none sm:px-6 lg:px-8",
              footerHidden && "translate-y-full opacity-0",
            )}>
              <QuickTakeBar take={take} headingId="report-take" />
            </div>
          </div>
        </div>
      )}
      {take && reader.readingConclusion && <QuickTakeFocus take={take} reader={reader} />}
    </div>
  );
}
