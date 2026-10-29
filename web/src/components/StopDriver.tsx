import { useState } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";
import { SecondaryButton } from "@opentrons/components";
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
import { api } from "../lib/api";

export function StopDriver({ runId, label, onStopped }: { runId: string; label: string; onStopped?: () => void }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  return (
    <>
      <SecondaryButton isDangerous onClick={() => setOpen(true)}>
        {t("stop.button")}
      </SecondaryButton>
      <AlertDialog open={open} onOpenChange={setOpen}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{t("stop.title")}</AlertDialogTitle>
            <AlertDialogDescription>
              {t("stop.body", { label })}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>{t("stop.keep")}</AlertDialogCancel>
            <AlertDialogAction
              variant="destructive"
              onClick={() =>
                void api
                  .cancel(runId)
                  .then(() => {
                    toast(t("stop.stopping", { label }));
                    onStopped?.();
                  })
                  .catch((error: Error) => toast.error(t("stop.couldNot", { message: error.message })))
              }
            >
              {t("stop.button")}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </>
  );
}
