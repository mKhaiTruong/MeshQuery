"use client";
import { useEffect, useRef } from "react";
import Link from "next/link";
import { Sparkles } from "lucide-react";
import { useChat } from "@/hooks/useChat";
import { useCurrentUser } from "@/hooks/useCurrentUser";
import { useDomainSelection } from "@/hooks/useDomainSelection";
import { useConversations } from "@/hooks/queries";
import { LOCK_HINT } from "@/lib/copy";
import { setTopBarTitle } from "@/components/shell/title";
import { Composer } from "./Composer";
import { TurnView } from "./TurnView";

function greeting(now = new Date()) {
  const h = now.getHours();
  return h >= 5 && h < 11 ? "Chào buổi sáng" : h >= 11 && h < 18 ? "Chào buổi chiều" : "Chào buổi tối";
}

export function ChatScreen({ sessionId }: { sessionId: string | null }) {
  const { user } = useCurrentUser();
  const { choice, setChoice, domains } = useDomainSelection(user);
  const { state, last, locked, send, actionsFor } = useChat(sessionId);
  const { data: conversations } = useConversations();
  const bottomRef = useRef<HTMLDivElement>(null);

  const title = sessionId ? conversations?.find((c) => c.session_id === sessionId)?.title : undefined;
  useEffect(() => {
    setTopBarTitle(title ?? null);
    return () => setTopBarTitle(null);
  }, [title]);

  // Tự cuộn xuống khi có turn mới hoặc trạng thái turn cuối đổi.
  const lastKey = last ? `${last.turn_id}:${last.status}:${last.plan?.version ?? 0}` : "";
  useEffect(() => {
    if (lastKey) bottomRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [lastKey]);

  if (!user) return null;

  const lockHint = last?.status === "awaiting_approval" ? LOCK_HINT.awaiting_approval : LOCK_HINT.busy;
  const onSend = (m: string) => send(m, domains);

  if (sessionId && state.notFound) {
    return (
      <div className="grid flex-1 place-items-center p-8 text-center">
        <div>
          <p className="text-lg font-semibold">Không tìm thấy hội thoại</p>
          <p className="mt-1 text-sm text-fg-muted">Hội thoại có thể thuộc người dùng khác, hoặc mock đã được làm mới khi tải lại trang.</p>
          <Link href="/" className="mt-4 inline-block text-sm font-medium text-brand-700 underline">
            Về Trang chủ
          </Link>
        </div>
      </div>
    );
  }

  const empty = state.turns.length === 0;
  if (!sessionId && empty) {
    // Màn 01
    const firstName = user.name.split(" ").slice(-1)[0];
    return (
      <div className="relative flex flex-1 flex-col items-center justify-center overflow-y-auto px-6 py-10">
        <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_at_top_right,#e6fdf9_0%,transparent_45%)]" />
        <div className="relative w-full max-w-3xl text-center">
          <span className="mx-auto grid size-16 place-items-center rounded-[var(--radius-xl)] bg-gradient-to-br from-brand-50 to-[#d9f8f3] shadow-sm ring-1 ring-brand-200/60">
            <Sparkles className="size-7 text-brand-700" aria-hidden />
          </span>
          <p className="mt-6 text-xs font-semibold tracking-[0.12em] text-brand-600 uppercase">Trợ lý dữ liệu doanh nghiệp</p>
          <h1 className="mt-3 text-5xl leading-tight font-bold tracking-tight">{greeting()}, {firstName}.</h1>
          <p className="text-5xl leading-tight font-medium tracking-tight text-fg-muted">Bạn muốn tìm hiểu điều gì?</p>
          <p className="mx-auto mt-5 max-w-xl text-sm leading-6 text-fg-subtle">
            Đặt câu hỏi bằng ngôn ngữ tự nhiên. MeshQuery sẽ kết nối, phân tích và tổng hợp dữ liệu từ nhiều lĩnh vực cho bạn.
          </p>
          <div className="mt-8 text-left">
            <Composer variant="hero" user={user} domainChoice={choice} onDomainChange={setChoice} locked={locked} lockHint={lockHint} onSend={onSend} />
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto max-w-4xl space-y-10 px-6 py-8">
          {!state.loaded && (
            <div className="space-y-4">
              <div className="ml-auto h-12 w-2/3 animate-pulse rounded-[var(--radius-lg)] bg-divider" />
              <div className="h-40 animate-pulse rounded-[var(--radius-lg)] bg-divider" />
            </div>
          )}
          {state.turns.map((t) => (
            <TurnView
              key={t.turn_id.startsWith("tmp_") ? "tmp" : t.turn_id}
              turn={t}
              actions={actionsFor(t)}
              busy={!!state.inFlight}
              stale={!!state.stale[t.turn_id]}
            />
          ))}
          <div ref={bottomRef} />
        </div>
      </div>
      <div className="border-t border-divider bg-canvas/95 px-6 py-4 backdrop-blur">
        <div className="mx-auto max-w-4xl">
          <Composer variant="docked" user={user} domainChoice={choice} onDomainChange={setChoice} locked={locked} lockHint={lockHint} onSend={onSend} />
        </div>
      </div>
    </div>
  );
}
