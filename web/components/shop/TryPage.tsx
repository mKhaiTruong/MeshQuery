"use client";
/** `/try`: mở link là thấy tiền rò của shop mẫu. Số do scripts/sample_shops.py tính sẵn (đi qua đúng code đọc file thật). Người xem là chủ shop nên chữ là tiếng Việt. */
import { useState } from "react";
import samples from "@/lib/sample-shops.json";
import { adMoney, money, moneyRange, type Shop, type ShopPage } from "@/lib/shop";
import { LeakPage } from "./LeakPage";
import s from "./shop.module.css";

const SHOPS = samples as unknown as Record<"web" | "shopee", Shop>;
const TABS = [["web", "Shop có web riêng"], ["shopee", "Shop trên Shopee"]] as const;

export function TryPage() {
  const [which, setWhich] = useState<keyof typeof SHOPS>("web");
  return (
    <main className={`${s.root} ${s.open}`}>
      <header className={s.top}>
        <b>MeshQuery</b>
        <span className={s.made}>Shop mẫu, số bịa</span>
        <div role="group" aria-label="Chọn shop mẫu">
          {TABS.map(([key, label]) => <button key={key} type="button" aria-pressed={which === key} onClick={() => setWhich(key)}>{label}</button>)}
        </div>
      </header>
      <LeakPage key={which} shop={SHOPS[which]} head={(page) => <Headline page={page} />} />
    </main>
  );
}

/** Câu to nhất trang: nền tảng khoe bao nhiêu, tiền thật bao nhiêu. */
function Headline({ page }: { page: ShopPage }) {
  const real = adMoney(page);
  return (
    <h1 className={s.boast}>
      <span>Nền tảng khoe <b>{money(page.claimed)}</b></span>
      {real ? <span>Tiền thật về <b>{real[0] === null ? `tối đa ${money(real[1])}` : moneyRange(real[0], real[1])}</b></span> : <span>Thật bao nhiêu? File đơn không cho biết</span>}
    </h1>
  );
}
