"use client";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { splitDisplayClauses, toSpeech } from "../lib/speech-text";

/** "downloading": tải model Piper lần đầu · "loading": đang tạo audio của câu sắp phát. */
export type ReaderStatus = "idle" | "downloading" | "loading" | "playing" | "paused";

/** Ký tự kết thúc câu. */
const END = new Set([".", "!", "?", "…"]);
/** Ký tự đóng có thể đứng ngay sau dấu kết câu: `thấp."`, `(… 4,55).`, `”`. */
const CLOSERS = new Set(['"', "'", "”", "’", "»", ")", "]"]);
const OPEN = new Set(["(", "["]);
const CLOSE = new Set([")", "]"]);
const isSpace = (c: string | undefined) => c === undefined || /\s/.test(c);

/**
 * Tách đoạn văn tiếng Việt thành câu (hàm thuần, dùng lại ở bước highlight câu).
 *
 * Cắt khi gặp xuống dòng, hoặc dấu `. ! ? …` (kèm dấu đóng ngoặc / ngoặc kép ngay sau) mà theo sau là khoảng trắng
 * hoặc hết chuỗi. Không cắt:
 * - trong số thập phân kiểu Việt ("6,5", "2,85 tỷ"): dấu phẩy không phải dấu kết câu; số dạng "2.5" cũng không,
 *   vì sau dấu chấm là chữ số chứ không phải khoảng trắng;
 * - trong ngoặc tròn / vuông: "(dưới 0,7 × 6,5 = 4,55. Xem bảng)" là một phần của câu ngoài;
 * - sau số thứ tự đầu dòng ("1. FB Q4…", "12. …"; 1–3 chữ số, đứng đầu dòng / đầu văn bản, theo sau là dấu cách):
 *   "1. FB Q4 Retarget có ROAS 6,0." là MỘT câu. ("1) …" vốn không bị cắt: ")" không phải dấu kết câu.)
 * Câu rỗng bị bỏ, mỗi câu đã trim. Mỗi câu là một đoạn con (đã trim) của `text`, theo thứ tự → tìm lại được bằng indexOf.
 *
 * splitSentences("Xếp hạng:\n1. A cao nhất.\n2. B thấp hơn.") → ["Xếp hạng:", "1. A cao nhất.", "2. B thấp hơn."]
 */
export function splitSentences(text: string | null | undefined): string[] {
  if (!text) return [];
  const out: string[] = [];
  let depth = 0;
  let start = 0;
  const push = (end: number) => {
    const s = text.slice(start, end).trim();
    if (s) out.push(s);
    start = end;
  };
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (c === "\n") {
      push(i + 1);
      depth = 0;
      continue;
    }
    if (OPEN.has(c)) depth++;
    else if (CLOSE.has(c)) depth = Math.max(0, depth - 1);
    if (!END.has(c) || depth > 0) continue;
    // Số thứ tự đầu dòng: "1. …" — chỉ có (khoảng trắng +) 1–3 chữ số từ đầu dòng tới dấu chấm, sau đó là dấu cách.
    if (c === "." && (text[i + 1] === " " || text[i + 1] === "\t") && /^[ \t]*\d{1,3}$/.test(text.slice(text.lastIndexOf("\n", i - 1) + 1, i))) {
      continue;
    }
    // Gom dấu kết câu lặp ("?!", "...") và dấu đóng ngay sau.
    let j = i + 1;
    while (j < text.length && (END.has(text[j]) || CLOSERS.has(text[j]))) j++;
    if (!isSpace(text[j])) continue;
    push(j);
    i = j - 1;
  }
  push(text.length);
  return out;
}

export function reportReaderSentences(summary: string | null, conclusion: string | null) {
  const summarySentences = splitSentences(summary);
  return { summarySentences, sentences: [...summarySentences, ...splitSentences(conclusion)] };
}

const synth = () => (typeof window !== "undefined" && "speechSynthesis" in window && "SpeechSynthesisUtterance" in window ? window.speechSynthesis : null);

/** Giọng tiếng Việt: lang bắt đầu bằng "vi"; ưu tiên vi-VN, rồi giọng cài trên máy (localService). */
function pickVietnamese(voices: SpeechSynthesisVoice[]): SpeechSynthesisVoice | null {
  const lang = (v: SpeechSynthesisVoice) => v.lang.toLowerCase().replace("_", "-");
  const vi = voices.filter((v) => lang(v).startsWith("vi"));
  const score = (v: SpeechSynthesisVoice) => (lang(v) === "vi-vn" ? 2 : 0) + (v.localService ? 1 : 0);
  return vi.sort((a, b) => score(b) - score(a))[0] ?? null;
}

/* ───────────── chọn nguồn giọng ───────────── */

/**
 * NEXT_PUBLIC_TTS_ENGINE (build-time): "viettel" = Viettel AI TTS qua /api/tts (rồi Piper, rồi giọng trình duyệt);
 * "piper" (mặc định) = Piper trong trình duyệt; "browser" = chỉ giọng trình duyệt.
 */
const PREFERRED: "viettel" | "piper" | "browser" =
  process.env.NEXT_PUBLIC_TTS_ENGINE === "viettel" ? "viettel" : process.env.NEXT_PUBLIC_TTS_ENGINE === "browser" ? "browser" : "piper";

export type ReaderEngine = "checking" | "viettel" | "piper" | "browser";
/** Engine phát bằng HTMLAudioElement (audio tạo sẵn, có cache / tạo trước). */
type AudioEngine = "viettel" | "piper";

/* ───────────── Viettel AI TTS (qua route server /api/tts) ───────────── */

/** Route server giữ token Viettel; trình duyệt chỉ biết đã bật chưa và tên giọng (để ghi nguồn). */
async function viettelStatus(): Promise<{ enabled: boolean; voice: string | null }> {
  try {
    const res = await fetch("/api/tts", { cache: "no-store" });
    if (!res.ok) return { enabled: false, voice: null };
    const body = (await res.json()) as { enabled?: unknown; voice?: unknown };
    return { enabled: body.enabled === true, voice: typeof body.voice === "string" ? body.voice : null };
  } catch {
    return { enabled: false, voice: null };
  }
}

/**
 * Gọi qua mạng → tạo trước 2 part; lỗi tạm (502/503/mạng) thử lại 1 lần sau 1,5 s.
 * Hết hạn mức ký tự ("quota") / token sai ("auth"): không thử lại, chuyển ngay sang giọng dự phòng.
 */
const VIETTEL_PREFETCH = 2;
const VIETTEL_RETRY_MS = 1500;

class ViettelError extends Error {
  constructor(readonly retry: boolean, message: string) {
    super(message);
  }
}

async function viettelSpeakOnce(text: string): Promise<Blob> {
  let res: Response;
  try {
    res = await fetch("/api/tts", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ text }) });
  } catch (e) {
    throw new ViettelError(true, `mạng: ${(e as Error).message}`);
  }
  if (!res.ok) {
    const code = await res
      .json()
      .then((b: { error?: unknown }) => b.error)
      .catch(() => undefined);
    const final = code === "quota" || code === "auth" || code === "not_configured";
    throw new ViettelError(!final && (res.status === 502 || res.status === 503), `HTTP ${res.status}${code ? ` ${code}` : ""}`);
  }
  return res.blob();
}

/* ───────────── Piper (TTS chạy ngay trong trình duyệt: WASM + onnxruntime-web) ───────────── */

type Vits = typeof import("@diffusionstudio/vits-web");
type Progress = import("@diffusionstudio/vits-web").Progress;

/** Giọng Piper cố định (lần đầu tải model rồi lưu OPFS). VAIS1000 là CC BY 4.0 → phải ghi nguồn (PIPER_CREDIT, ở title nút Nghe). */
const PIPER_VOICE = "vi_VN-vais1000-medium" satisfies import("@diffusionstudio/vits-web").VoiceId;
export const PIPER_CREDIT = "Piper, giọng VAIS1000 (CC BY 4.0)";

/** Thư viện nạp khi cần (lần bấm Nghe đầu), không vào bundle ban đầu, không chạy phía server. Nạp lỗi → lần sau thử lại. */
let vits: Promise<Vits> | null = null;
const loadVits = () => (vits ??= import("@diffusionstudio/vits-web").catch((e) => ((vits = null), Promise.reject(e))));

/** Piper cần WebAssembly, Worker và OPFS (navigator.storage.getDirectory) để lưu model. */
function piperSupported(): boolean {
  return (
    typeof window !== "undefined" &&
    typeof WebAssembly === "object" &&
    typeof Worker === "function" &&
    typeof navigator !== "undefined" &&
    typeof navigator.storage?.getDirectory === "function"
  );
}

/** Engine dự phòng khi không dùng Viettel: Piper nếu trình duyệt chạy được (và không bị tắt), không thì giọng trình duyệt. */
const localEngine = (): "piper" | "browser" => (PREFERRED !== "browser" && piperSupported() ? "piper" : "browser");

/** Model đã nằm trong OPFS chưa. Lỗi → coi như chưa (sẽ tải). */
async function modelStored(voiceId: import("@diffusionstudio/vits-web").VoiceId): Promise<boolean> {
  try {
    return (await (await loadVits()).stored()).includes(voiceId);
  } catch {
    return false;
  }
}

/**
 * Tốc độ đọc cố định 0,85× (không còn chọn tốc độ; giá trị cũ "report_reader_rate" trong localStorage không còn được đọc):
 * playbackRate của Viettel / Piper và rate của Web Speech. Piper vais1000 đọc khá nhanh nên chậm lại một chút.
 */
export const READER_RATE = 0.85;
/** Nghỉ giữa 2 câu / giữa 2 vế của cùng câu (ms). */
const GAP_SENTENCE_MS = 350;
const GAP_CLAUSE_MS = 150;

/**
 * Đơn vị phát: 1 vế của câu hiển thị `sentence`. `source`: vế gốc trên màn hình (splitDisplayClauses) — để biết chữ đang đọc
 * (làm nổi đúng thanh / điểm của biểu đồ); `text`: vế đó sau toSpeech (chữ đưa vào giọng đọc).
 */
export type ReaderPart = { sentence: number; text: string; source: string };
type Part = ReaderPart;

/**
 * Cách đọc thuật ngữ tiếng Anh theo engine. Hiện mọi engine đọc chữ theo luật tiếng Việt (chưa biết Viettel có đọc được tiếng Anh)
 * → "phonetic". Engine nào tự đọc được tiếng Anh thì đổi thành "keep".
 */
const ENGLISH: Record<ReaderEngine, "phonetic" | "keep"> = { checking: "phonetic", viettel: "phonetic", piper: "phonetic", browser: "phonetic" };

/** Câu hiển thị → chia vế trên chữ hiển thị → toSpeech từng vế (theo kiểu của engine). Vế đọc ra rỗng bị bỏ. */
const buildParts = (sentences: string[], engine: ReaderEngine): Part[] => {
  const english = ENGLISH[engine];
  return sentences.flatMap((s, sentence) =>
    splitDisplayClauses(s)
      .map((source) => ({ sentence, source, text: toSpeech(source, { english }) }))
      .filter((p) => p.text.trim()),
  );
};

/**
 * Đọc to một đoạn văn tiếng Việt.
 *
 * `sentences` / `index` / `total` là câu hiển thị (màn hình). Bên trong, mỗi câu → toSpeech (đọc đúng thuật ngữ, số, ký hiệu)
 * → splitClauses (câu dài chia vế) → các "part"; phát lần lượt từng part, nghỉ ~350 ms giữa 2 câu và ~150 ms giữa 2 vế.
 * Danh sách part dựng lại khi đổi engine (kể cả lúc dự phòng), để mỗi engine nhận đúng kiểu chữ của nó.
 *
 * Nguồn giọng (`engine`), theo thứ tự dự phòng viettel → piper → browser:
 * - "viettel": Viettel AI TTS, gọi qua route server /api/tts (token không lộ ra trình duyệt; mỗi yêu cầu trừ hạn mức ký tự tháng).
 *   Chỉ dùng khi NEXT_PUBLIC_TTS_ENGINE = "viettel" và GET /api/tts báo đã cấu hình. Mỗi part một POST /api/tts → audio; tạo trước 2 part.
 * - "piper": Piper (giọng cố định VAIS1000), chạy trong trình duyệt (@diffusionstudio/vits-web). Lần đầu dùng giọng
 *   thì tải model của giọng đó (`status = "downloading"`, `progress` 0–100) rồi lưu OPFS; các lần sau đọc ngay. Tạo trước 1 part.
 * - "browser": Web Speech API, mỗi part một utterance (rate = READER_RATE).
 * - "checking": lúc mới mount, trước khi xét trình duyệt / hỏi /api/tts.
 * Viettel và Piper phát bằng một HTMLAudioElement dùng chung (playbackRate = READER_RATE, giữ cao độ); các yêu cầu tạo audio chạy nối đuôi,
 * tối đa 1 cái một lúc. Engine lỗi → engine kế tiếp đọc tiếp từ câu đang lỗi, và dùng engine đó cho phần còn lại của màn.
 *
 * Đổi `text`, unmount hoặc rời trang → dừng hết (audio, speechSynthesis, blob URL, hẹn giờ nghỉ). Yêu cầu tạo audio không hủy được:
 * kết quả về muộn (sai lượt) bị thu hồi và bỏ; model Piper tải xong vẫn được lưu cho lần sau.
 * Tạm dừng trong lúc nghỉ giữa 2 part → không phát gì; Tiếp → phát part kế.
 * `supported` / `hasVietnameseVoice` / `voicesReady` nói về giọng trình duyệt; `voicesReady` = đã kiểm xong (giọng đã tải, hoặc biết
 * là không hỗ trợ) — để không hiện "chưa có giọng tiếng Việt" quá sớm.
 */
export function useReportReader(
  text: string | null,
  { disabled = false, conclusion = null }: { disabled?: boolean; conclusion?: string | null } = {},
) {
  const { summarySentences, sentences } = useMemo(() => reportReaderSentences(text, conclusion), [text, conclusion]);
  const [engine, setEngine] = useState<ReaderEngine>("checking");
  const parts = useMemo(() => buildParts(sentences, engine), [sentences, engine]);
  const [viettelVoice, setViettelVoice] = useState<string | null>(null);
  const [supported, setSupported] = useState(false);
  const [voice, setVoice] = useState<SpeechSynthesisVoice | null>(null);
  const [voicesReady, setVoicesReady] = useState(false);
  const [status, setStatus] = useState<ReaderStatus>("idle");
  const [index, setIndex] = useState(-1);
  /** Part đang đọc (vị trí trong danh sách part); -1 khi rảnh. Đi cùng `index` (câu của part đó). */
  const [partIndex, setPartIndex] = useState(-1);
  /** % tải model Piper lần đầu (chỉ khi status = "downloading"); null khi không tải hoặc chưa biết tổng dung lượng. */
  const [progress, setProgress] = useState<number | null>(null);

  // Callback bất đồng bộ (onend, audio tạo xong, hẹn giờ) đọc giá trị mới nhất qua ref.
  const sentencesRef = useRef(sentences);
  const partsRef = useRef(parts);
  const voiceRef = useRef(voice);
  const engineRef = useRef(engine);
  useEffect(() => {
    sentencesRef.current = sentences;
    partsRef.current = parts;
    voiceRef.current = voice;
    engineRef.current = engine;
  });
  // Mỗi lần play / stop / dự phòng tăng lượt → callback của lượt cũ (onend / onerror khi cancel, audio về muộn) bị bỏ qua.
  const turn = useRef(0);
  /** Engine đang phát trong lượt hiện tại (pause / resume gọi đúng chỗ). */
  const active = useRef<AudioEngine | "browser" | null>(null);
  /** Part đang phát (hoặc vừa phát xong, trong lúc nghỉ). */
  const current = useRef(-1);
  /** Hẹn giờ nghỉ giữa 2 part, và part sẽ phát khi hết nghỉ. Tạm dừng trong lúc nghỉ → hủy hẹn giờ, giữ `next` để Tiếp. */
  const gap = useRef<{ timer: number | null; next: number } | null>(null);
  const audio = useRef<HTMLAudioElement | null>(null);
  /** Blob URL theo chỉ số part, chỉ của lượt hiện tại. */
  const cache = useRef(new Map<number, string>());
  /** Yêu cầu tạo audio đang chờ / đang xếp hàng theo chỉ số part (lượt hiện tại). */
  const inflight = useRef(new Map<number, Promise<string>>());
  /** Đuôi hàng: mỗi yêu cầu chờ cái trước xong (không hủy được) → không bao giờ 2 cái chạy cùng lúc. */
  const queue = useRef<Promise<unknown>>(Promise.resolve());
  /** Tiến độ tải model Piper theo từng file (cộng dồn) và nơi nhận: chỉ lượt đang tải mới cập nhật giao diện. */
  const files = useRef(new Map<string, Progress>());
  const progressSink = useRef<((p: Progress) => void) | null>(null);

  // Chọn engine 1 lần khi mount (phía client). "viettel": hỏi route server; chưa cấu hình / lỗi → Piper hoặc giọng trình duyệt.
  // `disabled` (vd màn Analyst): không chọn engine, không gọi /api/tts → engine "checking", ready = false, không hiện gì.
  useEffect(() => {
    if (disabled) return;
    if (PREFERRED !== "viettel") {
      setEngine(localEngine());
      return;
    }
    let live = true;
    viettelStatus().then(({ enabled, voice: name }) => {
      if (!live) return;
      // Tên hiển thị để ghi nguồn: bỏ hậu tố " chất lượng cao" của danh sách giọng Viettel.
      setViettelVoice(name ? name.replace(/\s+chất lượng cao\s*$/iu, "").trim() : null);
      setEngine(enabled ? "viettel" : localEngine());
    });
    return () => {
      live = false;
    };
  }, [disabled]);

  // Giọng trình duyệt: danh sách giọng tải bất đồng bộ — đọc ngay, rồi đọc lại khi có voiceschanged.
  useEffect(() => {
    const s = synth();
    if (!s) {
      setVoicesReady(true); // không hỗ trợ: coi như đã kiểm xong, để UI hiện chú thích
      return;
    }
    setSupported(true);
    const load = () => {
      const voices = s.getVoices();
      if (voices.length) setVoicesReady(true);
      setVoice(pickVietnamese(voices));
    };
    load();
    s.addEventListener("voiceschanged", load);
    // Có trình duyệt không bao giờ phát voiceschanged khi không có giọng nào → sau 1,5 s coi như đã tải xong.
    const timer = window.setTimeout(() => setVoicesReady(true), 1500);
    return () => {
      s.removeEventListener("voiceschanged", load);
      window.clearTimeout(timer);
    };
  }, []);

  const clearGap = useCallback(() => {
    if (gap.current?.timer != null) window.clearTimeout(gap.current.timer);
    gap.current = null;
  }, []);

  /** Dọn phần audio của lượt hiện tại: dừng audio, thu hồi mọi blob URL, quên yêu cầu đang chờ (kết quả về sẽ bị bỏ). */
  const clearAudio = useCallback(() => {
    inflight.current.clear();
    progressSink.current = null;
    const a = audio.current;
    if (a) {
      a.onended = a.onerror = null;
      a.pause();
      a.removeAttribute("src");
      a.load();
    }
    for (const url of cache.current.values()) URL.revokeObjectURL(url);
    cache.current.clear();
  }, []);

  /**
   * Lần kết thúc gần nhất do người dùng bấm Dừng ("stopped") hoặc đọc hết ("finished"); `n` tăng mỗi lần — để thông báo
   * cho trình đọc màn hình. Dừng nội bộ (bấm Nghe / bấm câu khi đang đọc, đổi giọng, đổi văn bản) không tính.
   */
  const [ended, setEnded] = useState<{ reason: "stopped" | "finished"; n: number } | null>(null);
  const signalEnd = useCallback((reason: "stopped" | "finished") => setEnded((e) => ({ reason, n: (e?.n ?? 0) + 1 })), []);

  const finish = useCallback(() => {
    clearGap();
    active.current = null;
    current.current = -1;
    setStatus("idle");
    setIndex(-1);
    setPartIndex(-1);
    setProgress(null);
  }, [clearGap]);

  const stop = useCallback(() => {
    turn.current++;
    clearGap();
    clearAudio();
    const s = synth();
    if (s) {
      s.cancel();
      // Chrome: cancel khi đang pause có thể giữ trạng thái pause → lần đọc sau im lặng.
      s.resume();
    }
    finish();
  }, [clearGap, clearAudio, finish]);

  const userStop = useCallback(() => {
    const reading = active.current !== null; // đang đọc / tạm dừng / đang tạo giọng
    stop();
    if (reading) signalEnd("stopped");
  }, [stop, signalEnd]);

  /** Part p vừa đọc xong → nghỉ (dài hơn nếu sang câu mới) rồi gọi `go(p + 1)`. */
  const afterPart = useCallback(
    (p: number, mine: number, go: (next: number, mine: number) => void) => {
      if (mine !== turn.current) return;
      const list = partsRef.current;
      const next = p + 1;
      if (next >= list.length) {
        finish();
        signalEnd("finished");
        return;
      }
      const ms = list[next].sentence !== list[p].sentence ? GAP_SENTENCE_MS : GAP_CLAUSE_MS;
      const timer = window.setTimeout(() => {
        if (mine !== turn.current || gap.current?.timer !== timer) return;
        gap.current = null;
        go(next, mine);
      }, ms);
      gap.current = { timer, next };
    },
    [finish, signalEnd],
  );

  /* ── giọng trình duyệt ── */

  const speakFrom = useCallback(
    (p: number, mine: number) => {
      const s = synth();
      const list = partsRef.current;
      if (!s || mine !== turn.current) return;
      if (p >= list.length) return finish();
      active.current = "browser";
      current.current = p;
      const u = new SpeechSynthesisUtterance(list[p].text);
      u.lang = "vi-VN";
      if (voiceRef.current) u.voice = voiceRef.current;
      u.rate = READER_RATE;
      u.pitch = 1;
      u.onstart = () => {
        if (mine !== turn.current) return;
        setIndex(list[p].sentence);
        setPartIndex(p);
      };
      u.onend = () => afterPart(p, mine, speakFrom);
      u.onerror = (e) => {
        // interrupted / canceled: do stop() / play() lại → lượt đã đổi, bỏ qua. Lỗi khác: dừng hẳn.
        if (mine !== turn.current || e.error === "interrupted" || e.error === "canceled") return;
        turn.current++;
        finish();
      };
      setIndex(list[p].sentence);
      setPartIndex(p);
      setStatus("playing");
      setProgress(null);
      s.speak(u);
    },
    [finish, afterPart],
  );

  /* ── Viettel / Piper: tạo audio từng part, phát bằng 1 HTMLAudioElement ── */

  /** Audio part p của engine `eng`: lấy từ cache, dùng lại yêu cầu đang chờ, hoặc xếp yêu cầu mới vào cuối hàng. */
  const fetchPart = useCallback((p: number, mine: number, eng: AudioEngine): Promise<string> => {
    const hit = cache.current.get(p);
    if (hit) return Promise.resolve(hit);
    const waiting = inflight.current.get(p);
    if (waiting) return waiting;
    const stale = () => new DOMException("stale", "AbortError");
    const run = async () => {
      if (mine !== turn.current) throw stale(); // đã dừng / đã chuyển engine trong lúc xếp hàng → không tạo nữa
      const textOf = () => partsRef.current[p].text;
      let blob: Blob;
      if (eng === "viettel") {
        try {
          blob = await viettelSpeakOnce(textOf());
        } catch (e) {
          if (!(e instanceof ViettelError && e.retry)) throw e;
          await new Promise((r) => window.setTimeout(r, VIETTEL_RETRY_MS)); // lỗi tạm: thử lại 1 lần
          if (mine !== turn.current) throw stale();
          blob = await viettelSpeakOnce(textOf());
        }
      } else {
        blob = await (await loadVits()).predict({ text: textOf(), voiceId: PIPER_VOICE }, (pr) => progressSink.current?.(pr));
      }
      const url = URL.createObjectURL(blob);
      if (mine !== turn.current) {
        URL.revokeObjectURL(url); // về muộn sau khi đã dừng / đổi văn bản / chuyển engine
        throw stale();
      }
      cache.current.set(p, url);
      return url;
    };
    const promise = queue.current.then(run, run);
    queue.current = promise.catch(() => undefined);
    inflight.current.set(p, promise);
    const forget = () => {
      if (inflight.current.get(p) === promise) inflight.current.delete(p);
    };
    promise.then(forget, forget);
    return promise;
  }, []);

  // playAudio và fallback gọi lẫn nhau → nối qua ref.
  const fallbackRef = useRef<(p: number, mine: number, why: unknown) => void>(() => undefined);

  const playAudio = useCallback(
    async (p: number, mine: number) => {
      if (mine !== turn.current) return;
      const eng = engineRef.current;
      if (eng !== "viettel" && eng !== "piper") return;
      const list = partsRef.current;
      if (p >= list.length) return finish();
      active.current = eng;
      current.current = p;
      setIndex(list[p].sentence);
      setPartIndex(p);
      let url = cache.current.get(p);
      if (!url) {
        // Piper: chưa có model trong OPFS → tải lần đầu (predict tự tải, báo tiến độ file .onnx, lưu OPFS rồi mới chạy).
        // Giọng của lượt này (đổi giọng → stop() → lượt mới, nên trong 1 lượt giọng không đổi).
        const voiceId = PIPER_VOICE;
        const firstDownload = eng === "piper" && !(await modelStored(voiceId));
        if (mine !== turn.current) return;
        let sink: ((pr: Progress) => void) | null = null;
        if (firstDownload) {
          setStatus("downloading");
          setProgress(0);
          progressSink.current = sink = (pr) => {
            // Bỏ tiến độ của lượt cũ đang tải giọng khác (predict không hủy được, vẫn báo về nơi nhận hiện tại).
            if (mine !== turn.current || !pr.url.includes(voiceId)) return;
            files.current.set(pr.url, pr);
            const all = [...files.current.values()].filter((f) => f.url.includes(voiceId));
            const total = all.reduce((n, f) => n + f.total, 0);
            const loaded = all.reduce((n, f) => n + f.loaded, 0);
            if (!total) return setProgress(null); // máy chủ không gửi Content-Length → không có %
            setProgress(Math.min(100, Math.floor((loaded / total) * 100)));
            if (loaded >= total) setStatus("loading"); // tải xong, đang tạo giọng part đầu
          };
        } else setStatus("loading");
        try {
          url = await fetchPart(p, mine, eng);
        } catch (e) {
          if (mine !== turn.current) return;
          // Thư viện Piper không kiểm mã HTTP khi tải: lỗi ngay lần tải đầu có thể đã lưu file hỏng → xóa để lần sau tải lại.
          if (firstDownload && (await modelStored(voiceId))) await (await loadVits()).remove(voiceId).catch(() => undefined);
          return fallbackRef.current(p, mine, e);
        } finally {
          // Chỉ gỡ nơi nhận của chính lượt này (lượt mới có thể đã đặt nơi nhận riêng).
          if (sink && progressSink.current === sink) progressSink.current = null;
        }
        if (mine !== turn.current) return;
        setProgress(null);
      }
      const a = (audio.current ??= new Audio());
      a.onended = () => {
        if (mine !== turn.current) return;
        const done = cache.current.get(p);
        if (done) URL.revokeObjectURL(done);
        cache.current.delete(p);
        afterPart(p, mine, (next, m) => void playAudio(next, m));
      };
      a.onerror = () => fallbackRef.current(p, mine, a.error);
      a.src = url;
      // Đặt src làm playbackRate về defaultPlaybackRate → đặt cả hai sau src. Giữ cao độ khi đọc chậm.
      a.defaultPlaybackRate = a.playbackRate = READER_RATE;
      a.preservesPitch = true;
      try {
        await a.play();
      } catch (e) {
        // play() bị ngắt vì stop() / đổi src là bình thường; lỗi khác (không phát được) → dự phòng.
        if (mine !== turn.current || (e as Error).name === "AbortError") return;
        return fallbackRef.current(p, mine, e);
      }
      if (mine !== turn.current) return;
      setStatus("playing");
      // Tạo trước các part kế tiếp trong lúc phát part này; lỗi thì để lúc cần part đó thử lại (rồi mới dự phòng).
      const ahead = eng === "viettel" ? VIETTEL_PREFETCH : 1;
      for (let k = 1; k <= ahead && p + k < list.length; k++) fetchPart(p + k, mine, eng).catch(() => undefined);
    },
    [fetchPart, finish, afterPart],
  );

  /**
   * Engine lỗi ở part p → engine kế tiếp (viettel → Piper nếu chạy được, không thì giọng trình duyệt; piper → giọng trình duyệt)
   * đọc tiếp từ câu chứa part p; phần còn lại của màn dùng engine đó. Lượt mới (turn++) để yêu cầu đang xếp hàng của engine cũ
   * không ghi vào cache; danh sách part dựng lại theo engine mới (Piper cần chữ phiên âm).
   */
  const fallback = useCallback(
    (p: number, mine: number, why: unknown) => {
      if (mine !== turn.current) return;
      const from = active.current ?? engineRef.current;
      const to: ReaderEngine = from === "viettel" && localEngine() === "piper" ? "piper" : "browser";
      console.debug(`[useReportReader] ${from} lỗi → chuyển sang ${to}`, why);
      const sentence = partsRef.current[p]?.sentence ?? 0;
      clearGap();
      clearAudio();
      engineRef.current = to;
      setEngine(to);
      partsRef.current = buildParts(sentencesRef.current, to);
      // Số vế có thể khác giữa 2 cách viết → đọc lại từ vế đầu của câu đang lỗi.
      const from_p = Math.max(0, partsRef.current.findIndex((x) => x.sentence === sentence));
      const next = ++turn.current;
      if (to === "piper") void playAudio(from_p, next);
      else if (synth() && voiceRef.current) speakFrom(from_p, next);
      else finish();
    },
    [clearGap, clearAudio, playAudio, speakFrom, finish],
  );
  useEffect(() => {
    fallbackRef.current = fallback;
  }, [fallback]);

  /* ── điều khiển ── */

  /**
   * Đọc từ đầu, hoặc từ câu hiển thị `fromSentence` (bấm vào một câu): bắt đầu từ part đầu của câu đó, tạo trước từ đó trở đi.
   * Dừng lượt đang đọc trước (bấm Nghe 2 lần liên tiếp: đọc lại từ đầu, không chồng tiếng). Dùng cho mọi engine.
   * Gọi thẳng làm onClick cũng được: tham số không phải số (event) → đọc từ đầu.
   */
  const play = useCallback(
    (fromSentence?: unknown) => {
      const list = partsRef.current;
      if (!list.length) return;
      const eng = engineRef.current;
      if (eng === "checking") return;
      if (eng === "browser" && !(synth() && voiceRef.current)) return; // không có giọng nào
      const start = typeof fromSentence === "number" ? Math.max(0, list.findIndex((x) => x.sentence === fromSentence)) : 0;
      stop();
      const mine = turn.current;
      if (eng === "browser") speakFrom(start, mine);
      else void playAudio(start, mine);
    },
    [stop, playAudio, speakFrom],
  ) as (fromSentence?: number) => void;

  const pause = useCallback(() => {
    if (status !== "playing") return;
    if (gap.current) {
      // Đang nghỉ giữa 2 part: hủy hẹn giờ, nhớ part kế cho Tiếp.
      if (gap.current.timer != null) window.clearTimeout(gap.current.timer);
      gap.current.timer = null;
    } else if (active.current === "browser") synth()?.pause();
    else audio.current?.pause();
    setStatus("paused");
  }, [status]);

  const resume = useCallback(() => {
    if (status !== "paused") return;
    const mine = turn.current;
    setStatus("playing");
    if (gap.current) {
      // Tạm dừng lúc đang nghỉ → phát part kế.
      const { next } = gap.current;
      gap.current = null;
      if (active.current === "browser") speakFrom(next, mine);
      else void playAudio(next, mine);
    } else if (active.current === "browser") synth()?.resume();
    else {
      const p = current.current;
      audio.current?.play().catch((e) => fallback(p, mine, e));
    }
  }, [status, playAudio, speakFrom, fallback]);

  // Đổi văn bản (đổi ticket) hoặc unmount → im ngay, không đọc tiếp nội dung cũ.
  useEffect(() => stop, [text, conclusion, stop]);

  // Rời trang / tải lại: trình duyệt có thể đọc tiếp sau khi trang đã đóng.
  useEffect(() => {
    const leave = () => stop();
    window.addEventListener("pagehide", leave);
    return () => window.removeEventListener("pagehide", leave);
  }, [stop]);

  return {
    engine,
    /** Bấm Nghe / bấm câu đọc được: có câu, đã chọn engine, và (giọng trình duyệt) có giọng tiếng Việt. */
    ready: sentences.length > 0 && engine !== "checking" && (engine !== "browser" || (supported && voice !== null)),
    /** Tên giọng Viettel (để ghi nguồn), null khi không dùng Viettel. */
    viettelVoice,
    supported,
    hasVietnameseVoice: voice !== null,
    voicesReady,
    status,
    index,
    total: sentences.length,
    sentences,
    summarySentences,
    readingConclusion: status !== "idle" && index >= summarySentences.length && index < sentences.length,
    /** Part đang đọc (vế gốc `source` + chữ đọc `text`), null khi rảnh; `partIndex` = vị trí của nó. */
    part: partIndex >= 0 ? (parts[partIndex] ?? null) : null,
    partIndex,
    progress,
    play,
    pause,
    resume,
    /** Dừng do người dùng (nút Dừng, phím Shift+K): như stop() và báo `ended` = "stopped". */
    stop: userStop,
    /** Lần kết thúc gần nhất (người dùng dừng / đọc hết), xem trên; null khi chưa có. */
    ended,
  };
}

export type ReportReader = ReturnType<typeof useReportReader>;
