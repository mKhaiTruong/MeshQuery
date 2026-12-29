/** Data riêng của chủ shop (mục Shop trong /manager): kiểu dữ liệu của `/api/v1/shop` + phép tính lời / lỗ theo thanh lãi gộp. Số gốc đều do backend tính. */
import { call } from "./api";

export type ShopLine = { name: string; channel: string; spend: number; claimed: number; low: number | null; high: number };
export type ShopClaim = Pick<ShopLine, "name" | "channel" | "spend" | "claimed">;
export type ShopPage = {
  level: "campaign" | "channel" | "total";
  spend: number;
  claimed: number;
  low: number | null; // null = file không cho biết đầu thấp
  high: number;
  missing: string[];
  lines: ShopLine[];
  others: { name: string; high: number }[];
  claims: ShopClaim[];
};
export type Shop = { ads_files: string[]; orders_file: string; read_at: string; orders: number; notes: string[]; months: string[]; month: string; pages: Record<string, ShopPage> };
export type ShopQuestion = { key: string; text: string; options: { value: string; label: string }[] };
export type ReadResult = { question: ShopQuestion; shop?: undefined } | { shop: Shop; question?: undefined };

export const shopApi = {
  get: () => call<{ own: boolean; shop: Shop | null }>("/api/v1/shop"),
  addFile: (kind: "ads" | "orders", file: File) => call(`/api/v1/shop/files?kind=${kind}&name=${encodeURIComponent(file.name.slice(-200))}`, { method: "POST", body: file }),
  read: (answer?: { key: string; value: string }) => call<ReadResult>("/api/v1/shop/read", { method: "POST", body: JSON.stringify({ answer: answer ?? null }) }),
  forgetFiles: () => call("/api/v1/shop/files", { method: "DELETE" }),
  remove: () => call("/api/v1/shop", { method: "DELETE" }),
};

/** Một dòng trên trang: mất ít nhất / nhiều nhất bao nhiêu (null = không biết đầu cao). */
export type Row = { name: string; channel: string; spend: number; claimed: number; low: number | null; high: number | null; least: number; most: number | null; state: "losing" | "earning" | "unsure" | "idle" };

/** `margin` = phần còn lại của 1 đồng bán ra sau khi trừ giá vốn, trước quảng cáo. */
export function rowOf(line: ShopLine, margin: number): Row {
  const least = Math.max(0, line.spend - margin * line.high);
  const most = line.low === null ? null : Math.max(0, line.spend - margin * line.low);
  const state = !line.spend ? "idle" : margin * line.high < line.spend ? "losing" : most === 0 ? "earning" : "unsure";
  return { ...line, least, most, state };
}

/** File đơn không biết chiến dịch: chỉ kết luận được "lỗ kể cả khi tin hết số nền tảng báo", không bao giờ kết luận "có lãi". */
export function claimRow(claim: ShopClaim, margin: number): Row {
  const least = Math.max(0, claim.spend - margin * claim.claimed);
  return { ...claim, low: null, high: null, least, most: null, state: !claim.spend ? "idle" : least > 0 ? "losing" : "unsure" };
}

export type Summary = { least: number; most: number | null; why: string; rows: Row[]; rest: Row[]; byClaim: boolean };

export function summaryOf(page: ShopPage, margin: number): Summary {
  if (page.level === "total" && page.claims.length) {
    const rows = page.claims.map((claim) => claimRow(claim, margin)).sort((a, b) => b.least - a.least || b.spend - a.spend);
    const losing = rows.filter((row) => row.state === "losing");
    const each = losing.reduce((sum, row) => sum + row.least, 0);
    const whole = Math.max(0, page.spend - margin * page.high);
    const least = Math.max(each, whole);
    const why = !least
      ? "file đơn không cho biết quảng cáo có lãi hay lỗ"
      : whole >= each
        ? "quảng cáo lỗ, kể cả khi mọi đơn của shop đều nhờ quảng cáo"
        : `mất ở ${losing.length} chiến dịch, kể cả khi tin hết số nền tảng báo`;
    return { least, most: null, why, rows: losing, rest: rows.filter((row) => row.state === "unsure"), byClaim: true };
  }
  const rows = page.lines.map((line) => rowOf(line, margin)).sort((a, b) => b.least - a.least || b.spend - a.spend);
  const most = rows.some((row) => row.most === null) ? null : rows.reduce((sum, row) => sum + (row.most ?? 0), 0);
  return { least: rows.reduce((sum, row) => sum + row.least, 0), most, why: "quảng cáo đang lỗ", rows, rest: [], byClaim: false };
}

/** Tiền thật quảng cáo mang về, [thấp nhất, cao nhất], để đặt cạnh số nền tảng khoe. null = file đơn không ghi chiến dịch nên không biết. */
export function adMoney(page: ShopPage): [number | null, number] | null {
  if (page.level === "total") return null;
  const low = page.lines.some((line) => line.low === null) ? null : page.lines.reduce((sum, line) => sum + (line.low ?? 0), 0);
  return [low, page.lines.reduce((sum, line) => sum + line.high, 0)];
}

/** ROAS: 5.4812 → "5,48", cùng kiểu dấu phẩy với tiền. */
export const times = (roas: number) => roas.toFixed(2).replace(".", ",");

/** 45.712.345 → "45,7 triệu"; 1.250.000.000 → "1,25 tỉ". */
export const money = (value: number) =>
  value >= 1e9 ? `${(value / 1e9).toLocaleString("vi-VN", { maximumFractionDigits: 2 })} tỉ` : `${(value / 1e6).toLocaleString("vi-VN", { maximumFractionDigits: 1 })} triệu`;

/** "3 triệu" khi hai đầu bằng nhau, "5,02 – 5,1 tỉ" khi cùng đơn vị, "900 triệu – 1,2 tỉ" khi khác. */
export function moneyRange(least: number, most: number) {
  const [low, high] = [money(least), money(most)];
  if (low === high) return low;
  return low.split(" ")[1] === high.split(" ")[1] || !least ? `${low.split(" ")[0]} – ${high}` : `${low} – ${high}`;
}
