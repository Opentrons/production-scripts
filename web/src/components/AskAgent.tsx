import { useNavigate } from "@tanstack/react-router";
import { MessageCircleQuestion } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Textarea } from "@/components/ui/textarea";
import { newId } from "../lib/id";

// The draft travels in the chat URL, so the attached context has to stay small.
const CAP = 3000;
const QUESTION = "What specifically happened here?";

export type AskTarget = { area: string; context: unknown };

function contextText(context: unknown): string {
  const raw = typeof context === "string" ? context : JSON.stringify(context, null, 2) ?? "";
  return raw.length > CAP ? `${raw.slice(0, CAP)}\n… (cut for length)` : raw;
}

export function askPrompt(subject: string, target: AskTarget, question: string): string {
  return `${question.trim() || QUESTION}\n\n${subject}\nLooking at: ${target.area}\n\`\`\`\n${contextText(target.context)}\n\`\`\``;
}

export function AskAgent({
  subject,
  target,
  compact = false,
  initialQuestion = QUESTION,
}: {
  subject: string;
  target: AskTarget;
  compact?: boolean;
  initialQuestion?: string;
}) {
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [question, setQuestion] = useState(initialQuestion);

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
          aria-label={`Ask agent about ${target.area}`}
          title={`Ask agent about ${target.area}`}
          onClick={(event) => {
            event.stopPropagation();
            setOpen(true);
          }}
        >
          <MessageCircleQuestion />
        </Button>
      ) : (
        <Button variant="outline" onClick={() => setOpen(true)}>
          <MessageCircleQuestion data-icon="inline-start" />
          Ask agent
        </Button>
      )}
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="sm:max-w-xl" onClick={(event) => event.stopPropagation()}>
          <DialogHeader>
            <DialogTitle>Ask the agent</DialogTitle>
            <DialogDescription>About {target.area}. What you are looking at is attached to the question.</DialogDescription>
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
            <summary className="cursor-pointer font-semibold text-muted-foreground">Attached context</summary>
            <pre className="mt-2 max-h-56 overflow-auto whitespace-pre-wrap break-words font-mono">{`${subject}\nLooking at: ${target.area}\n\n${contextText(target.context)}`}</pre>
          </details>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setOpen(false)}>
              Cancel
            </Button>
            <Button onClick={send}>Ask</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}
