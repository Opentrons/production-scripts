import { Chip, StyledText } from "@opentrons/components";
import { elapsed } from "../lib/time";
import type { AgentInfo, AgentInstance } from "../lib/types";

export function AgentRow({ agent, instance }: { agent: AgentInfo; instance?: AgentInstance }) {
  const running = !!instance?.alive || agent.instances.some((item) => item.alive);
  const off = agent.availability !== "enabled";
  const activity = running
    ? instance?.detail || agent.instances.find((item) => item.alive)?.detail || agent.purpose
    : off
      ? agent.availability
      : `Idle. ${agent.purpose}`;
  const started = instance?.started_at || agent.instances.find((item) => item.alive)?.started_at;
  return (
    <div className="grid w-full grid-cols-[1fr_auto] items-center gap-3 py-1">
      <div className="min-w-0">
        <StyledText desktopStyle="bodyDefaultSemiBold">{agent.display}</StyledText>
        <StyledText desktopStyle="bodyDefaultRegular" className="truncate text-muted-foreground">{activity}</StyledText>
      </div>
      <div className="flex items-center gap-2">
        {running && <StyledText desktopStyle="captionRegular" className="nums text-muted-foreground">{elapsed(started)}</StyledText>}
        <Chip
          type={running ? "info" : off ? "warning" : "neutral"}
          text={running ? "Running" : off ? "Not connected" : "Idle"}
          chipSize="small"
          background
          hasIcon={running}
          pulseIcon={running}
        />
      </div>
    </div>
  );
}
