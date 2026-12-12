import type { Metadata } from "next";
import { PublishedReportScreen } from "@/components/manager/PublishedReportScreen";

export const metadata: Metadata = { title: "Kết quả" };

export default async function PublishedPage({ params }: { params: Promise<{ ticketId: string }> }) {
  const { ticketId } = await params;
  return (
    <>
      <p className="sr-only">Kết quả</p>
      <PublishedReportScreen ticketId={ticketId} />
    </>
  );
}
