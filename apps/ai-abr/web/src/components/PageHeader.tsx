import { StyledText } from "@opentrons/components";
import type { ReactNode } from "react";
import type { HelpTopic } from "../lib/help";
import { FeatureHelp } from "./FeatureHelp";

export function PageHeader({ title, subtitle, actions, help, children }: { title: ReactNode; subtitle?: ReactNode; actions?: ReactNode; help?: HelpTopic; children?: ReactNode }) {
  return (
    <header className="border-b bg-card px-6 pt-5 pb-4">
      {children}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex items-center gap-1.5">
            <StyledText desktopStyle="headingLargeBold" as="h1">{title}</StyledText>
            {help && <FeatureHelp topic={help} />}
          </div>
          {subtitle && <StyledText desktopStyle="bodyDefaultRegular" className="mt-1 text-muted-foreground">{subtitle}</StyledText>}
        </div>
        {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
      </div>
    </header>
  );
}
