// Profile tạm cho Edge headless của các script đo / chụp ở thư mục này. Mỗi lần chạy tốn ~30 MB trong %TEMP% → phải tự xoá.
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

export const newProfile = () => mkdtempSync(join(tmpdir(), "edge-"));

/** Đóng Edge cho hẳn (`close` = gửi Browser.close qua CDP) rồi mới xoá profile: còn tiến trình con thì Windows khoá file. */
export async function closeEdge(edge, profile, close) {
  const gone = new Promise((r) => edge.once("exit", r));
  close();
  await Promise.race([gone, new Promise((r) => setTimeout(r, 3000))]);
  edge.kill();
  try {
    rmSync(profile, { recursive: true, force: true, maxRetries: 10, retryDelay: 200 });
  } catch (e) {
    console.log(`Chưa xoá được profile tạm ${profile}: ${e.code}`);
  }
}
