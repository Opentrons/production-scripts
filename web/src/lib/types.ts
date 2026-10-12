export type Role = "manager" | "developer" | "operator" | "admin";

export type User = { id: string; name: string; role: Role };

export type WellStatus = "completed" | "error" | "recovered" | "live" | "idle" | "unknown";

export type ProtocolRun = {
  id?: string;
  protocolName?: string | null;
  status: WellStatus;
  error_notch?: boolean;
  createdAt?: string | null;
  startedAt?: string | null;
  completedAt?: string | null;
};

export type RobotLive = {
  reachable: boolean;
  fetched_at: string;
  name?: string | null;
  model?: string | null;
  software?: string | null;
  run?:
    | (ProtocolRun & {
        robotStatus?: string | null;
        current: boolean;
        errors?: Array<{ detail?: string; errorType?: string }>;
        step: { index: number; total: number | null; command: string | null; status: string | null } | null;
      })
    | null;
};

export type DriverBrief = {
  run_id: string;
  script_id: string;
  status: string;
  started_at?: string | null;
  finished_at?: string | null;
  error_excerpt?: string | null;
};

export type Robot = {
  robot: string;
  ip: string;
  drivers: string[];
  reachable: boolean;
  active_driver: DriverBrief | null;
  last_finished: DriverBrief | null;
  tickets_7d: string[];
  protocol_runs: ProtocolRun[];
};

export type AgentInstance = {
  id?: number;
  agent?: string;
  status?: string;
  alive?: boolean;
  robot_ip?: string | null;
  started_at?: string | null;
  run_id?: string | null;
  detail?: string | null;
  output_ref?: string | null;
  finished_at?: string | null;
};

export type AgentInfo = {
  name: string;
  display: string;
  purpose: string;
  availability: string;
  reason: string | null;
  trigger: string;
  model: string | null;
  counts_24h: { total?: number; failed?: number; succeeded?: number; started?: number };
  instances: AgentInstance[];
};

export type Approval = {
  approval_id: string;
  tool_name: string;
  tool_call_id?: string;
  input?: Record<string, unknown>;
  requested_by?: string;
  status: string;
  decided_by?: string | null;
  decided_at?: string | null;
};

export type Conversation = {
  id: string;
  title: string | null;
  updated_at: string;
};

export type RunRow = {
  run_id: string;
  script_id: string;
  status: string;
  created_at: string;
  started_at?: string | null;
  finished_at?: string | null;
  error_excerpt?: string | null;
  requested_by?: string;
};

export type AnyRun = {
  kind: "robot" | "driver";
  id: string;
  robot: string;
  protocol: string | null;
  status: string;
  created_at: string | null;
  driver_run_id: string | null;
  driver: string | null;
};

export type ArtifactRef = { id: string; title: string };

export type SubagentJob = { job_id: string; agent: "summary" | "jira"; robot: string; started_at: string; done: boolean };

export type ChatJobs = { jobs: SubagentJob[]; resuming: boolean };

export type ArtifactDoc = ArtifactRef & { content: string; created_by: string; created_at: string };

export type UiPart = {
  type: string;
  text?: string;
  toolCallId?: string;
  toolName?: string;
  state?: string;
  input?: unknown;
  output?: unknown;
  errorText?: string;
  approval?: { id?: string; approved?: boolean };
  data?: unknown;
};
