import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "@tanstack/react-router";
import { toast } from "sonner";
import { MoreHorizontal, Pin, PinOff, Trash2 } from "lucide-react";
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
import { Button } from "@/components/ui/button";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { api } from "../lib/api";
import { robotName } from "../lib/robot";
import { useSession } from "../session";

const PINS = "fleet.pins";

export function usePins() {
  const [pins, setPins] = useState<string[]>(() => {
    try {
      const saved = JSON.parse(localStorage.getItem(PINS) || "[]");
      return Array.isArray(saved) ? saved : [];
    } catch {
      return [];
    }
  });
  function toggle(robot: string, on = !pins.includes(robot)) {
    const next = on ? [...new Set([...pins, robot])] : pins.filter((name) => name !== robot);
    setPins(next);
    localStorage.setItem(PINS, JSON.stringify(next));
  }
  return { pins, toggle };
}

export function RobotMenu({ robot, pinned, onPin }: { robot: string; pinned: boolean; onPin: (on: boolean) => void }) {
  const { t } = useTranslation();
  const { user } = useSession();
  const client = useQueryClient();
  const navigate = useNavigate();
  const [confirm, setConfirm] = useState(false);
  const role = user?.role || "manager";
  const canDelete = role === "developer" || role === "operator" || role === "admin";
  const name = robotName(robot);
  return (
    <>
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button variant="ghost" size="icon-sm" aria-label={t("fleet.actionsFor", { name })}>
            <MoreHorizontal />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end">
          <DropdownMenuItem onSelect={() => onPin(!pinned)}>
            {pinned ? <PinOff /> : <Pin />}
            {pinned ? t("fleet.unpin") : t("fleet.pin")}
          </DropdownMenuItem>
          {canDelete && (
            <DropdownMenuItem variant="destructive" onSelect={() => setConfirm(true)}>
              <Trash2 />
              {t("fleet.delete")}
            </DropdownMenuItem>
          )}
        </DropdownMenuContent>
      </DropdownMenu>
      <AlertDialog open={confirm} onOpenChange={setConfirm}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{t("fleet.deleteTitle", { name })}</AlertDialogTitle>
            <AlertDialogDescription>{t("fleet.deleteBody")}</AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>{t("common.cancel")}</AlertDialogCancel>
            <AlertDialogAction
              variant="destructive"
              onClick={() =>
                void api
                  .removeRobot(robot)
                  .then(() => {
                    toast(t("fleet.deleted", { name }));
                    onPin(false);
                    void navigate({ to: "/fleet" });
                    void client.invalidateQueries({ queryKey: ["fleet"] });
                    void client.invalidateQueries({ queryKey: ["robots"] });
                  })
                  .catch((error: Error) => toast.error(t("fleet.couldNotDelete", { name, message: error.message })))
              }
            >
              {t("fleet.delete")}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </>
  );
}
