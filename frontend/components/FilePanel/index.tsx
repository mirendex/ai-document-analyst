"use client";
import { useCallback, useRef, useState } from "react";
import { FileText, Trash2, UploadCloud, X } from "lucide-react";
import { uploadFiles, deleteDocument, listDocuments } from "@/lib/api";
import { useStore } from "@/store/useStore";
import { Button } from "@/components/ui/Button";
import { cn } from "@/lib/cn";

export function FilePanel() {
  const { documents, setDocuments, addDocument, removeDocument, isUploading, setUploading, setPreviewDocId, previewDocId } = useStore();
  const [dragOver, setDragOver] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  const handleFiles = useCallback(
    async (files: FileList | null) => {
      if (!files || !files.length) return;
      setError(null);
      setUploading(true);
      try {
        const uploaded = await uploadFiles(Array.from(files));
        for (const doc of uploaded) addDocument(doc);
      } catch (e: unknown) {
        setError(e instanceof Error ? e.message : "Upload failed");
      } finally {
        setUploading(false);
      }
    },
    [addDocument, setUploading],
  );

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
      removeDocument(id);
      if (previewDocId === id) setPreviewDocId(null);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "Delete failed");
    }
  };

  return (
    <aside className="flex h-full w-64 shrink-0 flex-col border-r border-zinc-200 bg-white">
      <div className="flex items-center justify-between border-b border-zinc-200 px-4 py-3">
        <span className="text-sm font-semibold text-zinc-800">Documents</span>
        <span className="text-xs text-zinc-500">{documents.length}/5</span>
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
          <p className="text-[10px] text-zinc-400">PDF, DOCX, TXT · max 50 MB</p>
        </div>

        <input
          ref={inputRef}
          type="file"
          multiple
          accept=".pdf,.docx,.txt"
          className="hidden"
          onChange={(e) => handleFiles(e.target.files)}
        />

        {error && (
          <div className="flex items-start gap-2 rounded-md bg-red-50 px-3 py-2 text-xs text-red-600">
            <span className="flex-1">{error}</span>
            <button onClick={() => setError(null)}><X className="h-3 w-3" /></button>
          </div>
        )}
      </div>

      <div className="flex-1 overflow-y-auto px-3 pb-3">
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
              onClick={() => setPreviewDocId(doc.id)}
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
    </aside>
  );
}
