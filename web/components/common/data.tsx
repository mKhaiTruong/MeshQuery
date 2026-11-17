"use client";
import { useState } from "react";
import ReactMarkdown from "react-markdown";
import { Check, Copy, Download, Lock } from "lucide-react";
import { DOMAINS, type DomainId, type ResultTable } from "@/lib/contract";
import { cn } from "@/lib/cn";
import { formatNumber } from "@/lib/format";
import { Badge, Button } from "./ui";

export const DOMAIN_STYLE: Record<DomainId, { dot: string; text: string; soft: string; border: string; hex: string }> = {
  car_sales: { dot: "bg-domain-car", text: "text-domain-car", soft: "bg-domain-car-soft", border: "border-domain-car", hex: "#3563e9" },
  ride_hailing: { dot: "bg-domain-ride", text: "text-domain-ride", soft: "bg-domain-ride-soft", border: "border-domain-ride", hex: "#e8862a" },
};

export function DomainBadge({ domain, showEngine }: { domain: DomainId; showEngine?: boolean }) {
  const d = DOMAINS[domain];
  const s = DOMAIN_STYLE[domain];
  return (
    <span className="inline-flex items-center gap-1.5 text-sm font-semibold text-fg">
      <span className={cn("size-2 rounded-full", s.dot)} aria-hidden />
      {d.label}
      {showEngine && (
        <span className="rounded bg-divider px-1.5 py-0.5 text-[10px] font-medium tracking-wide text-fg-muted uppercase">
          {d.engine === "mysql" ? "MySQL" : "Postgres"}
        </span>
      )}
    </span>
  );
}

export function ReadOnlyBadge() {
  return (
    <Badge className="bg-info-soft text-info">
      <Lock className="size-3" aria-hidden /> READ-ONLY
    </Badge>
  );
}

export function Markdown({ text, className }: { text: string; className?: string }) {
  return (
    <div className={cn("md text-sm leading-6 text-fg-subtle", className)}>
      <ReactMarkdown allowedElements={["p", "strong", "em", "ul", "ol", "li", "code", "br"]} unwrapDisallowed>
        {text}
      </ReactMarkdown>
    </div>
  );
}

export function SqlBlock({ sql }: { sql: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="relative rounded-[var(--radius-md)] bg-sidebar">
      <button
        type="button"
        aria-label="Sao chép SQL"
        onClick={() => {
          navigator.clipboard?.writeText(sql).then(() => {
            setCopied(true);
            setTimeout(() => setCopied(false), 1500);
          });
        }}
        className="absolute top-2 right-2 rounded-md p-1.5 text-sidebar-muted hover:bg-sidebar-active hover:text-white"
      >
        {copied ? <Check className="size-3.5" /> : <Copy className="size-3.5" />}
      </button>
      <pre className="scrollbar-thin overflow-x-auto p-3 pr-10 font-mono text-xs leading-5 text-[#d6e2f5]">{sql}</pre>
    </div>
  );
}

export function DataTable({ table }: { table: ResultTable }) {
  return (
    <div className="overflow-x-auto rounded-[var(--radius-md)] border border-border">
      <table className="w-full text-sm">
        <thead>
          <tr className="bg-canvas">
            {table.columns.map((c) => (
              <th
                key={c.key}
                scope="col"
                className={cn(
                  "border-b border-border px-3 py-2 text-left text-xs font-semibold whitespace-nowrap text-fg-subtle",
                  c.type === "number" && "text-right",
                )}
              >
                <span className="inline-flex items-center gap-1.5">
                  {c.domain && <span className={cn("size-1.5 rounded-full", DOMAIN_STYLE[c.domain].dot)} aria-hidden />}
                  {c.label}
                  {c.unit && <span className="font-normal text-fg-muted">({c.unit})</span>}
                </span>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {table.rows.map((r, i) => (
            <tr key={i} className="border-b border-divider last:border-0 hover:bg-canvas/60">
              {table.columns.map((c) => {
                const v = r[c.key];
                return (
                  <td key={c.key} className={cn("px-3 py-2 whitespace-nowrap text-fg", c.type === "number" && "text-right tabular-nums")}>
                    {typeof v === "number" ? formatNumber(v) : (v ?? "—")}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Xuất CSV phía client, BOM UTF-8 để Excel đọc đúng dấu. */
export function ExportCsvButton({ table, filename }: { table: ResultTable; filename: string }) {
  const onClick = () => {
    const esc = (v: unknown) => {
      const s = v === null || v === undefined ? "" : String(v);
      return /[",\n;]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
    };
    const header = table.columns.map((c) => esc(c.unit ? `${c.label} (${c.unit})` : c.label)).join(",");
    const rows = table.rows.map((r) => table.columns.map((c) => esc(r[c.key])).join(","));
    const blob = new Blob(["﻿" + [header, ...rows].join("\r\n")], { type: "text/csv;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename.endsWith(".csv") ? filename : `${filename}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };
  return (
    <Button size="sm" onClick={onClick}>
      <Download className="size-3.5" aria-hidden /> Xuất CSV
    </Button>
  );
}
