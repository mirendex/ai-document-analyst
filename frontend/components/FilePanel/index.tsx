"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { FileText, Trash2, UploadCloud, X } from "lucide-react";
import { uploadFiles, deleteDocument, listDocuments, clearSession } from "@/lib/api";
import { useStore } from "@/store/useStore";
import { Button } from "@/components/ui/Button";
import { cn } from "@/lib/cn";
const STAGES = ["Parsing text", "Chunking", "Generating embeddings"];

// A 15-page excerpt (chapters 1-2) of the handbook: it indexes in seconds,
// while the full 356-page sample.pdf stays for backend/evals/retrieval_eval.py.
const SAMPLE_FILE = {
  path: "/samples/sample-short.pdf",
  name: "nasa-se-handbook-ch1-2.pdf",
  type: "application/pdf",
};

interface FilePanelProps {
  className?: string;
}

export function FilePanel({ className }: FilePanelProps) {
  const {
    documents,
    setDocuments,
    addDocument,
    removeDocument,
    isUploading,
    setUploading,
    setPreviewDocId,
    previewDocId,
    clearAll,
    setMobileTab,
    config,
  } = useStore();
  const [dragOver, setDragOver] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [stageIndex, setStageIndex] = useState<number | null>(null);
  const [elapsed, setElapsed] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    let active = true;

    const loadDocuments = async () => {
      try {
        const docs = await listDocuments();
        if (!active) return;
        setDocuments(docs);
        const currentPreviewDocId = useStore.getState().previewDocId;
        const hasCurrentPreview = docs.some((doc) => doc.id === currentPreviewDocId);
        if (docs.length > 0 && !hasCurrentPreview) {
          setPreviewDocId(docs[0].id);
        }
      } catch {
        if (active) {
          setDocuments([]);
        }
      }
    };

    void loadDocuments();

    return () => {
      active = false;
    };
  }, [setDocuments, setPreviewDocId]);

  useEffect(() => {
    if (!isUploading) {
      setStageIndex(null);
      setElapsed(0);
      return;
    }

    setStageIndex(0);
    setElapsed(0);

    const stageTimer = window.setInterval(() => {
      setStageIndex((current) =>
        current === null ? 0 : Math.min(current + 1, STAGES.length - 1),
      );
    }, 900);
    const elapsedTimer = window.setInterval(() => setElapsed((s) => s + 1), 1000);

    return () => {
      window.clearInterval(stageTimer);
      window.clearInterval(elapsedTimer);
    };
  }, [isUploading]);

  const handleFiles = useCallback(
    async (files: FileList | File[] | null) => {
      if (!files || !files.length) return;
      setError(null);
      setUploading(true);
      try {
        const uploaded = await uploadFiles(Array.from(files));
        for (const doc of uploaded) addDocument(doc);
        if (uploaded[0]) {
          setPreviewDocId(uploaded[0].id);
          setMobileTab("preview");
        }
      } catch (e: unknown) {
        setError(e instanceof Error ? e.message : "Upload failed");
      } finally {
        setUploading(false);
      }
    },
    [addDocument, setMobileTab, setPreviewDocId, setUploading],
  );

  const loadSample = useCallback(async () => {
    setError(null);
    try {
      const response = await fetch(SAMPLE_FILE.path);
      if (!response.ok) throw new Error("Sample document is unavailable");
      const blob = await response.blob();
      const file = new File([blob], SAMPLE_FILE.name, { type: SAMPLE_FILE.type });
      await handleFiles([file]);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "Could not load the sample");
    }
  }, [handleFiles]);

  const onDrop = useCallback(
    (e: React.DragEvent) => {
      e.preventDefault();
      setDragOver(false);
      handleFiles(e.dataTransfer.files);
    },
    [handleFiles],
  );

  const handleDelete = async (id: string) => {
    try {
      await deleteDocument(id);
      const remainingDocuments = documents.filter((doc) => doc.id !== id);
      removeDocument(id);
      const previewDocId = useStore.getState().previewDocId;
      if (previewDocId === id) {
        setPreviewDocId(remainingDocuments[0]?.id ?? null);
      }
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "Delete failed");
    }
  };

  const handleClearSession = async () => {
    try {
      await clearSession();
      clearAll();
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "Session reset failed");
    }
  };

  return (
    <aside className={cn("flex h-full min-h-0 w-full shrink-0 flex-col bg-white md:w-64 md:border-r md:border-zinc-200", className)}>
      <div className="flex items-center justify-between border-b border-zinc-200 px-4 py-3">
        <span className="text-sm font-semibold text-zinc-800">Documents</span>
        <span className="text-xs text-zinc-500">
          {documents.length}
          {config.maxFilesPerSession > 0 && `/${config.maxFilesPerSession}`}
        </span>
      </div>

      <div className="flex flex-col gap-3 p-3">
        <div
          className={cn(
            "flex cursor-pointer flex-col items-center justify-center gap-2 rounded-lg border-2 border-dashed p-6 transition-colors",
            dragOver
              ? "border-zinc-500 bg-zinc-50"
              : "border-zinc-300 hover:border-zinc-400",
            isUploading && "pointer-events-none opacity-50",
          )}
          onClick={() => inputRef.current?.click()}
          onDragOver={(e) => { e.preventDefault(); setDragOver(true); }}
          onDragLeave={() => setDragOver(false)}
          onDrop={onDrop}
          role="button"
          tabIndex={0}
          onKeyDown={(e) => e.key === "Enter" && inputRef.current?.click()}
        >
          <UploadCloud className="h-8 w-8 text-zinc-400" />
          <p className="text-center text-xs text-zinc-500">
            {isUploading ? "Uploading..." : "Drop files here or click to browse"}
          </p>
          <p className="text-[10px] text-zinc-400">
            PDF, DOCX, TXT
            {config.maxFileSizeMb > 0 && ` · max ${config.maxFileSizeMb} MB`}
          </p>
        </div>

        {documents.length === 0 && !isUploading && (
          <button
            type="button"
            onClick={loadSample}
            className="rounded-lg border border-zinc-300 px-3 py-2 text-xs font-medium text-zinc-700 transition-colors hover:border-zinc-400 hover:bg-zinc-50"
          >
            No file handy? Try a sample document
          </button>
        )}

        <input
          ref={inputRef}
          type="file"
          multiple
          accept=".pdf,.docx,.txt"
          className="hidden"
          onChange={(e) => {
            // Copy the list before resetting the input: on some mobile browsers the
            // FileList is live and empties once the input is cleared.
            const picked = e.target.files ? Array.from(e.target.files) : null;
            e.target.value = "";
            void handleFiles(picked);
          }}
        />

        {isUploading && stageIndex !== null && (
          <div className="rounded-lg border border-zinc-200 bg-zinc-50 p-3">
            <div className="h-2 overflow-hidden rounded-full bg-zinc-200">
              <div className="h-full w-full animate-pulse rounded-full bg-zinc-900" />
            </div>
            <div className="mt-3 flex flex-col gap-2 text-xs text-zinc-500">
              {STAGES.map((stage, index) => (
                <div key={stage} className="flex items-center gap-2">
                  <span
                    className={cn(
                      "h-2 w-2 rounded-full",
                      index <= stageIndex ? "bg-zinc-900" : "bg-zinc-300",
                    )}
                  />
                  <span className={index === stageIndex ? "text-zinc-900" : undefined}>
                    {stage}
                  </span>
                </div>
              ))}
            </div>
            <p className="mt-3 text-[10px] text-zinc-400">
              {elapsed}s elapsed. Large documents can take a minute or two,
              please keep this tab open.
            </p>
          </div>
        )}

        {error && (
          <div className="flex items-start gap-2 rounded-md bg-red-50 px-3 py-2 text-xs text-red-600">
            <span className="flex-1">{error}</span>
            <button onClick={() => setError(null)}><X className="h-3 w-3" /></button>
          </div>
        )}
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto px-3 pb-3">
        {documents.length === 0 && (
          <p className="mt-4 text-center text-xs text-zinc-400">No documents yet</p>
        )}
        <ul className="flex flex-col gap-1">
          {documents.map((doc) => (
            <li
              key={doc.id}
              className={cn(
                "group flex cursor-pointer items-start gap-2 rounded-md px-2 py-2 hover:bg-zinc-50",
                previewDocId === doc.id && "bg-zinc-100",
              )}
              onClick={() => {
                setPreviewDocId(doc.id);
                setMobileTab("preview");
              }}
            >
              <FileText className="mt-0.5 h-4 w-4 shrink-0 text-zinc-400" />
              <div className="min-w-0 flex-1">
                <p className="truncate text-xs font-medium text-zinc-800">{doc.filename}</p>
                <p className="text-[10px] text-zinc-400">
                  {doc.page_count} {doc.page_count === 1 ? "page" : "pages"} · {doc.chunk_count} chunks
                </p>
              </div>
              <button
                className="ml-1 shrink-0 opacity-0 transition-opacity group-hover:opacity-100"
                onClick={(e) => { e.stopPropagation(); handleDelete(doc.id); }}
                title="Delete"
              >
                <Trash2 className="h-3.5 w-3.5 text-red-400 hover:text-red-600" />
              </button>
            </li>
          ))}
        </ul>
      </div>

      <div className="border-t border-zinc-200 p-3 pb-[calc(env(safe-area-inset-bottom)+0.75rem)] md:pb-3">
        <Button
          variant="outline"
          className="w-full"
          onClick={handleClearSession}
          disabled={documents.length === 0}
        >
          Clear session
        </Button>
      </div>
    </aside>
  );
}
