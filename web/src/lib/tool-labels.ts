function short(id: unknown): string {
  const text = typeof id === "string" ? id : "";
  return text.slice(0, 8);
}

function field(input: unknown, key: string): string {
  if (!input || typeof input !== "object") return "";
  const value = (input as Record<string, unknown>)[key];
  return typeof value === "string" ? value : "";
}

function skillName(path: string): string {
  const parts = path.split("/");
  const idx = parts.lastIndexOf("SKILL.md");
  return idx > 0 ? parts[idx - 1] : "skill";
}

export function toolLabel(name: string, input: unknown, done: boolean): string {
  const script = field(input, "script_id");
  const run = field(input, "run_id");
  const robot = field(input, "robot");
  const path = field(input, "path") || field(input, "file") || field(input, "filename");
  const command = field(input, "command") || field(input, "cmd");
  if (path.includes("SKILL.md")) {
    const skill = skillName(path);
    return done ? `Opened the ${skill} skill` : `Opening the ${skill} skill`;
  }
  if (name === "shell" || name.includes("shell") || command) {
    const preview = (command || name).slice(0, 60);
    return done ? `Ran \`${preview}\`` : "Running a command";
  }
  if (path) return done ? `Read ${path.split("/").pop()}` : `Reading ${path.split("/").pop()}`;
  switch (name) {
    case "list_scripts":
      return done ? "Listed robot drivers" : "Listing robot drivers";
    case "query_runs":
      return done ? `Looked up runs for ${script || "the fleet"}` : `Looking up runs for ${script || "the fleet"}`;
    case "get_run":
      return done ? `Opened run ${short(run)}` : `Opening run ${short(run)}`;
    case "find_similar_failures":
      return done ? "Found similar failures" : "Checking for similar failures";
    case "read_summary":
      return run
        ? done ? `Read the summary for run ${short(run)}` : `Reading the summary for run ${short(run)}`
        : done ? "Read a summary" : "Reading a summary";
    case "summarize":
      return done ? `Started the summary agent for ${robot || "the robot"}` : `Starting the summary agent for ${robot || "a robot"}`;
    case "create_artifact":
      return done ? "Attached a document" : "Writing a document";
    case "get_robot_protocol":
      return done ? `Attached the ${robot || "robot"} protocol` : `Fetching the ${robot || "robot"} protocol`;
    case "file_ticket":
      return done ? `Started the Jira agent for ${robot || "the robot"}` : `Starting the Jira agent for ${robot || "a robot"}`;
    case "start_run":
      return done ? `Queued ${script || "a driver"}` : `Starting ${script || "a driver"}`;
    case "cancel_run":
      return done ? `Stop requested` : `Stopping the ${script || short(run) || "driver"} driver`;
    case "driver_state":
      return done ? `Checked where the ${robot || "robot"} driver stopped` : `Checking where the ${robot || "robot"} driver stopped`;
    case "fix_driver":
      return done ? `Started the driver agent for ${robot || "the robot"}` : `Starting the driver agent for ${robot || "a robot"}`;
    case "apply_driver_fix":
      return done ? "Applied the driver fix" : "Applying the driver fix";
    case "fix_screen":
      return done ? `Started the screen agent for ${robot || "the robot"}` : `Starting the screen agent for ${robot || "a robot"}`;
    case "list_schedules":
      return done ? "Checked schedules" : "Checking schedules";
    default:
      return done ? `Used ${name}` : `Using ${name}`;
  }
}

export function isSubAgent(name: string): boolean {
  return name in SUB_AGENTS;
}

const SUB_AGENTS: Record<string, { agent: string; task: (input: unknown) => string; doing: (input: unknown) => string }> = {
  summarize: {
    agent: "Summary agent",
    task: (input) => `Summarize ${field(input, "robot") || "a robot"}`,
    doing: () => "Reading the latest run logs and writing a summary",
  },
  file_ticket: {
    agent: "Jira agent",
    task: (input) => `File a bug for ${field(input, "robot") || "a robot"}`,
    doing: () => "Reading the latest run logs and filing a Jira bug",
  },
  investigate_release_change: {
    agent: "Release-change agent",
    task: (input) => `Trace ${field(input, "release") || "release"} changes${field(input, "robot") ? ` for ${field(input, "robot")}` : ""}`,
    doing: () => "Mapping the error to commits in the release",
  },
  fix_driver: {
    agent: "Driver agent",
    task: (input) => `Fix the ${field(input, "robot") || "robot"} driver`,
    doing: () => "Diagnosing the error and drafting a fix",
  },
  fix_screen: {
    agent: "Screen agent",
    task: (input) => `Fix the ${field(input, "robot") || "robot"} screen`,
    doing: (input) => field(input, "goal") || "Working the touchscreen",
  },
};

export function subAgent(name: string, input: unknown) {
  const info = SUB_AGENTS[name];
  return { agent: info.agent, task: info.task(input), doing: info.doing(input) };
}
