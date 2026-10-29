import { Download } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { api } from "../lib/api";

export function ProtocolDownload({ robot, runId }: { robot: string; runId: string }) {
  const { t } = useTranslation();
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
          .catch((error: Error) => toast.error(t("protocol.couldNot", { message: error.message })))
          .finally(() => setBusy(false));
      }}
    >
      <Download data-icon="inline-start" />
      {busy ? t("protocol.downloading") : t("protocol.download")}
    </Button>
  );
}
