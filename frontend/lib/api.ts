import { Document, Source } from "./types";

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
  return `${BACKEND_URL}/documents/${id}/file?session=${getSessionId()}`;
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

  const run = async () => {
    const res = await fetch(`${BACKEND_URL}/chat`, {
      method: "POST",
      headers: { ...headers(), "Content-Type": "application/json" },
      body: JSON.stringify({ question, model }),
      signal: controller.signal,
    });

    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: res.statusText }));
      onError(err.detail || "Chat failed");
      return;
    }

    const reader = res.body!.getReader();
    const decoder = new TextDecoder();
    let buffer = "";

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split("\n");
      buffer = lines.pop() || "";

      for (const line of lines) {
        if (!line.startsWith("data: ")) continue;
        try {
          const data = JSON.parse(line.slice(6));
          if (data.type === "token") onToken(data.content);
          else if (data.type === "sources") onSources(data.sources);
          else if (data.type === "done") onDone();
          else if (data.type === "error") onError(data.message);
        } catch {}
      }
    }
  };

  run().catch((err) => {
    if (err.name !== "AbortError") onError(String(err));
  });

  return () => controller.abort();
}
