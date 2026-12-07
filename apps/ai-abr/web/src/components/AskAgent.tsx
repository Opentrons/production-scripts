import { useNavigate } from "@tanstack/react-router";
import { MessageCircleQuestion } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import i18n from "../i18n";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Textarea } from "@/components/ui/textarea";
import { newId } from "../lib/id";
import { FeatureHelp } from "./FeatureHelp";

// The draft travels in the chat URL, so the attached context has to stay small.
const CAP = 3000;

export type AskTarget = { area: string; context: unknown };

function contextText(context: unknown): string {
  const raw = typeof context === "string" ? context : JSON.stringify(context, null, 2) ?? "";
  return raw.length > CAP ? `${raw.slice(0, CAP)}\n${i18n.t("ask.cut")}` : raw;
}

export function askPrompt(subject: string, target: AskTarget, question: string): string {
  const asked = question.trim() || i18n.t("ask.question");
  return `${asked}\n\n${subject}\n${i18n.t("ask.lookingAt", { area: target.area })}\n\`\`\`\n${contextText(target.context)}\n\`\`\``;
}

export function AskAgent({
  subject,
  target,
  compact = false,
  initialQuestion,
}: {
  subject: string;
  target: AskTarget;
  compact?: boolean;
  initialQuestion?: string;
}) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const starter = initialQuestion ?? t("ask.question");
  const [question, setQuestion] = useState(starter);

  const send = () => {
    setOpen(false);
    void navigate({
      to: "/chat/$conversationId",
      params: { conversationId: newId() },
      search: { draft: askPrompt(subject, target, question) },
    });
  };

  return (
    <>
      {compact ? (
        <Button
          variant="ghost"
          size="icon-xs"
          aria-label={t("ask.about", { area: target.area })}
          title={t("ask.about", { area: target.area })}
          onClick={(event) => {
            event.stopPropagation();
            setQuestion(starter);
            setOpen(true);
          }}
        >
          <MessageCircleQuestion />
        </Button>
      ) : (
        <Button variant="outline" onClick={() => { setQuestion(starter); setOpen(true); }}>
          <MessageCircleQuestion data-icon="inline-start" />
          {t("ask.button")}
        </Button>
      )}
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="sm:max-w-xl" onClick={(event) => event.stopPropagation()}>
          <DialogHeader>
            <div className="flex items-center gap-1">
              <DialogTitle>{t("ask.title")}</DialogTitle>
              <FeatureHelp topic="askAgent" />
            </div>
            <DialogDescription>{t("ask.description", { area: target.area })}</DialogDescription>
          </DialogHeader>
          <Textarea
            value={question}
            onChange={(event) => setQuestion(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter" && (event.metaKey || event.ctrlKey)) send();
            }}
            rows={3}
            autoFocus
          />
          <details className="rounded-md bg-muted/60 p-2 text-xs">
            <summary className="cursor-pointer font-semibold text-muted-foreground">{t("ask.attached")}</summary>
            <pre className="mt-2 max-h-56 overflow-auto whitespace-pre-wrap break-words font-mono">{`${subject}\n${t("ask.lookingAt", { area: target.area })}\n\n${contextText(target.context)}`}</pre>
          </details>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setOpen(false)}>
              {t("common.cancel")}
            </Button>
            <Button onClick={send}>{t("common.ask")}</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}
