"use client";
import dynamic from "next/dynamic";
import { FilePanel } from "@/components/FilePanel";
import { ChatPanel } from "@/components/ChatPanel";

const PreviewPanel = dynamic(
  () => import("@/components/PreviewPanel").then((m) => m.PreviewPanel),
  { ssr: false },
);

export default function Home() {
  return (
    <div className="flex h-screen overflow-hidden bg-white">
      <FilePanel />
      <ChatPanel />
      <PreviewPanel />
    </div>
  );
}