import type { Metadata } from "next";
import { Inter } from "next/font/google";
import "./globals.css";
import { Providers } from "./providers";
import { THEME_INIT_SCRIPT } from "@/lib/theme";

// Inter là variable font → không cần liệt kê weight (đủ 400–700 đang dùng); có bộ ký tự tiếng Việt.
const font = Inter({
  subsets: ["latin", "vietnamese"],
  variable: "--font-inter",
  display: "swap",
});

export const metadata: Metadata = {
  // Tên màn đặt ở từng trang (metadata.title) → "Hàng đợi duyệt · MeshQuery AI".
  title: { default: "MeshQuery AI", template: "%s · MeshQuery AI" },
  description: "AI Agent hỏi đáp dữ liệu đa nguồn theo mô hình Data Mesh",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    // suppressHydrationWarning: script dưới thêm class `dark` vào <html> trước khi React hydrate.
    <html lang="vi" className={font.variable} suppressHydrationWarning>
      <head>
        {/* Đặt chế độ sáng/tối trước khi vẽ để không nháy màu (lib/theme.ts). */}
        <script dangerouslySetInnerHTML={{ __html: THEME_INIT_SCRIPT }} />
      </head>
      <body>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
