import { Container } from "./Container";

/** Footer (port AppFooter.astro): bỏ link mạng xã hội mẫu; giữ credit template theo license MIT. */
export function LandingFooter() {
  return (
    <footer className="mt-28 border-t border-border/60 md:mt-36">
      <Container className="flex flex-wrap justify-between gap-3 py-8 text-sm text-fg-muted">
        <span>MeshQuery AI · VinUni AI20K · Khoá 5 · G03-T168</span>
        <span>Template: Astrolus by Tailus UI (MIT)</span>
      </Container>
    </footer>
  );
}
