import type { Metadata } from "next";
import { TryPage } from "@/components/shop/TryPage";

export const metadata: Metadata = {
  title: { absolute: "Quảng cáo của shop đang lời hay lỗ? · MeshQuery" },
  description: "So số nền tảng khoe với tiền thật thu về, từng chiến dịch. Xem thử trên shop mẫu, không cần đăng nhập.",
};

/** Trang thử công khai: 2 shop mẫu đã tính sẵn. Không đăng nhập, không gọi backend, không gọi AI. */
export default function Page() {
  return <TryPage />;
}
