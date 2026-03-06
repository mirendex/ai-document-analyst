"use client";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ChevronLeft, ChevronRight, FileX, ZoomIn, ZoomOut } from "lucide-react";
import { Document, Page, pdfjs } from "react-pdf";
import "react-pdf/dist/Page/TextLayer.css";
import "react-pdf/dist/Page/AnnotationLayer.css";
import { useStore } from "@/store/useStore";
import { Button } from "@/components/ui/Button";
import { cn } from "@/lib/cn";
import { getDocumentFileUrl, getSessionId } from "@/lib/api";

pdfjs.GlobalWorkerOptions.workerSrc = `https://unpkg.com/pdfjs-dist@${pdfjs.version}/build/pdf.worker.min.mjs`;

interface PreviewPanelProps {
  className?: string;
}

function escapeHtml(value: string) {
  return value
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;");
}

function escapeRegExp(value: string) {
  return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function buildHighlightPatterns(text: string) {
  const normalized = text.replace(/\s+/g, " ").trim();
  if (!normalized) return [];

  const fragments = new Set<string>();
  const words = normalized.split(" ").filter((word) => word.length > 2);

  if (normalized.length >= 18) {
    fragments.add(normalized.slice(0, 80));
  }

  for (let index = 0; index < words.length - 2; index += 1) {
    const fragment = words.slice(index, index + 3).join(" ");
    if (fragment.length >= 12) {
      fragments.add(fragment);
    }
    if (fragments.size >= 5) break;
  }

  return Array.from(fragments).map((fragment) => new RegExp(escapeRegExp(fragment), "ig"));
}

export function PreviewPanel({ className }: PreviewPanelProps) {
  const { previewDocId, documents, activeSource, setActiveSource } = useStore();
  const [numPages, setNumPages] = useState(0);
  const [currentPage, setCurrentPage] = useState(1);
  const [scale, setScale] = useState(1.0);
  const pageRefs = useRef<Record<number, HTMLDivElement | null>>({});

  const doc = documents.find((d) => d.id === previewDocId);
  const fileRequest = useMemo(
    () => {
      if (!previewDocId) return null;
      return {
        url: getDocumentFileUrl(previewDocId),
        httpHeaders: { "X-Session-ID": getSessionId() },
      };
    },
    [previewDocId],
  );
  const effectivePage =
    activeSource && activeSource.docId === previewDocId ? activeSource.page : currentPage;
  const highlightPatterns = useMemo(
    () => buildHighlightPatterns(activeSource?.text ?? ""),
    [activeSource?.text],
  );

  const scrollToPage = useCallback((pageNumber: number, behavior: ScrollBehavior = "smooth") => {
    pageRefs.current[pageNumber]?.scrollIntoView({ behavior, block: "start" });
  }, []);

  useEffect(() => {
    if (activeSource && activeSource.docId === previewDocId) {
      scrollToPage(activeSource.page);
    }
  }, [activeSource, previewDocId, scrollToPage]);

  const customTextRenderer = useCallback(
    ({ str }: { str: string }) => {
      if (!highlightPatterns.length || !str.trim()) {
        return escapeHtml(str);
      }

      let rendered = escapeHtml(str);

      for (const pattern of highlightPatterns) {
        rendered = rendered.replace(
          pattern,
          (match) => `<mark style="background:rgba(253,224,71,0.6);border-radius:2px">${match}</mark>`,
        );
      }

      return rendered;
    },
    [highlightPatterns],
  );

  const handlePageChange = (nextPage: number) => {
    const clampedPage = Math.min(Math.max(nextPage, 1), numPages || 1);
    setActiveSource(null);
    setCurrentPage(clampedPage);
    scrollToPage(clampedPage);
  };

  if (!previewDocId || !doc) {
    return (
      <aside className={cn("flex h-full min-h-0 w-full shrink-0 flex-col items-center justify-center bg-zinc-50 md:w-105 md:border-l md:border-zinc-200", className)}>
        <FileX className="mb-3 h-10 w-10 text-zinc-300" />
        <p className="text-sm text-zinc-400">Select a document to preview</p>
        <Button variant="outline" className="mt-4 md:hidden" onClick={() => useStore.getState().setMobileTab("files")}>
          Open files
        </Button>
      </aside>
    );
  }

  return (
    <aside className={cn("flex h-full min-h-0 w-full shrink-0 flex-col bg-zinc-50 md:w-105 md:border-l md:border-zinc-200", className)}>
      <div className="flex items-center gap-2 border-b border-zinc-200 bg-white px-3 py-2">
        <span className="flex-1 truncate text-xs font-medium text-zinc-700">{doc.filename}</span>
        <Button variant="ghost" size="icon" onClick={() => setScale((s) => Math.max(0.5, s - 0.1))}>
          <ZoomOut className="h-4 w-4" />
        </Button>
        <span className="text-xs text-zinc-500">{Math.round(scale * 100)}%</span>
        <Button variant="ghost" size="icon" onClick={() => setScale((s) => Math.min(2.5, s + 0.1))}>
          <ZoomIn className="h-4 w-4" />
        </Button>
        <Button variant="ghost" size="icon" onClick={() => handlePageChange(effectivePage - 1)} disabled={effectivePage <= 1}>
          <ChevronLeft className="h-4 w-4" />
        </Button>
        <span className="text-xs text-zinc-500">{effectivePage}/{numPages || 1}</span>
        <Button variant="ghost" size="icon" onClick={() => handlePageChange(effectivePage + 1)} disabled={effectivePage >= numPages}>
          <ChevronRight className="h-4 w-4" />
        </Button>
      </div>

      <div className="min-h-0 flex-1 overflow-auto p-2 pb-[calc(env(safe-area-inset-bottom)+0.5rem)] md:pb-2">
        {doc.filename.toLowerCase().endsWith(".pdf") ? (
          <Document
            file={fileRequest}
            onLoadSuccess={({ numPages: totalPages }) => {
              setNumPages(totalPages);
              window.requestAnimationFrame(() => {
                scrollToPage(Math.min(effectivePage, totalPages), "auto");
              });
            }}
            loading={<p className="p-4 text-xs text-zinc-400">Loading PDF...</p>}
            error={<p className="p-4 text-xs text-red-400">Failed to load PDF</p>}
            className="flex flex-col gap-4"
          >
            {Array.from({ length: numPages }, (_, index) => {
              const pageNumber = index + 1;
              return (
                <div
                  key={pageNumber}
                  ref={(node) => {
                    pageRefs.current[pageNumber] = node;
                  }}
                  className={cn(
                    "rounded-lg border border-transparent p-1 transition-colors",
                    effectivePage === pageNumber && "border-yellow-300 bg-yellow-50/40",
                  )}
                >
                  <Page
                    pageNumber={pageNumber}
                    scale={scale}
                    customTextRenderer={customTextRenderer}
                    className="mx-auto shadow-md"
                  />
                </div>
              );
            })}
          </Document>
        ) : (
          <div className="rounded-lg bg-white p-4 shadow">
            <p className="text-xs text-zinc-500">
              Preview is only available for PDF files. {doc.filename} was processed and indexed successfully.
            </p>
          </div>
        )}
      </div>
    </aside>
  );
}
