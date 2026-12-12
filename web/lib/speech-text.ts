/**
 * Văn bản hiển thị → văn bản cho giọng đọc ("Nghe báo cáo"). Hàm thuần: không React, không DOM.
 * Màn hình vẫn hiện chữ gốc; chỉ chữ đưa vào giọng đọc (Viettel / Piper / Web Speech) đi qua đây.
 *
 *   toSpeech(câu)        1 câu hiển thị → câu để đọc (từ điển, viết tắt, số, ký hiệu)
 *   splitClauses(câu)    câu để đọc → các vế ngắn (ngắt sau ":" ";", câu dài ngắt ở ",")
 *   numberToWords(n)     số nguyên → chữ tiếng Việt (tới hàng tỷ)
 */

/**
 * Từ điển phát âm: thuật ngữ tiếng Anh / viết tắt → cách đọc tiếng Việt. Khớp nguyên từ, không phân biệt hoa thường
 * (trừ mục `exact`); cụm dài được khớp trước cụm ngắn ("Google Ads" trước "Google", "Net Sales" trước "Sales"). Thêm từ: thêm 1 dòng.
 *
 * Quy ước phiên âm (đã duyệt):
 * 1. Thuật ngữ có nghĩa tiếng Việt quen dùng → đọc bằng nghĩa (kind "translate": Net Sales → doanh thu thuần, campaign → chiến dịch).
 * 2. Tên riêng / từ tiếng Anh → viết thành các âm tiết tiếng Việt, cách nhau bằng dấu cách, KHÔNG dùng gạch nối (kind "phonetic").
 *    - Cụm phụ âm tách bằng "ờ": pr → "pờ r" (Prospecting → pờ rốt pếch tinh), br → "bờ r" (Brand → bờ ren).
 *    - Âm cuối tiếng Việt không có → bỏ hoặc đổi thành t / c (Search → sớt, Ads → át, Traffic → tra phích).
 * 3. Viết tắt: quen đọc liền thành 1 từ thì đọc liền (ROI → rô i); còn lại đánh vần bằng tên chữ cái tiếng Việt (CTR → xê tê rờ).
 *    Viết tắt in hoa không có trong từ điển cũng được đánh vần tự động (luật đánh vần trong toSpeech).
 * Đơn vị sau số ("500tr", "500k", "2 pp") là luật trong toSpeech, không phải mục từ điển (để không khớp chữ "tr" / "k" đứng riêng).
 *
 * `kind`:
 * - "translate": đọc bằng nghĩa tiếng Việt — áp dụng cho mọi giọng.
 * - "phonetic": phiên âm theo chữ Việt — cho giọng đọc mọi chữ theo luật tiếng Việt (mọi giọng hiện có: Viettel, Piper, trình duyệt);
 *   giọng tự đọc được tiếng Anh thì có thể giữ nguyên chữ gốc (toSpeech english: "keep" — hiện chưa dùng).
 * `exact`: chỉ khớp đúng kiểu hoa thường của khóa (YoY / MoM / WoW — để không đọc nhầm "wow" trong câu thường).
 */
type DictEntry = { say: string; kind: "translate" | "phonetic"; exact?: true };
export const SPEECH_DICTIONARY: Readonly<Record<string, DictEntry>> = {
  // ── Chỉ số ROAS và hai cách tính
  "Reported ROAS": { say: "rờ o a ét nền tảng báo cáo", kind: "phonetic" },
  "Reconciled ROAS": { say: "rờ o a ét đối soát", kind: "phonetic" },
  ROAS: { say: "rờ o a ét", kind: "phonetic" },
  // "Reported / Reconciled ROAS" (mock evidence-only): hai chữ đứng riêng. Ở chế độ "keep" giữ tiếng Anh, như "Reported ROAS".
  Reported: { say: "nền tảng báo cáo", kind: "phonetic" },
  Reconciled: { say: "đối soát", kind: "phonetic" },

  // ── Dịch nghĩa
  "Net Sales": { say: "doanh thu thuần", kind: "translate" },
  campaign: { say: "chiến dịch", kind: "translate" },
  VND: { say: "đồng", kind: "translate" },
  Q1: { say: "quý một", kind: "translate" },
  Q2: { say: "quý hai", kind: "translate" },
  Q3: { say: "quý ba", kind: "translate" },
  Q4: { say: "quý bốn", kind: "translate" },
  domain: { say: "miền dữ liệu", kind: "translate" },
  revision: { say: "phiên bản", kind: "translate" },
  spend: { say: "chi tiêu", kind: "translate" },
  budget: { say: "ngân sách", kind: "translate" },
  revenue: { say: "doanh thu", kind: "translate" },
  orders: { say: "đơn hàng", kind: "translate" },
  impressions: { say: "lượt hiển thị", kind: "translate" },
  clicks: { say: "lượt nhấp", kind: "translate" },
  reach: { say: "lượt tiếp cận", kind: "translate" },
  YoY: { say: "so với cùng kỳ năm trước", kind: "translate", exact: true },
  MoM: { say: "so với tháng trước", kind: "translate", exact: true },
  WoW: { say: "so với tuần trước", kind: "translate", exact: true },
  USD: { say: "đô la Mỹ", kind: "translate" },

  // ── Nền tảng, kênh
  Sales: { say: "seo", kind: "phonetic" },
  TikTok: { say: "tích tốc", kind: "phonetic" },
  "TikTok Shop": { say: "tích tốc sốp", kind: "phonetic" },
  FB: { say: "phây búc", kind: "phonetic" },
  Facebook: { say: "phây búc", kind: "phonetic" },
  Google: { say: "gu gồ", kind: "phonetic" },
  "Google Ads": { say: "gu gồ át", kind: "phonetic" },
  Meta: { say: "mê ta", kind: "phonetic" },
  "Meta Ads": { say: "mê ta át", kind: "phonetic" },
  Ads: { say: "át", kind: "phonetic" },
  YouTube: { say: "diu túp", kind: "phonetic" },
  Instagram: { say: "in xờ ta gờ ram", kind: "phonetic" },
  Messenger: { say: "mét xen giơ", kind: "phonetic" },
  Zalo: { say: "da lô", kind: "phonetic" },
  Shopee: { say: "sốp pi", kind: "phonetic" },
  Lazada: { say: "la da đa", kind: "phonetic" },

  // ── Loại chiến dịch, mục tiêu, tệp
  Awareness: { say: "ơ oe nét", kind: "phonetic" },
  Consideration: { say: "con xi đơ rây sần", kind: "phonetic" },
  Conversion: { say: "con vơ sần", kind: "phonetic" },
  Traffic: { say: "tra phích", kind: "phonetic" },
  Prospecting: { say: "pờ rốt pếch tinh", kind: "phonetic" },
  Retarget: { say: "ri ta gét", kind: "phonetic" },
  Retargeting: { say: "ri ta gét tinh", kind: "phonetic" },
  Remarketing: { say: "ri ma két tinh", kind: "phonetic" },
  Lookalike: { say: "lúc cờ lai", kind: "phonetic" },
  Search: { say: "sớt", kind: "phonetic" },
  Brand: { say: "bờ ren", kind: "phonetic" },
  Generic: { say: "giê ne rích", kind: "phonetic" },
  Competitor: { say: "com pe ti tơ", kind: "phonetic" },
  Display: { say: "đi xờ pờ lây", kind: "phonetic" },
  Video: { say: "vi đi ô", kind: "phonetic" },
  Shopping: { say: "sóp pinh", kind: "phonetic" },
  "Performance Max": { say: "pơ pho mần mác", kind: "phonetic" },
  PMax: { say: "pi mác", kind: "phonetic" },
  Marketing: { say: "ma két tinh", kind: "phonetic" },
  "Flash Sale": { say: "phờ lát seo", kind: "phonetic" },
  "Black Friday": { say: "bờ lách phờ rai đây", kind: "phonetic" },
  Livestream: { say: "lai sờ trim", kind: "phonetic" },
  Voucher: { say: "vâu chơ", kind: "phonetic" },

  // ── Viết tắt
  ROI: { say: "rô i", kind: "phonetic" },
  CPC: { say: "xê pê xê", kind: "phonetic" },
  CPM: { say: "xê pê mờ", kind: "phonetic" },
  CPA: { say: "xê pê a", kind: "phonetic" },
  CPL: { say: "xê pê lờ", kind: "phonetic" },
  CTR: { say: "xê tê rờ", kind: "phonetic" },
  CVR: { say: "xê vê rờ", kind: "phonetic" },
  CR: { say: "xê rờ", kind: "phonetic" },
  AOV: { say: "a o vê", kind: "phonetic" },
  GMV: { say: "giê mờ vê", kind: "phonetic" },
  CAC: { say: "xê a xê", kind: "phonetic" },
  LTV: { say: "lờ tê vê", kind: "phonetic" },
  KPI: { say: "ca pê i", kind: "phonetic" },
  KOL: { say: "ca o lờ", kind: "phonetic" },
  KOC: { say: "ca o xê", kind: "phonetic" },
  SKU: { say: "ét ca u", kind: "phonetic" },
  COD: { say: "xê o đê", kind: "phonetic" },
  UTM: { say: "u tê mờ", kind: "phonetic" },
  GA4: { say: "giê a bốn", kind: "phonetic" },
};

/** Chữ cái Latin đọc kiểu Việt, để đánh vần viết tắt không có trong từ điển. */
const LETTERS: Readonly<Record<string, string>> = {
  A: "a", B: "bê", C: "xê", D: "đê", E: "e", F: "ép", G: "giê", H: "hát", I: "i", J: "gi", K: "ca", L: "lờ", M: "mờ",
  N: "nờ", O: "o", P: "pê", Q: "quy", R: "rờ", S: "ét", T: "tê", U: "u", V: "vê", W: "vê kép", X: "ích", Y: "i", Z: "dét",
};

const DIGITS = ["không", "một", "hai", "ba", "bốn", "năm", "sáu", "bảy", "tám", "chín"];

/** Ranh giới từ có dấu tiếng Việt (\b của JS chỉ hiểu chữ ASCII). */
const B_START = "(?<![\\p{L}\\p{N}])";
const B_END = "(?![\\p{L}\\p{N}])";

const escape = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
const spell = (letters: string) =>
  [...letters.toUpperCase()].map((c) => LETTERS[c] ?? c).join(" ");
const digitByDigit = (digits: string) => [...digits].map((d) => DIGITS[Number(d)]).join(" ");

/* ───────────── số ───────────── */

/**
 * 3 chữ số (0–999). `full`: đã có hàng cao hơn đứng trước → đọc cả "không trăm" và "linh"
 * (2026 → "hai nghìn không trăm hai mươi sáu", 1005 → "một nghìn không trăm linh năm").
 */
function triple(n: number, full: boolean): string {
  const [h, t, u] = [Math.floor(n / 100), Math.floor((n % 100) / 10), n % 10];
  const out: string[] = [];
  if (h > 0 || full) out.push(`${DIGITS[h]} trăm`);
  if (t === 0) {
    if (u > 0 && (h > 0 || full)) out.push("linh"); // 105 → một trăm linh năm
  } else out.push(t === 1 ? "mười" : `${DIGITS[t]} mươi`); // mười / mươi
  if (u > 0) {
    if (u === 1 && t >= 2) out.push("mốt"); // 21, 31… → mốt (11 vẫn là "mười một")
    else if (u === 5 && t >= 1) out.push("lăm"); // 15, 25… → lăm (105 vẫn là "linh năm")
    else out.push(DIGITS[u]);
  }
  return out.join(" ");
}

const SCALES = ["", "nghìn", "triệu", "tỷ"];

/** Số nguyên không âm → chữ, tới hàng tỷ (< 10¹²); lớn hơn thì đọc từng chữ số. */
export function numberToWords(n: number): string {
  if (!Number.isFinite(n) || n < 0 || !Number.isInteger(n)) return String(n);
  if (n === 0) return "không";
  if (n >= 1e12) return digitByDigit(String(n));
  const groups: number[] = [];
  for (let x = n; x > 0; x = Math.floor(x / 1000)) groups.push(x % 1000);
  const out: string[] = [];
  for (let g = groups.length - 1; g >= 0; g--) {
    if (groups[g] === 0) continue; // 1.000.000.000 → "một tỷ", không đọc các nhóm 000
    out.push(triple(groups[g], out.length > 0) + (SCALES[g] ? ` ${SCALES[g]}` : ""));
  }
  return out.join(" ");
}

/** Phần nguyên: số nguyên rất dài (mã) đọc từng chữ số. */
const intWords = (digits: string) => (digits.length > 12 ? digitByDigit(digits) : numberToWords(Number(digits)));

/** Phần thập phân: 1–2 chữ số đọc như số ("4,55" → "năm mươi lăm"); 3+ chữ số hoặc có số 0 đầu ("4,05") đọc từng chữ số. */
const fracWords = (digits: string) =>
  digits.length <= 2 && !(digits.length === 2 && digits[0] === "0") ? numberToWords(Number(digits)) : digitByDigit(digits);

/**
 * Một số dạng hiển thị → chữ. Kiểu Việt: "." ngăn nghìn, "," thập phân ("500.000", "6,5").
 * Số do backend in tất định dùng "." thập phân ("4.50 lần"): sau "." không đúng 3 chữ số → coi là thập phân.
 */
function readNumber(token: string): string {
  let int = token;
  let frac = "";
  if (/^\d{1,3}(\.\d{3})+(,\d+)?$/.test(token)) [int, frac = ""] = token.replace(/\./g, "").split(",");
  else if (token.includes(",")) [int, frac] = token.split(",");
  else if (token.includes(".")) {
    const [a, b] = token.split(".");
    [int, frac] = b.length === 3 ? [a + b, ""] : [a, b];
  }
  return frac ? `${intWords(int)} phẩy ${fracWords(frac)}` : intWords(int);
}

/** Đơn vị viết tắt đứng ngay sau số. */
const UNITS: Readonly<Record<string, string>> = { tr: "triệu", k: "nghìn", pp: "điểm phần trăm" };

const month = (mm: string, yyyy: string, saidMonth: boolean) =>
  `${saidMonth ? "" : "tháng "}${numberToWords(Number(mm))} năm ${numberToWords(Number(yyyy))}`;

/* ───────────── toSpeech ───────────── */

const norm = (s: string) => s.replace(/\s+/g, " ");

/** Regex khớp các mục của từ điển (cụm dài trước) và bảng tra theo chữ thường. */
function dictionary(kinds: readonly ("translate" | "phonetic")[]) {
  const entries = Object.entries(SPEECH_DICTIONARY).filter(([, v]) => kinds.includes(v.kind));
  const re = new RegExp(
    `${B_START}(${entries
      .map(([k]) => k)
      .sort((a, b) => b.length - a.length) // cụm dài trước
      .map((k) => escape(k).replace(/ /g, "\\s+"))
      .join("|")})${B_END}`,
    "giu",
  );
  const lookup = new Map(entries.map(([k, v]) => [norm(k).toLowerCase(), { ...v, key: k }]));
  /** Chữ khớp → cách đọc; mục `exact` sai hoa thường ("wow") → giữ nguyên. */
  const say = (m: string) => {
    const e = lookup.get(norm(m).toLowerCase());
    return !e || (e.exact && norm(m) !== e.key) ? m : e.say;
  };
  return { re, lookup, say };
}
const DICT_ALL = dictionary(["translate", "phonetic"]);
const DICT_TRANSLATE = dictionary(["translate"]);

export type SpeechOptions = {
  /** "phonetic" (mặc định): phiên âm thuật ngữ tiếng Anh + đánh vần viết tắt. "keep": giữ nguyên (cho giọng tự đọc được tiếng Anh; hiện chưa dùng). */
  english?: "phonetic" | "keep";
};

const CURRENCY = String.raw`(?:VND|USD|đồng|đ|₫)(?![\p{L}\p{N}_])`;
const SERIES_VALUE = String.raw`(?:[+−-]?\d+(?:[.,]\d+)*(?:[ \t]*(?:tỷ|triệu|nghìn|tr|k)(?![\p{L}\p{N}_]))?|[–—])(?:[ \t]*${CURRENCY})?`;
const NUMERIC_SERIES = new RegExp(String.raw`(?<![\p{L}\p{N}_.,/-])${SERIES_VALUE}(?:[ \t]*[→←↑↓][ \t]*${SERIES_VALUE})+`, "giu");
const HAS_CURRENCY = new RegExp(String.raw`(?<![\p{L}_])${CURRENCY}`, "iu");
const EMPTY_SERIES_VALUE = new RegExp(String.raw`(^|[\s:(→←↑↓])[–—](?=\s*(?:[→←↑↓]|$|[,;)]|${CURRENCY}))`, "giu");

/**
 * 1 câu hiển thị → câu để đọc. `english: "keep"` chỉ áp dụng mục "translate" của từ điển cùng các luật số / ký hiệu / ngày tháng;
 * bỏ qua mục "phonetic" và luật đánh vần viết tắt.
 */
export function toSpeech(text: string, { english = "phonetic" }: SpeechOptions = {}): string {
  const keep = english === "keep";
  const dict = keep ? DICT_TRANSLATE : DICT_ALL;
  let s = text;

  // 0. Dấu đầu dòng của danh sách ("- FB…").
  s = s.replace(/^\s*[-•*]\s+/, "");
  // Đơn vị tiền có thể chỉ xuất hiện ở cuối cả chuỗi. Chuyển mũi tên trước khi đọc số và thay tên đơn vị.
  s = s.replace(NUMERIC_SERIES, (series) => HAS_CURRENCY.test(series)
    ? series.replace(EMPTY_SERIES_VALUE, "$1trống").replace(/[→↑]/g, " lên ").replace(/[←↓]/g, " xuống ")
    : series);
  // 0. Số thứ tự đầu câu ("1. FB…", "2) B…") → "một, …" (nghỉ ngắn bằng dấu phẩy, không thành câu "một." riêng).
  s = s.replace(/^\s*(\d{1,3})[.)]\s+/, (_, n: string) => `${numberToWords(Number(n))}, `);
  // 0. Mã campaign "fb_1024" → "mã phây búc một không hai bốn" (tiền tố theo từ điển hoặc đánh vần, số đọc từng chữ số).
  s = s.replace(new RegExp(`${B_START}([a-z]{1,5})_(\\d+)${B_END}`, "giu"), (_, p: string, d: string) => {
    const prefix = keep ? p.toUpperCase() : (DICT_ALL.lookup.get(p.toLowerCase())?.say ?? spell(p));
    return `mã ${prefix} ${digitByDigit(d)}`;
  });

  // 1. Từ điển phát âm (1 lượt, cụm dài trước → không đọc lại chữ đã thay).
  s = s.replace(dict.re, dict.say);
  // YoY / MoM / WoW đã đọc thành "so với …": câu gốc có sẵn "so với" ngay trước ("so với MoM") → không lặp.
  s = s.replace(/(so với)\s+so với\b/giu, "$1");

  // 2. Viết tắt 2–5 chữ in hoa còn lại → đánh vần ("ABC" → "a bê xê").
  if (!keep) s = s.replace(new RegExp(`${B_START}[A-Z]{2,5}${B_END}`, "gu"), (m) => spell(m));

  // 3. Ngày tháng (trước phép tính, để "2026-10" không thành "trừ"): "10/2026", "2026-10" → "tháng mười năm …";
  //    đã có chữ "tháng" ngay trước thì không lặp.
  s = s.replace(/(tháng\s+)?(\d{1,2})\/(\d{4})(?!\d)/giu, (_, t: string | undefined, mm: string, yyyy: string) => (t ?? "") + month(mm, yyyy, !!t));
  s = s.replace(/(tháng\s+)?(?<!\d)(\d{4})-(\d{1,2})(?!\d)/giu, (_, t: string | undefined, yyyy: string, mm: string) => (t ?? "") + month(mm, yyyy, !!t));
  // 3. Phép tính giữa hai số: × / x → nhân, + → cộng, − / - → trừ, / → trên.
  s = s.replace(/(\d)\s*[×xX]\s*(?=\d)/g, "$1 nhân ");
  s = s.replace(/(\d)\s*\+\s*(?=\d)/g, "$1 cộng ");
  s = s.replace(/(\d)\s*[−-]\s*(?=\d)/g, "$1 trừ ");
  s = s.replace(/(\d)\s*\/\s*(?=\d)/g, "$1 trên ");
  // Dấu của số chênh lệch đứng trước số ("+2 pp", "−3%"): + → cộng, − → trừ.
  s = s.replace(/(^|[\s(:])\+(?=\d)/gu, "$1cộng ");
  s = s.replace(/(^|[\s(:])−(?=\d)/gu, "$1trừ ");
  // 3. Đơn vị: "500.000đ" → "… đồng"; tỷ / triệu giữ nguyên.
  s = s.replace(/(\d)\s?đ(?![\p{L}])/gu, "$1 đồng");
  // 3. Số, kèm đơn vị ngay sau (có hoặc không có dấu cách): % → "phần trăm"; tr → "triệu"; k / K → "nghìn"; pp → "điểm phần trăm"
  //    ("1,5tr" → "một phẩy năm triệu", "+2 pp" → "… hai điểm phần trăm"). Đơn vị phải đứng riêng: "5 trăm", "2kg" không khớp.
  s = s.replace(
    /(\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:[.,]\d+)?)(?:(\s*%)|\s?(tr|k|pp)(?![\p{L}\p{N}]))?/giu,
    (_, n: string, pct: string | undefined, unit: string | undefined) =>
      readNumber(n) + (pct ? " phần trăm" : unit ? ` ${UNITS[unit.toLowerCase()]}` : ""),
  );

  // 4. Ký hiệu.
  // Gạch đứng một mình làm ô trống của chuỗi số ("– → – → 200"): đọc "trống" thay vì ngắt nghỉ.
  s = s.replace(EMPTY_SERIES_VALUE, "$1trống");
  s = s.replace(/=/g, " bằng ");
  s = s.replace(/[→←↑↓]/g, " sang ");
  // "/" giữa hai chữ ("Reported / Reconciled") là "hay"; giữa hai số đã thành "trên" ở bước 3.
  s = s.replace(/\s*\/\s*/g, " hay ");
  s = s.replace(/["“”'‘’]/g, ""); // bỏ ngoặc kép, giữ chữ bên trong
  s = s.replace(/\s*[—–]\s*/g, ", "); // gạch dài → nghỉ
  s = s.replace(/\s*[()]\s*/g, ", "); // ngoặc → nghỉ

  // 5. Gom khoảng trắng và dấu phẩy lặp; bỏ phẩy thừa trước dấu câu / đầu, cuối câu.
  s = s.replace(/\s+/g, " ");
  s = s.replace(/\s*,(?:\s*,)*\s*/g, ", ");
  s = s.replace(/\s+([.,:;!?])/g, "$1");
  s = s.replace(/,([.:;!?])/g, "$1");
  s = s.replace(/([:;]),/g, "$1");
  s = s.replace(/^[\s,]+|[\s,]+$/g, "");
  return s;
}

/* ───────────── splitClauses ───────────── */

const CLAUSE_MAX_WORDS = 12;
const CLAUSE_MIN_WORDS = 3;
const words = (s: string) => s.split(/\s+/).filter(Boolean).length;

/** Gộp vế < 3 từ vào vế bên cạnh (ưu tiên vế trước; vế đầu thì gộp vào vế sau). */
function mergeShort(parts: string[]): string[] {
  const out: string[] = [];
  for (const p of parts) {
    if (out.length && (words(p) < CLAUSE_MIN_WORDS || words(out[out.length - 1]) < CLAUSE_MIN_WORDS)) out[out.length - 1] += ` ${p}`;
    else out.push(p);
  }
  return out;
}

/**
 * Câu để đọc → các vế ngắn hơn, để giọng đọc nghỉ ở chỗ hợp lý:
 * - luôn ngắt sau ":" và ";";
 * - vế còn dài hơn ~12 từ thì ngắt ở "," (số thập phân đã thành "phẩy" ở toSpeech nên không cắt nhầm số);
 * - không tạo vế dưới 3 từ: gộp vào vế bên cạnh.
 */
export function splitClauses(speech: string): string[] {
  const out: string[] = [];
  for (const segment of speech.split(/(?<=[:;])\s+/)) {
    if (words(segment) <= CLAUSE_MAX_WORDS) {
      out.push(segment);
      continue;
    }
    // Gom các mẩu giữa dấu phẩy cho tới khi vế sắp vượt ~12 từ.
    let current = "";
    for (const piece of segment.split(/(?<=,)\s+/)) {
      if (current && words(current) >= CLAUSE_MIN_WORDS && words(current) + words(piece) > CLAUSE_MAX_WORDS) {
        out.push(current);
        current = piece;
      } else current = current ? `${current} ${piece}` : piece;
    }
    if (current) out.push(current);
  }
  return mergeShort(out.map((p) => p.trim()).filter(Boolean));
}

/* ───────────── splitDisplayClauses ───────────── */

/** Số liệu trong một đoạn hiển thị (để quyết định ngắt ở "nhưng" / trước ngoặc). */
const HAS_NUMBER = /\d/;

/**
 * Câu HIỂN THỊ → các vế (đoạn con của câu gốc, đã trim), để mỗi vế vừa là 1 part để đọc (toSpeech từng vế) vừa biết chữ gốc
 * đang đọc (làm nổi biểu đồ theo vế). Ranh giới giống splitClauses (trên chữ đã đọc), cộng 2 chỗ ngắt mới:
 * - luôn ngắt sau ":" / ";" (có khoảng trắng sau) và quanh gạch dài " — " / " – " giữa chữ (gạch làm ô trống "– →" thì không);
 * - ngắt trước "(" khi trong ngoặc có số ("(dưới 0,7 × 6,5 = 4,55)", "(fb_1024)"); "(chưa có đơn)" thì không;
 * - ngắt trước "nhưng" khi cả hai bên đều có số ("ROAS 6,5 nhưng đối soát … 2,6": mỗi bên một giá trị);
 * - vế còn dài hơn ~12 từ (đếm trên chữ đã đọc) thì ngắt ở ", " (dấu phẩy có khoảng trắng sau → không cắt "6,5");
 * - không tạo vế dưới 3 từ đọc: gộp vào vế bên cạnh ("TikTok Awareness" đọc 5 từ → đứng riêng được).
 */
export function splitDisplayClauses(sentence: string): string[] {
  const spoken = (a: number, b: number) => words(toSpeech(sentence.slice(a, b)));
  // 1. Ranh giới cứng: vị trí bắt đầu vế mới.
  const hard = new Set<number>();
  for (const m of sentence.matchAll(/[:;](?=\s)/g)) hard.add(m.index + 1);
  for (const m of sentence.matchAll(/\s[—–](?=\s)(?!\s*(?:[→←↑↓]|$|[,;)]))/gu)) {
    if (/[\p{L}\p{N})]\s*$/u.test(sentence.slice(0, m.index + 1))) hard.add(m.index);
  }
  const cuts = [0, ...[...hard].sort((a, b) => a - b), sentence.length];
  const spans: [number, number][] = [];
  for (let h = 0; h < cuts.length - 1; h++) {
    const [a, b] = [cuts[h], cuts[h + 1]];
    // 2. Ngắt mềm luôn áp dụng: trước "(" có số, trước "nhưng" khi hai bên đều có số.
    const soft = [a];
    for (const m of sentence.slice(a, b).matchAll(/\s\(([^()]*)\)/g)) if (HAS_NUMBER.test(m[1])) soft.push(a + m.index);
    for (const m of sentence.slice(a, b).matchAll(/\snhưng\s/giu)) {
      const at = a + m.index;
      if (HAS_NUMBER.test(sentence.slice(a, at)) && HAS_NUMBER.test(sentence.slice(at, b))) soft.push(at);
    }
    soft.sort((x, y) => x - y);
    soft.push(b);
    for (let k = 0; k < soft.length - 1; k++) {
      const [c, d] = [soft[k], soft[k + 1]];
      if (spoken(c, d) <= CLAUSE_MAX_WORDS) {
        spans.push([c, d]);
        continue;
      }
      // 3. Vế dài: gom các mẩu giữa ", " tới khi sắp vượt ~12 từ.
      const commas = [...sentence.slice(c, d).matchAll(/,(?=\s)/g)].map((m) => c + m.index + 1);
      let start = c;
      let prev = c;
      for (const cut of [...commas, d]) {
        if (prev > start && spoken(start, prev) >= CLAUSE_MIN_WORDS && spoken(start, cut) > CLAUSE_MAX_WORDS) {
          spans.push([start, prev]);
          start = prev;
        }
        prev = cut;
      }
      spans.push([start, d]);
    }
  }
  // 4. Gộp vế < 3 từ đọc vào vế bên cạnh (ưu tiên vế trước; vế đầu gộp vào vế sau).
  const merged: [number, number][] = [];
  for (const sp of spans) {
    if (!sentence.slice(sp[0], sp[1]).trim()) continue;
    const last = merged[merged.length - 1];
    if (last && (spoken(sp[0], sp[1]) < CLAUSE_MIN_WORDS || spoken(last[0], last[1]) < CLAUSE_MIN_WORDS)) last[1] = sp[1];
    else merged.push([sp[0], sp[1]]);
  }
  return merged.map(([a, b]) => sentence.slice(a, b).trim()).filter(Boolean);
}
