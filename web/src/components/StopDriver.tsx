import { useState } from "react";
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
  const [open, setOpen] = useState(false);
  return (
    <>
      <SecondaryButton isDangerous onClick={() => setOpen(true)}>
        Stop driver
      </SecondaryButton>
      <AlertDialog open={open} onOpenChange={setOpen}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Are you sure?</AlertDialogTitle>
            <AlertDialogDescription>
              This stops the {label} driver. It does not stop the protocol on the robot.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Keep running</AlertDialogCancel>
            <AlertDialogAction
              variant="destructive"
              onClick={() =>
                void api
                  .cancel(runId)
                  .then(() => {
                    toast(`Stopping the ${label} driver.`);
                    onStopped?.();
                  })
                  .catch((error: Error) => toast.error(`Could not stop: ${error.message}`))
              }
            >
              Stop driver
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </>
  );
}
