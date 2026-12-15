import { VT323 } from "next/font/google";
import { AnalystBoard } from "@/components/board/AnalystBoard";

// Font pixel (có dấu tiếng Việt) cho tiêu đề thẻ (mood "giấy + mực"), chỉ dùng trong /board.
const cardFont = VT323({ weight: "400", subsets: ["latin", "vietnamese"], variable: "--font-card" });

export const metadata = { title: "Bàn duyệt · MeshQuery Analyst (prototype)" };

/** Prototype UI Analyst kiểu thẻ bài; không đụng UI hiện tại (/queue). Dữ liệu demo, chưa nối API. */
export default function BoardPage() {
  return (
    <div className={cardFont.variable}>
      <AnalystBoard />
    </div>
  );
}
