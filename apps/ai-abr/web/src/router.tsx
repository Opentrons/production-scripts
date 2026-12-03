import { createRootRoute, createRoute, createRouter, redirect } from "@tanstack/react-router";
import { lazy } from "react";
import { Shell } from "./components/Shell";
import { isStep, type Step } from "./lib/automation-steps";

const ChatPage = lazy(() => import("./pages/Chat").then((mod) => ({ default: mod.ChatPage })));
const RobotPage = lazy(() => import("./pages/RobotPage").then((mod) => ({ default: mod.RobotPage })));
const FleetPage = lazy(() => import("./pages/Fleet").then((mod) => ({ default: mod.FleetPage })));
const RunsPage = lazy(() => import("./pages/Runs").then((mod) => ({ default: mod.RunsPage })));
const RunDetailPage = lazy(() => import("./pages/RunDetail").then((mod) => ({ default: mod.RunDetailPage })));
const RobotRunPage = lazy(() => import("./pages/RobotRun").then((mod) => ({ default: mod.RobotRunPage })));
const AutomationsPage = lazy(() => import("./pages/Automations").then((mod) => ({ default: mod.AutomationsPage })));
const AutomationWizardPage = lazy(() => import("./pages/AutomationWizard").then((mod) => ({ default: mod.AutomationWizardPage })));
const CustomDriversPage = lazy(() => import("./pages/CustomDrivers").then((mod) => ({ default: mod.CustomDriversPage })));
const CustomDriverEditorPage = lazy(() => import("./pages/CustomDrivers").then((mod) => ({ default: mod.CustomDriverEditorPage })));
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
  component: ChatPage,
});

const chatIdRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/chat/$conversationId",
  validateSearch: (search: Record<string, unknown>): { draft?: string; robot?: string; agent?: "custom_driver" } => ({
    ...(typeof search.draft === "string" && search.draft ? { draft: search.draft } : {}),
    ...(typeof search.robot === "string" && search.robot ? { robot: search.robot } : {}),
    ...(search.agent === "custom_driver" ? { agent: search.agent } : {}),
  }),
  component: ChatPage,
});

const robotsRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/robots",
  beforeLoad: () => {
    throw redirect({ to: "/fleet" });
  },
});

const robotRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/robots/$robot",
  beforeLoad: ({ params }) => {
    throw redirect({ to: "/fleet/$robot", params });
  },
});

const fleetRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/fleet",
  component: FleetPage,
});

const fleetRobotRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/fleet/$robot",
  component: RobotPage,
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

const stepSearch = (search: Record<string, unknown>): { step?: Step } => (isStep(search.step) ? { step: search.step } : {});

const newAutomationRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/automations/new",
  validateSearch: stepSearch,
  component: AutomationWizardPage,
});

const editAutomationRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/automations/$automationId/edit",
  validateSearch: stepSearch,
  component: AutomationWizardPage,
});

const driversRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/drivers",
  component: CustomDriversPage,
});

const newDriverRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/drivers/new",
  component: CustomDriverEditorPage,
});

const editDriverRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/drivers/$driverId/edit",
  component: CustomDriverEditorPage,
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
  robotsRoute,
  robotRoute,
  fleetRoute,
  fleetRobotRoute,
  runsRoute,
  runRoute,
  robotRunRoute,
  automationsRoute,
  newAutomationRoute,
  editAutomationRoute,
  driversRoute,
  newDriverRoute,
  editDriverRoute,
  reportsRoute,
  settingsRoute,
]);

const basepath = import.meta.env.BASE_URL.replace(/\/$/, "") || "/";

export const router = createRouter({ routeTree, basepath });

declare module "@tanstack/react-router" {
  interface Register {
    router: typeof router;
  }
}
