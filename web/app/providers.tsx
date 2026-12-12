"use client";
import { useState, type ReactNode } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { DemoUserProvider } from "@/hooks/useDemoUser";
import { Toaster } from "@/components/shell/Toaster";
import { ApiRequestError } from "@/lib/api-error";

export function Providers({ children }: { children: ReactNode }) {
  const [qc] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            staleTime: 5_000,
            retry: (n, e) => !(e instanceof ApiRequestError) && n < 1,
            refetchOnWindowFocus: true,
          },
        },
      }),
  );
  return (
    <QueryClientProvider client={qc}>
      <DemoUserProvider>
        {children}
        <Toaster />
      </DemoUserProvider>
    </QueryClientProvider>
  );
}
