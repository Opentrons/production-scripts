import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useParams } from "@tanstack/react-router";
import { toast } from "sonner";
import { Banner, Chip, InfoScreen, PrimaryButton, SecondaryButton, StyledText } from "@opentrons/components";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { PageHeader } from "../components/PageHeader";
import { api } from "../lib/api";
import { robotName } from "../lib/robot";
import type { CameraRow, CustomDriver, CustomDriverDraft, CustomDriverLeg, CustomDriverLoop, CustomDriverSpec } from "../lib/types";
import { useSession } from "../session";
import { Check, Field, Parameter } from "./AutomationWizard";

const LOOPS: CustomDriverLoop[] = ["forward_reverse", "single_repeat", "once"];
const FLAGS = ["confirm_values", "apply_offsets", "confirm_placements", "proceed_to_run"] as const;
const CAMERA: CameraRow[] = ["enabled", "live_video", "error_image_capture"];
const STEP_ROLES = ["button", "checkbox", "radio", "option", "tab", "link"];
const STATUS_CHIP = { draft: "neutral", approved: "success", changed: "warning" } as const;

const blankLeg = (): CustomDriverLeg => ({
  protocol: "",
  date_added: "",
  rtp: {},
  confirm_values: true,
  apply_offsets: true,
  proceed_to_run: true,
  confirm_placements: false,
  camera: null,
  setup_steps: [],
});

const legCount = ({ loop, legs }: CustomDriverSpec) => (loop === "single_repeat" ? 1 : loop === "forward_reverse" || legs[1]?.protocol ? 2 : 1);

function useCanEdit() {
  const role = useSession().user?.role || "manager";
  return { canEdit: role === "developer" || role === "operator" || role === "admin", canApproveCode: role === "developer" || role === "admin" };
}

export function CustomDriversPage() {
  const { t } = useTranslation();
  const client = useQueryClient();
  const navigate = useNavigate();
  const { canEdit, canApproveCode } = useCanEdit();
  const drivers = useQuery({ queryKey: ["custom-drivers"], queryFn: api.customDrivers });
  const [deleting, setDeleting] = useState<CustomDriver | null>(null);
  const refresh = () => {
    void client.invalidateQueries({ queryKey: ["custom-drivers"] });
    void client.invalidateQueries({ queryKey: ["fleet"] });
  };
  const fail = (error: Error) => toast.error(t("customDrivers.couldNot", { message: error.message }));

  function approve(driver: CustomDriver) {
    void api
      .approveCustomDriver(driver.driver_id)
      .then((saved) => {
        toast(t("customDrivers.approved", { name: saved.name }));
        refresh();
      })
      .catch(fail);
  }

  return (
    <div className="h-full overflow-auto">
      <PageHeader
        title={t("customDrivers.title")}
        subtitle={t("customDrivers.subtitle")}
        actions={canEdit && <PrimaryButton onClick={() => void navigate({ to: "/drivers/new" })}>{t("customDrivers.new")}</PrimaryButton>}
      />
      <div className="px-4 py-5 md:px-6">
        {drivers.isError && <Banner type="error">{t("customDrivers.loadError")}</Banner>}
        {drivers.isLoading && <Skeleton className="h-32 w-full" />}
        {drivers.data?.length === 0 && (
          <div className="overflow-hidden rounded-lg">
            <InfoScreen content={t("customDrivers.empty")} subContent={t("customDrivers.emptyHint")} backgroundColor="var(--white)" />
          </div>
        )}
        <div className="grid gap-3 lg:grid-cols-2">
          {(drivers.data || []).map((driver) => (
            <article key={driver.driver_id} className="grid gap-2 rounded-lg bg-card p-4">
              <div className="flex items-start justify-between gap-3">
                <StyledText desktopStyle="bodyLargeSemiBold" as="h2" className="min-w-0 break-words">{driver.name}</StyledText>
                <Chip type={STATUS_CHIP[driver.status]} text={t(`customDrivers.status_${driver.status}`)} chipSize="small" background />
              </div>
              <StyledText desktopStyle="bodyDefaultRegular">{robotName(driver.robot)}</StyledText>
              <StyledText desktopStyle="captionRegular" className="text-muted-foreground">
                {driver.spec
                  ? `${t(`customDrivers.loop_${driver.spec.loop}`)} · ${driver.spec.legs.map((leg) => `${leg.protocol} (${leg.date_added})`).join(" · ")}`
                  : t("customDrivers.agentCode")}
              </StyledText>
              {driver.status === "approved" && (
                <StyledText desktopStyle="captionRegular" className="text-muted-foreground">{t("customDrivers.startFromFleet")}</StyledText>
              )}
              {canEdit && (
                <div className="mt-1 flex flex-wrap gap-2">
                  {driver.status !== "approved" && (driver.kind === "spec" || canApproveCode) && (
                    <PrimaryButton onClick={() => approve(driver)}>{t("customDrivers.approve")}</PrimaryButton>
                  )}
                  {driver.kind === "spec" && (
                    <SecondaryButton onClick={() => void navigate({ to: "/drivers/$driverId/edit", params: { driverId: driver.driver_id } })}>
                      {t("customDrivers.edit")}
                    </SecondaryButton>
                  )}
                  <SecondaryButton isDangerous onClick={() => setDeleting(driver)}>{t("customDrivers.delete")}</SecondaryButton>
                </div>
              )}
            </article>
          ))}
        </div>
      </div>
      <AlertDialog open={!!deleting} onOpenChange={(open) => !open && setDeleting(null)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{t("customDrivers.deleteTitle", { name: deleting?.name })}</AlertDialogTitle>
            <AlertDialogDescription>{t("customDrivers.deleteBody")}</AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>{t("customDrivers.keep")}</AlertDialogCancel>
            <AlertDialogAction
              variant="destructive"
              onClick={() =>
                deleting &&
                void api
                  .deleteCustomDriver(deleting.driver_id)
                  .then(() => {
                    toast(t("customDrivers.deleted", { name: deleting.name }));
                    refresh();
                  })
                  .catch(fail)
              }
            >
              {t("customDrivers.delete")}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}

export function CustomDriverEditorPage() {
  const { t } = useTranslation();
  const { canEdit } = useCanEdit();
  const { driverId } = useParams({ strict: false });
  const drivers = useQuery({ queryKey: ["custom-drivers"], queryFn: api.customDrivers, enabled: !!driverId });
  const found = drivers.data?.find((driver) => driver.driver_id === driverId);
  let problem: React.ReactNode = null;
  if (!canEdit) problem = <Banner type="warning">{t("customDrivers.noAccess")}</Banner>;
  else if (driverId && drivers.isLoading) problem = <Skeleton className="h-64 w-full" />;
  else if (driverId && (!found || !found.spec)) problem = <Banner type="error">{t("customDrivers.notFound")}</Banner>;
  return (
    <div className="h-full overflow-auto">
      <PageHeader title={driverId ? t("customDrivers.editTitle") : t("customDrivers.newTitle")} subtitle={found?.name} />
      <div className="mx-auto grid max-w-3xl gap-5 px-4 py-5 md:px-6">
        {problem ?? <Editor key={driverId || "new"} driver={found} />}
        {problem && <Link to="/drivers" className="text-sm text-primary hover:underline">{t("customDrivers.backToList")}</Link>}
      </div>
    </div>
  );
}

function Editor({ driver }: { driver?: CustomDriver }) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const client = useQueryClient();
  const fleet = useQuery({ queryKey: ["fleet"], queryFn: api.fleet });
  const [name, setName] = useState(driver?.name || "");
  const [robot, setRobot] = useState(driver?.robot || "");
  const [spec, setSpec] = useState<CustomDriverSpec>(
    () => driver?.spec || { loop: "forward_reverse", legs: [blankLeg(), blankLeg()], agents: { summary_agent: true, jira_agent: true } },
  );
  const [saving, setSaving] = useState(false);
  const legs = [spec.legs[0] || blankLeg(), spec.legs[1] || blankLeg()];
  const count = legCount(spec);
  const setLeg = (i: number, leg: CustomDriverLeg) => setSpec({ ...spec, legs: legs.map((item, j) => (j === i ? leg : item)) });
  const problem = !robot ? t("customDrivers.needRobot") : legs.slice(0, count).some((leg) => !leg.protocol) ? t("customDrivers.needProtocol") : !name.trim() ? t("customDrivers.needName") : null;

  function save() {
    const draft: CustomDriverDraft = { name: name.trim(), robot, kind: "spec", spec: { ...spec, legs: legs.slice(0, count) } };
    setSaving(true);
    api
      .saveCustomDriver(draft, driver?.driver_id)
      .then((saved) => {
        toast(t("customDrivers.saved", { name: saved.name }));
        void client.invalidateQueries({ queryKey: ["custom-drivers"] });
        void navigate({ to: "/drivers" });
      })
      .catch((error: Error) => toast.error(t("customDrivers.couldNot", { message: error.message })))
      .finally(() => setSaving(false));
  }

  return (
    <>
      <section className="grid gap-5 rounded-lg bg-card p-4 md:p-6">
        <Field label={t("customDrivers.name")}>
          <Input value={name} aria-label={t("customDrivers.name")} placeholder={t("customDrivers.namePlaceholder")} onChange={(event) => setName(event.target.value)} className="bg-card" />
        </Field>
        <Field label={t("customDrivers.robot")} help={driver?.status === "draft" || !driver ? undefined : t("customDrivers.robotLocked")}>
          <Select
            value={robot}
            disabled={!!driver && driver.status !== "draft"}
            onValueChange={(value) => {
              setRobot(value);
              setSpec({ ...spec, legs: [blankLeg(), blankLeg()] });
            }}
          >
            <SelectTrigger className="w-full bg-card sm:w-72" aria-label={t("customDrivers.robot")}>
              <SelectValue placeholder={t("customDrivers.pickRobot")} />
            </SelectTrigger>
            <SelectContent>
              {(fleet.data || []).map((item) => (
                <SelectItem key={item.robot} value={item.robot}>{robotName(item.robot)}</SelectItem>
              ))}
            </SelectContent>
          </Select>
        </Field>
        <Field label={t("customDrivers.loop")} help={t(`customDrivers.loop_${spec.loop}_help`)}>
          <Select value={spec.loop} onValueChange={(value) => setSpec({ ...spec, loop: value as CustomDriverLoop })}>
            <SelectTrigger className="w-full bg-card sm:w-72" aria-label={t("customDrivers.loop")}>
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {LOOPS.map((loop) => (
                <SelectItem key={loop} value={loop}>{t(`customDrivers.loop_${loop}`)}</SelectItem>
              ))}
            </SelectContent>
          </Select>
        </Field>
        <Field label={t("customDrivers.agents")}>
          <Check checked={spec.agents.summary_agent} onChange={(on) => setSpec({ ...spec, agents: { ...spec.agents, summary_agent: on } })}>
            {t("customDrivers.summaryAgent")}
          </Check>
          <Check checked={spec.agents.jira_agent} onChange={(on) => setSpec({ ...spec, agents: { ...spec.agents, jira_agent: on } })}>
            {t("customDrivers.jiraAgent")}
          </Check>
        </Field>
      </section>
      {robot &&
        legs.slice(0, spec.loop === "once" ? 2 : count).map((leg, i) => (
          <LegEditor
            key={`${robot}-${i}`}
            robot={robot}
            title={spec.loop === "single_repeat" ? t("customDrivers.protocol") : i ? t("customDrivers.second") : t("customDrivers.first")}
            optional={spec.loop === "once" && i === 1}
            leg={leg}
            onChange={(next) => setLeg(i, next)}
          />
        ))}
      <footer className="flex flex-wrap items-center gap-2">
        <SecondaryButton type="button" onClick={() => void navigate({ to: "/drivers" })}>{t("common.cancel")}</SecondaryButton>
        <StyledText desktopStyle="captionRegular" className="min-w-0 flex-1 text-right text-muted-foreground" aria-live="polite">
          {problem || t("customDrivers.approveAfter")}
        </StyledText>
        <PrimaryButton type="button" disabled={!!problem || saving} onClick={save}>
          {saving ? t("customDrivers.saving") : t("customDrivers.saveDraft")}
        </PrimaryButton>
      </footer>
    </>
  );
}

function LegEditor({ robot, title, optional, leg, onChange }: { robot: string; title: string; optional: boolean; leg: CustomDriverLeg; onChange: (leg: CustomDriverLeg) => void }) {
  const { t } = useTranslation();
  const protocols = useQuery({ queryKey: ["robot-protocols", robot], queryFn: () => api.robotProtocols(robot), staleTime: 60_000, retry: false });
  const parameters = useQuery({
    queryKey: ["protocol-parameters", robot, leg.protocol, leg.date_added],
    queryFn: () => api.protocolParameters(robot, leg.protocol, leg.date_added),
    enabled: !!leg.protocol,
    staleTime: 60_000,
    retry: false,
  });
  const key = (name: string, date: string) => JSON.stringify([name, date]);
  const set = (patch: Partial<CustomDriverLeg>) => onChange({ ...leg, ...patch });
  const choices = [...new Map((protocols.data || []).map((p) => [key(p.name, p.date_added), p])).values()];
  const camera = (row: CameraRow) => (leg.camera?.[row] === undefined ? "keep" : leg.camera[row] ? "on" : "off");

  function setCamera(row: CameraRow, value: string) {
    const next = { ...leg.camera };
    if (value === "keep") delete next[row];
    else next[row] = value === "on";
    set({ camera: Object.keys(next).length ? next : null });
  }

  return (
    <section className="grid gap-5 rounded-lg bg-card p-4 md:p-6">
      <StyledText desktopStyle="headingSmallBold" as="h2">{title}</StyledText>
      <Field label={t("customDrivers.protocol")} help={t("customDrivers.protocolHelp")}>
        {protocols.isError && <Banner type="error">{t("customDrivers.protocolsError", { robot: robotName(robot) })}</Banner>}
        <Select
          value={leg.protocol ? key(leg.protocol, leg.date_added) : "none"}
          onValueChange={(value) => {
            const [protocol, date_added] = value === "none" ? ["", ""] : (JSON.parse(value) as string[]);
            set({ protocol, date_added, rtp: {} });
          }}
        >
          <SelectTrigger className="w-full bg-card" aria-label={t("customDrivers.protocol")}>
            <SelectValue placeholder={protocols.isLoading ? t("customDrivers.loadingProtocols") : t("customDrivers.pickProtocol")} />
          </SelectTrigger>
          <SelectContent>
            {optional && <SelectItem value="none">{t("customDrivers.noSecond")}</SelectItem>}
            {leg.protocol && !choices.some((p) => key(p.name, p.date_added) === key(leg.protocol, leg.date_added)) && (
              <SelectItem value={key(leg.protocol, leg.date_added)}>{t("customDrivers.missing", { protocol: leg.protocol, date: leg.date_added })}</SelectItem>
            )}
            {choices.map((p) => (
              <SelectItem key={p.protocol_id} value={key(p.name, p.date_added)}>{`${p.name} · ${p.date_added}`}</SelectItem>
            ))}
          </SelectContent>
        </Select>
      </Field>
      {leg.protocol && (
        <>
          <Field label={t("customDrivers.setup")}>
            {FLAGS.map((flag) => (
              <Check key={flag} checked={leg[flag]} onChange={(on) => set({ [flag]: on })}>
                {t(`customDrivers.${flag}`)}
              </Check>
            ))}
          </Field>
          <Field label={t("customDrivers.camera")} help={t("customDrivers.cameraHelp")}>
            {CAMERA.map((row) => (
              <div key={row} className="flex items-center justify-between gap-3 sm:justify-start">
                <StyledText desktopStyle="bodyDefaultRegular" className="sm:w-48">{t(`customDrivers.camera_${row}`)}</StyledText>
                <Select value={camera(row)} onValueChange={(value) => setCamera(row, value)}>
                  <SelectTrigger className="w-40 bg-card" aria-label={t(`customDrivers.camera_${row}`)}>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="keep">{t("customDrivers.leave")}</SelectItem>
                    <SelectItem value="on">{t("automations.on")}</SelectItem>
                    <SelectItem value="off">{t("automations.off")}</SelectItem>
                  </SelectContent>
                </Select>
              </div>
            ))}
          </Field>
          <Field label={t("customDrivers.steps")} help={t("customDrivers.stepsHelp")}>
            <Textarea
              className="bg-card font-mono"
              rows={3}
              defaultValue={leg.setup_steps.map((step) => ("text" in step ? step.text : `${step.role}: ${step.name}`)).join("\n")}
              onBlur={(event) =>
                set({
                  setup_steps: event.target.value
                    .split("\n")
                    .map((line) => line.trim())
                    .filter(Boolean)
                    .map((line) => {
                      const [role, ...rest] = line.split(":");
                      return STEP_ROLES.includes(role.trim()) && rest.join(":").trim() ? { role: role.trim(), name: rest.join(":").trim() } : { text: line };
                    }),
                })
              }
            />
          </Field>
          <Field label={t("customDrivers.parameters")} help={t("customDrivers.parametersHelp")}>
            {parameters.isLoading && <Skeleton className="h-16 w-full" />}
            {parameters.isError && <Banner type="error">{(parameters.error as Error).message}</Banner>}
            {parameters.data?.parameters === null && <Banner type="error">{t("automations.notOnRobot", { protocol: leg.protocol })}</Banner>}
            {parameters.data?.parameters?.length === 0 && <StyledText desktopStyle="captionRegular" className="text-muted-foreground">{t("automations.noParameters")}</StyledText>}
            {parameters.data?.parameters?.map((param) => (
              <Parameter
                key={param.variableName}
                param={param}
                value={leg.rtp[param.variableName]}
                onChange={(value) => {
                  const rtp = { ...leg.rtp };
                  if (value === undefined) delete rtp[param.variableName];
                  else rtp[param.variableName] = value;
                  set({ rtp });
                }}
              />
            ))}
          </Field>
        </>
      )}
    </section>
  );
}
