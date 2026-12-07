import { MonitorSmartphone, SquareTerminal } from "lucide-react";
import { useTranslation } from "react-i18next";
import { StyledText } from "@opentrons/components";
import { Button } from "@/components/ui/button";
import { usePanel } from "../panel";
import { FeatureHelp } from "./FeatureHelp";

export function OddCard({ robot }: { robot: string }) {
  const { t } = useTranslation();
  const panel = usePanel();
  return (
    <section aria-label={t("odd.title")} className="mt-4 flex items-center gap-3 rounded-lg border bg-card p-4">
      <MonitorSmartphone className="size-5 shrink-0 text-muted-foreground" aria-hidden />
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-1">
          <StyledText desktopStyle="bodyDefaultSemiBold" as="h3">{t("odd.title")}</StyledText>
          <FeatureHelp topic="touchscreen" />
        </div>
        <StyledText desktopStyle="captionRegular" className="block text-muted-foreground">{t("odd.description")}</StyledText>
      </div>
      <div className="flex shrink-0 flex-col gap-2">
        <Button
          size="sm"
          variant="outline"
          onClick={() => panel.openTerminal(robot)}
        >
          <SquareTerminal data-icon="inline-start" />
          {t("terminal.open")}
        </Button>
        <Button
          size="sm"
          onClick={() => panel.openTab(robot)}
        >
          {t("odd.open")}
        </Button>
      </div>
    </section>
  );
}
