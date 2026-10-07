import { useQuery, useQueryClient } from "@tanstack/react-query";
import { InfoScreen } from "@opentrons/components";
import { ApprovalCard } from "../components/ApprovalCard";
import { PageHeader } from "../components/PageHeader";
import { api } from "../lib/api";
import { useSession } from "../session";

export function ApprovalsPage() {
  const { user } = useSession();
  const client = useQueryClient();
  const pending = useQuery({ queryKey: ["approvals"], queryFn: api.approvals, refetchInterval: 5000 });
  const items = pending.data?.items || [];
  const role = user?.role || "manager";

  return (
    <div className="h-full overflow-auto">
      <PageHeader title="Approvals" subtitle="Actions the orchestrator wants to take that need a person to sign off." />
      <div className="grid max-w-2xl gap-3 px-6 py-5">
        {!items.length && !pending.isLoading && <InfoScreen content="Nothing is waiting" iconName="check-circle" backgroundColor="var(--white)" />}
        {items.map((item) => (
          <ApprovalCard
            key={item.approval_id}
            approvalId={item.approval_id}
            tool={item.tool_name}
            input={item.input}
            role={role}
            who={item.requested_by || "the orchestrator"}
            onDecide={(approved) => void api.decide(item.approval_id, approved).then(() => client.invalidateQueries({ queryKey: ["approvals"] }))}
          />
        ))}
      </div>
    </div>
  );
}
