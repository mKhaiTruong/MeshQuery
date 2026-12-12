"use client";
import { Bar, BarChart, Cell, LabelList, ResponsiveContainer, XAxis } from "recharts";

/**
 * Status đúng trên AR02 held-out (26 câu × 5 lượt, status cuối sau Builder) — eval/results/planner_rag_ablation.md:
 * C1 không RAG 53,8% · C4 cả hai tầng 85,4% · C4b cả hai tầng + fix #70 (tự điền domain) 96,2%.
 * Màu cố định (recharts cần mã màu): slate nhạt → indigo-300 → indigo-600, khớp mockup.
 */
const DATA = [
  { name: "Không RAG", value: 53.8, color: "#C3D3E6" },
  { name: "RAG 2 tầng", value: 85.4, color: "#A5B4FC" },
  { name: "+ tự điền domain", value: 96.2, color: "#4F46E5" },
];

const pct = (v: unknown) => `${String(v).replace(".", ",")}%`;

export function AccuracyChart() {
  return (
    <figure className="mt-6">
      <div className="h-[280px]" role="img" aria-label="Độ chính xác Planner trên AR02: không RAG 53,8%, RAG 2 tầng 85,4%, thêm tự điền domain 96,2%">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={DATA} margin={{ top: 28, right: 0, bottom: 0, left: 0 }} barCategoryGap="18%">
            <XAxis dataKey="name" tickLine={false} axisLine={{ stroke: "#C3D3E6" }} tick={{ fill: "#52617A", fontSize: 13 }} interval={0} />
            <Bar dataKey="value" radius={[10, 10, 0, 0]} isAnimationActive={false}>
              {DATA.map((d) => (
                <Cell key={d.name} fill={d.color} />
              ))}
              <LabelList dataKey="value" position="top" formatter={pct} fill="#0B1220" fontSize={15} fontWeight={700} />
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
    </figure>
  );
}
