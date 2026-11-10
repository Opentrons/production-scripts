import { ListItem, StyledText } from "@opentrons/components";
import { useTranslation } from "react-i18next";
import { Button } from "@/components/ui/button";
import { LanguageSwitch } from "../components/LanguageSwitch";
import { PageHeader } from "../components/PageHeader";
import { roleLabel } from "../i18n";
import { zoneName } from "../lib/time";
import { useSession } from "../session";

export function SettingsPage() {
  const { t } = useTranslation();
  const { user, logout } = useSession();
  return (
    <div className="h-full overflow-auto">
      <PageHeader title={t("settings.title")} />
      <div className="grid max-w-2xl gap-2 px-6 py-5">
        <ListItem type="default" padding="1rem" justifyContent="space-between">
          <div>
            <StyledText desktopStyle="bodyDefaultSemiBold">{user?.name}</StyledText>
            <StyledText desktopStyle="bodyDefaultRegular" className="text-muted-foreground">{user?.id} · {roleLabel(user?.role)}</StyledText>
          </div>
          <Button variant="outline" onClick={() => void logout()}>{t("auth.logout")}</Button>
        </ListItem>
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
