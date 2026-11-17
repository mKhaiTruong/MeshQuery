"use client";
import { useCallback, useEffect, useSyncExternalStore } from "react";
import { useRouter } from "next/navigation";
import { useQueryClient } from "@tanstack/react-query";
import { api, ApiRequestError } from "@/lib/api";
import { chatStore, EMPTY_CHAT, NEW_KEY, type ChatState } from "@/lib/chat-store";
import { STEPS, type AgentEvent, type DomainId, type PlanAction, type Turn } from "@/lib/contract";
import { isLocked } from "@/lib/turn-selectors";
import { toast } from "@/lib/toast";

export interface TurnActions {
  approve(): void;
  edit(feedback: string): void;
  reject(): void;
  ask(prompt: string): void;
  retry(): void;
}

/** Trang hội thoại: sessionId = null là màn 01 (chưa có session). */
export function useChat(sessionId: string | null) {
  const key = sessionId ?? NEW_KEY;
  const router = useRouter();
  const qc = useQueryClient();
  const state: ChatState = useSyncExternalStore(
    chatStore.subscribe,
    () => chatStore.get(key),
    () => EMPTY_CHAT,
  );

  const refreshSidebar = useCallback(() => qc.invalidateQueries({ queryKey: ["conversations"] }), [qc]);

  const load = useCallback(
    (id: string) =>
      api
        .conversation(id)
        .then((c) => {
          if (!chatStore.get(id).inFlight) chatStore.dispatch(id, { type: "LOAD", conversation: c });
        })
        .catch((e) => {
          if (e instanceof ApiRequestError && e.code === "not_found") chatStore.dispatch(id, { type: "NOT_FOUND" });
        }),
    [],
  );

  // Mở trang: "/" → làm mới màn 01; "/chat/[id]" → tải hội thoại (trừ khi request của chính session đang chạy).
  useEffect(() => {
    if (!sessionId) {
      if (!chatStore.get(NEW_KEY).inFlight) chatStore.dispatch(NEW_KEY, { type: "RESET" });
      return;
    }
    if (!chatStore.get(sessionId).inFlight) load(sessionId);
  }, [sessionId, load]);

  // Mở lại một hội thoại đang chạy dở (không có request của tab này) → poll tới khi xong.
  const last = state.turns[state.turns.length - 1];
  const needsPoll = !!sessionId && !state.inFlight && !!last && (last.status === "processing" || last.status === "running");
  useEffect(() => {
    if (!needsPoll || !sessionId) return;
    const t = setInterval(() => load(sessionId), 800);
    return () => clearInterval(t);
  }, [needsPoll, sessionId, load]);

  const send = useCallback(
    async (message: string, domains: DomainId[]) => {
      let k = key;
      const current = chatStore.get(k);
      if (current.inFlight || isLocked(current.turns[current.turns.length - 1])) return;
      const now = new Date().toISOString();
      const temp: Turn = {
        turn_id: `tmp_${Date.now()}`,
        session_id: current.sessionId ?? "",
        question: message,
        domains,
        status: "processing",
        steps: STEPS.map((s) => ({ id: s.id, status: "pending" })),
        edits_used: 0,
        created_at: now,
        updated_at: now,
      };
      chatStore.dispatch(k, { type: "SEND_START", tempTurn: temp });

      const onEvent = (e: AgentEvent) => {
        if (e.type === "turn") {
          if (k === NEW_KEY && e.turn.session_id) {
            chatStore.move(NEW_KEY, e.turn.session_id);
            k = e.turn.session_id;
            chatStore.dispatch(k, { type: "TURN", turn: e.turn });
            router.replace(`/chat/${k}`);
            refreshSidebar();
            return;
          }
          chatStore.dispatch(k, { type: "TURN", turn: e.turn });
        } else {
          chatStore.dispatch(k, { type: "STEP", turnId: e.turn_id, step: e.step });
        }
      };

      try {
        await api.send({ message, session_id: current.sessionId ?? undefined, domains }, onEvent);
      } catch (e) {
        if (e instanceof ApiRequestError && e.code === "validation") {
          chatStore.dispatch(k, { type: "REMOVE_TEMP" });
          toast(e.message, "danger");
        } else {
          chatStore.dispatch(k, { type: "SEND_FAILED", message: e instanceof Error ? e.message : "Lỗi không xác định" });
        }
      } finally {
        chatStore.dispatch(k, { type: "REQUEST_DONE" });
        refreshSidebar();
      }
    },
    [key, router, refreshSidebar],
  );

  const resume = useCallback(
    async (turn: Turn, action: PlanAction, feedback?: string) => {
      const k = turn.session_id;
      if (!turn.plan || chatStore.get(k).inFlight) return;
      chatStore.dispatch(k, { type: "RESUME_START", turnId: turn.turn_id, action, feedback });
      try {
        await api.resume(
          {
            session_id: turn.session_id,
            turn_id: turn.turn_id,
            plan_id: turn.plan.plan_id,
            plan_version: turn.plan.version,
            action,
            feedback,
          },
          (e) =>
            e.type === "turn"
              ? chatStore.dispatch(k, { type: "TURN", turn: e.turn })
              : chatStore.dispatch(k, { type: "STEP", turnId: e.turn_id, step: e.step }),
        );
      } catch (e) {
        if (!(e instanceof ApiRequestError)) {
          toast("Không gửi được quyết định, hãy thử lại", "danger");
          await load(k);
        } else if (e.code === "plan_stale") {
          // Kế hoạch đã mất ở backend → lượt này coi như đóng, mở ô nhập để "Hỏi lại" (D3).
          chatStore.dispatch(k, { type: "TURN", turn: { ...turn, status: "cancelled" } });
          chatStore.dispatch(k, { type: "PLAN_STALE", turnId: turn.turn_id });
        } else if (e.code === "turn_not_awaiting") {
          toast("Kế hoạch đã được xử lý ở nơi khác", "info");
          await load(k);
        } else {
          toast(e.message, "danger");
          chatStore.dispatch(k, { type: "TURN", turn });
        }
      } finally {
        chatStore.dispatch(k, { type: "REQUEST_DONE" });
        refreshSidebar();
      }
    },
    [load, refreshSidebar],
  );

  const actionsFor = useCallback(
    (turn: Turn): TurnActions => ({
      approve: () => resume(turn, "approve"),
      edit: (feedback) => resume(turn, "edit", feedback),
      reject: () => resume(turn, "reject"),
      ask: (prompt) => send(prompt, turn.domains),
      retry: () => send(turn.question, turn.domains),
    }),
    [resume, send],
  );

  const locked = !!state.inFlight || isLocked(last);
  return { state, last, locked, send, actionsFor };
}
