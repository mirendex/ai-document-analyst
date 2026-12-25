"use client";
import { useEffect, useRef, useState } from "react";
import { Send, Trash2, Bot, User, ChevronDown, ChevronRight } from "lucide-react";
import { streamChat } from "@/lib/api";
import { useStore } from "@/store/useStore";
import { Button } from "@/components/ui/Button";
import { cn } from "@/lib/cn";
import { Document, Source } from "@/lib/types";
import { Markdown } from "./Markdown";

interface ChatPanelProps {
  className?: string;
}

/** By id: two uploaded files can have the same name. */
function findSourceDocument(source: Source, documents: Document[]) {
  return documents.find((d) =>
    source.doc_id ? d.id === source.doc_id : d.filename === source.file,
  );
}

export function ChatPanel({ className }: ChatPanelProps) {
  const {
    messages,
    model,
    isChatLoading,
    documents,
    config,
    setModel,
    addMessage,
    updateLastMessage,
    setChatLoading,
    clearChat,
    setPreviewDocId,
    setActiveSource,
    setMobileTab,
  } = useStore();
  const [input, setInput] = useState("");
  const [expandedSources, setExpandedSources] = useState<Set<string>>(new Set());
  const bottomRef = useRef<HTMLDivElement>(null);
  const abortRef = useRef<(() => void) | null>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  useEffect(() => () => abortRef.current?.(), []);

  const sendMessage = () => {
    const q = input.trim();
    if (!q || isChatLoading) return;
    if (documents.length === 0) return;

    setInput("");
    setMobileTab("chat");
    const userMsgId = crypto.randomUUID();
    const asstMsgId = crypto.randomUUID();
    addMessage({ id: userMsgId, role: "user", content: q });
    addMessage({ id: asstMsgId, role: "assistant", content: "", isStreaming: true });
    setChatLoading(true);

    let content = "";
    abortRef.current = streamChat(
      q,
      model,
      (token) => {
        content += token;
        updateLastMessage({ content, isStreaming: true });
      },
      (sources) => {
        updateLastMessage({ sources });
      },
      () => {
        updateLastMessage({ isStreaming: false });
        setChatLoading(false);
        abortRef.current = null;
      },
      (err) => {
        updateLastMessage({ content: `Error: ${err}`, isStreaming: false });
        setChatLoading(false);
        abortRef.current = null;
      },
    );
  };

  const handleSourceClick = (source: Source) => {
    const doc = findSourceDocument(source, documents);
    if (doc) {
      setPreviewDocId(doc.id);
      setActiveSource({ docId: doc.id, filename: source.file, page: source.page, text: source.text });
      setMobileTab("preview");
    }
  };

  const toggleSources = (msgId: string) => {
    setExpandedSources((prev) => {
      const next = new Set(prev);
      if (next.has(msgId)) {
        next.delete(msgId);
      } else {
        next.add(msgId);
      }
      return next;
    });
  };

  return (
    <div className={cn("flex h-full flex-1 flex-col overflow-hidden", className)}>
      <header className="hidden items-center justify-between border-b border-zinc-200 bg-white px-4 py-2 md:flex">
        <h1 className="text-sm font-semibold text-zinc-800">AI Document Analyst</h1>
        <div className="flex items-center gap-2">
          {config.availableModels.length > 1 && (
            <select
              className="rounded border border-zinc-300 bg-white px-2 py-1 text-xs text-zinc-700 focus:outline-none"
              value={model}
              onChange={(e) => setModel(e.target.value)}
            >
              {config.availableModels.map((m) => (
                <option key={m.id} value={m.id}>{m.label}</option>
              ))}
            </select>
          )}
          <Button variant="ghost" size="icon" onClick={clearChat} title="Clear chat">
            <Trash2 className="h-4 w-4 text-zinc-500" />
          </Button>
        </div>
      </header>

      <div className="min-h-0 flex-1 overflow-y-auto px-4 py-4">
        {messages.length === 0 && (
          <div className="flex h-full flex-col items-center justify-center text-center">
            <Bot className="mb-3 h-10 w-10 text-zinc-300" />
            <p className="text-sm text-zinc-500">
              {documents.length === 0
                ? "Upload documents to start chatting"
                : "Ask a question about your documents"}
            </p>
          </div>
        )}

        <div className="flex flex-col gap-4">
          {messages.map((msg) => (
            <div key={msg.id} className={cn("flex gap-3", msg.role === "user" && "flex-row-reverse")}>
              <div className={cn("flex h-7 w-7 shrink-0 items-center justify-center rounded-full text-white",
                msg.role === "user" ? "bg-zinc-800" : "bg-zinc-500")}>
                {msg.role === "user" ? <User className="h-4 w-4" /> : <Bot className="h-4 w-4" />}
              </div>

              <div className={cn("flex max-w-[80%] flex-col gap-1", msg.role === "user" && "items-end")}>
                <div className={cn(
                  "rounded-2xl px-4 py-2.5 text-sm",
                  msg.role === "user"
                    ? "bg-zinc-900 text-white"
                    : "bg-zinc-100 text-zinc-800",
                )}>
                  {msg.content ? (
                    msg.role === "assistant" ? (
                      <Markdown content={msg.content} />
                    ) : (
                      <span className="whitespace-pre-wrap">{msg.content}</span>
                    )
                  ) : (
                    msg.isStreaming && <span className="animate-pulse">●●●</span>
                  )}
                </div>

                {msg.sources && msg.sources.length > 0 && (
                  <div className="mt-1 w-full">
                    <button
                      onClick={() => toggleSources(msg.id)}
                      className="flex items-center gap-1 text-xs text-zinc-500 hover:text-zinc-700"
                    >
                      {expandedSources.has(msg.id) ? <ChevronDown className="h-3 w-3" /> : <ChevronRight className="h-3 w-3" />}
                      Sources ({msg.sources.length})
                    </button>

                    {expandedSources.has(msg.id) && (
                      <div className="mt-1 flex flex-col gap-1">
                        {msg.sources.map((src, i) => {
                          const docAvailable = Boolean(findSourceDocument(src, documents));
                          return (
                            <button
                              key={i}
                              onClick={() => handleSourceClick(src)}
                              disabled={!docAvailable}
                              title={docAvailable ? undefined : "This document was removed from the session"}
                              className={cn(
                                "rounded-lg border border-zinc-200 bg-white px-3 py-2 text-left text-xs transition-colors",
                                docAvailable
                                  ? "hover:border-zinc-400 hover:bg-zinc-50"
                                  : "cursor-not-allowed opacity-50",
                              )}
                            >
                              <div className="font-medium text-zinc-700">
                                {src.file}, p. {src.page}
                                {!docAvailable && " (removed)"}
                              </div>
                              <div className="mt-0.5 line-clamp-2 text-zinc-500">{src.text}</div>
                            </button>
                          );
                        })}
                      </div>
                    )}
                  </div>
                )}
              </div>
            </div>
          ))}
          <div ref={bottomRef} />
        </div>
      </div>

      <div className="border-t border-zinc-200 bg-white p-3 pb-[calc(env(safe-area-inset-bottom)+0.75rem)] md:pb-3">
        <div className="flex items-center gap-2 rounded-xl border border-zinc-300 bg-zinc-50 px-3 py-2 focus-within:border-zinc-500">
          <textarea
            className="block h-8 min-h-8 flex-1 resize-none overflow-y-auto bg-transparent py-0 text-sm leading-8 text-zinc-800 placeholder-zinc-400 outline-none"
            placeholder={documents.length === 0 ? "Upload documents first..." : "Ask a question..."}
            rows={1}
            value={input}
            disabled={documents.length === 0 || isChatLoading}
            onChange={(e) => {
              setInput(e.target.value);
              e.target.style.height = "auto";
              e.target.style.height = Math.max(32, Math.min(e.target.scrollHeight, 120)) + "px";
            }}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                sendMessage();
              }
            }}
          />
          <Button
            size="icon"
            className="shrink-0 self-center"
            onClick={sendMessage}
            disabled={!input.trim() || isChatLoading || documents.length === 0}
          >
            <Send className="h-4 w-4" />
          </Button>
        </div>
      </div>
    </div>
  );
}
