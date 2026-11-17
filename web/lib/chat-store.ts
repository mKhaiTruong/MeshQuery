/**
 * Store theo session cho trang hội thoại. Reducer thuần (xem docs/nextjs-design/05-state-va-du-lieu.md).
 * Đặt ở module scope (không trong component) để request đang chạy vẫn ghi được state
 * khi trang đổi từ "/" sang "/chat/[id]".
 */
import { STEPS, type Conversation, type PlanAction, type Step, type Turn } from "./contract";

export interface ChatState {
  sessionId: string | null;
  turns: Turn[];
  inFlight: null | { kind: "send" | "resume"; turnId: string };
  stale: Record<string, true>;
  loaded: boolean;
  notFound: boolean;
}

export type ChatAction =
  | { type: "LOAD"; conversation: Conversation }
  | { type: "NOT_FOUND" }
  | { type: "RESET" }
  | { type: "SEND_START"; tempTurn: Turn }
  | { type: "SEND_FAILED"; message: string }
  | { type: "REMOVE_TEMP" }
  | { type: "RESUME_START"; turnId: string; action: PlanAction; feedback?: string }
  | { type: "STEP"; turnId: string; step: Step }
  | { type: "TURN"; turn: Turn }
  | { type: "REQUEST_DONE" }
  | { type: "PLAN_STALE"; turnId: string };

export const EMPTY_CHAT: ChatState = {
  sessionId: null,
  turns: [],
  inFlight: null,
  stale: {},
  loaded: false,
  notFound: false,
};

const isTemp = (t: Turn) => t.turn_id.startsWith("tmp_");

function indexFor(turns: Turn[], turnId: string): number {
  const i = turns.findIndex((t) => t.turn_id === turnId);
  if (i >= 0) return i;
  const last = turns.length - 1;
  return last >= 0 && isTemp(turns[last]) ? last : -1;
}

export function chatReducer(state: ChatState, action: ChatAction): ChatState {
  switch (action.type) {
    case "LOAD":
      return {
        ...state,
        sessionId: action.conversation.session_id,
        turns: action.conversation.turns,
        loaded: true,
        notFound: false,
      };
    case "NOT_FOUND":
      return { ...state, loaded: true, notFound: true };
    case "RESET":
      return EMPTY_CHAT;
    case "SEND_START":
      return {
        ...state,
        loaded: true,
        turns: [...state.turns, action.tempTurn],
        inFlight: { kind: "send", turnId: action.tempTurn.turn_id },
      };
    case "SEND_FAILED": {
      const i = state.turns.length - 1;
      if (i < 0) return state;
      const turns = [...state.turns];
      const t = turns[i];
      turns[i] = {
        ...t,
        status: "error",
        steps: t.steps.map((s) => (s.status === "running" ? { ...s, status: "failed" } : s.status === "pending" ? { ...s, status: "skipped" } : s)),
        error: { kind: "internal", message: action.message },
      };
      return { ...state, turns };
    }
    case "REMOVE_TEMP":
      return { ...state, turns: state.turns.filter((t) => !isTemp(t)) };
    case "STEP": {
      const i = indexFor(state.turns, action.turnId);
      if (i < 0) return state;
      const turns = [...state.turns];
      turns[i] = { ...turns[i], steps: turns[i].steps.map((s) => (s.id === action.step.id ? action.step : s)) };
      return { ...state, turns };
    }
    case "TURN": {
      const i = indexFor(state.turns, action.turn.turn_id);
      const turns = [...state.turns];
      if (i < 0) turns.push(action.turn);
      else turns[i] = action.turn;
      const inFlight =
        state.inFlight && state.inFlight.turnId.startsWith("tmp_")
          ? { ...state.inFlight, turnId: action.turn.turn_id }
          : state.inFlight;
      return { ...state, turns, inFlight, sessionId: action.turn.session_id, loaded: true };
    }
    case "RESUME_START": {
      const i = indexFor(state.turns, action.turnId);
      if (i < 0) return state;
      const turns = [...state.turns];
      const t = turns[i];
      const at = new Date().toISOString();
      if (action.action === "approve") {
        turns[i] = { ...t, status: "running", decision: { action: "approve", at } };
      } else if (action.action === "edit") {
        turns[i] = {
          ...t,
          status: "processing",
          decision: { action: "edit", feedback: action.feedback, at },
          steps: STEPS.map((s) => ({ id: s.id, status: "pending" })),
        };
      }
      return { ...state, turns, inFlight: { kind: "resume", turnId: action.turnId } };
    }
    case "REQUEST_DONE":
      return { ...state, inFlight: null };
    case "PLAN_STALE":
      return { ...state, stale: { ...state.stale, [action.turnId]: true } };
  }
}

/* ───────────── Store ───────────── */

export const NEW_KEY = "__new__";
const states = new Map<string, ChatState>();
const listeners = new Set<() => void>();
const notify = () => listeners.forEach((l) => l());

export const chatStore = {
  get(key: string): ChatState {
    return states.get(key) ?? EMPTY_CHAT;
  },
  dispatch(key: string, action: ChatAction) {
    states.set(key, chatReducer(chatStore.get(key), action));
    notify();
  },
  move(from: string, to: string) {
    const s = states.get(from);
    if (!s) return;
    states.set(to, s);
    states.delete(from);
    notify();
  },
  clear() {
    states.clear();
    notify();
  },
  subscribe(l: () => void) {
    listeners.add(l);
    return () => {
      listeners.delete(l);
    };
  },
};
