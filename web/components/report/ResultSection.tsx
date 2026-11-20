"use client";
import { useState } from "react";
import type { Comparison, EvidenceRow, Threshold } from "@/lib/contract";
import { groupByPeriod } from "@/lib/evidence";
import { ComparisonTable, RoasTable, TableTitle, ThresholdSentence } from "./RoasTable";

/** Bảng ROAS theo từng kỳ + câu ngưỡng + so sánh kỳ. Dùng chung A2 và M2. */
export function ResultSection({
  rows,
  thresholds,
  comparisons,
}: {
  rows: EvidenceRow[];
  thresholds?: Record<string, Threshold>;
  comparisons?: Comparison[];
}) {
  const groups = groupByPeriod(rows);
  const [onlyFlagged, setOnlyFlagged] = useState(false);
  const hasFlags = !!thresholds;
  return (
    <div className="space-y-5">
      {groups.map(([period, rs]) => (
        <div key={period}>
          <TableTitle
            period={period}
            right={
              hasFlags && (
                <label className="inline-flex items-center gap-1.5 text-xs text-fg-subtle">
                  <input type="checkbox" checked={onlyFlagged} onChange={(e) => setOnlyFlagged(e.target.checked)} />
                  Chỉ campaign bị cờ
                </label>
              )
            }
          />
          <RoasTable rows={rs} threshold={thresholds?.[period]} onlyFlagged={onlyFlagged} />
          {thresholds?.[period] && <ThresholdSentence t={thresholds[period]} />}
        </div>
      ))}
      {groups.length === 0 && <p className="text-sm text-fg-muted">Không có dòng kết quả.</p>}
      {comparisons && comparisons.length > 0 && <ComparisonTable items={comparisons} rows={rows} />}
    </div>
  );
}
