import { AnalystGate } from "@/components/orbit/gate";

export const metadata = { title: "Review table · MeshQuery Analyst (prototype)" };

/** UI Analyst mới: cách chơi của /board, tối + đỏ máu. /queue vẫn là UI đang dùng cho tới khi Khuê duyệt. */
export default function AnalystPage() {
  return <AnalystGate />;
}
