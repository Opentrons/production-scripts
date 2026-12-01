import i18n from "../i18n";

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

export function isSkillRead(input: unknown): boolean {
  const path = field(input, "path") || field(input, "file") || field(input, "filename");
  return path.includes("SKILL.md");
}

export function toolLabel(name: string, input: unknown, done: boolean): string {
  const script = field(input, "script_id");
  const run = field(input, "run_id");
  const robot = field(input, "robot");
  const path = field(input, "path") || field(input, "file") || field(input, "filename");
  const command = field(input, "command") || field(input, "cmd");
  if (path.includes("SKILL.md")) {
    const skill = skillName(path);
    return done ? i18n.t("tools.openedSkill", { skill }) : i18n.t("tools.openingSkill", { skill });
  }
  if (name === "shell" || name.includes("shell") || command) {
    const preview = (command || name).slice(0, 60);
    return done ? i18n.t("tools.ran", { command: preview }) : i18n.t("tools.runningCommand");
  }
  if (path) {
    const file = path.split("/").pop();
    return done ? i18n.t("tools.read", { name: file }) : i18n.t("tools.reading", { name: file });
  }
  switch (name) {
    case "list_scripts":
      return done ? i18n.t("tools.listedDrivers") : i18n.t("tools.listingDrivers");
    case "query_runs":
      return done
        ? i18n.t("tools.lookedUp", { target: script || i18n.t("tools.fleet") })
        : i18n.t("tools.lookingUp", { target: script || i18n.t("tools.fleet") });
    case "get_run":
      return done ? i18n.t("tools.openedRun", { id: short(run) }) : i18n.t("tools.openingRun", { id: short(run) });
    case "find_similar_failures":
      return done ? i18n.t("tools.foundSimilar") : i18n.t("tools.checkingSimilar");
    case "read_summary":
      return run
        ? done
          ? i18n.t("tools.readSummaryRun", { id: short(run) })
          : i18n.t("tools.readingSummaryRun", { id: short(run) })
        : done
          ? i18n.t("tools.readSummary")
          : i18n.t("tools.readingSummary");
    case "summarize":
      return done
        ? i18n.t("tools.startedSummary", { robot: robot || i18n.t("tools.theRobot") })
        : i18n.t("tools.startingSummary", { robot: robot || i18n.t("tools.aRobot") });
    case "create_artifact":
      return done ? i18n.t("tools.attachedDoc") : i18n.t("tools.writingDoc");
    case "get_robot_protocol":
      return done
        ? i18n.t("tools.attachedProtocol", { robot: robot || i18n.t("tools.robot") })
        : i18n.t("tools.fetchingProtocol", { robot: robot || i18n.t("tools.robot") });
    case "file_ticket":
      return done
        ? i18n.t("tools.startedJira", { robot: robot || i18n.t("tools.theRobot") })
        : i18n.t("tools.startingJira", { robot: robot || i18n.t("tools.aRobot") });
    case "start_run":
      return done
        ? i18n.t("tools.queued", { script: script || i18n.t("tools.aDriver") })
        : i18n.t("tools.starting", { script: script || i18n.t("tools.aDriver") });
    case "cancel_run":
      return done ? i18n.t("tools.stopRequested") : i18n.t("tools.stopping", { script: script || short(run) || i18n.t("tools.aDriver") });
    case "driver_state":
      return done
        ? i18n.t("tools.checkedStop", { robot: robot || i18n.t("tools.robot") })
        : i18n.t("tools.checkingStop", { robot: robot || i18n.t("tools.robot") });
    case "fix_driver":
      return done
        ? i18n.t("tools.startedDriver", { robot: robot || i18n.t("tools.theRobot") })
        : i18n.t("tools.startingDriver", { robot: robot || i18n.t("tools.aRobot") });
    case "apply_driver_fix":
      return done ? i18n.t("tools.appliedFix") : i18n.t("tools.applyingFix");
    case "fix_screen":
      return done
        ? i18n.t("tools.startedScreen", { robot: robot || i18n.t("tools.theRobot") })
        : i18n.t("tools.startingScreen", { robot: robot || i18n.t("tools.aRobot") });
    case "build_custom_driver":
      return done
        ? i18n.t("tools.startedCustomDriver", { robot: robot || i18n.t("tools.theRobot") })
        : i18n.t("tools.startingCustomDriver", { robot: robot || i18n.t("tools.aRobot") });
    case "list_schedules":
      return done ? i18n.t("tools.checkedSchedules") : i18n.t("tools.checkingSchedules");
    case "ask_question":
      return done ? i18n.t("tools.askedYou") : i18n.t("tools.askingYou");
    default:
      return done ? i18n.t("tools.used", { name }) : i18n.t("tools.using", { name });
  }
}

export function isSubAgent(name: string): boolean {
  return name in SUB_AGENTS;
}

const SUB_AGENTS: Record<string, { agent: string; task: (input: unknown) => string; doing: (input: unknown) => string }> = {
  summarize: {
    agent: "tools.summaryAgent",
    task: (input) => i18n.t("tools.summarize", { robot: field(input, "robot") || i18n.t("tools.aRobot") }),
    doing: () => i18n.t("tools.summarizeDoing"),
  },
  file_ticket: {
    agent: "tools.jiraAgent",
    task: (input) => i18n.t("tools.fileBug", { robot: field(input, "robot") || i18n.t("tools.aRobot") }),
    doing: () => i18n.t("tools.jiraDoing"),
  },
  investigate_release_change: {
    agent: "tools.releaseAgent",
    task: (input) => {
      const release = field(input, "release") || i18n.t("tools.release");
      const robot = field(input, "robot");
      return robot ? i18n.t("tools.traceFor", { release, robot }) : i18n.t("tools.trace", { release });
    },
    doing: () => i18n.t("tools.releaseDoing"),
  },
  fix_driver: {
    agent: "tools.driverAgent",
    task: (input) => i18n.t("tools.fixDriver", { robot: field(input, "robot") || i18n.t("tools.robot") }),
    doing: () => i18n.t("tools.driverDoing"),
  },
  fix_screen: {
    agent: "tools.screenAgent",
    task: (input) => i18n.t("tools.fixScreen", { robot: field(input, "robot") || i18n.t("tools.robot") }),
    doing: (input) => field(input, "goal") || i18n.t("tools.screenDoing"),
  },
  build_custom_driver: {
    agent: "tools.customDriverAgent",
    task: (input) => i18n.t("tools.buildCustomDriver", { robot: field(input, "robot") || i18n.t("tools.robot") }),
    doing: (input) => field(input, "request") || i18n.t("tools.customDriverDoing"),
  },
};

export function subAgent(name: string, input: unknown) {
  const info = SUB_AGENTS[name];
  return { agent: i18n.t(info.agent), task: info.task(input), doing: info.doing(input) };
}
