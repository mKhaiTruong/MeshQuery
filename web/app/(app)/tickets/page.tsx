import type { Metadata } from "next";
import { ManagerTicketsScreen } from "@/components/manager/ManagerTicketsScreen";

export const metadata: Metadata = { title: "Ticket của tôi" };

export default async function TicketsPage({ searchParams }: { searchParams: Promise<{ ticket?: string | string[] }> }) {
  const { ticket } = await searchParams;
  return <ManagerTicketsScreen focusTicketId={typeof ticket === "string" ? ticket : undefined} />;
}
