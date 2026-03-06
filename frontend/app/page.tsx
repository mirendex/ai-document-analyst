"use client";
import dynamic from "next/dynamic";
import { Files, MessageSquareText, FileSearch } from "lucide-react";
import { FilePanel } from "@/components/FilePanel";
import { ChatPanel } from "@/components/ChatPanel";
import { useStore } from "@/store/useStore";
import { cn } from "@/lib/cn";

const PreviewPanel = dynamic(
  () => import("@/components/PreviewPanel").then((m) => m.PreviewPanel),
  { ssr: false },
);

export default function Home() {
  const { mobileTab, setMobileTab } = useStore();

  return (
    <div className="flex h-dvh flex-col overflow-hidden bg-white md:h-screen md:flex-row">
      <FilePanel
        className={cn(
          "h-full md:flex",
          mobileTab === "files" ? "flex" : "hidden md:flex",
        )}
      />
      <ChatPanel
        className={cn(
          "h-full flex-1 md:flex",
          mobileTab === "chat" ? "flex" : "hidden md:flex",
        )}
      />
      <PreviewPanel
        className={cn(
          "h-full md:flex",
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