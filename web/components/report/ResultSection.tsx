"use client";
import { useState } from "react";
import { Scale } from "lucide-react";
import type { Comparison, EvidenceRow, Threshold } from "@/lib/contract";
import { groupByPeriod } from "@/lib/evidence";
import { EmptyState } from "@/components/ui";
import { ComparisonTable, RoasTable, TableTitle, ThresholdSentence } from "./RoasTable";

/**
 * Bảng ROAS theo từng kỳ + câu ngưỡng + so sánh kỳ. Dùng chung A2 và M2.
 * `rows: []` (backend chưa có bước đối soát — contract mục 10 #2) → empty state, không vẽ số giả.
 */
export function ResultSection({
  rows,
  thresholds,
  comparisons,
  emptyHint,
  emptyTitle = "Chưa có số đối soát ROAS",
}: {
  rows: EvidenceRow[];
  thresholds?: Record<string, Threshold>;
  comparisons?: Comparison[];
  emptyHint?: string;
  /** Tiêu đề empty state; plan 1 domain dùng câu khác (xem `emptyResultCopy`). */
  emptyTitle?: string;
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
      {groups.length === 0 && (
        <EmptyState icon={<Scale className="size-8" />} title={emptyTitle}>
          {emptyHint ?? "Bước đối soát Marketing ↔ Sales chưa chạy cho báo cáo này, nên chưa có Reported / Reconciled ROAS."}
        </EmptyState>
      )}
      {comparisons && comparisons.length > 0 && <ComparisonTable items={comparisons} rows={rows} />}
    </div>
  );
}
