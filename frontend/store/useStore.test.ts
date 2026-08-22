import { describe, it, expect, beforeEach } from "vitest";
import { useStore } from "./useStore";
import { DEFAULT_MODEL, MODEL_STORAGE_KEY } from "@/lib/config";
import { Document, Message } from "@/lib/types";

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

  it("persists the configured model to localStorage and normalizes invalid values", () => {
    useStore.getState().setModel(DEFAULT_MODEL);
    expect(useStore.getState().model).toBe(DEFAULT_MODEL);
    expect(localStorage.getItem(MODEL_STORAGE_KEY)).toBe(DEFAULT_MODEL);

    useStore.getState().setModel("not-a-real-model");
    expect(useStore.getState().model).toBe(DEFAULT_MODEL);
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
