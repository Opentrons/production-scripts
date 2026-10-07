import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

export function useLiveFeed(enabled: boolean) {
  const client = useQueryClient();
  const [connected, setConnected] = useState<"idle" | "open" | "down">("idle");
  const [heartbeat, setHeartbeat] = useState<string | null>(null);

  useEffect(() => {
    if (!enabled) return;
    const source = new EventSource("/api/live");
    source.onopen = () => setConnected("open");
    source.onerror = () => setConnected((state) => (state === "open" ? "down" : state));
    source.addEventListener("fleet", (event) => {
      client.setQueryData(["fleet"], JSON.parse((event as MessageEvent).data));
    });
    source.addEventListener("agents", (event) => {
      client.setQueryData(["agents-live"], JSON.parse((event as MessageEvent).data));
    });
    source.addEventListener("approvals", (event) => {
      client.setQueryData(["approvals"], JSON.parse((event as MessageEvent).data));
    });
    source.addEventListener("heartbeat", (event) => {
      const body = JSON.parse((event as MessageEvent).data) as { t?: string };
      setHeartbeat(body.t || new Date().toISOString());
      setConnected("open");
    });
    return () => source.close();
  }, [client, enabled]);

  return { connected, heartbeat };
}
