import { PublishedReportScreen } from "@/components/manager/PublishedReportScreen";

export default async function PublishedPage({ params }: { params: Promise<{ ticketId: string }> }) {
  const { ticketId } = await params;
  return <PublishedReportScreen ticketId={ticketId} />;
}
