"use client";
/** Báo cáo tiền rò của 1 shop: 1 số thật to, rồi từng chiến dịch với ROAS nền tảng báo / ROAS thật / vạch hoà vốn. */
import { useState, type ReactNode } from "react";
import { money, moneyRange, summaryOf, times, type Row, type Shop, type ShopPage } from "@/lib/shop";
import s from "./shop.module.css";

/** Cột phải của 1 dòng: số tiền + nó nghĩa là gì. */
function verdict({ state, least, most }: Row, byClaim: boolean): [string, string] {
  if (state === "idle") return ["0", "không chi"];
  if (state === "earning") return ["0", "có lãi"];
  if (state === "losing") return most === null ? [money(least), "lỗ ít nhất"] : [moneyRange(least, most), "lỗ"];
  return byClaim ? ["?", "chưa kết luận được"] : most === null ? ["?", "chưa chắc"] : [moneyRange(least, most), "có thể lỗ"];
}

/** `head` = tiêu đề phía trên, theo tháng đang chọn (trang `/try`); nó đã so số khoe với tiền thật nên số "nhận dư" bên dưới thôi hiện. */
export function LeakPage({ shop, head }: { shop: Shop; head?: (page: ShopPage) => ReactNode }) {
  const [month, setMonth] = useState(shop.month);
  const [percent, setPercent] = useState(30);
  const page = shop.pages[month];
  const margin = percent / 100;
  const { least, most, why, rows, rest, byClaim } = summaryOf(page, margin);
  const nothing = byClaim ? least === 0 : least === 0 && most === 0;
  const over = page.claimed - page.high;
  const even = 1 / margin;
  const top = Math.max(even, ...[...rows, ...rest].filter((row) => row.spend).flatMap((row) => [row.claimed / row.spend, (row.high ?? 0) / row.spend])) * 1.06;

  return (
    <article className={s.report}>
      {head?.(page)}
      <div className={s.controls}>
        <label>Tháng <select value={month} onChange={(e) => setMonth(e.target.value)}>{shop.months.map((each) => <option key={each}>{each}</option>)}</select></label>
        <label>Lãi gộp trên 100đ bán ra <input type="range" min={10} max={70} value={percent} onChange={(e) => setPercent(+e.target.value)} /> <b>{percent}đ</b></label>
      </div>
      <div className={s.hero}>
        <div><strong className={s.big} data-loss={!nothing}>{nothing ? (byClaim ? "chưa kết luận được" : "0") : most === null ? <><small>ít nhất </small>{money(least)}</> : moneyRange(least, most)}</strong><p>{nothing && !byClaim ? "không chiến dịch nào lỗ" : why}</p></div>
        {(!head || page.level === "total") && <div><strong className={s.mid}>{over > 0 ? money(over) : page.low === null ? `tối đa ${money(page.high)}` : moneyRange(page.low, page.high)}</strong><p>{over > 0 ? "nền tảng nhận dư, chắc chắn" : "cả shop bán được, có quảng cáo hay không"}</p></div>}
        <div><strong className={s.mid}>{money(page.spend)}</strong><p>đã chi quảng cáo</p></div>
      </div>
      {page.missing.length > 0 && <ul className={s.missing}>{page.missing.map((each) => <li key={each}>{each}</li>)}</ul>}
      <p className={s.key}><span data-dot="said">ROAS nền tảng báo</span>{!byClaim && <span data-dot="real">ROAS thật</span>}<span data-dot="even">hoà vốn</span></p>
      {rows.map((row, at) => <LeakRow key={at} row={row} even={even} top={top} byClaim={byClaim} />)}
      {rest.length > 0 && (
        <details>
          <summary>{rest.length} chiến dịch còn lại: nền tảng báo có lãi, nhưng file đơn không cho biết có thật không</summary>
          {rest.map((row, at) => <LeakRow key={at} row={row} even={even} top={top} byClaim={byClaim} />)}
        </details>
      )}
      {!byClaim && page.others.length > 0 && <p className={s.quiet}>Bán được mà không nhờ quảng cáo: {page.others.map((each) => `${each.name} ${money(each.high)}`).join(", ")}.</p>}
      {shop.notes.length > 0 && <details><summary>File được đọc thế nào</summary><ul className={s.notes}>{shop.notes.map((each) => <li key={each}>{each}</li>)}</ul></details>}
    </article>
  );
}

function LeakRow({ row, even, top, byClaim }: { row: Row; even: number; top: number; byClaim: boolean }) {
  const at = (roas: number) => `${Math.min(100, (roas / top) * 100)}%`;
  const said = row.claimed / (row.spend || 1), low = (row.low ?? 0) / (row.spend || 1), high = (row.high ?? 0) / (row.spend || 1);
  const [amount, meaning] = verdict(row, byClaim);
  return (
    <div className={s.row} data-state={row.state}>
      <div><b>{row.name}</b><small>{row.channel !== row.name && row.channel !== "shop" ? `${row.channel} · ` : ""}chi {money(row.spend)}</small></div>
      <div className={s.track}>
        {row.state !== "idle" && (
          <>
            <i className={s.even} style={{ left: at(even) }} />
            {!byClaim && <i className={s.real} style={{ left: at(low), width: `calc(${at(high)} - ${at(low)} + 14px)` }} />}
            <i className={s.said} style={{ left: at(said) }} />
            <span className={s.up} style={{ left: at(said) }}>{times(said)}</span>
            {!byClaim && <span className={s.down} style={{ left: at((low + high) / 2) }}>{low === high ? times(high) : `${times(low)} – ${times(high)}`}</span>}
          </>
        )}
      </div>
      <div className={s.money}>{amount}<small>{meaning}</small></div>
    </div>
  );
}
