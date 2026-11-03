import { Copy, ExternalLink, MonitorSmartphone } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";
import { Banner, StyledText } from "@opentrons/components";
import { Button } from "@/components/ui/button";
import { api } from "../lib/api";
import type { OddDevtools as Link } from "../lib/types";

export function OddDevtools({ robot, name, driverRunning }: { robot: string; name: string; driverRunning: boolean }) {
  const { t } = useTranslation();
  const [busy, setBusy] = useState(false);
  const [link, setLink] = useState<Link | null>(null);

  async function fetchLink(): Promise<Link> {
    setBusy(true);
    try {
      const found = await api.oddDevtools(robot);
      setLink(found);
      return found;
    } finally {
      setBusy(false);
    }
  }

  function open() {
    // The robot answers within the server's 3 s timeout, inside the click's popup allowance.
    fetchLink()
      .then((found) => window.open(found.url, "_blank", "noopener"))
      .catch((error: Error) => toast.error(t("odd.couldNotOpen", { name, message: error.message })));
  }

  function copy() {
    fetchLink()
      .then((found) => navigator.clipboard.writeText(found.url))
      .then(() => toast(t("odd.copied")))
      .catch((error: Error) => toast.error(t("odd.couldNotOpen", { name, message: error.message })));
  }

  return (
    <section aria-label={t("odd.title")} className="mt-4 rounded-lg border bg-card p-4">
      <div className="flex items-center gap-2">
        <MonitorSmartphone className="size-4 text-muted-foreground" aria-hidden />
        <StyledText desktopStyle="bodyDefaultSemiBold" as="h3">{t("odd.title")}</StyledText>
      </div>
      <StyledText desktopStyle="captionRegular" className="mt-1 block text-muted-foreground">{t("odd.description")}</StyledText>
      {driverRunning && (
        <div className="mt-3">
          <Banner type="warning">{t("odd.driverRunning", { name })}</Banner>
        </div>
      )}
      <div className="mt-3 flex flex-wrap gap-2">
        <Button size="sm" disabled={busy} onClick={open}>
          <ExternalLink data-icon="inline-start" />
          {busy ? t("odd.connecting") : t("odd.open")}
        </Button>
        <Button size="sm" variant="outline" disabled={busy} onClick={copy}>
          <Copy data-icon="inline-start" />
          {t("odd.copy")}
        </Button>
      </div>
      {link && (
        <div className="mt-3 grid gap-1">
          <StyledText desktopStyle="captionRegular" className="text-muted-foreground">
            {link.screen ? t("odd.onScreen", { screen: link.screen }) : t("odd.attached", { title: link.title || name })}
          </StyledText>
          <a href={link.url} target="_blank" rel="noopener" className="break-all font-mono text-xs text-primary hover:underline">
            {link.url}
          </a>
        </div>
      )}
      <StyledText desktopStyle="captionRegular" className="mt-3 block text-muted-foreground">{t("odd.closeBeforePush")}</StyledText>
    </section>
  );
}
