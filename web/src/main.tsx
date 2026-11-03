import "./i18n";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { RouterProvider } from "@tanstack/react-router";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { Toaster } from "@/components/ui/sonner";
import { TooltipProvider } from "@/components/ui/tooltip";
import "@fontsource/public-sans/400.css";
import "@fontsource/public-sans/600.css";
import "@fontsource/public-sans/700.css";
import "@fontsource-variable/jetbrains-mono";
import { PanelProvider } from "./panel";
import { router } from "./router";
import { SessionProvider } from "./session";
import "./styles/globals.css";

const queryClient = new QueryClient();

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <TooltipProvider>
        <SessionProvider>
          <PanelProvider>
            <RouterProvider router={router} />
            <Toaster />
          </PanelProvider>
        </SessionProvider>
      </TooltipProvider>
    </QueryClientProvider>
  </StrictMode>,
);
