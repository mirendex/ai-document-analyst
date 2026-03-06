"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { ChevronLeft, ChevronRight, FileX, ZoomIn, ZoomOut } from "lucide-react";
import { Document, Page, pdfjs } from "react-pdf";
import "react-pdf/dist/Page/TextLayer.css";
import "react-pdf/dist/Page/AnnotationLayer.css";
import { useStore } from "@/store/useStore";
import { Button } from "@/components/ui/Button";
import { getDocumentFileUrl } from "@/lib/api";

pdfjs.GlobalWorkerOptions.workerSrc = new URL(
  "pdfjs-dist/build/pdf.worker.min.mjs",
  import.meta.url,
).toString();

export function PreviewPanel() {
  const { previewDocId, documents, activeSource } = useStore();
  const [numPages, setNumPages] = useState(0);
  const [currentPage, setCurrentPage] = useState(1);
  const [scale, setScale] = useState(1.0);

  const doc = documents.find((d) => d.id === previewDocId);
  const fileUrl = doc ? getDocumentFileUrl(doc.id) : null;

  useEffect(() => {
    if (activeSource && activeSource.docId === previewDocId) {
      setCurrentPage(activeSource.page);
    }
  }, [activeSource, previewDocId]);

  const customTextRenderer = useCallback(
    ({ str }: { str: string }) => {
      if (!activeSource || !str) return str;
      const needle = activeSource.text.slice(0, 60).toLowerCase();
      if (str.toLowerCase().includes(needle.slice(0, 20))) {
        return `<mark style="background:rgba(253,224,71,0.6);border-radius:2px">${str}</mark>`;
      }
      return str;
    },
    [activeSource],
  );

  if (!previewDocId || !doc) {
    return (
      <aside className="flex h-full w-[420px] shrink-0 flex-col items-center justify-center border-l border-zinc-200 bg-zinc-50">
        <FileX className="mb-3 h-10 w-10 text-zinc-300" />
        <p className="text-sm text-zinc-400">Select a document to preview</p>
      </aside>
    );
  }

  return (
    <aside className="flex h-full w-[420px] shrink-0 flex-col border-l border-zinc-200 bg-zinc-50">
      {/* Toolbar */}
      <div className="flex items-center gap-2 border-b border-zinc-200 bg-white px-3 py-2">
        <span className="flex-1 truncate text-xs font-medium text-zinc-700">{doc.filename}</span>
        <Button variant="ghost" size="icon" onClick={() => setScale((s) => Math.max(0.5, s - 0.1))}>
          <ZoomOut className="h-4 w-4" />
        </Button>
        <span className="text-xs text-zinc-500">{Math.round(scale * 100)}%</span>
        <Button variant="ghost" size="icon" onClick={() => setScale((s) => Math.min(2.5, s + 0.1))}>
          <ZoomIn className="h-4 w-4" />
        </Button>
        <Button variant="ghost" size="icon" onClick={() => setCurrentPage((p) => Math.max(1, p - 1))} disabled={currentPage <= 1}>
          <ChevronLeft className="h-4 w-4" />
        </Button>
        <span className="text-xs text-zinc-500">{currentPage}/{numPages}</span>
        <Button variant="ghost" size="icon" onClick={() => setCurrentPage((p) => Math.min(numPages, p + 1))} disabled={currentPage >= numPages}>
          <ChevronRight className="h-4 w-4" />
        </Button>
      </div>

      {/* PDF Viewer */}
      <div className="flex-1 overflow-auto p-2">
        {doc.filename.toLowerCase().endsWith(".pdf") ? (
          <Document
            file={fileUrl}
            onLoadSuccess={({ numPages }) => setNumPages(numPages)}
            loading={<p className="p-4 text-xs text-zinc-400">Loading PDF...</p>}
            error={<p className="p-4 text-xs text-red-400">Failed to load PDF</p>}
          >
            <Page
              pageNumber={currentPage}
              scale={scale}
              customTextRenderer={customTextRenderer}
              className="shadow-md"
            />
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
