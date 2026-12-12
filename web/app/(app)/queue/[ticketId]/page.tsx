import { GateSwitch } from "@/components/analyst/GateSwitch";

export default async function GatePage({ params }: { params: Promise<{ ticketId: string }> }) {
  const { ticketId } = await params;
  return <GateSwitch ticketId={ticketId} />;
}
