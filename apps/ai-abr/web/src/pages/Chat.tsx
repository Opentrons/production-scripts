import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Icon, InlineNotification, StyledText } from "@opentrons/components";
import { useChat } from "@ai-sdk/react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useParams, useSearch } from "@tanstack/react-router";
import { DefaultChatTransport, lastAssistantMessageIsCompleteWithApprovalResponses } from "ai";
import { ArrowUpIcon, SquareIcon } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useTranslation } from "react-i18next";
import { useTier } from "@/hooks/use-tier";
import { roleLabel } from "../i18n";
import { Conversation, ConversationContent, ConversationScrollButton } from "@/components/ai-elements/conversation";
import { Message, MessageContent, MessageResponse } from "@/components/ai-elements/message";
import { PromptInput, PromptInputFooter, PromptInputSubmit, PromptInputTextarea } from "@/components/ai-elements/prompt-input";
import { Suggestion, Suggestions } from "@/components/ai-elements/suggestion";
import { Shimmer } from "@/components/ai-elements/shimmer";
import { ApprovalCard } from "../components/ApprovalCard";
import { AskQuestionDialog, type QuestionReply } from "../components/AskQuestionDialog";
import { ArtifactCard, ArtifactPanel } from "../components/Artifacts";
import { ContextUsage } from "../components/ContextUsage";
import { FeatureHelp } from "../components/FeatureHelp";
import { SubagentCard, SubagentHold, type SubagentState } from "../components/SubagentHold";
import { Thinking } from "../components/Thinking";
import { api, withBase } from "../lib/api";
import { newId } from "../lib/id";
import { robotName } from "../lib/robot";
import { isSubAgent } from "../lib/tool-labels";
import type { ArtifactRef, ContextUsage as Usage, Role, UiPart } from "../lib/types";
import { useSession } from "../session";

const COLUMN = "mx-auto w-full max-w-3xl px-4 md:px-6";

function toolName(part: UiPart) {
  return part.toolName || part.type.replace(/^tool-/, "");
}

function isTool(part: UiPart) {
  return part.type.startsWith("tool-") || part.type === "dynamic-tool";
}

function isWork(part: UiPart) {
  return (isTool(part) && !isSubAgent(toolName(part))) || (part.type === "reasoning" && !!part.text);
}

// Everything up to the last reasoning or tool part is one "work" block, including text the
// model wrote between steps; the text after it is the answer. Parts that render nothing
// (step boundaries, empty text) are skipped so they do not split the block.
function blocks(parts: UiPart[]) {
  const out: Array<{ kind: "work" | "text" | "agent" | "other"; parts: UiPart[]; ms?: number }> = [];
  let lastWork = -1;
  parts.forEach((part, index) => {
    if (isWork(part)) lastWork = index;
  });
  let thought: number | undefined;
  for (const part of parts.slice(lastWork + 1)) {
    if (part.type === "data-elapsed") thought = (part.data as { ms: number }).ms;
    if (part.type === "text" && part.text) break;
    if (part.type === "data-timing") thought ??= (part.data as { ms: number }).ms;
  }
  parts.forEach((part, index) => {
    if (isTool(part) && isSubAgent(toolName(part))) {
      out.push({ kind: "agent", parts: [part] });
    } else if (index <= lastWork && (isWork(part) || (part.type === "text" && !!part.text))) {
      const last = out.at(-1);
      if (last?.kind === "work") last.parts.push(part);
      else out.push({ kind: "work", parts: [part] });
    } else if (part.type === "text") {
      if (part.text) out.push({ kind: "text", parts: [part] });
    } else if (part.type === "data-turn-limit") {
      out.push({ kind: "other", parts: [part] });
    }
  });
  const work = out.filter((block) => block.kind === "work").at(-1);
  if (work) work.ms = thought;
  return out;
}

type Block = ReturnType<typeof blocks>[number];

function hasVisibleContent(parts: UiPart[]) {
  return parts.some((part) => ((part.type === "text" || part.type === "reasoning") && !!part.text) || part.type.startsWith("tool-") || part.type === "dynamic-tool");
}

function Heading({ builder = false }: { builder?: boolean }) {
  const { t } = useTranslation();
  return (
    <div className="flex flex-col items-center gap-3 text-center">
      <span className="flex size-12 items-center justify-center rounded-2xl bg-sidebar text-white">
        <Icon name={builder ? "step-detail" : "ot-logo"} size="1.75rem" />
      </span>
      <div className="flex items-center gap-1.5">
        <StyledText desktopStyle="headingLargeBold" as="h1">{t(builder ? "customDrivers.chatTitle" : "chat.title")}</StyledText>
        <FeatureHelp topic={builder ? "customDrivers" : "chat"} />
      </div>
      <StyledText desktopStyle="bodyDefaultRegular" className="text-muted-foreground">
        {t(builder ? "customDrivers.chatSubtitle" : "chat.subtitle")}
      </StyledText>
    </div>
  );
}

function Hero({ show, role, builder, onAsk }: { show: boolean; role: Role; builder: boolean; onAsk: (text: string) => void }) {
  const { t } = useTranslation();
  const suggestions = t(builder ? "customDrivers.chatSuggestions" : `chat.suggestions.${role}`, { returnObjects: true }) as string[];
  return (
    <AnimatePresence initial={false} mode="popLayout">
      {show && (
        <motion.div
          key="hero"
          className="flex min-h-[60vh] flex-col items-center justify-center gap-6 py-10"
          exit={{ opacity: 0, y: -32, scale: 0.96, filter: "blur(4px)" }}
          transition={{ duration: 0.4, ease: [0.2, 0, 0, 1] }}
        >
          <Heading builder={builder} />
          <Suggestions className="mx-auto">
            {suggestions.map((item) => (
              <Suggestion key={item} suggestion={item} onClick={onAsk} />
            ))}
          </Suggestions>
        </motion.div>
      )}
    </AnimatePresence>
  );
}

function RobotChip({ robot }: { robot: string }) {
  const { t } = useTranslation();
  const detail = useQuery({ queryKey: ["robot", robot], queryFn: () => api.robot(robot) });
  const name = robotName(robot);
  return (
    <Link
      to="/fleet/$robot"
      params={{ robot }}
      className="inline-flex h-7 shrink-0 items-center gap-1.5 rounded-full bg-secondary px-2.5 text-[13px] font-semibold text-foreground hover:bg-accent"
    >
      <Icon name="flex-robot" size="0.875rem" />
      {detail.data ? t("robots.chipNotes", { name, count: detail.data.notes.length }) : name}
    </Link>
  );
}

function Composer({
  status,
  holding = false,
  context,
  centered = false,
  robot = null,
  builder = false,
  onSubmit,
  onStop,
}: {
  status?: ReturnType<typeof useChat>["status"];
  holding?: boolean;
  context?: Usage;
  centered?: boolean;
  robot?: string | null;
  builder?: boolean;
  onSubmit: (text: string) => void;
  onStop?: () => void;
}) {
  const { t } = useTranslation();
  const busy = status === "submitted" || status === "streaming";
  return (
    <div className="w-full">
      <PromptInput
        className="[&_[data-slot=input-group]]:rounded-2xl [&_[data-slot=input-group]]:bg-card [&_[data-slot=input-group]]:shadow-sm"
        onSubmit={({ text }) => onSubmit(text)}
      >
        <PromptInputTextarea
          id="composer"
          className={`px-4 pt-3.5 pb-1 text-[15px] leading-6 ${centered ? "min-h-20" : "min-h-11"}`}
          placeholder={
            holding
              ? t("chat.holding")
              : builder
                ? t("customDrivers.chatPlaceholder")
                : robot
                  ? t("robots.askPlaceholder", { name: robotName(robot) })
                  : t("chat.placeholder")
          }
          disabled={holding}
          autoFocus={centered}
          onKeyDown={(event) => event.key === "Escape" && busy && onStop?.()}
        />
        <PromptInputFooter className="justify-end px-2.5 pt-0 pb-2.5">
          <div className="mr-auto flex min-w-0 items-center gap-2">
            {robot && <RobotChip robot={robot} />}
            {context && <ContextUsage usage={context} />}
          </div>
          <PromptInputSubmit
            status={status}
            onStop={onStop}
            disabled={holding}
            aria-label={busy ? t("common.stop") : t("common.send")}
            className="size-8 shrink-0 rounded-full"
          >
            {busy ? <SquareIcon className="size-3.5 fill-current" /> : <ArrowUpIcon className="size-4" />}
          </PromptInputSubmit>
        </PromptInputFooter>
      </PromptInput>
    </div>
  );
}

function Thread({
  conversationId,
  draft,
  newRobot,
  newAgent,
  initial,
}: {
  conversationId: string;
  draft: string;
  newRobot: string | null;
  newAgent: "custom_driver" | null;
  initial: Array<{ id: string; role: string; parts: UiPart[] }>;
}) {
  const { t } = useTranslation();
  const { user } = useSession();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const conversations = useQuery({ queryKey: ["conversations"], queryFn: api.conversations });
  const saved = conversations.data?.find((item) => item.id === conversationId);
  const savedTitle = saved?.title || "";
  const robot = saved?.robot || newRobot;
  const builder = (saved?.agent || newAgent) === "custom_driver";
  const [title, setTitle] = useState<string | null>(null);
  const shownTitle = title ?? savedTitle;
  const [editing, setEditing] = useState(false);
  const tier = useTier();
  const [slot, setSlot] = useState<HTMLElement | null>(null);
  useEffect(() => setSlot(document.getElementById("page-title")), [tier]);
  const [openArtifact, setOpenArtifact] = useState<ArtifactRef | null>(null);
  const role = user?.role || "operator";
  const refreshList = () => {
    void queryClient.invalidateQueries({ queryKey: ["conversations"] });
    if (!robot) return;
    void queryClient.invalidateQueries({ queryKey: ["robot", robot] });
    void queryClient.invalidateQueries({ queryKey: ["robots"] });
  };
  const [resume] = useState(!draft && !newAgent);
  const chat = useChat({
    id: conversationId,
    messages: initial as never,
    resume,
    transport: new DefaultChatTransport({ api: withBase("/api/chat"), credentials: "same-origin", body: newRobot || newAgent ? { robot: newRobot, agent: newAgent } : undefined }),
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
      void navigate({ to: "/chat/$conversationId", params: { conversationId }, search: {}, replace: true });
    }, 0);
    return () => clearTimeout(timer);
  }, [chat, conversationId, draft, navigate, user]);

  const streaming = chat.status === "submitted" || chat.status === "streaming";
  const answering = chat.status === "streaming";
  useEffect(() => {
    if (answering) void queryClient.invalidateQueries({ queryKey: ["conversations"] });
  }, [answering, queryClient]);
  const started = chat.messages.length > 0 || streaming || !!draft;
  const lastMessage = chat.messages.at(-1);
  const pending = ((lastMessage?.role === "assistant" ? lastMessage.parts : []) as UiPart[]).filter(
    (part) => part.state === "approval-requested" && part.approval?.id,
  );
  const approvals = pending.filter((part) => toolName(part) !== "ask_question");
  // The answers ride on the approval request, which only goes out once the stream has finished.
  const asking = streaming ? undefined : pending.find((part) => toolName(part) === "ask_question");
  const [hiddenQuestion, setHiddenQuestion] = useState<string | null>(null);
  const askingOpen = !!asking && hiddenQuestion !== asking.approval?.id;
  function reply(part: UiPart, answers: QuestionReply) {
    void chat.addToolApprovalResponse({ id: part.approval?.id || "", approved: true, options: { body: { answers } } });
  }
  const waiting = streaming && (lastMessage?.role !== "assistant" || !hasVisibleContent((lastMessage.parts || []) as UiPart[]));
  const context = chat.messages
    .flatMap((message) => (message.parts || []) as UiPart[])
    .filter((part) => part.type === "data-context")
    .at(-1)?.data as Usage | undefined;

  const jobs = useQuery({
    queryKey: ["jobs", conversationId],
    queryFn: () => api.jobs(conversationId),
    enabled: !!saved || initial.length > 0,
    refetchInterval: (query) => (streaming || query.state.data?.jobs.length || query.state.data?.resuming ? 2000 : false),
  });
  const holding = !streaming && !!jobs.data && (jobs.data.jobs.length > 0 || jobs.data.resuming);
  const held = useRef(false);
  const { setMessages, resumeStream } = chat;
  useEffect(() => {
    if (holding) held.current = true;
    else if (held.current && !streaming) {
      held.current = false;
      void api.messages(conversationId).then((fresh) => setMessages(fresh as never));
      refreshList();
    }
  }, [holding, streaming, conversationId, setMessages]);

  const reporting = !streaming && !!jobs.data?.resuming;
  const resumedFor = useRef(0);
  useEffect(() => {
    if (!reporting || resumedFor.current === jobs.dataUpdatedAt) return;
    resumedFor.current = jobs.dataUpdatedAt;
    void resumeStream();
  }, [reporting, jobs.dataUpdatedAt, resumeStream]);

  function agentState(part: UiPart, live: boolean): SubagentState {
    if (part.state === "output-error") return { status: "failed", error: part.errorText };
    if (part.state === "output-denied") return { status: "failed", error: t("chat.notApproved") };
    if (part.state !== "output-available") return live ? { status: "starting" } : { status: "failed", error: t("chat.stoppedEarly") };
    const output = (part.output || {}) as { job_id?: string; error?: string };
    if (output.error) return { status: "failed", error: output.error };
    if (!output.job_id) return { status: "done" };
    const job = jobs.data?.jobs.find((item) => item.job_id === output.job_id);
    if (job) return { status: job.done ? "done" : "running" };
    return { status: live ? "running" : "done" };
  }

  function renderBlock(block: Block, key: string, live: boolean, final: boolean) {
    if (block.kind === "work") {
      return <Thinking key={key} parts={block.parts} active={live && final} ms={block.ms} />;
    }
    const part = block.parts[0];
    if (block.kind === "agent") {
      return <SubagentCard key={key} name={toolName(part)} input={part.input} state={agentState(part, live)} />;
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
          {t("chat.turnLimit")}{" "}
          <Button variant="link" className="h-auto p-0" onClick={() => void chat.sendMessage({ text: t("chat.continue") })}>
            {t("chat.continue")}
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
    if (newAgent && chat.messages.length === 0) {
      void navigate({ to: "/chat/$conversationId", params: { conversationId }, search: {}, replace: true });
    }
  }

  function commitTitle() {
    setEditing(false);
    const next = shownTitle.trim();
    if (next && next !== savedTitle) void api.rename(conversationId, next).then(refreshList);
    else setTitle(null);
  }

  const heading = (
    <div className="flex min-w-0 items-center">
      {robot && (
        <nav aria-label={t("common.breadcrumb")} className="flex shrink-0 items-center gap-1.5 pr-2 text-[13px] text-muted-foreground">
          <Link to="/fleet" className="hover:text-foreground">{t("nav.fleet")}</Link>
          <span aria-hidden>/</span>
          <Link to="/fleet/$robot" params={{ robot }} className="font-semibold hover:text-foreground">{robotName(robot)}</Link>
          <span aria-hidden>/</span>
        </nav>
      )}
      {editing ? (
        <Input
          aria-label={t("chat.conversationTitle")}
          className="h-8 w-72 max-w-md text-[15px] font-semibold sm:w-96"
          value={shownTitle}
          autoFocus
          onChange={(event) => setTitle(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter") {
              event.preventDefault();
              commitTitle();
            } else if (event.key === "Escape") {
              event.preventDefault();
              setTitle(null);
              setEditing(false);
            }
          }}
          onBlur={commitTitle}
        />
      ) : (
        <Button variant="ghost" className={`${robot ? "-ml-1" : "-ml-3"} h-8 min-w-0 truncate text-[15px] font-semibold`} onClick={() => setEditing(true)}>
          {shownTitle || t("chat.newConversation")}
        </Button>
      )}
    </div>
  );

  return (
    <div className="relative flex h-full min-h-0">
    <div className="flex h-full min-h-0 min-w-0 flex-1 flex-col">
      {slot ? createPortal(heading, slot) : (
      <AnimatePresence initial={false}>
        {started && (
          <motion.header
            key="title"
            className="shrink-0 overflow-hidden border-b bg-card"
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: 56, opacity: 1 }}
            transition={{ duration: 0.3, ease: [0.2, 0, 0, 1], delay: 0.15 }}
          >
            <div className={`${COLUMN} flex h-14 items-center`}>{heading}</div>
          </motion.header>
        )}
      </AnimatePresence>
      )}
      <Conversation className="min-h-0 flex-1" aria-live="polite">
        <ConversationContent className={`${COLUMN} gap-6 py-6`}>
          <Hero show={!started} role={role} builder={builder} onAsk={send} />
          {chat.messages.map((message, index) => {
            const last = index === chat.messages.length - 1;
            const parts = (message.parts || []) as UiPart[];
            if (message.role === "assistant" && !hasVisibleContent(parts) && !parts.some((part) => part.type === "data-turn-limit")) return null;
            const live = streaming && last;
            return (
              <Message key={message.id} from={message.role}>
                <MessageContent>
                  {blocks(parts).map((block, blockIndex, all) =>
                    renderBlock(block, `${message.id}-${blockIndex}`, live, blockIndex === all.length - 1),
                  )}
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
                <Shimmer>{t("chat.thinking")}</Shimmer>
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
            <InlineNotification type="error" heading={t("chat.failed")} message={chat.error?.message} linkText={t("common.retry")} onLinkClick={() => void chat.regenerate()} />
          )}
        </ConversationContent>
        <ConversationScrollButton />
      </Conversation>
      {(approvals.length > 0 || (asking && !askingOpen)) && (
        <div className="shrink-0 border-t bg-card py-3">
          <div className={`${COLUMN} flex flex-col gap-2`}>
            {asking && !askingOpen && (
              <div className="flex items-center justify-between gap-3">
                <p className="text-[15px] leading-6">{t("question.waiting")}</p>
                <Button className="h-10 shrink-0" onClick={() => setHiddenQuestion(null)}>
                  {t("question.answer")}
                </Button>
              </div>
            )}
            {approvals.map((part) => (
              <ApprovalCard
                key={part.approval?.id}
                tool={part.toolName || part.type.replace(/^tool-/, "")}
                input={part.input}
                role={role}
                who={t("approval.who", { name: user?.name || t("common.you"), role: roleLabel(role) })}
                approvalId={part.approval?.id || ""}
                onDecide={(approved) => void chat.addToolApprovalResponse({ id: part.approval?.id || "", approved })}
              />
            ))}
          </div>
        </div>
      )}
      {asking && (
        <AskQuestionDialog
          key={asking.approval?.id}
          input={asking.input}
          open={askingOpen}
          onOpenChange={(open) => setHiddenQuestion(open ? null : asking.approval?.id || null)}
          onReply={(answers) => reply(asking, answers)}
        />
      )}
      <div className={`${COLUMN} shrink-0 pt-2 pb-4`}>
        <Composer status={chat.status} holding={holding} context={context} robot={robot} builder={builder} onSubmit={send} onStop={() => void Promise.all([chat.stop(), api.stopChat(conversationId)])} />
      </div>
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
  const search = useSearch({ strict: false }) as { draft?: string; robot?: string; agent?: "custom_driver" };
  const id = params.conversationId;
  const draft = search.draft || "";
  if (!id) return <Starter />;
  return <HistoryGate key={id} conversationId={id} draft={draft} robot={search.robot || null} agent={search.agent || null} />;
}

function LoadingConversation() {
  const { t } = useTranslation();
  return <p className="p-6 text-muted-foreground">{t("chat.loading")}</p>;
}

function HistoryGate({
  conversationId,
  draft,
  robot,
  agent,
}: {
  conversationId: string;
  draft: string;
  robot: string | null;
  agent: "custom_driver" | null;
}) {
  const [fresh] = useState(!!draft || !!agent);
  const [newRobot] = useState(fresh ? robot : null);
  const [newAgent] = useState(fresh ? agent : null);
  const history = useQuery({
    queryKey: ["conversation", conversationId],
    queryFn: () => api.messages(conversationId),
    enabled: !fresh,
  });
  if (!fresh && !history.isFetchedAfterMount) return <LoadingConversation />;
  return <Thread key={conversationId} conversationId={conversationId} draft={draft} newRobot={newRobot} newAgent={newAgent} initial={fresh ? [] : history.data || []} />;
}

function Starter() {
  const { t } = useTranslation();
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

  const suggestions = t(`chat.suggestions.${role}`, { returnObjects: true }) as string[];
  return (
    <div className="flex h-full min-h-0 flex-col items-center justify-center overflow-auto py-10">
      <div className="flex w-full max-w-2xl flex-col items-center gap-6 px-4 md:px-6">
        <Heading />
        <Composer centered onSubmit={ask} />
        <div className="flex flex-wrap justify-center gap-2">
          {suggestions.map((item) => (
            <Suggestion key={item} suggestion={item} onClick={ask} className="bg-card text-muted-foreground hover:text-foreground" />
          ))}
        </div>
      </div>
    </div>
  );
}
