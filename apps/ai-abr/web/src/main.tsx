import "./i18n";
import { MutationCache, QueryCache, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { RouterProvider } from "@tanstack/react-router";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { Toaster } from "@/components/ui/sonner";
import { TooltipProvider } from "@/components/ui/tooltip";
import "@fontsource/public-sans/400.css";
import "@fontsource/public-sans/600.css";
import "@fontsource/public-sans/700.css";
import "@fontsource-variable/jetbrains-mono";
import { LoginPage } from "./pages/Login";
import { PanelProvider } from "./panel";
import { router } from "./router";
import { SessionProvider, useSession } from "./session";
import "./styles/globals.css";

// A 401 anywhere means the session ended: forget the user and the login page takes over.
const status = (error: Error) => (error as Error & { status?: number }).status ?? 0;
const signedOut = (error: Error) => {
  if (status(error) === 401) queryClient.setQueryData(["me"], null);
};
// A 4xx (signed out, not yours, gone) will not change on retry.
const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: (count, error) => !(status(error) >= 400 && status(error) < 500) && count < 3 } },
  queryCache: new QueryCache({ onError: signedOut }),
  mutationCache: new MutationCache({ onError: signedOut }),
});

function App() {
  const { user, loading } = useSession();
  if (loading) return null;
  if (!user) return <LoginPage />;
  return (
    <PanelProvider>
      <RouterProvider router={router} />
    </PanelProvider>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <TooltipProvider>
        <SessionProvider>
          <App />
          <Toaster />
        </SessionProvider>
      </TooltipProvider>
    </QueryClientProvider>
  </StrictMode>,
);
