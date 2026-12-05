import type { Metadata } from "next";
import { ManagerAskScreen } from "@/components/manager/ManagerTicketsScreen";

export const metadata: Metadata = { title: "Câu hỏi mới" };

/** Manager: màn "Câu hỏi mới" — chỉ lời chào + ô hỏi, danh sách ticket ở /tickets. */
export default function AskPage() {
  return (
    <>
      <p className="sr-only">Câu hỏi mới</p>
      <ManagerAskScreen />
    </>
  );
}
