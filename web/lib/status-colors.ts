import type { Tone } from "@/lib/copy";

/**
 * Màu trạng thái ticket dùng chung (một nơi để đổi): chấm nhóm ở sidebar "Gần đây" và chip trạng thái ở "Ticket của tôi".
 * Màu chấm rực ở cả 2 chế độ; chip: nền = màu chấm ~12–15%, chữ = tông đậm (sáng) / nhạt (tối) của màu đó để đủ tương phản.
 * gate1 / gate2 cùng màu "Chờ duyệt".
 */
type StatusColor = { dot: string; glow: string; pill: string };

export const STATUS_COLORS: Record<Tone, StatusColor> = {
  published: {
    dot: "bg-[#30D158]",
    glow: "dark:shadow-[0_0_6px_rgb(48_209_88/0.55)]",
    pill: "bg-[#30D158]/12 text-[#1F8F45] dark:bg-[#30D158]/15 dark:text-[#4ADE80]",
  },
  gate1: {
    dot: "bg-[#64D2FF]",
    glow: "dark:shadow-[0_0_6px_rgb(100_210_255/0.55)]",
    pill: "bg-[#64D2FF]/15 text-[#0A7FB8] dark:bg-[#64D2FF]/15 dark:text-[#93DBFF]",
  },
  gate2: {
    dot: "bg-[#64D2FF]",
    glow: "dark:shadow-[0_0_6px_rgb(100_210_255/0.55)]",
    pill: "bg-[#64D2FF]/15 text-[#0A7FB8] dark:bg-[#64D2FF]/15 dark:text-[#93DBFF]",
  },
  clarify: {
    dot: "bg-[#FF9F0A]",
    glow: "dark:shadow-[0_0_6px_rgb(255_159_10/0.55)]",
    pill: "bg-[#FF9F0A]/12 text-[#B86E00] dark:bg-[#FF9F0A]/15 dark:text-[#FDBA74]",
  },
  failed: {
    dot: "bg-[#FF3B30]",
    glow: "dark:shadow-[0_0_6px_rgb(255_59_48/0.55)]",
    pill: "bg-[#FF3B30]/10 text-[#D70015] dark:bg-[#FF3B30]/15 dark:text-[#FCA5A5]",
  },
  closed: {
    dot: "bg-[#A1A1AA]",
    glow: "dark:shadow-[0_0_6px_rgb(161_161_170/0.55)]",
    pill: "bg-zinc-500/10 text-[#52525B] dark:bg-white/8 dark:text-[#CBD5E1]",
  },
};

/** Chấm nhóm ở sidebar: màu rực + glow ở chế độ tối. */
export const STATUS_DOT = Object.fromEntries(
  Object.entries(STATUS_COLORS).map(([tone, c]) => [tone, `${c.dot} ${c.glow}`]),
) as Record<Tone, string>;
