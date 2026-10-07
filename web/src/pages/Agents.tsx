import { useQuery } from "@tanstack/react-query";
import { ListItem, StyledText } from "@opentrons/components";
import { AgentRow } from "../components/AgentRow";
import { PageHeader } from "../components/PageHeader";
import { api } from "../lib/api";

export function AgentsPage() {
  const catalog = useQuery({ queryKey: ["agents"], queryFn: api.agents, refetchInterval: 5000 });
  const agents = catalog.data?.agents || [];
  return (
    <div className="h-full overflow-auto">
      <PageHeader title="Agents" subtitle="Who is working, and who is not connected." />
      <div className="grid max-w-3xl gap-2 px-6 py-5">
        {agents.map((agent) => (
          <ListItem key={agent.name} type={agent.availability === "enabled" ? "default" : "unavailable"} padding="0.75rem 1rem" flexDirection="column">
            <AgentRow agent={agent} />
            <StyledText desktopStyle="captionRegular" className="text-muted-foreground">
              {agent.model || "No model"} · {agent.trigger}
              {agent.reason ? ` · ${agent.reason}` : ""}
              {" · "}
              <span className="nums">{agent.counts_24h.total || 0}</span> in the last 24 hours
            </StyledText>
          </ListItem>
        ))}
      </div>
    </div>
  );
}
