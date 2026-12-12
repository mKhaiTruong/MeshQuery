import { Container, SectionTitle } from "./Container";

/** Đội ngũ (thay Testimonials.astro): avatar chữ cái đầu, không dùng ảnh mẫu của template. */
const MEMBERS = [
  { initials: "KY", name: "Võ Thị Kim Ý", role: "Leader · Planner · Phó AI core", tone: "bg-indigo-100 text-indigo-700" },
  { initials: "MK", name: "Trương Đặng Minh Khuê", role: "Full-stack · AI core", tone: "bg-sky-100 text-sky-700" },
  { initials: "VL", name: "Đoàn Văn Long", role: "UI/UX · DevOps", tone: "bg-orange-100 text-orange-700" },
  { initials: "TS", name: "Giang Thái Sơn", role: "Data · Security · DevOps", tone: "bg-emerald-100 text-emerald-700" },
] as const;

export function Team() {
  return (
    <section id="team" className="scroll-mt-8 pt-28 md:pt-36">
      <Container>
        <SectionTitle>Đội ngũ</SectionTitle>
        <ul className="mt-10 grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
          {MEMBERS.map((m) => (
            <li key={m.name} className="flex items-center gap-4 rounded-3xl border border-border bg-surface p-[26px]">
              <span aria-hidden className={`flex size-[52px] shrink-0 items-center justify-center rounded-full text-lg font-bold ${m.tone}`}>
                {m.initials}
              </span>
              <div className="min-w-0">
                <div className="text-base font-bold text-fg">{m.name}</div>
                <div className="mt-0.5 text-sm text-fg-subtle">{m.role}</div>
              </div>
            </li>
          ))}
        </ul>
      </Container>
    </section>
  );
}
