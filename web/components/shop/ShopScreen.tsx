"use client";
/**
 * Mục Shop trong /manager, chỉ cho người tự mang data: thả 2 file → trả lời vài câu chỉ chủ shop biết → trang tiền rò.
 * Chữ của app = tiếng Anh; câu hỏi về file và báo cáo = tiếng Việt (luật chung của app). Tính lời / lỗ ở lib/shop.ts.
 */
import { useEffect, useState } from "react";
import { USE_MOCK } from "@/lib/api";
import { ApiRequestError } from "@/lib/api-error";
import { shopApi, type ReadResult, type Shop, type ShopQuestion } from "@/lib/shop";
import { LeakPage } from "./LeakPage";
import s from "./shop.module.css";

const ERRORS: Record<string, string> = {
  files_missing: "Choose both files first.",
  too_many_files: "At most 5 ads reports.",
  file_too_large: "This file is too large.",
  empty_file: "This file has no data.",
  unreadable: "This file could not be read. Try exporting it again as CSV UTF-8.",
  not_saved: "The files were read but the page could not be built. Your old data is still here.",
  shop_in_use: "Your data is being read right now. Try again in a few seconds.",
  shop_busy: "Many people are uploading right now. Try again in a few minutes.",
};
const said = (error: unknown) => (error instanceof ApiRequestError ? (ERRORS[error.body.code] ?? "Something went wrong. Try again.") : "Something went wrong. Try again.");

/** Data của người đang đăng nhập. `own` = họ chỉ hỏi trên file tự thả vào; Manager của công ty (data có sẵn) → false, UI không đổi. */
export function useShop() {
  const [own, setOwn] = useState(false);
  const [shop, setShop] = useState<Shop | null>(null);
  useEffect(() => {
    if (USE_MOCK) return;
    let here = true;
    shopApi.get().then((found) => { if (here) { setOwn(found.own); setShop(found.shop); } }, () => undefined); // cờ tắt = 404 → như chưa có tính năng này
    return () => { here = false; };
  }, []);
  return { own, shop, setShop };
}

/** Chưa có data → chỗ thả file; có rồi → trang tiền rò + thay / xoá file. */
export function ShopScreen({ shop, onShop }: { shop: Shop | null; onShop: (shop: Shop | null) => void }) {
  const [adding, setAdding] = useState(false);
  const [error, setError] = useState("");
  const remove = async () => {
    if (!window.confirm("Delete this shop's data and its questions? This cannot be undone.")) return;
    try { await shopApi.remove(); onShop(null); } catch (failure) { setError(said(failure)); }
  };
  return (
    <section className={s.root} aria-label="Shop" data-shop>
      {error && <p className={s.error} role="alert">{error}</p>}
      {shop && !adding ? (
        <>
          <p className={s.tools}>
            <button type="button" onClick={() => setAdding(true)}>Replace files</button>
            <button type="button" onClick={remove}>Delete data</button>
          </p>
          <LeakPage shop={shop} />
        </>
      ) : (
        <AddFiles onDone={(found) => { setAdding(false); setError(""); onShop(found); }} onCancel={shop ? () => setAdding(false) : undefined} />
      )}
    </section>
  );
}

function AddFiles({ onDone, onCancel }: { onDone: (shop: Shop) => void; onCancel?: () => void }) {
  const [ads, setAds] = useState<File[]>([]);
  const [orders, setOrders] = useState<File[]>([]);
  const [question, setQuestion] = useState<ShopQuestion | null>(null);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");

  const run = async (what: string, work: () => Promise<ReadResult>) => {
    setBusy(what);
    setError("");
    try {
      const found = await work();
      if (found.shop) return onDone(found.shop);
      setQuestion(found.question);
    } catch (failure) {
      setQuestion(null);
      setError(said(failure));
    } finally {
      setBusy("");
    }
  };
  const start = () => run("Reading your files…", async () => {
    await shopApi.forgetFiles(); // lần thử trước có thể còn file trong RAM
    for (const file of ads) await shopApi.addFile("ads", file);
    await shopApi.addFile("orders", orders[0]);
    return shopApi.read();
  });
  const again = () => { setQuestion(null); setAds([]); setOrders([]); void shopApi.forgetFiles().catch(() => undefined); };

  if (busy) return <p className={s.quiet} role="status">{busy}</p>;
  if (question)
    return (
      <section className={s.ask}>
        <h1>{question.text}</h1>
        <div className={s.options}>
          {question.options.map((option) => (
            <button key={option.value} type="button" onClick={() => run("Reading your files…", () => shopApi.read({ key: question.key, value: option.value }))}>{option.label}</button>
          ))}
        </div>
        <button type="button" className={s.link} onClick={again}>Choose other files</button>
      </section>
    );
  return (
    <section className={s.add}>
      <h1>Where do your ads lose money?</h1>
      <div className={s.drops}>
        <Drop label="Ads report" hint="CSV, split by day" files={ads} many onFiles={setAds} />
        <Drop label="Order list" hint="CSV, one line per order" files={orders} onFiles={setOrders} />
      </div>
      {error && <p className={s.error} role="alert">{error}</p>}
      <button type="button" className={s.go} disabled={!ads.length || !orders.length} onClick={start}>Read files</button>
      {onCancel && <button type="button" className={s.link} onClick={onCancel}>Cancel</button>}
      <p className={s.quiet}>Customer names, phones and addresses are never saved.</p>
    </section>
  );
}

function Drop({ label, hint, files, many = false, onFiles }: { label: string; hint: string; files: File[]; many?: boolean; onFiles: (files: File[]) => void }) {
  const [over, setOver] = useState(false);
  const take = (list: FileList | null) => list?.length && onFiles(many ? [...list].slice(0, 5) : [list[0]]);
  return (
    <label
      className={s.drop}
      data-over={over}
      data-filled={files.length > 0}
      onDragOver={(e) => { e.preventDefault(); setOver(true); }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => { e.preventDefault(); setOver(false); take(e.dataTransfer.files); }}
    >
      <input type="file" accept=".csv,.txt,.tsv,text/csv" multiple={many} aria-label={label} onChange={(e) => take(e.target.files)} />
      <b>{label}</b>
      <span>{files.length ? files.map((file) => file.name).join(", ") : hint}</span>
    </label>
  );
}
