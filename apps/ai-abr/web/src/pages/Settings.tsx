import { ListItem, StyledText } from "@opentrons/components";
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { LanguageSwitch } from "../components/LanguageSwitch";
import { PageHeader } from "../components/PageHeader";
import { roleLabel } from "../i18n";
import { api } from "../lib/api";
import { zoneName } from "../lib/time";
import { useSession } from "../session";

function NameForm({ name }: { name: string }) {
  const { t } = useTranslation();
  const client = useQueryClient();
  const [value, setValue] = useState(name);
  const [busy, setBusy] = useState(false);
  const next = value.trim();
  return (
    <form
      className="grid w-full gap-2"
      onSubmit={(event) => {
        event.preventDefault();
        setBusy(true);
        api
          .renameMe(next)
          .then((user) => {
            client.setQueryData(["me"], user);
            toast(t("settings.nameSaved"));
          })
          .catch((error: Error) => toast.error(error.message))
          .finally(() => setBusy(false));
      }}
    >
      <label htmlFor="display-name">
        <StyledText desktopStyle="bodyDefaultSemiBold">{t("settings.name")}</StyledText>
      </label>
      <div className="flex gap-2">
        <Input id="display-name" className="w-64 bg-card" value={value} maxLength={80} onChange={(event) => setValue(event.target.value)} />
        <Button type="submit" disabled={busy || !next || next === name}>{t("settings.saveName")}</Button>
      </div>
      <StyledText desktopStyle="bodyDefaultRegular" className="text-muted-foreground">{t("settings.nameHelp")}</StyledText>
    </form>
  );
}

export function SettingsPage() {
  const { t } = useTranslation();
  const { user, logout } = useSession();
  return (
    <div className="h-full overflow-auto">
      <PageHeader title={t("settings.title")} help="settings" />
      <div className="grid max-w-2xl gap-2 px-6 py-5">
        <ListItem type="default" padding="1rem" justifyContent="space-between">
          <div>
            <StyledText desktopStyle="bodyDefaultSemiBold">{user?.name}</StyledText>
            <StyledText desktopStyle="bodyDefaultRegular" className="text-muted-foreground">{user?.id} · {roleLabel(user?.role)}</StyledText>
          </div>
          <Button variant="outline" onClick={() => void logout()}>{t("auth.logout")}</Button>
        </ListItem>
        {user && (
          <ListItem type="default" padding="1rem">
            <NameForm key={user.name} name={user.name} />
          </ListItem>
        )}
        <ListItem type="default" padding="1rem">
          <div className="grid w-full gap-2">
            <StyledText desktopStyle="bodyDefaultSemiBold">{t("settings.language")}</StyledText>
            <LanguageSwitch className="w-48 bg-card" />
            <StyledText desktopStyle="bodyDefaultRegular" className="text-muted-foreground">{t("settings.languageHelp")}</StyledText>
          </div>
        </ListItem>
        <ListItem type="default" padding="1rem">
          <StyledText desktopStyle="bodyDefaultRegular">{t("settings.timeZone", { zone: zoneName() })}</StyledText>
        </ListItem>
      </div>
    </div>
  );
}
