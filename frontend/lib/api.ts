import { Document, DocumentPreviewResponse, Source } from "./types";

import { BACKEND_URL } from "./config";

export function getSessionId(): string {
  if (typeof window === "undefined") return "";
  let id = sessionStorage.getItem("session_id");
  if (!id) {
    id = crypto.randomUUID();
    sessionStorage.setItem("session_id", id);
  }
  return id;
}

function headers(): Record<string, string> {
  return { "X-Session-ID": getSessionId() };
}

export function getSessionHeaders(): Record<string, string> {
  return headers();
}

export async function uploadFiles(files: File[]): Promise<Document[]> {
  const form = new FormData();
  for (const file of files) form.append("files", file);
  const res = await fetch(`${BACKEND_URL}/upload`, {
    method: "POST",
    headers: headers(),
    body: form,
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || "Upload failed");
  }
  return res.json();
}

export async function listDocuments(): Promise<Document[]> {
  const res = await fetch(`${BACKEND_URL}/documents`, { headers: headers() });
  if (!res.ok) throw new Error("Failed to list documents");
  return res.json();
}

export async function deleteDocument(id: string): Promise<void> {
  const res = await fetch(`${BACKEND_URL}/documents/${id}`, {
    method: "DELETE",
    headers: headers(),
  });
  if (!res.ok) throw new Error("Failed to delete document");
}

export async function clearSession(): Promise<void> {
  const res = await fetch(`${BACKEND_URL}/session`, {
    method: "DELETE",
    headers: headers(),
  });
  if (!res.ok) throw new Error("Failed to clear session");
}

export function getDocumentFileUrl(id: string): string {
  return `${BACKEND_URL}/documents/${id}/file`;
}

export function getDocumentFileRequest(id: string) {
  return {
    url: getDocumentFileUrl(id),
    httpHeaders: headers(),
  };
}

export async function getDocumentPreviewContent(id: string): Promise<DocumentPreviewResponse> {
  const res = await fetch(`${BACKEND_URL}/documents/${id}/content`, {
    headers: headers(),
  });
  if (!res.ok) throw new Error("Failed to load document preview");
  return res.json();
}

export function streamChat(
  question: string,
  model: string,
  onToken: (token: string) => void,
  onSources: (sources: Source[]) => void,
  onDone: () => void,
  onError: (err: string) => void,
): () => void {
  const params = new URLSearchParams({
    question,
    model,
    session_id: getSessionId(),
  });
  const eventSource = new EventSource(`${BACKEND_URL}/chat/stream?${params.toString()}`);
  let closed = false;

  eventSource.onmessage = (event) => {
    try {
      const data = JSON.parse(event.data);
      if (data.type === "token") onToken(data.content);
      else if (data.type === "sources") onSources(data.sources);
      else if (data.type === "done") {
        closed = true;
        eventSource.close();
        onDone();
      } else if (data.type === "error") {
        closed = true;
        eventSource.close();
        onError(data.message);
      }
    } catch {
      closed = true;
      eventSource.close();
      onError("Invalid stream payload");
    }
  };

  eventSource.onerror = () => {
    if (closed) return;
    closed = true;
    eventSource.close();
    onError("Chat stream failed");
  };

  return () => {
    closed = true;
    eventSource.close();
  };
}
