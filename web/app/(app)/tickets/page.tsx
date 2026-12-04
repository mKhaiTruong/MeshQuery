import type { Metadata } from "next";
import { ManagerTicketsScreen } from "@/components/manager/ManagerTicketsScreen";

export const metadata: Metadata = { title: "Ticket của tôi" };

export default function TicketsPage() {
  return <ManagerTicketsScreen />;
}
