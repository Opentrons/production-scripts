import { useQuery } from "@tanstack/react-query";
import { Eye, Hand, RotateCw, SquareTerminal } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";
import { Banner, StyledText } from "@opentrons/components";
import { Button } from "@/components/ui/button";
import { api, withBase } from "../lib/api";
import { robotName } from "../lib/robot";

type Status = "connecting" | "live" | "closed";
type Message =
  | { type: "hello"; control: boolean; route: string | null }
  | { type: "frame"; data: string; w?: number; h?: number }
  | { type: "route"; route: string }
  | { type: "error"; message: string };

function socketUrl(robot: string) {
  const scheme = location.protocol === "https:" ? "wss" : "ws";
  return `${scheme}://${location.host}${withBase(`/api/fleet/${encodeURIComponent(robot)}/odd-screen`)}`;
}

export function OddScreen({ robot }: { robot: string }) {
  const { t } = useTranslation();
  const fleet = useQuery({ queryKey: ["fleet"], queryFn: api.fleet });
  const driverRunning = !!fleet.data?.find((row) => row.robot === robot)?.active_driver;
  const name = robotName(robot);
  const img = useRef<HTMLImageElement>(null);
  const socket = useRef<WebSocket | null>(null);
  const size = useRef({ w: 1024, h: 600 });
  const pressed = useRef(false);
  const [attempt, setAttempt] = useState(0);
  const [status, setStatus] = useState<Status>("connecting");
  const [error, setError] = useState<string | null>(null);
  const [route, setRoute] = useState<string | null>(null);
  const [hasFrame, setHasFrame] = useState(false);
  const [allowed, setAllowed] = useState(false);
  const [control, setControl] = useState(false);
  const [aspect, setAspect] = useState("1024 / 600");

  useEffect(() => {
    setStatus("connecting");
    setError(null);
    setHasFrame(false);
    const ws = new WebSocket(socketUrl(robot));
    socket.current = ws;
    ws.onmessage = (event) => {
      const message = JSON.parse(event.data) as Message;
      if (message.type === "hello") {
        setStatus("live");
        setAllowed(message.control);
        setControl(message.control && !driverRunning);
        setRoute(message.route);
      } else if (message.type === "frame") {
        if (message.w && message.h && (message.w !== size.current.w || message.h !== size.current.h)) {
          size.current = { w: message.w, h: message.h };
          setAspect(`${message.w} / ${message.h}`);
        }
        if (img.current) img.current.src = `data:image/jpeg;base64,${message.data}`;
        setHasFrame(true);
      } else if (message.type === "route") {
        setRoute(message.route);
      } else if (message.type === "error") {
        setError(message.message);
      }
    };
    ws.onclose = () => setStatus("closed");
    return () => {
      ws.onmessage = null;
      ws.onclose = null;
      ws.close();
    };
    // driverRunning only seeds the first control state; a fleet refresh must not reconnect.
  }, [robot, attempt]);

  function send(message: object) {
    if (control && socket.current?.readyState === WebSocket.OPEN) socket.current.send(JSON.stringify(message));
  }

  function point(event: React.PointerEvent | React.WheelEvent) {
    const box = event.currentTarget.getBoundingClientRect();
    return {
      x: Math.round(((event.clientX - box.left) / box.width) * size.current.w),
      y: Math.round(((event.clientY - box.top) / box.height) * size.current.h),
    };
  }

  function openDevtools() {
    api
      .oddDevtools(robot)
      .then((found) => window.open(found.url, "_blank", "noopener"))
      .catch((failure: Error) => toast.error(t("odd.couldNotOpen", { name, message: failure.message })));
  }

  const dot = status === "live" ? "animate-pulse bg-[var(--green-50)]" : status === "connecting" ? "bg-[var(--yellow-50)]" : "bg-[var(--grey-40)]";

  return (
    <div className="flex h-full min-h-0 flex-col bg-card">
      <div className="flex min-h-10 flex-wrap items-center gap-2 border-b px-3 py-1.5">
        <span className={`size-2 shrink-0 rounded-full ${dot}`} aria-hidden />
        <StyledText desktopStyle="captionSemiBold" aria-live="polite">{t(`odd.${status}`)}</StyledText>
        {route && <StyledText desktopStyle="captionRegular" className="truncate font-mono text-muted-foreground">{route}</StyledText>}
        <div className="ml-auto flex items-center gap-1">
          {status === "closed" && (
            <Button size="xs" variant="outline" onClick={() => setAttempt((n) => n + 1)}>
              <RotateCw data-icon="inline-start" />
              {t("odd.reconnect")}
            </Button>
          )}
          {allowed && status === "live" && (
            <Button size="xs" variant={control ? "default" : "outline"} aria-pressed={control} onClick={() => setControl(!control)}>
              {control ? <Hand data-icon="inline-start" /> : <Eye data-icon="inline-start" />}
              {control ? t("odd.controlling") : t("odd.takeControl")}
            </Button>
          )}
          {allowed && (
            <Button size="icon-xs" variant="ghost" title={t("odd.devtools")} aria-label={t("odd.devtools")} onClick={openDevtools}>
              <SquareTerminal />
            </Button>
          )}
        </div>
      </div>
      {driverRunning && allowed && (
        <div className="px-3 pt-3">
          <Banner type="warning">{t("odd.driverRunning", { name })}</Banner>
        </div>
      )}
      <div className="flex min-h-0 flex-1 items-center justify-center overflow-hidden p-4">
        <div className="w-full max-w-[1024px] rounded-[20px] bg-[#16181d] p-3 shadow-lg">
          <div className="relative overflow-hidden rounded-lg bg-black" style={{ aspectRatio: aspect }}>
            <img
              ref={img}
              alt={t("odd.screenOf", { name })}
              draggable={false}
              className={`size-full touch-none select-none ${hasFrame ? "" : "invisible"} ${control ? "cursor-pointer" : "cursor-default"}`}
              onPointerDown={(event) => {
                if (!control || event.button !== 0) return;
                event.currentTarget.setPointerCapture(event.pointerId);
                pressed.current = true;
                send({ type: "mouse", event: "down", ...point(event) });
              }}
              onPointerMove={(event) => pressed.current && send({ type: "mouse", event: "move", ...point(event) })}
              onPointerUp={(event) => {
                if (!pressed.current) return;
                pressed.current = false;
                send({ type: "mouse", event: "up", ...point(event) });
              }}
              onPointerCancel={(event) => {
                if (!pressed.current) return;
                pressed.current = false;
                send({ type: "mouse", event: "up", ...point(event) });
              }}
              onWheel={(event) => send({ type: "wheel", dy: event.deltaY, ...point(event) })}
            />
            {!hasFrame && (
              <div className="absolute inset-0 grid place-items-center p-6 text-center">
                <StyledText desktopStyle="bodyDefaultRegular" className="text-white/70">
                  {error || (status === "closed" ? t("odd.lost", { name }) : t("odd.waiting", { name }))}
                </StyledText>
              </div>
            )}
          </div>
        </div>
      </div>
      {status === "live" && (
        <StyledText desktopStyle="captionRegular" className="border-t px-3 py-2 text-muted-foreground">
          {allowed ? (control ? t("odd.hintControl") : t("odd.hintView")) : t("odd.viewOnly")}
        </StyledText>
      )}
    </div>
  );
}
