import { Container, SectionTitle } from "./Container";

/**
 * Hành trình (thay Blog.astro): mỗi mốc = ngày + công nghệ + 1 con số. Nguồn: WORKLOG (demo 21/11), JOURNAL 02/12 + 05/12,
 * PR #124 (09/12), PR #123 (188 lượt, WRONG sau builder = 0), PR #136 (bấm 1 chip ra plan 3/24 → 12/24), PR #145 + #150 (11/12).
 */
const MILESTONES = [
  { date: "21/11", title: "SQL mẫu + LangGraph", note: "Không text-to-SQL tự do" },
  { date: "02/12", title: "RAG 2 tầng", note: "Tài liệu + few-shot · 53,8% → 96,2%" },
  { date: "05/12", title: "Held-out AR11", note: "30 câu mới · 86,7%" },
  { date: "09/12", title: "“Ý bạn là…?”", note: "Propose & confirm · 0 số sai" },
  { date: "10/12", title: "Chip mang giá trị", note: "1 bấm ra plan · 3/24 → 12/24" },
  { date: "11/12", title: "Claim-level grounding", note: "Business Insights · LLM chọn biểu đồ" },
] as const;

export function Journey() {
  return (
    <section id="journey" className="scroll-mt-8 pt-28 md:pt-36">
      <Container>
        <SectionTitle>Hành trình</SectionTitle>
        <ol className="mt-10 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
          {MILESTONES.map((m) => (
            <li key={m.title} className="flex flex-col gap-2.5 rounded-3xl border border-border bg-surface p-[26px] transition-shadow duration-300 hover:shadow-2xl hover:shadow-brand-logo/20">
              <span className="text-[13px] font-semibold text-indigo-600 tabular-nums">{m.date}</span>
              <strong className="text-[19px] font-bold text-fg">{m.title}</strong>
              <span className="text-sm text-fg-subtle">{m.note}</span>
            </li>
          ))}
        </ol>
      </Container>
    </section>
  );
}
