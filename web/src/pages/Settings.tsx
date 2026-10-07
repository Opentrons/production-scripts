import { ListItem, StyledText } from "@opentrons/components";
import { PageHeader } from "../components/PageHeader";
import { zoneName } from "../lib/time";
import { useSession } from "../session";

export function SettingsPage() {
  const { user } = useSession();
  return (
    <div className="h-full overflow-auto">
      <PageHeader title="Settings" />
      <div className="grid max-w-2xl gap-2 px-6 py-5">
        <ListItem type="default" padding="1rem">
          <div>
            <StyledText desktopStyle="bodyDefaultSemiBold">{user?.name}</StyledText>
            <StyledText desktopStyle="bodyDefaultRegular" className="capitalize text-muted-foreground">{user?.role}</StyledText>
          </div>
        </ListItem>
        <ListItem type="default" padding="1rem">
          <StyledText desktopStyle="bodyDefaultRegular">Times are shown in {zoneName()}. The API sends UTC.</StyledText>
        </ListItem>
      </div>
    </div>
  );
}
