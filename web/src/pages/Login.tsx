import { Icon, StyledText } from "@opentrons/components";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { FeatureHelp } from "../components/FeatureHelp";
import { LanguageSwitch } from "../components/LanguageSwitch";
import { useSession } from "../session";

export function LoginPage() {
  const { t } = useTranslation();
  const session = useSession();
  const [registering, setRegistering] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const [username, password, name] = ["username", "password", "name"].map((key) => String(form.get(key) || ""));
    setBusy(true);
    setError("");
    try {
      await (registering ? session.register(username, password, name) : session.login(username, password));
    } catch (failed) {
      setError((failed as Error).message);
      setBusy(false);
    }
  }

  return (
    <main className="grid min-h-svh place-items-center bg-sidebar p-4">
      <form onSubmit={submit} className="grid w-full max-w-sm gap-4 rounded-xl bg-card p-6 shadow-lg">
        <div className="flex items-center gap-2">
          <Icon name="ot-logo" size="1.5rem" />
          <StyledText desktopStyle="headingSmallBold" as="h1">{t(registering ? "auth.register" : "auth.login")}</StyledText>
          <FeatureHelp topic="signIn" />
        </div>
        <label className="grid gap-1">
          <StyledText desktopStyle="bodyDefaultSemiBold">{t("auth.username")}</StyledText>
          <Input name="username" required autoFocus autoComplete="username" autoCapitalize="none" minLength={registering ? 3 : undefined} maxLength={32} />
        </label>
        {registering && (
          <label className="grid gap-1">
            <StyledText desktopStyle="bodyDefaultSemiBold">{t("auth.name")}</StyledText>
            <Input name="name" autoComplete="name" maxLength={80} />
          </label>
        )}
        <label className="grid gap-1">
          <StyledText desktopStyle="bodyDefaultSemiBold">{t("auth.password")}</StyledText>
          <Input name="password" type="password" required autoComplete={registering ? "new-password" : "current-password"} minLength={registering ? 8 : undefined} />
        </label>
        {error && <StyledText role="alert" desktopStyle="bodyDefaultRegular" className="text-destructive">{error}</StyledText>}
        <Button type="submit" size="lg" disabled={busy}>{t(registering ? "auth.register" : "auth.login")}</Button>
        <Button type="button" variant="link" onClick={() => { setRegistering(!registering); setError(""); }}>
          {t(registering ? "auth.haveAccount" : "auth.needAccount")}
        </Button>
        <LanguageSwitch className="w-full" />
      </form>
    </main>
  );
}
