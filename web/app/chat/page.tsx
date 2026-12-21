import { Cormorant_Garamond, VT323 } from "next/font/google";
import { ManagerDen } from "@/components/den/ManagerDen";

// VT323: chữ trên lá bài (cùng /board). Cormorant italic: giọng "nhà cái" trong bóng tối. Cả 2 có dấu tiếng Việt.
const cardFont = VT323({ weight: "400", subsets: ["latin", "vietnamese"], variable: "--font-card" });
const voiceFont = Cormorant_Garamond({
  weight: ["500", "600"],
  style: ["italic", "normal"],
  subsets: ["latin", "vietnamese"],
  variable: "--font-voice",
});

export const metadata = { title: "Bàn hỏi · MeshQuery Manager (prototype)" };

/** Prototype UI Manager kiểu chat dưới một ngọn đèn; không đụng UI hiện tại (/ask, /tickets). Dữ liệu qua api (mock mặc định). */
export default function ChatPage() {
  return (
    <div className={`${cardFont.variable} ${voiceFont.variable}`}>
      <ManagerDen />
    </div>
  );
}
