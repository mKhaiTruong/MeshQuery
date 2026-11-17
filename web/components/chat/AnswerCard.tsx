"use client";
import { useState } from "react";
import Link from "next/link";
import { AlertTriangle, Database, ThumbsDown, ThumbsUp } from "lucide-react";
import { Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip as RTooltip, XAxis, YAxis } from "recharts";
import type { Answer, ChartSpec, ResultTable } from "@/lib/contract";
import { cn } from "@/lib/cn";
import { formatDateTime, formatNumber } from "@/lib/format";
import { domainLabels } from "@/lib/turn-selectors";
import { Badge, Collapsible, Tabs } from "@/components/common/ui";
import { DataTable, DOMAIN_STYLE, ExportCsvButton, Markdown, ReadOnlyBadge, SqlBlock } from "@/components/common/data";
import { DomainBadge } from "@/components/common/data";
import { toast } from "@/lib/toast";

const FALLBACK_COLORS = ["#2a9d8f", "#172846", "#8a94a8"];

function ResultChart({ spec, table }: { spec: ChartSpec; table: ResultTable }) {
  const color = (i: number) => {
    const d = spec.series[i].domain;
    return d ? DOMAIN_STYLE[d].hex : FALLBACK_COLORS[i % FALLBACK_COLORS.length];
  };
  const common = (
    <>
      <CartesianGrid strokeDasharray="3 3" stroke="#eef0f4" vertical={false} />
      <XAxis dataKey={spec.x} tick={{ fontSize: 12, fill: "#5b6478" }} axisLine={false} tickLine={false} />
      <YAxis
        tick={{ fontSize: 12, fill: "#788298" }}
        axisLine={false}
        tickLine={false}
        tickFormatter={(v: number) => formatNumber(v)}
        label={spec.y_unit ? { value: spec.y_unit, angle: -90, position: "insideLeft", fontSize: 11, fill: "#788298" } : undefined}
      />
      <RTooltip
        formatter={(v) => `${formatNumber(Number(v))}${spec.y_unit ? " " + spec.y_unit : ""}`}
        contentStyle={{ borderRadius: 10, border: "1px solid #e7eaee", fontSize: 12 }}
      />
      <Legend wrapperStyle={{ fontSize: 12 }} />
    </>
  );
  return (
    <div className="h-72 w-full">
      <ResponsiveContainer width="100%" height="100%">
        {spec.type === "line" ? (
          <LineChart data={table.rows}>
            {common}
            {spec.series.map((s, i) => (
              <Line key={s.key} dataKey={s.key} name={s.label} stroke={color(i)} strokeWidth={2} dot={{ r: 3 }} />
            ))}
          </LineChart>
        ) : (
          <BarChart data={table.rows} barGap={4}>
            {common}
            {spec.series.map((s, i) => (
              <Bar key={s.key} dataKey={s.key} name={s.label} fill={color(i)} radius={[4, 4, 0, 0]} maxBarSize={48} />
            ))}
          </BarChart>
        )}
      </ResponsiveContainer>
    </div>
  );
}

export function AnswerCard({ answer, question }: { answer: Answer; question: string }) {
  const [tab, setTab] = useState<"chart" | "table">(answer.chart ? "chart" : "table");
  const [rating, setRating] = useState<"up" | "down" | null>(null);
  const skipped = answer.skipped_domains ?? [];
  const warnings = (answer.warnings ?? []).filter((w) => !(skipped.length && w.startsWith("Đã bỏ qua domain")));

  return (
    <section aria-label="Kết quả" className="animate-fade-in space-y-5 rounded-[var(--radius-lg)] border border-border bg-surface p-5 shadow-[var(--shadow-card)]">
      <div className="flex flex-wrap items-center gap-2 text-xs text-fg-muted">
        <span>Số liệu lúc {formatDateTime(answer.data_as_of)}</span>
        {answer.from_cache && <Badge className="bg-info-soft text-info">Từ cache</Badge>}
      </div>

      {skipped.length > 0 && (
        <p className="flex items-start gap-2 rounded-[var(--radius-md)] border border-warning/25 bg-warning-soft px-3 py-2 text-sm text-fg">
          <AlertTriangle className="mt-0.5 size-4 shrink-0 text-warning" aria-hidden />
          Đã bỏ qua domain <b className="font-semibold">{domainLabels(skipped)}</b> do chưa được cấp quyền. Kết quả chỉ gồm domain được phép, không ghép.
        </p>
      )}
      {warnings.map((w) => (
        <p key={w} className="flex items-start gap-2 rounded-[var(--radius-md)] border border-warning/25 bg-warning-soft px-3 py-2 text-sm text-fg">
          <AlertTriangle className="mt-0.5 size-4 shrink-0 text-warning" aria-hidden />
          {w}
        </p>
      ))}

      <Markdown text={answer.text} className="text-[15px] leading-7 text-fg" />

      {answer.highlights.length > 0 && (
        <div className="grid gap-3 sm:grid-cols-3">
          {answer.highlights.map((h) => (
            <div
              key={h.label}
              className={cn("rounded-[var(--radius-md)] border border-border border-t-[3px] bg-canvas px-4 py-3", h.domain ? DOMAIN_STYLE[h.domain].border : "border-t-brand-600")}
            >
              <p className="text-xs text-fg-muted">{h.label}</p>
              <p className="mt-1 text-2xl font-semibold tabular-nums">{h.value}</p>
            </div>
          ))}
        </div>
      )}

      <div className="space-y-3">
        {answer.chart && (
          <Tabs<"chart" | "table">
            tabs={[
              { id: "chart", label: "Biểu đồ" },
              { id: "table", label: "Bảng" },
            ]}
            value={tab}
            onChange={setTab}
          />
        )}
        {tab === "chart" && answer.chart ? <ResultChart spec={answer.chart} table={answer.table} /> : <DataTable table={answer.table} />}
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <span className="text-xs font-medium text-fg-muted">Nguồn</span>
        {answer.sources.map((s) => (
          <Link
            key={s.table}
            href={`/catalog?table=${encodeURIComponent(s.table)}`}
            title={s.label}
            className="inline-flex items-center gap-1.5 rounded-full border border-border bg-canvas px-2.5 py-1 font-mono text-xs text-fg-subtle hover:border-brand-400"
          >
            <span className={cn("size-1.5 rounded-full", DOMAIN_STYLE[s.domain].dot)} aria-hidden />
            <Database className="size-3" aria-hidden />
            {s.table}
          </Link>
        ))}
      </div>

      <div className="space-y-3 border-t border-divider pt-4">
        <Collapsible title={`Định nghĩa chỉ số (${answer.metric_definitions.length})`}>
          <dl className="space-y-2">
            {answer.metric_definitions.map((m) => (
              <div key={m.id} className="rounded-[var(--radius-md)] bg-canvas px-3 py-2">
                <dt className="text-sm font-medium">{m.label} <code className="ml-1 font-mono text-xs text-fg-muted">{m.id}</code></dt>
                <dd className="mt-0.5 text-sm text-fg-subtle">{m.definition}</dd>
              </div>
            ))}
          </dl>
        </Collapsible>
        <Collapsible title={`Xem truy vấn SQL (${answer.queries.length})`} right={<ReadOnlyBadge />}>
          <div className="space-y-3">
            {answer.queries.map((q) => (
              <div key={q.sub_query_id} className="space-y-1.5">
                <div className="flex items-center gap-3 text-xs text-fg-muted">
                  <DomainBadge domain={q.domain} showEngine />
                  <span>{q.row_count} dòng · {q.duration_ms} ms</span>
                </div>
                <SqlBlock sql={q.sql} />
              </div>
            ))}
          </div>
        </Collapsible>
      </div>

      <footer className="flex items-center justify-between border-t border-divider pt-4">
        <div className="flex items-center gap-1">
          <span className="mr-1 text-xs text-fg-muted">Câu trả lời có hữu ích?</span>
          {(["up", "down"] as const).map((r) => {
            const Icon = r === "up" ? ThumbsUp : ThumbsDown;
            return (
              <button
                key={r}
                type="button"
                aria-label={r === "up" ? "Hữu ích" : "Không hữu ích"}
                aria-pressed={rating === r}
                onClick={() => {
                  setRating(r);
                  toast("Đã ghi nhận phản hồi (MVP: chỉ giao diện)", "success");
                }}
                className={cn("rounded-md p-1.5 hover:bg-divider", rating === r ? "text-brand-600" : "text-fg-muted")}
              >
                <Icon className="size-4" />
              </button>
            );
          })}
        </div>
        <ExportCsvButton table={answer.table} filename={`meshquery-${question.slice(0, 30)}`} />
      </footer>
    </section>
  );
}
