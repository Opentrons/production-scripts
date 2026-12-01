import { cn } from "cn";
import { CheckIcon } from "lucide-react";
import { useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";

type Question = { id: string; prompt: string; options: Array<{ id: string; label: string }>; allow_multiple?: boolean };

export type QuestionReply =
  | { outcome: "answered"; answers: Array<{ question_id: string; selected_option_ids: string[]; other?: string }> }
  | { outcome: "skipped" };

export function questionsOf(input: unknown): { title: string; questions: Question[] } {
  const record = input && typeof input === "object" ? (input as { title?: unknown; questions?: unknown }) : {};
  const questions = Array.isArray(record.questions)
    ? (record.questions as Question[]).filter((question) => typeof question?.id === "string" && Array.isArray(question.options))
    : [];
  return { title: typeof record.title === "string" ? record.title : "", questions };
}

function without(record: Record<string, string>, key: string) {
  return Object.fromEntries(Object.entries(record).filter(([item]) => item !== key));
}

function Choice({ on, multi, mark, onClick, children }: { on: boolean; multi: boolean; mark: string; onClick: () => void; children: ReactNode }) {
  return (
    <button
      type="button"
      role={multi ? "checkbox" : "radio"}
      aria-checked={on}
      onClick={onClick}
      className={cn(
        "flex w-full items-center gap-3 rounded-lg border px-3 py-2.5 text-left text-[14px] leading-5 transition-colors outline-none focus-visible:ring-3 focus-visible:ring-ring/50",
        on ? "border-primary bg-primary/5" : "hover:bg-muted",
      )}
    >
      <span
        className={cn(
          "flex size-6 shrink-0 items-center justify-center border text-[12px] font-semibold",
          multi ? "rounded-md" : "rounded-full",
          on && "border-primary bg-primary text-primary-foreground",
        )}
      >
        {on ? <CheckIcon className="size-3.5" /> : mark}
      </span>
      <span className="min-w-0">{children}</span>
    </button>
  );
}

export function AskQuestionDialog({
  input,
  open,
  onOpenChange,
  onReply,
}: {
  input: unknown;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onReply: (reply: QuestionReply) => void;
}) {
  const { t } = useTranslation();
  const { title, questions } = questionsOf(input);
  const [picked, setPicked] = useState<Record<string, string[]>>({});
  // A question's key is present once Other is chosen, even while its text is still empty.
  const [other, setOther] = useState<Record<string, string>>({});

  function choose(question: Question, id: string) {
    if (question.allow_multiple) {
      setPicked((prev) => {
        const current = prev[question.id] || [];
        return { ...prev, [question.id]: current.includes(id) ? current.filter((item) => item !== id) : [...current, id] };
      });
      return;
    }
    setPicked((prev) => ({ ...prev, [question.id]: [id] }));
    setOther((prev) => without(prev, question.id));
  }

  function chooseOther(question: Question) {
    if (question.id in other) {
      setOther((prev) => without(prev, question.id));
      return;
    }
    setOther((prev) => ({ ...prev, [question.id]: "" }));
    if (!question.allow_multiple) setPicked((prev) => ({ ...prev, [question.id]: [] }));
  }

  const ready = questions.length > 0 && questions.every((question) => (picked[question.id] || []).length > 0 || !!other[question.id]?.trim());

  function submit() {
    if (!ready) return;
    onReply({
      outcome: "answered",
      answers: questions.map((question) => {
        const text = other[question.id]?.trim();
        return { question_id: question.id, selected_option_ids: picked[question.id] || [], ...(text ? { other: text } : {}) };
      }),
    });
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle className="text-[17px] leading-6 font-semibold">{title || t("question.title", { count: questions.length })}</DialogTitle>
          <DialogDescription>{t("question.description")}</DialogDescription>
        </DialogHeader>
        <div className="-mx-4 flex max-h-[60vh] flex-col gap-5 overflow-y-auto px-4 py-1">
          {questions.map((question, index) => {
            const multi = !!question.allow_multiple;
            const chosen = picked[question.id] || [];
            const typing = question.id in other;
            return (
              <fieldset key={question.id} className="flex flex-col gap-2">
                <legend className="mb-2 text-[15px] leading-6 font-medium text-foreground">
                  {questions.length > 1 && <span className="nums mr-1.5 text-muted-foreground">{index + 1}.</span>}
                  {question.prompt}
                  {multi && <span className="ml-2 text-[13px] font-normal text-muted-foreground">{t("question.pickMany")}</span>}
                </legend>
                {question.options.map((option, optionIndex) => (
                  <Choice key={option.id} on={chosen.includes(option.id)} multi={multi} mark={String.fromCharCode(65 + optionIndex)} onClick={() => choose(question, option.id)}>
                    {option.label}
                  </Choice>
                ))}
                <Choice on={typing} multi={multi} mark={String.fromCharCode(65 + question.options.length)} onClick={() => chooseOther(question)}>
                  {t("question.other")}
                </Choice>
                {typing && (
                  <Input
                    autoFocus
                    aria-label={t("question.other")}
                    placeholder={t("question.otherPlaceholder")}
                    className="h-10 text-[14px]"
                    value={other[question.id]}
                    onChange={(event) => {
                      const text = event.target.value;
                      setOther((prev) => ({ ...prev, [question.id]: text }));
                    }}
                    onKeyDown={(event) => {
                      if (event.key !== "Enter") return;
                      event.preventDefault();
                      submit();
                    }}
                  />
                )}
              </fieldset>
            );
          })}
        </div>
        <DialogFooter>
          <Button variant="outline" className="h-10" onClick={() => onReply({ outcome: "skipped" })}>
            {t("question.skip")}
          </Button>
          <Button className="h-10" disabled={!ready} onClick={submit}>
            {t("question.submit")}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
