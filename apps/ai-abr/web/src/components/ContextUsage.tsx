import { useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Context, ContextContent, ContextIcon, ContextTrigger } from "@/components/ai-elements/context";
import { Button } from "@/components/ui/button";
import type { ContextUsage as Usage } from "../lib/types";

const COLOR: Record<Usage["categories"][number]["key"], string> = {
  system: "bg-neutral-400",
  tools: "bg-violet-400",
  skills: "bg-amber-300",
  subagents: "bg-sky-400",
  conversation: "bg-red-400",
};

export function ContextUsage({ usage, className }: { usage: Usage; className?: string }) {
  const { t, i18n } = useTranslation();
  const triggerRef = useRef<HTMLButtonElement>(null);
  const [sideOffset, setSideOffset] = useState(12);
  const compact = new Intl.NumberFormat(i18n.language, { notation: "compact", maximumFractionDigits: 1 });
  const percent = Math.round((usage.usedTokens / usage.maxTokens) * 100);
  const full = t("chat.context.full", { percent });

  function updateOffset() {
    const button = triggerRef.current;
    const group = button?.closest("[data-slot='input-group']");
    if (!button || !group) return;
    const gap = Math.round(button.getBoundingClientRect().top - group.getBoundingClientRect().top);
    setSideOffset(Math.max(8, gap + 8));
  }

  return (
    <Context usedTokens={usage.usedTokens} maxTokens={usage.maxTokens} onOpenChange={(open) => open && updateOffset()}>
      <ContextTrigger>
        <Button ref={triggerRef} type="button" variant="ghost" size="icon-sm" aria-label={full} className={`text-muted-foreground ${className ?? ""}`}>
          <ContextIcon />
        </Button>
      </ContextTrigger>
      <ContextContent side="top" align="start" sideOffset={sideOffset} className="w-80 divide-y-0 p-3">
        <p className="text-sm font-semibold">{t("chat.context.title")}</p>
        <div className="mt-2 flex items-center justify-between text-xs text-muted-foreground">
          <span>{full}</span>
          <span className="tabular-nums">
            {t("chat.context.tokens", { used: compact.format(usage.usedTokens), max: compact.format(usage.maxTokens) })}
          </span>
        </div>
        <div className="mt-1.5 flex h-1.5 gap-px overflow-hidden rounded-full bg-muted">
          {usage.categories.map((item) => (
            <div key={item.key} className={COLOR[item.key]} style={{ width: `${(item.tokens / usage.maxTokens) * 100}%` }} />
          ))}
        </div>
        <ul className="mt-3 flex flex-col gap-1.5 text-xs">
          {usage.categories
            .filter((item) => item.tokens > 0)
            .map((item) => (
              <li key={item.key} className="flex items-center gap-2">
                <span className={`size-2.5 shrink-0 rounded-[2px] ${COLOR[item.key]}`} />
                <span className="flex-1">{t(`chat.context.${item.key}`)}</span>
                <span className="tabular-nums text-muted-foreground">{compact.format(item.tokens)}</span>
              </li>
            ))}
        </ul>
      </ContextContent>
    </Context>
  );
}
