"use client";
import { useEffect, useRef, useState } from "react";
import dynamic from "next/dynamic";
import { Files, MessageSquareText, FileSearch } from "lucide-react";
import { FilePanel } from "@/components/FilePanel";
import { ChatPanel } from "@/components/ChatPanel";
import { useStore } from "@/store/useStore";
import { cn } from "@/lib/cn";
import { fetchClientConfig } from "@/lib/config";

const PreviewPanel = dynamic(
  () => import("@/components/PreviewPanel").then((m) => m.PreviewPanel),
  { ssr: false },
);

export default function Home() {
  const { mobileTab, setMobileTab, model, setModel, config, applyConfig, documents } =
    useStore();
  const [previewWidth, setPreviewWidth] = useState(420);
  const resizeStateRef = useRef<{ startX: number; startWidth: number } | null>(null);

  useEffect(() => {
    const controller = new AbortController();

    fetchClientConfig(controller.signal)
      .then(applyConfig)
      .catch(() => {
        // Leaves the empty config in place: the picker stays hidden and limits
        // are enforced by the server regardless.
      });

    return () => controller.abort();
  }, [applyConfig]);

  useEffect(() => {
    const handlePointerMove = (event: PointerEvent) => {
      const resizeState = resizeStateRef.current;
      if (!resizeState) return;

      const nextWidth = resizeState.startWidth + (resizeState.startX - event.clientX);
      setPreviewWidth(Math.min(960, Math.max(320, nextWidth)));
    };

    const handlePointerUp = () => {
      resizeStateRef.current = null;
      document.body.style.removeProperty("cursor");
      document.body.style.removeProperty("user-select");
    };

    window.addEventListener("pointermove", handlePointerMove);
    window.addEventListener("pointerup", handlePointerUp);

    return () => {
      window.removeEventListener("pointermove", handlePointerMove);
      window.removeEventListener("pointerup", handlePointerUp);
    };
  }, []);

  const startPreviewResize = (event: React.PointerEvent<HTMLDivElement>) => {
    if (window.innerWidth < 768) return;

    resizeStateRef.current = {
      startX: event.clientX,
      startWidth: previewWidth,
    };

    document.body.style.cursor = "col-resize";
    document.body.style.userSelect = "none";
  };

  return (
    <div className="flex h-dvh flex-col overflow-hidden bg-white md:h-screen md:flex-row">
      <header className="border-b border-zinc-200 bg-white px-4 py-3 md:hidden">
        <div className="flex items-center justify-between gap-3">
          <div className="min-w-0">
            <h1 className="truncate text-sm font-semibold text-zinc-900">AI Document Analyst</h1>
            <p className="text-xs text-zinc-500">
              {documents.length === 0 ? "Upload files to start" : `${documents.length} document${documents.length === 1 ? "" : "s"} loaded`}
            </p>
          </div>

          {config.availableModels.length > 1 && (
            <select
              className="max-w-40 rounded-lg border border-zinc-300 bg-white px-2 py-1.5 text-xs text-zinc-700 outline-none"
              value={model}
              onChange={(e) => setModel(e.target.value)}
            >
              {config.availableModels.map((option) => (
                <option key={option.id} value={option.id}>
                  {option.label}
                </option>
              ))}
            </select>
          )}
        </div>
      </header>

      <FilePanel
        className={cn(
          "min-h-0 flex-1 md:h-full md:flex-none",
          mobileTab === "files" ? "flex" : "hidden md:flex",
        )}
      />
      <ChatPanel
        className={cn(
          "min-h-0 flex-1 md:h-full",
          mobileTab === "chat" ? "flex" : "hidden md:flex",
        )}
      />
      <div
        className={cn(
          "relative min-h-0 flex-1 md:h-full md:flex-none",
          mobileTab === "preview" ? "flex" : "hidden md:flex",
        )}
        style={{ width: `min(100%, ${previewWidth}px)` }}
      >
        <div
          role="separator"
          aria-orientation="vertical"
          aria-label="Resize preview panel"
          onPointerDown={startPreviewResize}
          className="absolute inset-y-0 left-0 z-10 hidden w-3 -translate-x-1/2 cursor-col-resize md:block"
        >
          <div className="absolute inset-y-0 left-1/2 w-px -translate-x-1/2 bg-zinc-200 transition-colors hover:bg-zinc-400" />
        </div>

        <PreviewPanel className="min-h-0 flex-1 md:h-full" />
      </div>

      <nav className="grid grid-cols-3 border-t border-zinc-200 bg-white md:hidden">
        {[
          { key: "files", label: "Files", icon: Files },
          { key: "chat", label: "Chat", icon: MessageSquareText },
          { key: "preview", label: "Document", icon: FileSearch },
        ].map((item) => {
          const Icon = item.icon;
          const active = mobileTab === item.key;
          return (
            <button
              key={item.key}
              type="button"
              onClick={() => setMobileTab(item.key as "files" | "chat" | "preview")}
              className={cn(
                "flex flex-col items-center gap-1 px-3 py-2 text-xs transition-colors",
                active ? "text-zinc-900" : "text-zinc-500",
              )}
            >
              <Icon className="h-4 w-4" />
              <span>{item.label}</span>
            </button>
          );
        })}
      </nav>
    </div>
  );
}