const nf = new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 2 });

/** 1047.1 → "1.047,1" */
export function formatNumber(n: number | null | undefined): string {
  if (n === null || n === undefined || Number.isNaN(n)) return "—";
  return nf.format(n);
}

function pad(n: number) {
  return String(n).padStart(2, "0");
}

/** "14:05 16/11/2026" */
export function formatDateTime(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return `${pad(d.getHours())}:${pad(d.getMinutes())} ${pad(d.getDate())}/${pad(d.getMonth() + 1)}/${d.getFullYear()}`;
}

/** "14:05" */
export function formatTime(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return `${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

/** 3200 → "3,2 s" */
export function formatDuration(ms: number): string {
  if (ms < 1000) return `${ms} ms`;
  return `${(ms / 1000).toLocaleString("vi-VN", { maximumFractionDigits: 1 })} s`;
}

/** Nhóm cho sidebar "Gần đây". */
export function dayGroup(iso: string, now = new Date()): "HÔM NAY" | "HÔM QUA" | "CŨ HƠN" {
  const d = new Date(iso);
  const start = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  if (d.getTime() >= start) return "HÔM NAY";
  if (d.getTime() >= start - 86_400_000) return "HÔM QUA";
  return "CŨ HƠN";
}

/** Bỏ dấu tiếng Việt + lowercase, dùng để so khớp từ khóa. */
export function normalizeVi(s: string): string {
  return s
    .toLowerCase()
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "")
    .replace(/đ/g, "d");
}
