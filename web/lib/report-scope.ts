/**
 * Báo cáo nói về phạm vi nào, ai đã đổi phạm vi đó, có phải bản đã duyệt từ trước không: viết bằng lời. Hàm thuần.
 * Vì sao có: cùng 1 câu hỏi mà 2 báo cáo ra 2 con số (Analyst thu hẹp 1 bản còn TikTok) thì phải nói ngay cạnh số.
 */
import type { AskedRange, ReportContext } from "./contract";
import { channelNames } from "./plan-cards";

/** "TikTok only" · "without Google"; mọi kênh → undefined. */
export function scopeLabel(c: ReportContext | null | undefined): string | undefined {
  if (c?.channels?.length) return `${channelNames(c.channels)} only`;
  if (c?.exclude_channels?.length) return `without ${channelNames(c.exclude_channels)}`;
}

/** App đọc câu hỏi ra phạm vi nào trước khi Analyst sửa. Backend cũ không gửi → undefined. */
function askedLabel(c: ReportContext): string | undefined {
  if (c.asked_channels === undefined && c.asked_exclude_channels === undefined) return;
  if (c.asked_channels?.length) return `${channelNames(c.asked_channels)} only`;
  return c.asked_exclude_channels?.length ? `all channels except ${channelNames(c.asked_exclude_channels)}` : "all channels";
}

/** Bỏ bớt kênh, hay đổi hẳn sang kênh Manager không hỏi tới (hỏi Facebook, nhận TikTok). */
const swapped = (c: ReportContext) =>
  !!c.channels?.some((x) => (c.asked_channels?.length && !c.asked_channels.includes(x)) || c.asked_exclude_channels?.includes(x));

const PART = { period: "the period", metric: "the metric", grain: "weeks or months", threshold: "the threshold", ranking: "the ranking" } as const;

/** Các phần Analyst đã đổi ngoài kênh: "the period and the metric". */
function otherParts(c: ReportContext): string | undefined {
  const parts = c.changed_by_analyst.flatMap((x) => (x === "channels" ? [] : [PART[x]]));
  return parts.length > 1 ? `${parts.slice(0, -1).join(", ")} and ${parts[parts.length - 1]}` : parts[0];
}

/** Thông báo cho Manager khi báo cáo không còn đúng phạm vi đã hỏi, đọc TRƯỚC con số (Khuê 2026-12-25). `before` viết là "app đọc
 *  ra", không viết "you asked": có khi app đọc sai và Analyst sửa về đúng ý Manager. Không đổi gì → undefined. */
export function analystNotice(c: ReportContext | null | undefined): { what: string; before?: string } | undefined {
  if (!c?.changed_by_analyst.length) return;
  const others = otherParts(c);
  if (!c.changed_by_analyst.includes("channels")) return { what: `The Analyst changed ${others}.` };
  const move = c.channels?.length
    ? `${swapped(c) ? "switched" : "narrowed"} this to ${channelNames(c.channels)}`
    : c.exclude_channels?.length
      ? `left out ${channelNames(c.exclude_channels)}`
      : "widened this to all channels";
  const asked = askedLabel(c);
  return { what: `The Analyst ${move}${others ? `, and changed ${others}` : ""}.`, before: asked && `Your question was first read as ${asked}.` };
}

/** Bản ngắn của thông báo trên, đứng cạnh số: "narrowed to TikTok by the Analyst". Không đổi gì → undefined. */
export function analystNote(c: ReportContext | null | undefined): string | undefined {
  if (!c?.changed_by_analyst.length) return;
  const others = otherParts(c);
  if (!c.changed_by_analyst.includes("channels")) return `${others} changed by the Analyst`;
  const scope = c.channels?.length ? `${swapped(c) ? "switched" : "narrowed"} to ${channelNames(c.channels)}` : c.exclude_channels?.length ? `set to leave out ${channelNames(c.exclude_channels)}` : "widened to all channels";
  return `${scope} by the Analyst${others ? `, who also changed ${others}` : ""}`;
}

const day = (iso: string, back = 0, year = true) =>
  new Date(Date.parse(`${iso}T00:00:00Z`) - back * 86_400_000).toLocaleDateString("en-GB", { day: "numeric", month: "short", ...(year && { year: "numeric" }), timeZone: "UTC" });

const askedDays = (r: AskedRange) => `${day(r.start, 0, r.start.slice(0, 4) !== r.end.slice(0, 4))} – ${day(r.end, 1)}`;

/** Khoảng hỏi dài hơn 1 báo cáo chứa được: nói phần nào có, phần nào bị cắt, đọc TRƯỚC con số. Đủ khoảng → undefined. */
export function rangeNotice(c: ReportContext | null | undefined): { what: string; before: string } | undefined {
  const r = c?.asked_range;
  if (!r) return;
  return {
    what: `Only the latest ${r.kept} ${r.grain}s are here.`,
    before: `You asked for ${askedDays(r)}, which is ${r.periods} full ${r.grain}s, and one report holds ${r.kept}. Ask for a shorter range to see the earlier ones.`,
  };
}

/** Bản ngắn, đứng cạnh số: "latest 12 of the 17 weeks asked for". */
export const rangeNote = (c: ReportContext | null | undefined): string | undefined =>
  c?.asked_range ? `latest ${c.asked_range.kept} of the ${c.asked_range.periods} ${c.asked_range.grain}s asked for` : undefined;

const JUST_NOW = 10 * 60_000;
const pad = (n: number) => String(n).padStart(2, "0");

/** Câu đã được duyệt từ trước, app vừa chạy lại SQL và ra đúng số cũ: "rechecked just now, same numbers". */
export function recheckNote(c: ReportContext | null | undefined, now = Date.now()): string | undefined {
  if (!c?.rechecked_at) return;
  const d = new Date(c.rechecked_at);
  const when = now - d.getTime() < JUST_NOW ? "just now" : `at ${pad(d.getHours())}:${pad(d.getMinutes())}`;
  return `rechecked ${when}, same numbers`;
}

export const sentence = (parts: (string | undefined)[]): string => {
  const text = parts.filter(Boolean).join(" · ");
  return text && text[0].toUpperCase() + text.slice(1);
};
