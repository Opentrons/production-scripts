import { Artifact, ArtifactAction, ArtifactActions, ArtifactClose, ArtifactContent, ArtifactDescription, ArtifactHeader, ArtifactTitle } from "@/components/ai-elements/artifact";
import { MessageResponse } from "@/components/ai-elements/message";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { Shimmer } from "@/components/ai-elements/shimmer";
import { cn } from "@/lib/utils";
import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { CheckIcon, CopyIcon, DownloadIcon, FileCodeIcon, FileTextIcon } from "lucide-react";
import { useRef, useState } from "react";
import { api } from "../lib/api";
import type { ArtifactRef } from "../lib/types";

const LANGUAGE: Record<string, string> = { py: "python", json: "json" };

function extension(filename: string): string {
  return filename.includes(".") ? filename.split(".").pop()!.toLowerCase() : "";
}

function kind(artifact: ArtifactRef, fileLabel: string, documentLabel: string): string {
  return artifact.filename ? fileLabel : documentLabel;
}

function asCodeBlock(source: string, filename: string): string {
  const longest = Math.max(2, ...(source.match(/`+/g) || []).map((run) => run.length));
  const fence = "`".repeat(longest + 1);
  return `${fence}${LANGUAGE[extension(filename)] || ""}\n${source}\n${fence}`;
}

export function ArtifactCard({ artifact, active, onOpen }: { artifact: ArtifactRef; active: boolean; onOpen: (artifact: ArtifactRef) => void }) {
  const { t } = useTranslation();
  const Icon = artifact.filename ? FileCodeIcon : FileTextIcon;
  const label = kind(
    artifact,
    t("artifact.file", { ext: (artifact.filename ? extension(artifact.filename).toUpperCase() : "") || "TXT" }),
    t("artifact.document"),
  );
  return (
    <button
      type="button"
      aria-pressed={active}
      onClick={() => onOpen(artifact)}
      className={cn(
        "flex w-full max-w-sm items-center gap-3 rounded-lg border bg-card px-3 py-2.5 text-left transition-colors hover:bg-muted/50",
        active && "bg-muted/50",
      )}
    >
      <span className="flex size-9 shrink-0 items-center justify-center rounded-md bg-muted text-muted-foreground">
        <Icon className="size-4" />
      </span>
      <span className="min-w-0">
        <span className="block truncate text-[14px] font-medium">{artifact.title}</span>
        <span className="block text-[12px] text-muted-foreground">{label}</span>
      </span>
    </button>
  );
}

// PDF = the browser's print-to-PDF on the rendered document, so tables, headings and fonts match the panel.
// A hidden iframe carries the page's stylesheets and only the document, so nothing else on the page is printed.
async function printAsPdf(title: string, source: HTMLElement) {
  const frame = document.createElement("iframe");
  frame.setAttribute("aria-hidden", "true");
  frame.style.cssText = "position:fixed;right:0;bottom:0;width:0;height:0;border:0";
  document.body.append(frame);
  const printDoc = frame.contentDocument;
  if (!printDoc || !frame.contentWindow) return frame.remove();
  printDoc.title = title;
  const loading: Promise<unknown>[] = [];
  document.querySelectorAll<HTMLElement>('link[rel="stylesheet"], style').forEach((node) => {
    const copy = node.cloneNode(true) as HTMLElement;
    if (copy instanceof HTMLLinkElement) {
      loading.push(
        new Promise((done) => {
          copy.onload = done;
          copy.onerror = done;
        }),
      );
    }
    printDoc.head.append(copy);
  });
  const body = source.cloneNode(true) as HTMLElement;
  body.querySelectorAll("button").forEach((button) => button.remove());
  printDoc.body.style.cssText = "margin:0;padding:24px;background:#fff;color:#111";
  printDoc.body.append(body);
  await Promise.all(loading);
  frame.contentWindow.addEventListener("afterprint", () => frame.remove());
  frame.contentWindow.print();
}

export function ArtifactPanel({ artifact, onClose }: { artifact: ArtifactRef; onClose: () => void }) {
  const { t } = useTranslation();
  const doc = useQuery({ queryKey: ["artifact", artifact.id], queryFn: () => api.artifact(artifact.id) });
  const [copied, setCopied] = useState(false);
  const content = useRef<HTMLDivElement>(null);
  const filename = artifact.filename || doc.data?.filename;

  async function copy() {
    if (!doc.data) return;
    await navigator.clipboard.writeText(doc.data.content);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  }

  return (
    <Artifact className="h-full" onKeyDown={(event) => event.key === "Escape" && onClose()}>
      <ArtifactHeader>
        <div className="min-w-0">
          <ArtifactTitle>{artifact.title}</ArtifactTitle>
          <ArtifactDescription className="text-[12px]">{filename || kind(artifact, t("artifact.file", { ext: (filename ? extension(filename).toUpperCase() : "") || "TXT" }), t("artifact.document"))}</ArtifactDescription>
        </div>
        <ArtifactActions>
          <ArtifactAction tooltip={copied ? t("common.copied") : t("common.copy")} icon={copied ? CheckIcon : CopyIcon} disabled={!doc.data} onClick={() => void copy()} />
          {filename ? (
            <ArtifactAction tooltip={t("artifact.downloadName", { filename })} icon={DownloadIcon} disabled={!doc.data} onClick={() => window.location.assign(api.artifactDownloadUrl(artifact.id))} />
          ) : (
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <ArtifactAction tooltip={t("common.download")} icon={DownloadIcon} disabled={!doc.data} />
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end">
              <DropdownMenuItem onSelect={() => window.location.assign(api.artifactDownloadUrl(artifact.id))}>{t("artifact.markdown")}</DropdownMenuItem>
              <DropdownMenuItem onSelect={() => content.current && void printAsPdf(artifact.title, content.current)}>{t("artifact.pdf")}</DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
          )}
          <ArtifactClose onClick={onClose} />
        </ArtifactActions>
      </ArtifactHeader>
      <ArtifactContent>
        {doc.isLoading && <Shimmer>{t("common.loading")}</Shimmer>}
        {doc.isError && <p className="text-[13px] text-muted-foreground">{t("artifact.couldNotLoad")}</p>}
        {doc.data && (
          <div ref={content}>
            {filename ? (
              <MessageResponse codeBlockMaxHeight={0} controls={{ code: false }}>{asCodeBlock(doc.data.content, filename)}</MessageResponse>
            ) : (
              <MessageResponse>{doc.data.content}</MessageResponse>
            )}
          </div>
        )}
      </ArtifactContent>
    </Artifact>
  );
}
