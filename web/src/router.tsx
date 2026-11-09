import { createRootRoute, createRoute, createRouter, redirect } from "@tanstack/react-router";
import { lazy } from "react";
import { Shell } from "./components/Shell";

const ChatPage = lazy(() => import("./pages/Chat").then((mod) => ({ default: mod.ChatPage })));
const FleetPage = lazy(() => import("./pages/Fleet").then((mod) => ({ default: mod.FleetPage })));
const RunsPage = lazy(() => import("./pages/Runs").then((mod) => ({ default: mod.RunsPage })));
const RunDetailPage = lazy(() => import("./pages/RunDetail").then((mod) => ({ default: mod.RunDetailPage })));
const RobotRunPage = lazy(() => import("./pages/RobotRun").then((mod) => ({ default: mod.RobotRunPage })));
const AutomationsPage = lazy(() => import("./pages/Automations").then((mod) => ({ default: mod.AutomationsPage })));
const ReportsPage = lazy(() => import("./pages/Reports").then((mod) => ({ default: mod.ReportsPage })));
const SettingsPage = lazy(() => import("./pages/Settings").then((mod) => ({ default: mod.SettingsPage })));

function Root() {
  return <Shell />;
}

const rootRoute = createRootRoute({ component: Root });

const indexRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/",
  beforeLoad: () => {
    throw redirect({ to: "/chat" });
  },
});

const chatRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/chat",
  validateSearch: (search: Record<string, unknown>): { robot?: string } => (typeof search.robot === "string" ? { robot: search.robot } : {}),
  component: ChatPage,
});

const chatIdRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/chat/$conversationId",
  validateSearch: (search: Record<string, unknown>): { draft: string; robot?: string } => ({
    draft: typeof search.draft === "string" ? search.draft : "",
    ...(typeof search.robot === "string" ? { robot: search.robot } : {}),
  }),
  component: ChatPage,
});

const fleetRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/fleet",
  component: FleetPage,
});

const fleetRobotRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/fleet/$robot",
  component: FleetPage,
});

const runsRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/runs",
  component: RunsPage,
});

const runRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/runs/$runId",
  component: RunDetailPage,
});

const robotRunRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/runs/robot/$robot/$runId",
  component: RobotRunPage,
});

const automationsRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/automations",
  component: AutomationsPage,
});

const reportsRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/reports",
  component: ReportsPage,
});

const settingsRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/settings",
  component: SettingsPage,
});

const routeTree = rootRoute.addChildren([
  indexRoute,
  chatRoute,
  chatIdRoute,
  fleetRoute,
  fleetRobotRoute,
  runsRoute,
  runRoute,
  robotRunRoute,
  automationsRoute,
  reportsRoute,
  settingsRoute,
]);

export const router = createRouter({ routeTree });

declare module "@tanstack/react-router" {
  interface Register {
    router: typeof router;
  }
}
