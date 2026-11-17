"use client";
import { useState, type ReactNode } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { CurrentUserProvider } from "@/hooks/useCurrentUser";
import { Toaster } from "@/components/shell/Toaster";

export function Providers({ children }: { children: ReactNode }) {
  const [qc] = useState(
    () => new QueryClient({ defaultOptions: { queries: { staleTime: 30_000, retry: 1, refetchOnWindowFocus: false } } }),
  );
  return (
    <QueryClientProvider client={qc}>
      <CurrentUserProvider>
        {children}
        <Toaster />
      </CurrentUserProvider>
    </QueryClientProvider>
  );
}
