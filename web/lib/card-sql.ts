/**
 * Mặt sau thẻ kế hoạch: đoạn SQL làm nên đúng thẻ đó, tách theo nguồn, xuống dòng cho dễ đọc (Khuê 2026-12-24: "bấm vào từng
 * thẻ để đọc SQL thì khá khó đọc"). CHỈ thêm khoảng trắng / xuống dòng: chữ trong SQL giữ nguyên từng ký tự, để Analyst không
 * duyệt nhầm 1 bản tóm tắt (test chặn). `say` = điều đoạn đó làm, viết bằng lời; `values` = giá trị thật của tham số.
 */
import type { QueryPlan } from "./contract";
import { DOMAIN_NAME, METRIC, metricNames, sayPeriod, type PlanCard } from "./plan-cards";

export interface CardSql {
  say: string[];
  code: { source: string; rows: string[] }[];
  /** ":period_start" → "2026-10-01" */
  values: Record<string, string>;
}

/** Dòng dài hơn thì tách tiếp (vừa bề ngang mặt sau thẻ, cỡ --sql-fs). */
const MAX = 60;

/* ───────────── Cắt SQL (theo ngoặc, không phân tích cú pháp) ───────────── */

/** Cắt trước mỗi chỗ khớp `at` nằm đúng ở độ sâu ngoặc `level`; phần cắt ra bỏ khoảng trắng 2 đầu. */
function splitAt(s: string, at: RegExp, level = 0): string[] {
  const out: string[] = [];
  let depth = 0;
  let from = 0;
  for (let i = 0; i < s.length; i++) {
    if (s[i] === "(") depth++;
    else if (s[i] === ")") depth--;
    else if (i > from && depth === level && at.test(s.slice(i, i + 8))) {
      out.push(s.slice(from, i).trim());
      from = i + 1; // ký tự ở i là khoảng trắng hoặc dấu phẩy
    }
  }
  return [...out, s.slice(from).trim()];
}
const oneLine = (s: string) => s.replace(/\s+/g, " ").trim();
const MATH = /^ [-+*/] /;

/** 1 biểu thức dài → nhiều dòng: "SUM(" · từng số hạng thụt vào · ") AS tên". */
function unfold(row: string): string[] {
  if (row.length <= MAX) return [row];
  const or = splitAt(row, /^ OR /, row.startsWith("(") ? 1 : 0);
  if (or.length > 1) return or.map((x, i) => (i ? `  ${x}` : x));
  const call = /^(\w+\()(.*)(\) AS \w+)$/.exec(row);
  if (!call) return [row];
  const terms = splitAt(call[2], MATH).flatMap((t) => (t.length <= MAX - 2 ? [t] : splitAt(t, MATH, 1).map((x, i) => (i ? `  ${x}` : x))));
  return [call[1], ...terms.map((t) => `  ${t}`), call[3]];
}

/** "SUM(s.spend) AS ad_spend": đi ngược từ "AS tên" tới dấu phẩy hoặc SELECT cùng độ sâu ngoặc. */
function column(sql: string, name: string): string | null {
  const m = new RegExp(`\\sAS\\s+${name}\\b`, "i").exec(sql);
  if (!m) return null;
  let depth = 0;
  let i = m.index;
  while (i > 0) {
    const ch = sql[i - 1];
    if (ch === ")") depth++;
    else if (ch === "(") depth--;
    if (depth < 0 || (depth === 0 && (ch === "," || /\bSELECT$/i.test(sql.slice(Math.max(0, i - 7), i))))) break;
    i--;
  }
  return oneLine(sql.slice(i, m.index + m[0].length));
}

/** Mọi điều kiện WHERE / AND, mỗi cái 1 phần tử (không gồm chữ WHERE / AND đứng đầu). */
const conditions = (sql: string) =>
  sql
    .split(/\bWHERE\b/i)
    .slice(1)
    .flatMap((part) => splitAt(oneLine(part), /^ (AND|GROUP|ORDER|LIMIT|HAVING)\b/i))
    .map((x) => x.replace(/^AND /i, ""));

/* ───────────── Kỳ ───────────── */

const iso = (d: Date) => d.toISOString().slice(0, 10);
/** Ngày đầu của kỳ và ngày đầu kỳ sau: "2026-10" → 2026-10-01, 2026-11-01 · tuần ISO tính từ thứ Hai. */
export function bounds(period: string): [string, string] | null {
  const m = /^(\d{4})-(W?)(\d{2})$/.exec(period);
  if (!m) return null;
  const [y, n] = [Number(m[1]), Number(m[3])];
  if (!m[2]) return [iso(new Date(Date.UTC(y, n - 1, 1))), iso(new Date(Date.UTC(y, n, 1)))];
  const jan4 = new Date(Date.UTC(y, 0, 4)); // luôn thuộc tuần 1
  const monday = Date.UTC(y, 0, 4 - ((jan4.getUTCDay() + 6) % 7) + (n - 1) * 7);
  return [iso(new Date(monday)), iso(new Date(monday + 7 * 864e5))];
}
const DAY = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
const sayDay = (d: string, plus = 0) => DAY.format(Date.parse(d) + plus * 864e5);

/* ───────────── Mặt sau từng thẻ ───────────── */

/** Cột SQL làm nên từng chỉ số; ROAS = cột đầu chia cột sau. */
const COLUMNS: Record<string, string[]> = {
  ad_spend: ["ad_spend"],
  attributed_revenue: ["attributed_revenue"],
  reconciled_revenue: ["reconciled_revenue"],
  reported_roas: ["attributed_revenue", "ad_spend"],
  reconciled_roas: ["reconciled_revenue", "ad_spend"],
};

export function cardSql(plan: QueryPlan, key: PlanCard["key"]): CardSql {
  /** `pick` chọn các đoạn trong 1 câu SQL; gộp theo nguồn, đoạn giống nhau chỉ ghi 1 lần. */
  const code = (pick: (sql: string) => (string | null)[]) => {
    const by = new Map<string, Set<string>>();
    for (const q of plan.queries) {
      const source = DOMAIN_NAME[q.domain];
      for (const x of pick(q.sql)) if (x) by.set(source, (by.get(source) ?? new Set()).add(x));
    }
    return [...by].map(([source, rows]) => ({ source, rows: [...rows].flatMap(unfold) }));
  };

  if (key === "metric") {
    const names = metricNames(plan);
    const cols = [...new Set(names.flatMap((n) => COLUMNS[n] ?? [n]))];
    const say = names.map((n) => {
      const c = COLUMNS[n];
      return c?.length === 2 ? `${METRIC[n].name} = ${METRIC[c[0]].name.toLowerCase()} ÷ ad spend` : METRIC[n] ? `${METRIC[n].name}: ${METRIC[n].how.toLowerCase()}` : n;
    });
    return { say, code: code((sql) => cols.map((x) => column(sql, x))), values: {} };
  }

  if (key === "period") {
    const { params } = plan;
    const periods = [...new Set(plan.queries.map((q) => q.period))].sort();
    const spans = periods.length > 1 ? periods.map(bounds) : [[params.period_start, params.period_end]];
    const each = (i: 0 | 1) => (spans.length > 2 || spans.some((x) => !x) ? `${i ? "end" : "start"} of each ${params.grain}` : spans.map((x) => x![i]).join(", then "));
    const say =
      periods.length > 1
        ? [`Runs ${periods.length} times: ${periods.map((p) => sayPeriod(p, true)).join(", ")}.`]
        : [`From ${sayDay(params.period_start)} to ${sayDay(params.period_end, -1)}, both days included.`];
    return { say, code: code((sql) => conditions(sql).filter((x) => /:period_(start|end)\b|_date\s*(>=|<=|<|>|BETWEEN\b)/i.test(x) && !/\bINTERVAL\b/i.test(x))), values: { ":period_start": each(0), ":period_end": each(1) } };
  }

  if (key === "channels") {
    const only = plan.params.channels ?? [];
    const except = plan.params.exclude_channels ?? [];
    const found = code((sql) => conditions(sql).filter((x) => /:(exclude_)?channels\b|\bchannel\s*(=|<>|IN\b|NOT IN\b)/i.test(x)));
    const want = [only.length && `Only ${only.join(", ")}.`, except.length && `Leaves out ${except.join(", ")}.`].filter((x): x is string => !!x);
    const say = found.length ? (want.length ? want : ["Both lists are empty, so every channel counts."]) : want.length ? [...want, "But this SQL has no channel filter."] : ["Every channel counts: this SQL has no channel filter."];
    return { say, code: found, values: { ":channels": only.join(", ") || "empty", ":exclude_channels": except.join(", ") || "empty" } };
  }

  return { say: ["Worked out after the queries, not in the SQL."], code: [], values: {} };
}
