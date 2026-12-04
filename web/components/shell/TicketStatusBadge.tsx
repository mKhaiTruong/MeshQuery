import { ChevronsUp, Lock } from "lucide-react";
import type { Priority, Role, TicketStatus } from "@/lib/contract";
import { ticketBadge } from "@/lib/copy";
import { Badge } from "@/components/ui";

export function TicketStatusBadge({
  status,
  role,
  priority,
  locked,
}: {
  status: TicketStatus;
  role: Role;
  priority?: Priority;
  locked?: boolean;
}) {
  const b = ticketBadge(status, role);
  return (
    <span className="inline-flex items-center gap-1.5">
      <Badge tone={b.tone} className="gap-1.5 rounded-full border border-current/25">
        <span className="size-1.5 rounded-full bg-current" aria-hidden />
        {b.label}
      </Badge>
      {priority === "high" && (
        <span className="inline-flex items-center text-xs font-medium text-danger">
          <ChevronsUp className="size-3.5" aria-hidden />
          Cao
        </span>
      )}
      {locked && (
        <span title="Bạn chưa được cấp đủ domain cho ticket này" className="text-fg-muted">
          <Lock className="size-3.5" aria-label="Không có quyền" />
        </span>
      )}
    </span>
  );
}
