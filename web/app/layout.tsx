import type { Metadata } from "next";
import { Be_Vietnam_Pro } from "next/font/google";
import "./globals.css";
import { Providers } from "./providers";
import { THEME_INIT_SCRIPT } from "@/lib/theme";

// Be Vietnam Pro không phải variable font → liệt kê weight đang dùng (400–700); nạp cả italic để chữ "AI" ở logo nghiêng thật (không skew giả).
const font = Be_Vietnam_Pro({
  subsets: ["latin", "vietnamese"],
  weight: ["400", "500", "600", "700"],
  style: ["normal", "italic"],
  variable: "--font-be-vietnam",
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
      {/* Tiện ích trình duyệt gắn thuộc tính riêng vào <body> trước khi React chạy (ColorZilla: cz-shortcut-listen) → cảnh báo
          hydration dù app không sai. Chỉ bỏ qua thuộc tính của chính <body>, nội dung bên trong vẫn được kiểm. */}
      <body suppressHydrationWarning>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
