"use client";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { useCurrentUser } from "./useCurrentUser";

export function useConversations() {
  const { user } = useCurrentUser();
  return useQuery({
    queryKey: ["conversations", user?.id],
    queryFn: () => api.conversations(),
    enabled: !!user,
  });
}

export function useDomainStatus() {
  return useQuery({
    queryKey: ["domains-status"],
    queryFn: () => api.domainsStatus(),
    refetchInterval: 60_000,
  });
}
