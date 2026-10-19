import { Download } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { api } from "../lib/api";

export function ProtocolDownload({ robot, runId }: { robot: string; runId: string }) {
  const [busy, setBusy] = useState(false);
  return (
    <Button
      size="xs"
      variant="outline"
      disabled={busy}
      onClick={() => {
        setBusy(true);
        api
          .downloadProtocol(robot, runId)
          .catch((error: Error) => toast.error(`Could not download the protocol: ${error.message}`))
          .finally(() => setBusy(false));
      }}
    >
      <Download data-icon="inline-start" />
      {busy ? "Downloading…" : "Download protocol"}
    </Button>
  );
}
