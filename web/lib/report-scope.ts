/**
 * Báo cáo nói về phạm vi nào, ai đã đổi phạm vi đó, có phải bản đã duyệt từ trước không: viết bằng lời. Hàm thuần.
 * Vì sao có: cùng 1 câu hỏi mà 2 báo cáo ra 2 con số (Analyst thu hẹp 1 bản còn TikTok) thì phải nói ngay cạnh số.
 */
import type { ReportContext } from "./contract";
import { channelNames } from "./plan-cards";

/** "TikTok only" · "without Google"; mọi kênh → undefined. */
export function scopeLabel(c: ReportContext | null | undefined): string | undefined {
  if (c?.channels?.length) return `${channelNames(c.channels)} only`;
  if (c?.exclude_channels?.length) return `without ${channelNames(c.exclude_channels)}`;
}

const PART = { period: "the period", metric: "the metric", grain: "weeks or months", threshold: "the threshold" } as const;

/** Phần Analyst đã đổi so với câu Manager hỏi: "narrowed to TikTok by the Analyst". Không đổi gì → undefined. */
export function analystNote(c: ReportContext | null | undefined): string | undefined {
  const changed = c?.changed_by_analyst ?? [];
  if (!c || !changed.length) return;
  const parts = changed.flatMap((x) => (x === "channels" ? [] : [PART[x]]));
  const others = parts.length > 1 ? `${parts.slice(0, -1).join(", ")} and ${parts[parts.length - 1]}` : parts[0];
  if (!changed.includes("channels")) return `${others} changed by the Analyst`;
  const scope = c.channels?.length ? `narrowed to ${channelNames(c.channels)}` : c.exclude_channels?.length ? `set to leave out ${channelNames(c.exclude_channels)}` : "widened to all channels";
  return `${scope} by the Analyst${others ? `, who also changed ${others}` : ""}`;
}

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
