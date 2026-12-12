import { Container, SectionTitle } from "./Container";
import { AccuracyChart } from "./AccuracyChart";

/**
 * Số liệu (nguồn: eval/results/planner_ar11_v1.md, eval/results/planner_rag_ablation.md, PR #154, pytest develop):
 * AR11 26/30 · PR #123 188 lượt, WRONG sau builder = 0 · AR12 74/107 → 95/107 · test tự động 2.500+.
 */
const STATS = [
  { value: "86,7%", caption: "30 câu chưa từng thấy (AR11)", accent: true },
  { value: "88,8%", caption: "107 câu khó (AR12), từ 69%", accent: true },
  { value: "0", caption: "số sai / 188 lượt", accent: false },
  { value: "2.500+", caption: "test tự động", accent: false },
] as const;

/** Kết quả (port Stats.astro): số lớn + caption ngắn; pie.svg của template thay bằng biểu đồ cột độ chính xác AR02. */
export function Results() {
  return (
    <section id="results" className="scroll-mt-8 pt-28 md:pt-36">
      <Container className="flex flex-wrap items-center gap-14">
        <div className="min-w-0 flex-[1_1_440px]">
          <SectionTitle>Kết quả</SectionTitle>
          <dl className="mt-9 grid grid-cols-2 gap-x-6 gap-y-9">
            {STATS.map((s) => (
              <div key={s.caption} className="flex flex-col-reverse">
                <dt className="mt-1 text-[15px] text-fg-subtle">{s.caption}</dt>
                <dd className={`text-4xl font-bold tracking-tight tabular-nums sm:text-5xl ${s.accent ? "text-indigo-600" : "text-fg"}`}>{s.value}</dd>
              </div>
            ))}
          </dl>
          <p className="mt-7 text-xs text-fg-muted">AR02, AR12 đo sau khi tinh chỉnh trên chính bộ đó.</p>
        </div>
        <div className="min-w-0 flex-[1_1_440px] rounded-[28px] border border-border bg-paper p-6 sm:p-8">
          <div className="text-sm font-semibold text-fg-subtle">Độ chính xác Planner · bộ AR02</div>
          <AccuracyChart />
        </div>
      </Container>
    </section>
  );
}
