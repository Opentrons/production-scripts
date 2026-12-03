import { CircleHelp, ExternalLink } from "lucide-react";
import { Popover } from "radix-ui";
import { useTranslation } from "react-i18next";
import { HELP, type HelpTopic } from "../lib/help";

export function FeatureHelp({ topic }: { topic: HelpTopic }) {
  const { t } = useTranslation();
  return (
    <Popover.Root>
      <Popover.Trigger
        aria-label={t("help.button")}
        className="inline-grid size-6 shrink-0 place-items-center rounded-full align-middle text-muted-foreground hover:bg-secondary hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
        onClick={(event) => event.stopPropagation()}
      >
        <CircleHelp className="size-4" />
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content
          side="bottom"
          align="start"
          sideOffset={6}
          collisionPadding={12}
          onClick={(event) => event.stopPropagation()}
          className="z-50 grid w-72 gap-2 rounded-lg bg-popover p-3 text-sm leading-5 font-normal text-popover-foreground shadow-md ring-1 ring-foreground/10 outline-none data-[state=open]:animate-in data-[state=open]:fade-in-0 data-[state=open]:zoom-in-95"
        >
          <p>{t(`help.topics.${topic}`)}</p>
          <a href={HELP[topic]} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 justify-self-start font-semibold text-primary hover:underline">
            {t("help.learnMore")}
            <ExternalLink className="size-3.5" aria-hidden />
          </a>
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
}
