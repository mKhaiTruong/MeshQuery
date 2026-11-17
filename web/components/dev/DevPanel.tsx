"use client";
import { useState } from "react";
import { FlaskConical, X } from "lucide-react";
import { DEMO_USERS } from "@/lib/demo-users";
import { devState, FORCEABLE_SCENARIOS } from "@/lib/mock/engine";
import { useCurrentUser } from "@/hooks/useCurrentUser";
import { toast } from "@/lib/toast";
import { Button } from "@/components/common/ui";

/** Chỉ có khi chạy mock. Chọn user, ép kịch bản, giả lập mất state, chỉnh tốc độ. */
export function DevPanel() {
  const { user, switchUser } = useCurrentUser();
  const [open, setOpen] = useState(false);
  const [forced, setForced] = useState<string>("");
  const [speed, setSpeed] = useState(devState.stepMs);

  return (
    <div className="fixed right-4 bottom-4 z-50">
      {open ? (
        <div className="w-80 space-y-4 rounded-[var(--radius-lg)] border border-border bg-surface p-4 text-sm shadow-[var(--shadow-card)]">
          <div className="flex items-center justify-between">
            <p className="flex items-center gap-2 font-semibold">
              <FlaskConical className="size-4 text-brand-600" /> Dev panel (mock)
            </p>
            <button aria-label="Đóng" onClick={() => setOpen(false)} className="rounded p-1 text-fg-muted hover:bg-divider">
              <X className="size-4" />
            </button>
          </div>

          <label className="block space-y-1">
            <span className="text-xs text-fg-muted">User demo</span>
            <select
              value={user?.id}
              onChange={(e) => switchUser(e.target.value)}
              className="block w-full rounded-md border border-border bg-surface px-2 py-1.5"
            >
              {DEMO_USERS.map((u) => (
                <option key={u.id} value={u.id}>
                  {u.name} — {u.role_label} ({u.allowed_domains.join(", ")})
                </option>
              ))}
            </select>
          </label>

          <label className="block space-y-1">
            <span className="text-xs text-fg-muted">Ép kịch bản cho câu hỏi kế tiếp</span>
            <select
              value={forced}
              onChange={(e) => {
                setForced(e.target.value);
                devState.forceScenario = e.target.value || null;
              }}
              className="block w-full rounded-md border border-border bg-surface px-2 py-1.5"
            >
              <option value="">— Theo từ khóa —</option>
              {FORCEABLE_SCENARIOS.map((s) => (
                <option key={s.id} value={s.id} title={s.description}>
                  {s.id}
                </option>
              ))}
            </select>
            <span className="block text-[11px] text-fg-muted">
              RBAC (partial / forbidden) tự áp theo user: đổi sang Lan hoặc Hùng rồi hỏi câu liên domain.
            </span>
          </label>

          <label className="block space-y-1">
            <span className="text-xs text-fg-muted">Tốc độ mỗi bước: {speed} ms</span>
            <input
              type="range"
              min={100}
              max={2000}
              step={100}
              value={speed}
              onChange={(e) => {
                const v = Number(e.target.value);
                setSpeed(v);
                devState.stepMs = v;
              }}
              className="w-full accent-[#2a9d8f]"
            />
          </label>

          <Button
            size="sm"
            className="w-full"
            onClick={() => {
              devState.simulateStale = true;
              toast("Lần Approve/Sửa/Reject kế tiếp sẽ nhận 409 plan_stale");
            }}
          >
            Giả lập mất state (409 plan_stale)
          </Button>
        </div>
      ) : (
        <button
          onClick={() => {
            setForced(devState.forceScenario ?? "");
            setOpen(true);
          }}
          className="flex items-center gap-2 rounded-full bg-primary px-4 py-2.5 text-xs font-semibold text-white shadow-lg hover:bg-primary/90"
        >
          <FlaskConical className="size-4" /> Dev
        </button>
      )}
    </div>
  );
}
