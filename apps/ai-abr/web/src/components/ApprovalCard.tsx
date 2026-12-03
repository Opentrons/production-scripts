import {
  Confirmation,
  ConfirmationAccepted,
  ConfirmationAction,
  ConfirmationActions,
  ConfirmationRejected,
  ConfirmationRequest,
  ConfirmationTitle,
} from "@/components/ai-elements/confirmation";
import { useTranslation } from "react-i18next";
import i18n from "../i18n";
import type { Role } from "../lib/types";
import { robotName } from "../lib/robot";
import { FeatureHelp } from "./FeatureHelp";

export function canApprove(role: Role, tool: string): boolean {
  if (tool === "cancel_run") return role === "operator" || role === "admin";
  if (tool === "file_ticket" || tool === "build_custom_driver") return role === "developer" || role === "operator" || role === "admin";
  return role === "operator" || role === "admin";
}

export function approvalCopy(tool: string, input: unknown): { body: string; verb: string } {
  const record = input && typeof input === "object" ? (input as Record<string, unknown>) : {};
  const run = typeof record.run_id === "string" ? record.run_id.slice(0, 8) : "";
  const script = typeof record.script_id === "string" ? record.script_id : "";
  if (tool === "build_custom_driver") {
    const robot = typeof record.robot === "string" ? robotName(record.robot) : i18n.t("tools.robot");
    return { body: i18n.t("approval.buildDriverBody", { robot }), verb: i18n.t("approval.buildDriver") };
  }
  if (tool === "file_ticket") {
    const robot = typeof record.robot === "string" ? record.robot : "";
    return {
      body: i18n.t("approval.fileBody", { target: robot ? i18n.t("approval.latestRun", { robot }) : i18n.t("approval.thisRun") }),
      verb: i18n.t("approval.file"),
    };
  }
  return {
    body: i18n.t("approval.stopBody", {
      target: script ? robotName(script) : i18n.t("common.driver"),
      run: run ? i18n.t("approval.forRun", { id: run }) : "",
    }),
    verb: i18n.t("stop.button"),
  };
}

export function ApprovalCard({
  tool,
  input,
  role,
  who,
  approvalId,
  onDecide,
}: {
  tool: string;
  input: unknown;
  role: Role;
  who: string;
  approvalId: string;
  onDecide: (approved: boolean) => void;
}) {
  const { t } = useTranslation();
  const allowed = canApprove(role, tool);
  const copy = approvalCopy(tool, input);
  return (
    <div
      tabIndex={0}
      className="outline-none"
      onKeyDown={(event) => {
        if (!allowed) return;
        if (event.key === "a" || event.key === "A") onDecide(true);
        if (event.key === "d" || event.key === "D") onDecide(false);
      }}
    >
      <Confirmation approval={{ id: approvalId }} state="approval-requested">
        <ConfirmationTitle>
          {t("approval.title")} <FeatureHelp topic="approval" />
        </ConfirmationTitle>
        <ConfirmationRequest>
          <p className="max-w-[68ch] text-[15px] leading-6">{copy.body}</p>
          <p className="text-[13px] text-muted-foreground">{t("approval.requested", { who })}</p>
          {allowed ? (
            <ConfirmationActions>
              <ConfirmationAction variant="outline" className="h-11" onClick={() => onDecide(false)}>
                {t("common.no")}
              </ConfirmationAction>
              <ConfirmationAction className="h-11" onClick={() => onDecide(true)}>
                {copy.verb}
              </ConfirmationAction>
            </ConfirmationActions>
          ) : (
            <p className="text-[13px] text-muted-foreground">{t("approval.cannotConfirm")}</p>
          )}
        </ConfirmationRequest>
        <ConfirmationAccepted>{t("approval.confirmed")}</ConfirmationAccepted>
        <ConfirmationRejected>{t("approval.cancelled")}</ConfirmationRejected>
      </Confirmation>
    </div>
  );
}
