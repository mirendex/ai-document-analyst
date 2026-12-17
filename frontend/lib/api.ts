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
  for (const file of files) {
    // Android Chrome can hand over files from Google Drive or messengers as
    // lazy references that end up empty. Read the bytes now so an unreadable
    // or empty file fails here with a clear message instead of reaching the server.
    let bytes: ArrayBuffer;
    try {
      bytes = await file.arrayBuffer();
    } catch {
      throw new Error(`Could not read ${file.name}. Save it to the device first and try again.`);
    }
    if (bytes.byteLength === 0) {
      throw new Error(`${file.name} is empty. Save it to the device first and try again.`);
    }
    form.append("files", new File([bytes], file.name, { type: file.type }));
  }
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
  const controller = new AbortController();
  const decoder = new TextDecoder();
  let closed = false;
  let buffer = "";

  const processEvent = (chunk: string) => {
    const lines = chunk
      .split("\n")
      .map((line) => line.trim())
      .filter(Boolean);

    const payload = lines
      .filter((line) => line.startsWith("data:"))
      .map((line) => line.slice(5).trim())
      .join("\n");

    if (!payload) return;

    try {
      const data = JSON.parse(payload);
      if (data.type === "token") onToken(data.content);
      else if (data.type === "sources") onSources(data.sources);
      else if (data.type === "done") {
        closed = true;
        onDone();
      } else if (data.type === "error") {
        closed = true;
        onError(data.message);
      }
    } catch {
      closed = true;
      onError("Invalid stream payload");
    }
  };

  void (async () => {
    try {
      const response = await fetch(`${BACKEND_URL}/chat`, {
        method: "POST",
        headers: {
          ...headers(),
          "Content-Type": "application/json",
          Accept: "text/event-stream",
        },
        body: JSON.stringify({ question, model }),
        signal: controller.signal,
      });

      if (!response.ok || !response.body) {
        const error = await response.json().catch(() => ({ detail: response.statusText }));
        throw new Error(error.detail || "Chat stream failed");
      }

      const reader = response.body.getReader();

      while (!closed) {
        const { done, value } = await reader.read();
        if (done) break;

        buffer += decoder.decode(value, { stream: true });
        const events = buffer.split("\n\n");
        buffer = events.pop() ?? "";

        for (const event of events) {
          processEvent(event);
          if (closed) {
            await reader.cancel();
            return;
          }
        }
      }

      if (!closed && buffer.trim()) {
        processEvent(buffer);
      }
    } catch (error) {
      if (controller.signal.aborted || closed) return;
      onError(error instanceof Error ? error.message : "Chat stream failed");
    }
  })();

  return () => {
    closed = true;
    controller.abort();
  };
}
