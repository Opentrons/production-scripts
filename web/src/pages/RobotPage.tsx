import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useParams } from "@tanstack/react-router";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";
import { ArrowUpIcon, Pencil, Trash2 } from "lucide-react";
import { Banner, ListItem, PrimaryButton, StyledText } from "@opentrons/components";
import { PromptInput, PromptInputFooter, PromptInputSubmit, PromptInputTextarea } from "@/components/ai-elements/prompt-input";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Badge } from "@/components/ui/badge";
import { Breadcrumb, BreadcrumbItem, BreadcrumbLink, BreadcrumbList, BreadcrumbPage, BreadcrumbSeparator } from "@/components/ui/breadcrumb";
import { Button } from "@/components/ui/button";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import { DriverBadge } from "../components/DriverBadge";
import { FeatureHelp } from "../components/FeatureHelp";
import { OddCard } from "../components/OddCard";
import { ProtocolDownload } from "../components/ProtocolDownload";
import { RobotLive } from "../components/RobotLive";
import { RobotMenu } from "../components/RobotMenu";
import { StopDriver } from "../components/StopDriver";
import { api } from "../lib/api";
import { newId } from "../lib/id";
import { robotName } from "../lib/robot";
import { driverTone, wellWord } from "../lib/status";
import { ago, localTime } from "../lib/time";
import type { DriverMode, Note, Robot } from "../lib/types";
import { usePins, useSession } from "../session";

export function RobotPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { robot: param } = useParams({ from: "/fleet/$robot" });
  const fleet = useQuery({ queryKey: ["fleet"], queryFn: api.fleet, refetchInterval: 5000 });
  const key = param.toLowerCase();
  const entry = fleet.data?.find((item) => [item.robot, item.ip, ...item.drivers].some((id) => id.toLowerCase() === key));
  const robot = entry?.robot || param;
  const detail = useQuery({ queryKey: ["robot", robot], queryFn: () => api.robot(robot), enabled: fleet.isFetched });
  const { pins, toggle } = usePins("robot");
  const name = robotName(robot);
  const data = detail.data;
  const driver = entry || data;
  const runs = (entry?.protocol_runs || [])
    .filter((run) => run.id)
    .sort((a, b) => (b.createdAt || "").localeCompare(a.createdAt || ""));
  const chats = [...(data?.conversations || [])].sort((a, b) => b.updated_at.localeCompare(a.updated_at));

  return (
    <div className="h-full overflow-auto">
      <div className="mx-auto grid max-w-6xl gap-6 px-4 py-5 md:px-8 lg:grid-cols-[minmax(0,1fr)_360px]">
        <div className="min-w-0">
          <Breadcrumb className="mb-3">
            <BreadcrumbList>
              <BreadcrumbItem>
                <BreadcrumbLink asChild>
                  <Link to="/fleet">{t("nav.fleet")}</Link>
                </BreadcrumbLink>
              </BreadcrumbItem>
              <BreadcrumbSeparator />
              <BreadcrumbItem>
                <BreadcrumbPage>{name}</BreadcrumbPage>
              </BreadcrumbItem>
            </BreadcrumbList>
          </Breadcrumb>
          <div className="flex items-start gap-2">
            <StyledText desktopStyle="headingLargeBold" as="h1" className="min-w-0 flex-1">{name}</StyledText>
            {entry && <RobotMenu robot={robot} pinned={pins.includes(robot)} onPin={(on) => toggle(robot, on)} />}
          </div>
          {data && (
            <div className="mt-1 flex flex-wrap items-center gap-2 text-muted-foreground">
              <StyledText desktopStyle="bodyDefaultRegular">{[data.model, data.ip, !data.reachable && t("fleet.notReachable")].filter(Boolean).join(" · ")}</StyledText>
              <DriverBadge
                status={driver?.active_driver?.status || driver?.last_finished?.status}
                runId={driver?.active_driver?.run_id || driver?.last_finished?.run_id}
                started={driver?.active_driver?.started_at}
              />
            </div>
          )}
          {entry && <DriverControls robot={entry} />}
          {detail.isError && <Banner type="error" marginTop="1rem">{(detail.error as Error).message}</Banner>}
          {data && <>
          <PromptInput
            className="mt-5 [&_[data-slot=input-group]]:rounded-2xl [&_[data-slot=input-group]]:bg-card [&_[data-slot=input-group]]:shadow-sm"
            onSubmit={({ text }) => {
              if (!text.trim()) return;
              void navigate({ to: "/chat/$conversationId", params: { conversationId: newId() }, search: { draft: text.trim(), robot } });
            }}
          >
            <PromptInputTextarea id="composer" className="min-h-20 px-4 pt-3.5 pb-1 text-[15px] leading-6" placeholder={t("robots.askPlaceholder", { name })} />
            <PromptInputFooter className="justify-end px-2.5 pt-0 pb-2.5">
              <PromptInputSubmit aria-label={t("common.send")} className="size-8 rounded-full">
                <ArrowUpIcon className="size-4" />
              </PromptInputSubmit>
            </PromptInputFooter>
          </PromptInput>
          <Tabs defaultValue="chats" className="mt-6">
            <TabsList>
              <TabsTrigger value="chats" className="px-3">{t("robots.chats")}</TabsTrigger>
              <TabsTrigger value="protocol" className="px-3">{t("fleet.protocolRuns")}</TabsTrigger>
              <TabsTrigger value="driver" className="px-3">{t("fleet.driverRuns")}</TabsTrigger>
            </TabsList>
            <TabsContent value="chats" className="grid gap-1">
              {chats.map((chat) => (
                <Link
                  key={chat.id}
                  to="/chat/$conversationId"
                  params={{ conversationId: chat.id }}
                  className="flex items-center justify-between gap-3 rounded-lg px-3 py-2.5 hover:bg-accent"
                >
                  <span className="truncate font-medium">{chat.title || t("shell.untitled")}</span>
                  <span className="nums shrink-0 text-muted-foreground">{ago(chat.updated_at)}</span>
                </Link>
              ))}
              {!chats.length && <StyledText desktopStyle="bodyDefaultRegular" className="py-10 text-center text-muted-foreground">{t("robots.noChats")}</StyledText>}
            </TabsContent>
            <TabsContent value="protocol" className="grid gap-1">
              {runs.map((run) => (
                <ListItem key={run.id} type={run.status === "error" ? "error" : "default"} padding="0.75rem 1rem" justifyContent="space-between" alignItems="center">
                  <div className="min-w-0">
                    <Link to="/runs/robot/$robot/$runId" params={{ robot, runId: run.id! }} className="line-clamp-2 break-words font-semibold text-primary">
                      {run.protocolName || t("common.unknownProtocol")}
                    </Link>
                    <StyledText desktopStyle="captionRegular" className="nums text-muted-foreground">
                      {wellWord(run.status)} · {localTime(run.startedAt || run.createdAt)}
                    </StyledText>
                  </div>
                  {run.protocolId && <ProtocolDownload robot={robot} runId={run.id!} />}
                </ListItem>
              ))}
              {fleet.isSuccess && !runs.length && <StyledText desktopStyle="bodyDefaultRegular" className="py-10 text-center text-muted-foreground">{t("fleet.noProtocolRuns")}</StyledText>}
            </TabsContent>
            <TabsContent value="driver" className="grid gap-1">
              <DriverRuns drivers={entry?.drivers || []} />
            </TabsContent>
          </Tabs>
          </>}
        </div>
        {data && (
          <div className="grid h-fit gap-4 lg:mt-16 [&>section]:mt-0">
            <RobotLive robot={robot} ip={data.ip} />
            <OddCard robot={robot} />
            <Notes robot={robot} notes={data.notes} />
          </div>
        )}
      </div>
    </div>
  );
}

function DriverControls({ robot }: { robot: Robot }) {
  const { t } = useTranslation();
  const { user } = useSession();
  const client = useQueryClient();
  const role = user?.role || "manager";
  const canStart = role === "developer" || role === "operator" || role === "admin";
  const canStop = role === "operator" || role === "admin";
  const [mode, setMode] = useState<DriverMode>("24/7");
  const startable = canStart && robot.drivers.length > 0 && !robot.active_driver;
  const stoppable = canStop && !!robot.active_driver;
  if (!startable && !stoppable) return null;

  return (
    <div className="mt-4 flex flex-wrap items-center gap-2">
      {startable && (
        <Select value={mode} onValueChange={(value) => setMode(value as DriverMode)}>
          <SelectTrigger className="w-56 bg-card" aria-label={t("fleet.schedule")}>
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="24/7">{t("fleet.allDay")}</SelectItem>
            <SelectItem value="12/7">{t("fleet.twelveHours")}</SelectItem>
          </SelectContent>
        </Select>
      )}
      {startable &&
        robot.drivers.map((script) => {
          const name = robot.driver_names?.[script] ?? robotName(script);
          return (
            <PrimaryButton
              key={script}
              onClick={() =>
                void api.start(script, mode).then(() => {
                  toast(t("fleet.started", { name, mode }));
                  void client.invalidateQueries({ queryKey: ["fleet"] });
                }).catch((error: Error) => toast.error(t("fleet.couldNotStart", { name, message: error.message })))
              }
            >
              {t("fleet.start", { name })}
            </PrimaryButton>
          );
        })}
      {stoppable && (
        <StopDriver runId={robot.active_driver!.run_id} label={robotName(robot.robot)} onStopped={() => void client.invalidateQueries({ queryKey: ["fleet"] })} />
      )}
      <FeatureHelp topic="driver" />
    </div>
  );
}

function DriverRuns({ drivers }: { drivers: string[] }) {
  const { t } = useTranslation();
  const runs = useQuery({
    queryKey: ["runs", drivers.join(",")],
    queryFn: () => api.runs(`?script_id=${drivers[0]}&limit=8`),
    enabled: drivers.length > 0,
  });
  if (!drivers.length) return <StyledText desktopStyle="bodyDefaultRegular" className="py-10 text-center text-muted-foreground">{t("fleet.noDriverScript")}</StyledText>;
  return (
    <>
      {(runs.data?.runs || []).map((run) => (
        <ListItem key={run.run_id} type={driverTone(run.status) === "error" ? "error" : "default"} padding="0.75rem 1rem" justifyContent="space-between" alignItems="center">
          <div>
            <Link to="/runs/$runId" params={{ runId: run.run_id }} className="font-semibold text-primary">
              {robotName(run.script_id)}
            </Link>
            <StyledText desktopStyle="captionRegular" className="nums text-muted-foreground">{localTime(run.created_at)}</StyledText>
          </div>
          <DriverBadge status={run.status} runId={run.run_id} started={run.started_at} />
        </ListItem>
      ))}
      {runs.isSuccess && !runs.data.runs.length && <StyledText desktopStyle="bodyDefaultRegular" className="py-10 text-center text-muted-foreground">{t("fleet.noDriverRuns")}</StyledText>}
    </>
  );
}

function Notes({ robot, notes }: { robot: string; notes: Note[] }) {
  const { t } = useTranslation();
  const client = useQueryClient();
  const [draft, setDraft] = useState("");
  const [editing, setEditing] = useState<{ id: string; text: string } | null>(null);
  const [deleting, setDeleting] = useState<Note | null>(null);
  const [busy, setBusy] = useState(false);
  const sorted = [...notes].sort((a, b) => b.created_at.localeCompare(a.created_at));

  function save(request: Promise<unknown>, done: () => void) {
    setBusy(true);
    void request
      .then(() => {
        done();
        void client.invalidateQueries({ queryKey: ["robot", robot] });
        void client.invalidateQueries({ queryKey: ["robots"] });
      })
      .catch((error: Error) => toast.error(t("robots.couldNotSave", { message: error.message })))
      .finally(() => setBusy(false));
  }

  return (
    <aside aria-labelledby="notes-title" className="rounded-xl border bg-card p-4">
      <div className="flex items-center gap-1">
        <StyledText id="notes-title" desktopStyle="bodyLargeSemiBold" as="h2">{t("robots.notes")}</StyledText>
        <FeatureHelp topic="notes" />
      </div>
      <StyledText desktopStyle="captionRegular" className="mt-1 text-muted-foreground">{t("robots.notesHelp")}</StyledText>
      <form
        className="mt-3 grid gap-2"
        onSubmit={(event) => {
          event.preventDefault();
          if (draft.trim()) save(api.addNote(robot, draft.trim()), () => setDraft(""));
        }}
      >
        <Textarea value={draft} onChange={(event) => setDraft(event.target.value)} maxLength={2000} placeholder={t("robots.notePlaceholder")} aria-label={t("robots.noteLabel")} />
        <Button type="submit" size="sm" className="justify-self-end" disabled={busy || !draft.trim()}>{t("robots.save")}</Button>
      </form>
      <ul className="mt-4 grid gap-3">
        {sorted.map((note) => (
          <li key={note.id} className="border-t pt-3">
            {editing?.id === note.id ? (
              <form
                className="grid gap-2"
                onSubmit={(event) => {
                  event.preventDefault();
                  if (editing.text.trim()) save(api.updateNote(robot, note.id, editing.text.trim()), () => setEditing(null));
                }}
              >
                <Textarea value={editing.text} onChange={(event) => setEditing({ id: note.id, text: event.target.value })} maxLength={2000} aria-label={t("robots.editNote")} autoFocus />
                <div className="flex justify-end gap-2">
                  <Button type="button" variant="ghost" size="sm" onClick={() => setEditing(null)}>{t("common.cancel")}</Button>
                  <Button type="submit" size="sm" disabled={busy || !editing.text.trim()}>{t("robots.save")}</Button>
                </div>
              </form>
            ) : (
              <>
                <p className="text-sm break-words whitespace-pre-wrap">{note.text}</p>
                <div className="mt-1 flex items-center gap-1 text-xs text-muted-foreground">
                  <span className="nums truncate">{note.created_by} · {ago(note.created_at)}</span>
                  {note.source === "agent" && <Badge variant="secondary">{t("robots.savedByAgent")}</Badge>}
                  <Button variant="ghost" size="icon-xs" className="ml-auto" aria-label={t("robots.editNote")} onClick={() => setEditing({ id: note.id, text: note.text })}>
                    <Pencil />
                  </Button>
                  <Button variant="ghost" size="icon-xs" aria-label={t("robots.deleteNote")} onClick={() => setDeleting(note)}>
                    <Trash2 />
                  </Button>
                </div>
              </>
            )}
          </li>
        ))}
      </ul>
      <AlertDialog open={!!deleting} onOpenChange={(open) => !open && setDeleting(null)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{t("robots.deleteTitle")}</AlertDialogTitle>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>{t("common.cancel")}</AlertDialogCancel>
            <AlertDialogAction variant="destructive" onClick={() => deleting && save(api.deleteNote(robot, deleting.id), () => setDeleting(null))}>
              {t("robots.deleteNote")}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </aside>
  );
}
