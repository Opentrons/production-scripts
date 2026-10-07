import { StyledText } from "@opentrons/components";
import type { ReactNode } from "react";

export function PageHeader({ title, subtitle, actions, children }: { title: ReactNode; subtitle?: ReactNode; actions?: ReactNode; children?: ReactNode }) {
  return (
    <header className="border-b bg-card px-6 pt-5 pb-4">
      {children}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <StyledText desktopStyle="headingLargeBold" as="h1">{title}</StyledText>
          {subtitle && <StyledText desktopStyle="bodyDefaultRegular" className="mt-1 text-muted-foreground">{subtitle}</StyledText>}
        </div>
        {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
      </div>
    </header>
  );
}
