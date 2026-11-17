import type {
  AgentEvent,
  ChatRequest,
  Conversation,
  ConversationSummary,
  DomainStatus,
  ResumeRequest,
  Turn,
  User,
} from "./contract";
import { mockApi } from "./mock/mock-api";

export { ApiRequestError } from "./api-error";

/** Ranh giới mock ↔ thật. Component và hook chỉ gọi qua interface này. */
export interface ChatApi {
  me(): Promise<User>;
  domainsStatus(): Promise<DomainStatus[]>;
  conversations(): Promise<ConversationSummary[]>;
  conversation(sessionId: string): Promise<Conversation>;
  /** Gọi onEvent cho từng event (step | turn), resolve bằng Turn cuối. */
  send(req: ChatRequest, onEvent: (e: AgentEvent) => void): Promise<Turn>;
  resume(req: ResumeRequest, onEvent: (e: AgentEvent) => void): Promise<Turn>;
}

// Bước tích hợp backend sẽ thêm httpApi (fetch /api/* + SSE) và chọn theo NEXT_PUBLIC_USE_MOCK.
export const api: ChatApi = mockApi;
