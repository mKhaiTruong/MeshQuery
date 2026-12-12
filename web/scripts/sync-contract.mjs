// Copy hợp đồng + mock từ docs/frontend/contract sang web/lib (nguồn chuẩn nằm ở docs/).
import { cpSync, copyFileSync, mkdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const src = join(root, "..", "docs", "frontend", "contract");

copyFileSync(join(src, "types.ts"), join(root, "lib", "contract.ts"));
mkdirSync(join(root, "lib", "mock", "data"), { recursive: true });
cpSync(join(src, "mocks"), join(root, "lib", "mock", "data"), {
  recursive: true,
  filter: (p) => !p.endsWith("README.md"),
});
console.log("Đã đồng bộ contract.ts và mock data từ docs/frontend/contract");
