import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Icon, InlineNotification, StyledText } from "@opentrons/components";
import { useChat } from "@ai-sdk/react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate, useParams, useSearch } from "@tanstack/react-router";
import { DefaultChatTransport, lastAssistantMessageIsCompleteWithApprovalResponses } from "ai";
import { AnimatePresence, motion } from "motion/react";
import { useEffect, useRef, useState } from "react";
import { ChainOfThought, ChainOfThoughtContent, ChainOfThoughtHeader } from "@/components/ai-elements/chain-of-thought";
import { Conversation, ConversationContent, ConversationScrollButton } from "@/components/ai-elements/conversation";
import { Message, MessageContent, MessageResponse } from "@/components/ai-elements/message";
import { PromptInput, PromptInputFooter, PromptInputSubmit, PromptInputTextarea } from "@/components/ai-elements/prompt-input";
import { Suggestion, Suggestions } from "@/components/ai-elements/suggestion";
import { Shimmer } from "@/components/ai-elements/shimmer";
import { ApprovalCard } from "../components/ApprovalCard";
import { ArtifactCard, ArtifactPanel } from "../components/Artifacts";
import { SubagentHold } from "../components/SubagentHold";
import { WorkGroup } from "../components/WorkGroup";
import { api } from "../lib/api";
import { newId } from "../lib/id";
import type { ArtifactRef, Role, UiPart } from "../lib/types";
import { useSession } from "../session";

const COLUMN = "mx-auto w-full max-w-3xl px-4 md:px-6";

const SUGGESTIONS: Record<Role, string[]> = {
  manager: ["How did the fleet do this week?", "Which robots stopped in the last 24 hours?", "What tickets were filed this week?"],
  developer: ["Why did the most recent run fail?", "Which failures keep repeating?", "What's running right now?"],
  operator: ["Which robots need attention?", "Which robots are idle?", "What's running right now?"],
  admin: ["Show agent activity for today", "Why did the most recent run fail?", "What's running right now?"],
};

function blocks(parts: UiPart[]) {
  const out: Array<{ kind: "text" | "tools" | "other"; parts: UiPart[] }> = [];
  for (const part of parts) {
    const tool = part.type.startsWith("tool-") || part.type === "dynamic-tool";
    if (tool) {
      const last = out.at(-1);
      if (last?.kind === "tools") last.parts.push(part);
      else out.push({ kind: "tools", parts: [part] });
    } else if (part.type === "text" || part.type === "reasoning") {
      out.push({ kind: "text", parts: [part] });
    } else {
      out.push({ kind: "other", parts: [part] });
    }
  }
  return out;
}

type Block = ReturnType<typeof blocks>[number];

function splitProcess(all: Block[]): [Block[], Block[]] {
  let cut = -1;
  all.forEach((block, index) => {
    if (block.kind === "tools" || block.parts[0].type === "reasoning") cut = index;
  });
  return [all.slice(0, cut + 1), all.slice(cut + 1)];
}

function timingMs(parts: UiPart[]): number | undefined {
  const spans = parts.filter((part) => part.type === "data-timing").map((part) => (part.data as { ms?: number } | undefined)?.ms || 0);
  return spans.length ? spans.reduce((sum, ms) => sum + ms, 0) : undefined;
}

function thoughtLabel(ms: number | undefined) {
  if (ms === undefined) return "Thought process";
  const seconds = Math.max(1, Math.round(ms / 1000));
  if (seconds < 60) return `Thought for ${seconds} ${seconds === 1 ? "second" : "seconds"}`;
  return `Thought for ${Math.floor(seconds / 60)}m ${seconds % 60}s`;
}

function stepCount(process: Block[]) {
  const steps = process.reduce((sum, block) => sum + (block.kind === "tools" ? block.parts.length : 0), 0);
  return steps ? `${steps} ${steps === 1 ? "step" : "steps"}` : "reasoning";
}

function hasVisibleContent(parts: UiPart[]) {
  return parts.some((part) => (part.type === "text" && !!part.text) || part.type.startsWith("tool-") || part.type === "dynamic-tool");
}

function Hero({ show, role, onAsk }: { show: boolean; role: Role; onAsk: (text: string) => void }) {
  return (
    <AnimatePresence initial={false} mode="popLayout">
      {show && (
        <motion.div
          key="hero"
          className="flex min-h-[60vh] flex-col items-center justify-center gap-6 py-10 text-center"
          exit={{ opacity: 0, y: -32, scale: 0.96, filter: "blur(4px)" }}
          transition={{ duration: 0.4, ease: [0.2, 0, 0, 1] }}
        >
          <div className="flex flex-col items-center gap-3">
            <span className="flex size-14 items-center justify-center rounded-2xl bg-sidebar text-white">
              <Icon name="ot-logo" size="2rem" />
            </span>
            <StyledText desktopStyle="displayBold" as="h1">ABR Dashboard</StyledText>
            <StyledText desktopStyle="bodyLargeRegular" className="text-muted-foreground">Ask about any robot, run, or ticket.</StyledText>
          </div>
          <Suggestions className="mx-auto">
            {SUGGESTIONS[role].map((item) => (
              <Suggestion key={item} suggestion={item} onClick={onAsk} />
            ))}
          </Suggestions>
        </motion.div>
      )}
    </AnimatePresence>
  );
}

function Composer({
  status,
  holding = false,
  onSubmit,
  onStop,
}: {
  status?: ReturnType<typeof useChat>["status"];
  holding?: boolean;
  onSubmit: (text: string) => void;
  onStop?: () => void;
}) {
  const busy = status === "submitted" || status === "streaming";
  return (
    <div className="border-t bg-card py-3">
      <div className={COLUMN}>
        <PromptInput className="rounded-xl" onSubmit={({ text }) => onSubmit(text)}>
          <PromptInputTextarea
            id="composer"
            className="min-h-11 px-3.5 pt-3 pb-1 text-[15px] leading-6"
            placeholder={holding ? "Waiting for the agents to finish…" : "Ask about the fleet…"}
            disabled={holding}
            onKeyDown={(event) => event.key === "Escape" && busy && onStop?.()}
          />
          <PromptInputFooter className="justify-end px-2 pt-0 pb-2">
            <PromptInputSubmit status={status} onStop={onStop} disabled={holding} size="sm" className="h-8 rounded-md px-3">
              {busy ? "Stop" : "Send"}
            </PromptInputSubmit>
          </PromptInputFooter>
        </PromptInput>
      </div>
    </div>
  );
}

function Thread({
  conversationId,
  draft,
  initial,
}: {
  conversationId: string;
  draft: string;
  initial: Array<{ id: string; role: string; parts: UiPart[] }>;
}) {
  const { user } = useSession();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const conversations = useQuery({ queryKey: ["conversations"], queryFn: api.conversations });
  const savedTitle = conversations.data?.find((item) => item.id === conversationId)?.title || "";
  const [title, setTitle] = useState<string | null>(null);
  const shownTitle = title ?? savedTitle;
  const [editing, setEditing] = useState(false);
  const [openArtifact, setOpenArtifact] = useState<ArtifactRef | null>(null);
  const role = user?.role || "operator";
  const refreshList = () => void queryClient.invalidateQueries({ queryKey: ["conversations"] });
  const [resume] = useState(!draft);
  const chat = useChat({
    id: conversationId,
    messages: initial as never,
    resume,
    transport: new DefaultChatTransport({ api: "/api/chat", credentials: "same-origin" }),
    sendAutomaticallyWhen: lastAssistantMessageIsCompleteWithApprovalResponses,
    onData: (part) => {
      if (part.type !== "data-title") return;
      setTitle((part.data as { title: string }).title);
      refreshList();
    },
    onFinish: () => {
      refreshList();
      void queryClient.invalidateQueries({ queryKey: ["jobs", conversationId] });
    },
  });

  useEffect(() => {
    if (!draft || !user) return;
    const timer = setTimeout(() => {
      void chat.sendMessage({ text: draft });
      void navigate({ to: "/chat/$conversationId", params: { conversationId }, search: { draft: "" }, replace: true });
    }, 0);
    return () => clearTimeout(timer);
  }, [chat, conversationId, draft, navigate, user]);

  const streaming = chat.status === "submitted" || chat.status === "streaming";
  const answering = chat.status === "streaming";
  useEffect(() => {
    if (answering) void queryClient.invalidateQueries({ queryKey: ["conversations"] });
  }, [answering, queryClient]);
  const started = chat.messages.length > 0 || streaming;
  const lastMessage = chat.messages.at(-1);
  const pending = ((lastMessage?.role === "assistant" ? lastMessage.parts : []) as UiPart[]).filter(
    (part) => part.state === "approval-requested" && part.approval?.id,
  );
  const waiting = streaming && (lastMessage?.role !== "assistant" || !hasVisibleContent((lastMessage.parts || []) as UiPart[]));

  const jobs = useQuery({
    queryKey: ["jobs", conversationId],
    queryFn: () => api.jobs(conversationId),
    enabled: !streaming,
    refetchInterval: (query) => (query.state.data?.jobs.length || query.state.data?.resuming ? 2000 : false),
  });
  const holding = !streaming && !!jobs.data && (jobs.data.jobs.length > 0 || jobs.data.resuming);
  const held = useRef(false);
  const { setMessages } = chat;
  useEffect(() => {
    if (holding) held.current = true;
    else if (held.current) {
      held.current = false;
      void api.messages(conversationId).then((fresh) => setMessages(fresh as never));
      refreshList();
    }
  }, [holding, conversationId, setMessages]);

  const turnStart = useRef<number | null>(null);
  const [clientMs, setClientMs] = useState<Record<string, number>>({});
  useEffect(() => {
    if (streaming && turnStart.current === null) turnStart.current = Date.now();
    if (!streaming && turnStart.current !== null) {
      const elapsed = Date.now() - turnStart.current;
      const id = chat.messages.at(-1)?.id;
      turnStart.current = null;
      if (id) setClientMs((prev) => ({ ...prev, [id]: (prev[id] || 0) + elapsed }));
    }
  }, [streaming, chat.messages]);

  function renderBlock(block: Block, key: string, live: boolean) {
    if (block.kind === "tools") {
      return (
        <WorkGroup key={key} parts={block.parts} streaming={live} />
      );
    }
    const part = block.parts[0];
    if (part.type === "reasoning") {
      if (role === "manager" || role === "operator" || !part.text) return null;
      return (
        <ChainOfThought key={key}>
          <ChainOfThoughtHeader>Reasoning</ChainOfThoughtHeader>
          <ChainOfThoughtContent className="border-l pl-3 text-[13px] text-muted-foreground">
            <MessageResponse>{part.text}</MessageResponse>
          </ChainOfThoughtContent>
        </ChainOfThought>
      );
    }
    if (part.type === "text") {
      return (
        <MessageResponse key={key} isAnimating={live}>
          {part.text || ""}
        </MessageResponse>
      );
    }
    if (part.type === "data-turn-limit") {
      return (
        <p key={key} className="text-[13px] text-muted-foreground">
          I ran out of steps for this question. Ask a narrower question or continue.{" "}
          <Button variant="link" className="h-auto p-0" onClick={() => void chat.sendMessage({ text: "Continue" })}>
            Continue
          </Button>
        </p>
      );
    }
    return null;
  }

  function send(text: string) {
    const next = text.trim();
    if (!next || streaming || holding) return;
    void chat.sendMessage({ text: next });
  }

  return (
    <div className="relative flex h-full min-h-0">
    <div className="flex h-full min-h-0 min-w-0 flex-1 flex-col">
      <AnimatePresence initial={false}>
        {started && (
          <motion.header
            key="title"
            className="shrink-0 overflow-hidden border-b bg-card"
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: 56, opacity: 1 }}
            transition={{ duration: 0.3, ease: [0.2, 0, 0, 1], delay: 0.15 }}
          >
            <div className={`${COLUMN} flex h-14 items-center`}>
              {editing ? (
                <Input
                  aria-label="Conversation title"
                  className="h-8 max-w-md text-[16px] font-semibold"
                  value={shownTitle}
                  autoFocus
                  onChange={(event) => setTitle(event.target.value)}
                  onBlur={() => {
                    setEditing(false);
                    const next = shownTitle.trim();
                    if (next && next !== savedTitle) void api.rename(conversationId, next).then(refreshList);
                    else setTitle(null);
                  }}
                />
              ) : (
                <Button variant="ghost" className="-ml-3 min-w-0 truncate text-[17px] font-bold" onClick={() => setEditing(true)}>
                  {shownTitle || "New conversation"}
                </Button>
              )}
            </div>
          </motion.header>
        )}
      </AnimatePresence>
      <Conversation className="min-h-0 flex-1" aria-live="polite">
        <ConversationContent className={`${COLUMN} gap-6 py-6`}>
          <Hero show={!started} role={role} onAsk={send} />
          {chat.messages.map((message, index) => {
            const last = index === chat.messages.length - 1;
            const parts = (message.parts || []) as UiPart[];
            if (message.role === "assistant" && !hasVisibleContent(parts) && !parts.some((part) => part.type === "data-turn-limit")) return null;
            const live = streaming && last;
            const all = blocks(parts);
            const [process, answer] = message.role === "assistant" && !live ? splitProcess(all) : [[], all];
            const render = (block: Block, key: string) => renderBlock(block, key, live);
            return (
              <Message key={message.id} from={message.role}>
                <MessageContent>
                  {process.length > 0 && (
                    <ChainOfThought defaultOpen={!answer.some((block) => block.kind === "text")}>
                      <ChainOfThoughtHeader>
                        {thoughtLabel(timingMs(parts) ?? clientMs[message.id])}
                        <span className="nums text-[12px]"> · {stepCount(process)}</span>
                      </ChainOfThoughtHeader>
                      <ChainOfThoughtContent className="mt-3 flex flex-col gap-2 border-l pl-4">
                        {process.map((block, blockIndex) => render(block, `${message.id}-p-${blockIndex}`))}
                      </ChainOfThoughtContent>
                    </ChainOfThought>
                  )}
                  {answer.map((block, blockIndex) => render(block, `${message.id}-a-${blockIndex}`))}
                  {parts
                    .filter((part) => part.type === "data-artifact")
                    .map((part) => part.data as ArtifactRef)
                    .map((item) => (
                      <ArtifactCard key={item.id} artifact={item} active={openArtifact?.id === item.id} onOpen={setOpenArtifact} />
                    ))}
                </MessageContent>
              </Message>
            );
          })}
          {waiting && (
            <Message from="assistant">
              <MessageContent>
                <Shimmer>Thinking…</Shimmer>
              </MessageContent>
            </Message>
          )}
          <AnimatePresence initial={false}>
            {holding && jobs.data && (
              <Message key="hold" from="assistant">
                <MessageContent>
                  <SubagentHold status={jobs.data} />
                </MessageContent>
              </Message>
            )}
          </AnimatePresence>
          {chat.status === "error" && (
            <InlineNotification type="error" heading="The request failed" message={chat.error?.message} linkText="Retry" onLinkClick={() => void chat.regenerate()} />
          )}
        </ConversationContent>
        <ConversationScrollButton />
      </Conversation>
      {pending.length > 0 && (
        <div className="shrink-0 border-t bg-card py-3">
          <div className={`${COLUMN} flex flex-col gap-2`}>
            {pending.map((part) => (
              <ApprovalCard
                key={part.approval?.id}
                tool={part.toolName || part.type.replace(/^tool-/, "")}
                input={part.input}
                role={role}
                who={`${user?.name || "you"} (${role})`}
                approvalId={part.approval?.id || ""}
                onDecide={(approved) => void chat.addToolApprovalResponse({ id: part.approval?.id || "", approved })}
              />
            ))}
          </div>
        </div>
      )}
      <Composer status={chat.status} holding={holding} onSubmit={send} onStop={() => void Promise.all([chat.stop(), api.stopChat(conversationId)])} />
    </div>
    <AnimatePresence initial={false}>
      {openArtifact && (
        <motion.aside
          key="artifact"
          className="absolute inset-0 z-20 bg-background p-3 lg:static lg:w-[46%] lg:max-w-2xl lg:shrink-0 lg:border-l"
          initial={{ opacity: 0, x: 24 }}
          animate={{ opacity: 1, x: 0 }}
          exit={{ opacity: 0, x: 24 }}
          transition={{ duration: 0.2, ease: [0.2, 0, 0, 1] }}
        >
          <ArtifactPanel key={openArtifact.id} artifact={openArtifact} onClose={() => setOpenArtifact(null)} />
        </motion.aside>
      )}
    </AnimatePresence>
    </div>
  );
}

export function ChatPage() {
  const params = useParams({ strict: false }) as { conversationId?: string };
  const search = useSearch({ strict: false }) as { draft?: string };
  const id = params.conversationId;
  const draft = search.draft || "";
  if (!id) return <Starter />;
  return <HistoryGate key={id} conversationId={id} draft={draft} />;
}

function HistoryGate({ conversationId, draft }: { conversationId: string; draft: string }) {
  const [fresh] = useState(!!draft);
  const history = useQuery({
    queryKey: ["conversation", conversationId],
    queryFn: () => api.messages(conversationId),
    enabled: !fresh,
  });
  if (!fresh && !history.isFetchedAfterMount) return <p className="p-6 text-muted-foreground">Loading conversation…</p>;
  return <Thread key={conversationId} conversationId={conversationId} draft={draft} initial={fresh ? [] : history.data || []} />;
}

function Starter() {
  const { user } = useSession();
  const navigate = useNavigate();
  const role = user?.role || "operator";
  const [asked, setAsked] = useState(false);

  function ask(value: string) {
    const next = value.trim();
    if (!next || asked) return;
    setAsked(true);
    void navigate({ to: "/chat/$conversationId", params: { conversationId: newId() }, search: { draft: next } });
  }

  return (
    <div className="flex h-full min-h-0 flex-col">
      <Conversation className="min-h-0 flex-1">
        <ConversationContent className={`${COLUMN} py-6`}>
          <Hero show role={role} onAsk={ask} />
        </ConversationContent>
      </Conversation>
      <Composer onSubmit={ask} />
    </div>
  );
}
