import { describe, it, expect, beforeEach } from "vitest";
import { useStore } from "./useStore";
import { MODEL_STORAGE_KEY, parseClientConfig } from "@/lib/config";
import { Document, Message } from "@/lib/types";

const serverConfig = parseClientConfig({
  available_models: ["vendor/model-a", "vendor/model-b"],
  default_model: "vendor/model-a",
  max_files_per_session: 15,
  max_file_size_mb: 50,
});

const doc = (id: string): Document => ({
  id,
  filename: `${id}.pdf`,
  file_size: 100,
  page_count: 1,
  chunk_count: 1,
  created_at: new Date().toISOString(),
});

function resetStore() {
  useStore.setState({
    documents: [],
    messages: [],
    isUploading: false,
    isChatLoading: false,
    activeSource: null,
    previewDocId: null,
    mobileTab: "chat",
  });
}

describe("useStore", () => {
  beforeEach(() => {
    resetStore();
    localStorage.clear();
  });

  it("adds and removes documents", () => {
    useStore.getState().addDocument(doc("a"));
    useStore.getState().addDocument(doc("b"));
    expect(useStore.getState().documents.map((d) => d.id)).toEqual(["a", "b"]);

    useStore.getState().removeDocument("a");
    expect(useStore.getState().documents.map((d) => d.id)).toEqual(["b"]);
  });

  it("appends messages and updates only the last one", () => {
    const m1: Message = { id: "1", role: "user", content: "hi" };
    const m2: Message = { id: "2", role: "assistant", content: "", isStreaming: true };
    useStore.getState().addMessage(m1);
    useStore.getState().addMessage(m2);

    useStore.getState().updateLastMessage({ content: "hello there", isStreaming: false });

    const messages = useStore.getState().messages;
    expect(messages[0].content).toBe("hi");
    expect(messages[1]).toMatchObject({ content: "hello there", isStreaming: false });
  });

  it("updateLastMessage on an empty message list is a no-op", () => {
    useStore.getState().updateLastMessage({ content: "orphaned" });
    expect(useStore.getState().messages).toEqual([]);
  });

  it("persists a model the server allows and rejects one it does not", () => {
    useStore.getState().applyConfig(serverConfig);

    useStore.getState().setModel("vendor/model-b");
    expect(useStore.getState().model).toBe("vendor/model-b");
    expect(localStorage.getItem(MODEL_STORAGE_KEY)).toBe("vendor/model-b");

    useStore.getState().setModel("vendor/not-offered");
    expect(useStore.getState().model).toBe("vendor/model-b");
  });

  it("falls back to the server default when the remembered model is gone", () => {
    useStore.getState().setModel("vendor/model-b");
    useStore.getState().applyConfig(
      parseClientConfig({
        available_models: ["vendor/model-a"],
        default_model: "vendor/model-a",
        max_files_per_session: 2,
        max_file_size_mb: 5,
      }),
    );

    expect(useStore.getState().model).toBe("vendor/model-a");
    expect(useStore.getState().config.maxFilesPerSession).toBe(2);
  });

  it("clearAll resets documents, messages, preview and active source", () => {
    useStore.getState().addDocument(doc("a"));
    useStore.getState().addMessage({ id: "1", role: "user", content: "hi" });
    useStore.getState().setPreviewDocId("a");
    useStore.getState().setActiveSource({ docId: "a", filename: "a.pdf", page: 1, text: "x" });
    useStore.getState().setMobileTab("preview");

    useStore.getState().clearAll();

    const state = useStore.getState();
    expect(state.documents).toEqual([]);
    expect(state.messages).toEqual([]);
    expect(state.previewDocId).toBeNull();
    expect(state.activeSource).toBeNull();
    expect(state.mobileTab).toBe("chat");
  });

  it("clearChat only clears messages, leaving documents intact", () => {
    useStore.getState().addDocument(doc("a"));
    useStore.getState().addMessage({ id: "1", role: "user", content: "hi" });

    useStore.getState().clearChat();

    expect(useStore.getState().messages).toEqual([]);
    expect(useStore.getState().documents).toHaveLength(1);
  });
});
