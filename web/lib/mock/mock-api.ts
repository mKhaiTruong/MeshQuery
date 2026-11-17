import type { ChatApi } from "../api";
import type { DomainStatus } from "../contract";
import { getDemoUser } from "../demo-users";
import domainsJson from "./data/domains-status.json";
import * as engine from "./engine";

const delay = <T>(v: T, ms = 120) => new Promise<T>((r) => setTimeout(() => r(v), ms));

export const mockApi: ChatApi = {
  me: () => delay(getDemoUser()),
  domainsStatus: () =>
    delay((domainsJson as DomainStatus[]).map((d) => ({ ...d, checked_at: new Date().toISOString() }))),
  conversations: async () => delay(engine.listConversations()),
  conversation: async (id) => {
    await delay(null, 80);
    return engine.getConversation(id);
  },
  send: (req, onEvent) => engine.send(req, onEvent),
  resume: (req, onEvent) => engine.resume(req, onEvent),
};
