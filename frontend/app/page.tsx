"use client";
import dynamic from "next/dynamic";
import { Files, MessageSquareText, FileSearch } from "lucide-react";
import { FilePanel } from "@/components/FilePanel";
import { ChatPanel } from "@/components/ChatPanel";
import { useStore } from "@/store/useStore";
import { cn } from "@/lib/cn";
import { AVAILABLE_MODELS } from "@/lib/config";

const PreviewPanel = dynamic(
  () => import("@/components/PreviewPanel").then((m) => m.PreviewPanel),
  { ssr: false },
);

export default function Home() {
  const { mobileTab, setMobileTab, model, setModel, documents } = useStore();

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

          <select
            className="max-w-40 rounded-lg border border-zinc-300 bg-white px-2 py-1.5 text-xs text-zinc-700 outline-none"
            value={model}
            onChange={(e) => setModel(e.target.value)}
          >
            {AVAILABLE_MODELS.map((option) => (
              <option key={option.id} value={option.id}>
                {option.label}
              </option>
            ))}
          </select>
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
      <PreviewPanel
        className={cn(
          "min-h-0 flex-1 md:h-full md:flex-none",
          mobileTab === "preview" ? "flex" : "hidden md:flex",
        )}
      />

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