import type { AgentInfo, AnyRun, ArtifactDoc, ArtifactRow, Automation, AutomationDraft, ChatJobs, Conversation, CustomDriver, CustomDriverDraft, DriverMode, DriverParameters, DriverRobotRuns, Note, OddDevtools, Prefs, Robot, RobotCommand, RobotDetail, RobotLive, RobotProtocol, RobotRunDetail, RobotSummary, RunRow, UiPart, User } from "./types";

async function fail(response: Response): Promise<never> {
  let detail = response.statusText;
  try {
    const body = await response.json();
    if (body && typeof body.detail === "string") detail = body.detail;
  } catch {
    /* empty body */
  }
  throw Object.assign(new Error(detail), { status: response.status });
}

export function withBase(path: string): string {
  const base = import.meta.env.BASE_URL;
  const prefix = base.endsWith("/") ? base.slice(0, -1) : base;
  return path.startsWith("/") ? `${prefix}${path}` : `${prefix}/${path}`;
}

const json = (method: string, body: unknown): RequestInit => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

async function read<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(withBase(path), { credentials: "same-origin", ...init });
  if (!response.ok) await fail(response);
  if (response.status === 204) return undefined as T;
  const type = response.headers.get("content-type") || "";
  if (type.includes("text/plain")) return (await response.text()) as T;
  return response.json() as Promise<T>;
}

async function download(path: string): Promise<void> {
  const response = await fetch(withBase(path), { credentials: "same-origin" });
  if (!response.ok) await fail(response);
  const name = /filename="([^"]+)"/.exec(response.headers.get("content-disposition") || "")?.[1] || "download";
  const url = URL.createObjectURL(await response.blob());
  Object.assign(document.createElement("a"), { href: url, download: name }).click();
  URL.revokeObjectURL(url);
}

export const api = {
  me: () => read<User>("/api/me"),
  savePrefs: (prefs: Prefs) => read<User>("/api/me", json("PATCH", { prefs })),
  renameMe: (name: string) => read<User>("/api/me", json("PATCH", { name })),
  login: (username: string, password: string) => read<User>("/api/session", json("POST", { username, password })),
  register: (username: string, password: string, name: string) => read<User>("/api/users", json("POST", { username, password, name })),
  logout: () => read<void>("/api/session", { method: "DELETE" }),
  fleet: () => read<Robot[]>("/api/fleet"),
  addRobot: (ip: string) =>
    read<Robot & { added: boolean }>("/api/fleet", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ip }),
    }),
  removeRobot: (robot: string) => read<void>(`/api/fleet/${encodeURIComponent(robot)}`, { method: "DELETE" }),
  robotLive: (robot: string) => read<RobotLive>(`/api/fleet/${encodeURIComponent(robot)}/live`),
  oddDevtools: (robot: string) => read<OddDevtools>(`/api/fleet/${encodeURIComponent(robot)}/odd-devtools`),
  agents: () => read<{ agents: AgentInfo[] }>("/api/agents"),
  runs: (query: string) => read<{ runs: RunRow[]; cursor: string | null }>(`/api/runs${query}`),
  allRuns: () => read<AnyRun[]>("/api/runs/all"),
  robotRun: (robot: string, id: string) => read<RobotRunDetail>(`/api/robots/${encodeURIComponent(robot)}/runs/${encodeURIComponent(id)}`),
  robotCommands: (robot: string, id: string) =>
    read<RobotCommand[]>(`/api/robots/${encodeURIComponent(robot)}/runs/${encodeURIComponent(id)}/commands`),
  downloadProtocol: (robot: string, id: string) => download(`/api/robots/${encodeURIComponent(robot)}/runs/${encodeURIComponent(id)}/protocol`),
  run: (id: string) => read<RunRow & { metrics?: Record<string, number> }>(`/api/runs/${id}`),
  driverRobotRuns: (id: string) => read<DriverRobotRuns>(`/api/runs/${id}/robot-runs`),
  events: (id: string) => read<Array<Record<string, unknown>>>(`/api/runs/${id}/events`),
  stdout: (id: string) =>
    read<{ text: string; summaries: string[]; tickets: string[]; logs_collected: number }>(`/api/runs/${id}/stdout`),
  stderr: (id: string) => read<{ text: string }>(`/api/runs/${id}/stderr`),
  summaries: (robot?: string) => read<Array<{ name: string; robot: string | null; when: string }>>(`/api/summaries${robot ? `?robot=${encodeURIComponent(robot)}` : ""}`),
  summary: (name: string) => read<string>(`/api/summaries/${encodeURIComponent(name)}`),
  start: (scriptId: string, mode: DriverMode) =>
    read<{ run_id: string }>(`/api/fleet/${encodeURIComponent(scriptId)}/start`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ reason: "from the fleet page", params: { mode, start: "next" } }),
    }),
  cancel: (runId: string) => read<{ status: string; run_id: string }>(`/api/runs/${runId}/cancel`, { method: "POST" }),
  driverParameters: (scriptId: string) => read<DriverParameters>(`/api/fleet/${encodeURIComponent(scriptId)}/parameters`),
  automations: () => read<Automation[]>("/api/automations"),
  saveAutomation: (draft: AutomationDraft, id?: string) =>
    read<Automation>(id ? `/api/automations/${encodeURIComponent(id)}` : "/api/automations", {
      method: id ? "PUT" : "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(draft),
    }),
  deleteAutomation: (id: string) => read<void>(`/api/automations/${encodeURIComponent(id)}`, { method: "DELETE" }),
  runAutomation: (id: string) => read<{ started: Record<string, string | null> }>(`/api/automations/${encodeURIComponent(id)}/run`, { method: "POST" }),
  robotProtocols: (robot: string) => read<RobotProtocol[]>(`/api/robots/${encodeURIComponent(robot)}/protocols`),
  protocolParameters: (robot: string, name: string, dateAdded: string) =>
    read<DriverParameters[number]>(
      `/api/robots/${encodeURIComponent(robot)}/protocol-parameters?${new URLSearchParams({ name, date_added: dateAdded })}`,
    ),
  customDrivers: () => read<CustomDriver[]>("/api/custom-drivers"),
  saveCustomDriver: (draft: CustomDriverDraft, id?: string) =>
    read<CustomDriver>(id ? `/api/custom-drivers/${encodeURIComponent(id)}` : "/api/custom-drivers", json(id ? "PUT" : "POST", draft)),
  deleteCustomDriver: (id: string) => read<void>(`/api/custom-drivers/${encodeURIComponent(id)}`, { method: "DELETE" }),
  artifacts: (q: string) => read<ArtifactRow[]>(`/api/artifacts?q=${encodeURIComponent(q)}`),
  artifact: (id: string) => read<ArtifactDoc>(`/api/artifacts/${encodeURIComponent(id)}`),
  artifactDownloadUrl: (id: string) => withBase(`/api/artifacts/${encodeURIComponent(id)}/download`),
  robots: () => read<RobotSummary[]>("/api/robots"),
  robot: (robot: string) => read<RobotDetail>(`/api/robots/${encodeURIComponent(robot)}`),
  addNote: (robot: string, text: string) =>
    read<Note>(`/api/robots/${encodeURIComponent(robot)}/notes`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text }),
    }),
  updateNote: (robot: string, id: string, text: string) =>
    read<Note>(`/api/robots/${encodeURIComponent(robot)}/notes/${encodeURIComponent(id)}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text }),
    }),
  deleteNote: (robot: string, id: string) => read<void>(`/api/robots/${encodeURIComponent(robot)}/notes/${encodeURIComponent(id)}`, { method: "DELETE" }),
  conversations: () => read<Conversation[]>("/api/conversations"),
  messages: (id: string) => read<Array<{ id: string; role: string; parts: UiPart[] }>>(`/api/conversations/${id}`),
  stopChat: (id: string) => read<void>(`/api/chat/${encodeURIComponent(id)}/stream`, { method: "DELETE" }),
  jobs: (id: string) => read<ChatJobs>(`/api/conversations/${id}/jobs`),
  rename: (id: string, title: string) =>
    read<{ ok: boolean }>(`/api/conversations/${id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title }),
    }),
  deleteConversation: (id: string) => read<void>(`/api/conversations/${encodeURIComponent(id)}`, { method: "DELETE" }),
};
