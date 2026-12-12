/**
 * Giọng đọc "Nghe báo cáo" qua Viettel AI TTS (https://viettelai.vn/tts).
 *
 *   GET  /api/tts           → { enabled, voice }: đã cấu hình chưa, tên giọng (để ghi nguồn)
 *   POST /api/tts { text }  → audio (Content-Type của Viettel; application/octet-stream → audio/mpeg)
 *
 * Biến server (không bao giờ gửi về trình duyệt, không log token):
 *   VIETTEL_TTS_TOKEN, VIETTEL_TTS_VOICE (mặc định "hn-namkhanh"), VIETTEL_TTS_RETURN_OPTION (mặc định 3 = mp3 theo tài liệu cũ),
 *   VIETTEL_TTS_SPEED (mặc định 1).
 *
 * MỖI yêu cầu lên Viettel trừ vào hạn mức ký tự hằng tháng (gói Tiny: 50.000 ký tự/tháng) → cache bộ nhớ theo giọng + tốc độ + câu
 * (cùng báo cáo nhiều người nghe / nghe lại → chỉ trả phí 1 lần), yêu cầu trùng đang chạy dùng chung 1 promise, lỗi không cache.
 */
export const runtime = "nodejs";
export const dynamic = "force-dynamic";

const API = "https://viettelai.vn/tts";
const TEXT_MAX = 600;
const UPSTREAM_TIMEOUT_MS = 30_000;
const VOICES_TIMEOUT_MS = 5_000;
/** Lấy danh sách giọng lỗi → thử lại sau chừng này (trong lúc đó dùng bảng có sẵn). */
const VOICES_RETRY_MS = 10 * 60_000;
const CACHE_MAX_BYTES = 50 * 1024 * 1024;
/** Số yêu cầu lên Viettel chạy cùng lúc (gói cho 15 luồng; để dư cho việc khác). */
const CONCURRENCY = 3;
/** Quá số này yêu cầu đang chờ → trả 503 ngay, thay vì để dồn rồi cùng hết giờ. */
const QUEUE_MAX = 30;

const config = () => {
  const token = (process.env.VIETTEL_TTS_TOKEN ?? "").trim();
  const voice = (process.env.VIETTEL_TTS_VOICE ?? "").trim() || "hn-namkhanh";
  const option = Number.parseInt(process.env.VIETTEL_TTS_RETURN_OPTION ?? "", 10);
  const speed = Number.parseFloat(process.env.VIETTEL_TTS_SPEED ?? "");
  return {
    token,
    voice,
    returnOption: Number.isFinite(option) ? option : 3,
    speed: Number.isFinite(speed) && speed > 0 ? speed : 1,
    enabled: Boolean(token),
  };
};

/* ── tên giọng (để ghi nguồn) ── */

/** Giọng miền Bắc, dùng khi không lấy được danh sách từ Viettel. */
const VOICE_NAMES: Readonly<Record<string, string>> = {
  "hn-namkhanh": "Nam Khánh",
  "hn-tienquan": "Tiến Quân",
  "hn-thanhtung": "Thanh Tùng",
  "hn-quynhanh": "Quỳnh Anh",
  "hn-phuongtrang": "Phương Trang",
  "hn-thaochi": "Thảo Chi",
  "hn-thanhha": "Thanh Hà",
  "hn-thanhphuong": "Thanh Phương",
};

let voiceNames: Map<string, string> | null = null;
let voicesFailedAt = 0;
let voicesLoading: Promise<void> | null = null;

/** Lấy danh sách giọng 1 lần (không cần token) rồi giữ trong bộ nhớ; lỗi → thử lại sau VOICES_RETRY_MS. */
function loadVoiceNames(): Promise<void> {
  if (voiceNames || Date.now() - voicesFailedAt < VOICES_RETRY_MS) return Promise.resolve();
  return (voicesLoading ??= (async () => {
    try {
      const res = await fetch(`${API}/voices`, { cache: "no-store", signal: AbortSignal.timeout(VOICES_TIMEOUT_MS) });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const list = (await res.json()) as unknown;
      if (!Array.isArray(list)) throw new Error("không phải danh sách");
      const map = new Map<string, string>();
      for (const v of list as { code?: unknown; name?: unknown }[]) {
        if (typeof v?.code === "string" && typeof v.name === "string" && v.name.trim()) map.set(v.code, v.name.trim());
      }
      if (!map.size) throw new Error("danh sách rỗng");
      voiceNames = map;
    } catch (e) {
      voicesFailedAt = Date.now();
      console.error(`[api/tts] không lấy được danh sách giọng: ${(e as Error).message}`);
    } finally {
      voicesLoading = null;
    }
  })());
}

async function voiceName(code: string): Promise<string> {
  await loadVoiceNames();
  return voiceNames?.get(code) ?? VOICE_NAMES[code] ?? code;
}

/* ── tạo audio ── */

type Audio = { bytes: ArrayBuffer; type: string };

/** Lỗi có mã HTTP trả về trình duyệt; không bao giờ được cache. `code`: "quota" / "auth" cho client biết không nên thử lại. */
class TtsError extends Error {
  constructor(
    readonly status: 502 | 503,
    message: string,
    readonly code?: "quota" | "auth",
  ) {
    super(message);
  }
}

/* cache LRU theo tổng dung lượng (Map giữ thứ tự chèn: đầu = cũ nhất) */

const cache = new Map<string, Audio>();
let cacheBytes = 0;
const inflight = new Map<string, Promise<Audio>>();

function cacheGet(key: string): Audio | undefined {
  const hit = cache.get(key);
  if (hit) {
    cache.delete(key); // đưa về cuối = mới dùng
    cache.set(key, hit);
  }
  return hit;
}

function cachePut(key: string, audio: Audio) {
  if (audio.bytes.byteLength > CACHE_MAX_BYTES) return;
  cache.set(key, audio);
  cacheBytes += audio.bytes.byteLength;
  for (const [k, v] of cache) {
    if (cacheBytes <= CACHE_MAX_BYTES) break;
    cache.delete(k);
    cacheBytes -= v.bytes.byteLength;
  }
}

/* hàng đợi: tối đa CONCURRENCY yêu cầu lên Viettel cùng lúc, tối đa QUEUE_MAX yêu cầu chờ */

let running = 0;
const pending: (() => void)[] = [];

function enqueue<T>(job: () => Promise<T>): Promise<T> {
  if (running >= CONCURRENCY && pending.length >= QUEUE_MAX) {
    return Promise.reject(new TtsError(503, "Hàng đợi giọng đọc đang đầy"));
  }
  return new Promise<T>((resolve, reject) => {
    const start = () => {
      running++;
      job()
        .then(resolve, reject)
        .finally(() => {
          running--;
          pending.shift()?.();
        });
    };
    if (running < CONCURRENCY) start();
    else pending.push(start);
  });
}

/** Viettel trả lỗi dạng JSON { code, en_message, vi_message }. 429 = hết lượt / hết hạn mức (cả khi token sai hoặc trống). */
async function upstreamError(res: Response): Promise<TtsError> {
  let code: number | undefined;
  let msg = "";
  try {
    const body = (await res.json()) as { code?: unknown; en_message?: unknown };
    code = typeof body.code === "number" ? body.code : Number(body.code) || undefined;
    msg = typeof body.en_message === "string" ? body.en_message.slice(0, 160) : "";
  } catch {}
  const c = code ?? res.status;
  const detail = `Viettel ${res.status}${code != null ? ` code ${code}` : ""}${msg ? `: ${msg}` : ""}`;
  if (c === 429) return new TtsError(503, detail, "quota");
  if (c === 401 || c === 403) return new TtsError(503, detail, "auth");
  return new TtsError(502, detail);
}

async function generate(text: string, cfg: ReturnType<typeof config>): Promise<Audio> {
  let res: Response;
  try {
    res = await fetch(`${API}/speech_synthesis`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      // Token nằm trong body (theo API Viettel), không phải header.
      body: JSON.stringify({
        text,
        voice: cfg.voice,
        speed: cfg.speed,
        tts_return_option: cfg.returnOption,
        token: cfg.token,
        without_filter: false,
      }),
      cache: "no-store",
      signal: AbortSignal.timeout(UPSTREAM_TIMEOUT_MS),
    });
  } catch (e) {
    const timeout = e instanceof Error && (e.name === "TimeoutError" || e.name === "AbortError");
    throw new TtsError(502, timeout ? "Viettel quá thời gian" : "Không kết nối được Viettel");
  }
  const type = (res.headers.get("content-type") ?? "").split(";")[0].trim().toLowerCase();
  const isAudio = type.startsWith("audio/") || type === "application/octet-stream";
  // Viettel có thể trả lỗi JSON với HTTP 200 → chỉ nhận khi 2xx VÀ Content-Type là audio.
  if (!res.ok || !isAudio) throw await upstreamError(res);
  return { bytes: await res.arrayBuffer(), type: type === "application/octet-stream" ? "audio/mpeg" : type };
}

export async function GET() {
  const { enabled, voice } = config();
  return Response.json({ enabled, voice: enabled ? await voiceName(voice) : null });
}

export async function POST(req: Request) {
  const cfg = config();
  let text: unknown;
  try {
    text = ((await req.json()) as { text?: unknown }).text;
  } catch {
    text = undefined;
  }
  const clean = typeof text === "string" ? text.trim() : "";
  if (!clean || clean.length > TEXT_MAX) {
    return Response.json({ error: `text phải là chuỗi 1–${TEXT_MAX} ký tự` }, { status: 400 });
  }
  if (!cfg.enabled) return Response.json({ error: "not_configured" }, { status: 503 });

  const key = `${cfg.voice}\u0000${cfg.speed}\u0000${clean}`;
  try {
    let audio = cacheGet(key);
    if (!audio) {
      let job = inflight.get(key);
      if (!job) {
        job = enqueue(() => generate(clean, cfg)).then((a) => (cachePut(key, a), a));
        inflight.set(key, job);
        const forget = () => inflight.delete(key);
        job.then(forget, forget);
      }
      audio = await job;
    }
    return new Response(audio.bytes.slice(0), {
      headers: { "content-type": audio.type, "cache-control": "private, max-age=3600" },
    });
  } catch (e) {
    const err = e instanceof TtsError ? e : new TtsError(502, "Lỗi giọng đọc");
    // Log ngắn; không bao giờ log token.
    console.error(`[api/tts] ${err.status} ${err.message}`);
    return Response.json({ error: err.code ?? (err.status === 503 ? "busy" : "upstream") }, { status: err.status });
  }
}
