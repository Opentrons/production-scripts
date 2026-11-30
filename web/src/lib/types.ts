export type Role = "manager" | "developer" | "operator" | "admin";

export type PinKind = "robot" | "chat";
export type Prefs = { locale?: "en" | "zh-CN"; pins?: Partial<Record<PinKind, string[]>> };
export type User = { id: string; name: string; role: Role; prefs: Prefs };

export type WellStatus = "completed" | "error" | "recovered" | "live" | "idle" | "unknown";

export type ProtocolRun = {
  id?: string;
  protocolId?: string | null;
  protocolName?: string | null;
  status: WellStatus;
  robotStatus?: string | null;
  errors?: RobotError[];
  hasEverEnteredErrorRecovery?: boolean;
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

export type OddDevtools = { url: string; title: string | null; screen: string | null };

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
  /** Names of custom drivers, by script id. */
  driver_names: Record<string, string>;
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

export type Conversation = {
  id: string;
  title: string | null;
  updated_at: string;
  robot: string | null;
};

export type Note = {
  id: string;
  robot: string;
  text: string;
  created_by: string;
  source: "user" | "agent";
  created_at: string;
  updated_at: string;
};

export type RobotSummary = {
  robot: string;
  ip: string;
  model: string | null;
  reachable: boolean;
  note_count: number;
  chat_count: number;
  last_chat_at: string | null;
};

export type RobotDetail = Pick<Robot, "robot" | "ip" | "reachable" | "active_driver" | "last_finished"> & {
  model: string | null;
  notes: Note[];
  conversations: Conversation[];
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
  request_reason?: string | null;
  params?: string | null;
  exit_code?: number | null;
  pid?: number | null;
  schedule_id?: string | null;
};

export type DriverMode = "24/7" | "12/7";

export type DriverStart = "forward" | "reverse" | "next" | "resume";

export type RtpValue = boolean | number | string;

/** robot → protocol name → variableName → value. Only values that differ from the default. */
export type RtpValues = Record<string, Record<string, Record<string, RtpValue>>>;

export type AutomationDraft = {
  name: string;
  robots: string[];
  mode: DriverMode;
  start: DriverStart;
  rtp: RtpValues;
  cron: string | null;
  release_robots: string[];
  enabled: boolean;
};

export type Automation = AutomationDraft & {
  automation_id: string;
  release_tag: string | null;
  last_fired: string | null;
  next_run: string | null;
  created_by: string;
  created_at: string;
};

export type RuntimeParameter = {
  displayName: string;
  variableName: string;
  description?: string | null;
  type: "int" | "float" | "bool" | "str" | "csv_file";
  choices?: Array<{ displayName: string; value: RtpValue }>;
  min?: number;
  max?: number;
  suffix?: string | null;
  default?: RtpValue;
  file?: { id: string; name: string } | null;
};

export type DriverParameters = Array<{ leg: "forward" | "reverse"; protocol: string; protocol_id: string | null; parameters: RuntimeParameter[] | null }>;

export type RobotProtocol = { protocol_id: string; name: string; date_added: string };

export type CustomDriverLoop = "forward_reverse" | "single_repeat" | "once";

export type CameraRow = "enabled" | "live_video" | "error_image_capture";

/** One protocol of a custom driver: the Launch options in utils/launch.py. */
export type CustomDriverLeg = {
  protocol: string;
  date_added: string;
  rtp: Record<string, RtpValue>;
  confirm_values: boolean;
  apply_offsets: boolean;
  proceed_to_run: boolean;
  confirm_placements: boolean;
  camera: Partial<Record<CameraRow, boolean>> | null;
  setup_steps: Array<{ text: string } | { role: string; name: string }>;
};

export type CustomDriverSpec = {
  loop: CustomDriverLoop;
  legs: CustomDriverLeg[];
  agents: { summary_agent: boolean; jira_agent: boolean };
};

export type CustomDriverDraft = { name: string; robot: string; kind: "spec"; spec: CustomDriverSpec };

export type CustomDriver = {
  driver_id: string;
  name: string;
  robot: string;
  kind: "spec" | "code";
  spec: CustomDriverSpec | null;
  code: string | null;
  script_id: string | null;
  status: "draft" | "approved" | "changed";
  created_by: string;
  updated_at: string;
  approved_by: string | null;
};

export type DriverRobotRuns = { robot: string | null; ip: string | null; runs: ProtocolRun[] };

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

export type RobotError = {
  id?: string;
  errorType?: string;
  errorCode?: string | null;
  detail?: string;
  createdAt?: string;
  wrappedErrors?: RobotError[];
};

export type RobotRunRecord = {
  id: string;
  status: string | null;
  well: WellStatus;
  protocolName?: string | null;
  createdAt?: string | null;
  startedAt?: string | null;
  completedAt?: string | null;
  current?: boolean;
  errors?: RobotError[];
  hasEverEnteredErrorRecovery?: boolean;
  actions?: Array<{ id: string; createdAt: string; actionType: string }>;
  pipettes?: Array<{ id: string; pipetteName: string; mount: string }>;
  modules?: Array<{ id: string; model: string; location?: { slotName?: string }; serialNumber?: string }>;
  labware?: Array<{ id: string; loadName: string; displayName?: string | null; location?: unknown; definitionUri?: string }>;
  liquids?: Array<{ id: string; displayName: string; description?: string }>;
  labwareOffsets?: unknown[];
  runTimeParameters?: Array<{ displayName: string; variableName?: string; value: unknown; type?: string }>;
};

export type RobotRunDetail = {
  reachable: boolean;
  robot: string;
  run: RobotRunRecord;
  protocol: { name: string | null; metadata: Record<string, unknown>; files: string[]; robotType?: string | null } | null;
  command_errors: RobotError[];
  driver: DriverBrief | null;
};

export type RobotCommand = {
  index: number;
  id: string;
  commandType: string;
  status: string;
  intent?: string | null;
  params: Record<string, unknown>;
  error: { errorType?: string; errorCode?: string | null; detail?: string } | null;
  notes: Array<{ noteKind?: string; shortMessage?: string; longMessage?: string }>;
  createdAt?: string | null;
  startedAt?: string | null;
  completedAt?: string | null;
};

export type ArtifactRef = { id: string; title: string; filename?: string | null };

export type SubagentJob = {
  job_id: string;
  agent: "summary" | "jira" | "release_change" | "driver" | "screen";
  robot: string;
  started_at: string;
  done: boolean;
};

export type ChatJobs = { jobs: SubagentJob[]; resuming: boolean };

export type ArtifactDoc = ArtifactRef & { content: string; created_by: string; created_at: string };

export type ArtifactRow = ArtifactRef & {
  conversation_id: string;
  conversation_title: string | null;
  created_by: string;
  created_at: string;
  tags: string[];
};

export type ContextUsage = {
  usedTokens: number;
  maxTokens: number;
  categories: Array<{ key: "system" | "tools" | "skills" | "subagents" | "conversation"; tokens: number }>;
};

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
