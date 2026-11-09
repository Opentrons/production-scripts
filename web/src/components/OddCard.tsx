import { useNavigate } from "@tanstack/react-router";
import { MonitorSmartphone, SquareTerminal } from "lucide-react";
import { useTranslation } from "react-i18next";
import { StyledText } from "@opentrons/components";
import { Button } from "@/components/ui/button";
import { usePanel } from "../panel";

export function OddCard({ robot }: { robot: string }) {
  const { t } = useTranslation();
  const panel = usePanel();
  const navigate = useNavigate();
  return (
    <section aria-label={t("odd.title")} className="mt-4 flex items-center gap-3 rounded-lg border bg-card p-4">
      <MonitorSmartphone className="size-5 shrink-0 text-muted-foreground" aria-hidden />
      <div className="min-w-0 flex-1">
        <StyledText desktopStyle="bodyDefaultSemiBold" as="h3">{t("odd.title")}</StyledText>
        <StyledText desktopStyle="captionRegular" className="block text-muted-foreground">{t("odd.description")}</StyledText>
      </div>
      <div className="flex shrink-0 flex-col gap-2">
        <Button
          size="sm"
          variant="outline"
          onClick={() => {
            panel.openTerminal(robot);
            void navigate({ to: "/fleet" });
          }}
        >
          <SquareTerminal data-icon="inline-start" />
          {t("terminal.open")}
        </Button>
        <Button
          size="sm"
          onClick={() => {
            panel.openTab(robot);
            void navigate({ to: "/fleet" });
          }}
        >
          {t("odd.open")}
        </Button>
      </div>
    </section>
  );
}
