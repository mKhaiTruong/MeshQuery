import type { LucideIcon } from "lucide-react";

export function EmptyState({ icon: Icon, title, description, note }: { icon: LucideIcon; title: string; description: string; note?: string }) {
  return (
    <div className="grid flex-1 place-items-center p-8">
      <div className="max-w-md text-center">
        <span className="mx-auto grid size-14 place-items-center rounded-[var(--radius-xl)] bg-brand-50 ring-1 ring-brand-200/60">
          <Icon className="size-6 text-brand-700" aria-hidden />
        </span>
        <h1 className="mt-5 text-2xl font-bold tracking-tight">{title}</h1>
        <p className="mt-1 text-xs font-semibold tracking-wider text-brand-600 uppercase">Sắp ra mắt sau MVP</p>
        <p className="mt-3 text-sm leading-6 text-fg-subtle">{description}</p>
        {note && <p className="mt-3 rounded-[var(--radius-md)] bg-divider px-3 py-2 font-mono text-xs text-fg-subtle">{note}</p>}
      </div>
    </div>
  );
}
