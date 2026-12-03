import { FitAddon } from "@xterm/addon-fit";
import { Terminal } from "@xterm/xterm";
import "@xterm/xterm/css/xterm.css";
import { RotateCw } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Banner, StyledText } from "@opentrons/components";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { withBase } from "../lib/api";
import { restoredTabs } from "../panel";

type Status = "connecting" | "live" | "closed";
type Message =
  | { type: "hello"; driverRunning: boolean }
  | { type: "output"; data: string }
  | { type: "exit"; code: number }
  | { type: "error"; message: string };

const DIM = "\x1b[2m";
const RED = "\x1b[31m";
const RESET = "\x1b[0m";

const THEME = {
  background: "#fbfbfc",
  foreground: "#16181d",
  cursor: "#006cfa",
  cursorAccent: "#fbfbfc",
  selectionBackground: "#cce1fe",
  black: "#16181d",
  red: "#c4191b",
  green: "#04811f",
  yellow: "#946400",
  blue: "#006cfa",
  magenta: "#8a3ffc",
  cyan: "#007c89",
  white: "#6c7079",
  brightBlack: "#525660",
  brightRed: "#e31e24",
  brightGreen: "#049e26",
  brightYellow: "#b07700",
  brightBlue: "#3c8bfc",
  brightMagenta: "#a56eff",
  brightCyan: "#0097a7",
  brightWhite: "#9ea1a8",
};

function socketUrl(robot: string) {
  const scheme = location.protocol === "https:" ? "wss" : "ws";
  return `${scheme}://${location.host}${withBase(`/api/fleet/${encodeURIComponent(robot)}/terminal`)}`;
}

export function TerminalTab({ id, robot, visible }: { id: string; robot: string; visible: boolean }) {
  const { t } = useTranslation();
  const host = useRef<HTMLDivElement>(null);
  const term = useRef<Terminal | null>(null);
  const socket = useRef<WebSocket | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [status, setStatus] = useState<Status>("connecting");
  const [ended, setEnded] = useState(false);
  const [driverRunning, setDriverRunning] = useState(false);

  function send(message: object) {
    if (socket.current?.readyState === WebSocket.OPEN) socket.current.send(JSON.stringify(message));
  }

  useEffect(() => {
    const terminal = new Terminal({ fontFamily: '"JetBrains Mono Variable", ui-monospace, monospace', fontSize: 13, cursorBlink: true, scrollback: 5000, theme: THEME });
    const fit = new FitAddon();
    terminal.loadAddon(fit);
    terminal.open(host.current!);
    terminal.onData((data) => send({ type: "input", data }));
    terminal.onResize(({ cols, rows }) => send({ type: "resize", cols, rows }));
    term.current = terminal;
    const observer = new ResizeObserver(() => {
      if (host.current?.clientWidth) fit.fit();
    });
    observer.observe(host.current!);
    return () => {
      observer.disconnect();
      terminal.dispose();
      term.current = null;
    };
  }, []);

  useEffect(() => {
    if (visible) term.current?.focus();
  }, [visible]);

  useEffect(() => {
    const terminal = term.current!;
    setStatus("connecting");
    setEnded(false);
    if (attempt > 0 || restoredTabs.has(id)) terminal.write(`${DIM}${t("terminal.newSession")}${RESET}\r\n`);
    const ws = new WebSocket(socketUrl(robot));
    socket.current = ws;
    ws.onopen = () => send({ type: "resize", cols: terminal.cols, rows: terminal.rows });
    ws.onmessage = (event) => {
      const message = JSON.parse(event.data) as Message;
      if (message.type === "hello") {
        setStatus("live");
        setDriverRunning(message.driverRunning);
      } else if (message.type === "output") {
        terminal.write(message.data);
      } else if (message.type === "exit") {
        setEnded(true);
        terminal.write(`\r\n${DIM}${t("terminal.ended")}${RESET}\r\n`);
      } else if (message.type === "error") {
        terminal.write(`\r\n${RED}${message.message}${RESET}\r\n`);
      }
    };
    ws.onclose = () => setStatus("closed");
    return () => {
      ws.onmessage = null;
      ws.onclose = null;
      ws.close();
    };
  }, [id, robot, attempt]);

  const dot = status === "live" ? "bg-[var(--green-50)]" : status === "connecting" ? "bg-[var(--yellow-50)]" : "bg-[var(--grey-40)]";

  return (
    <div className={cn("flex h-full min-h-0 flex-col bg-card", !visible && "hidden")}>
      <div className="flex min-h-10 items-center gap-2 border-b px-3 py-1.5">
        <span className={`size-2 shrink-0 rounded-full ${dot}`} aria-hidden />
        <StyledText desktopStyle="captionSemiBold" aria-live="polite">{ended ? t("terminal.ended") : t(`odd.${status}`)}</StyledText>
        <StyledText desktopStyle="captionRegular" className="truncate font-mono text-muted-foreground">root@{robot}</StyledText>
        {status === "closed" && (
          <Button size="xs" variant="outline" className="ml-auto" onClick={() => setAttempt((n) => n + 1)}>
            <RotateCw data-icon="inline-start" />
            {t("odd.reconnect")}
          </Button>
        )}
      </div>
      {driverRunning && (
        <div className="px-3 pt-3">
          <Banner type="warning">{t("terminal.driverRunning")}</Banner>
        </div>
      )}
      <div className="min-h-0 flex-1 bg-[#fbfbfc] py-2 pl-3">
        {/* Keys typed into the shell must not reach the app's window shortcuts (command palette etc.). */}
        <div ref={host} className="size-full" onKeyDown={(event) => event.stopPropagation()} />
      </div>
    </div>
  );
}
