"use client";
import { create } from "zustand";
import { ClientConfig, EMPTY_CONFIG, MODEL_STORAGE_KEY } from "@/lib/config";
import { Document, Message } from "@/lib/types";

type MobileTab = "files" | "chat" | "preview";

interface ActiveSource {
  docId: string;
  filename: string;
  page: number;
  text: string;
}

interface AppState {
  documents: Document[];
  messages: Message[];
  model: string;
  config: ClientConfig;
  isUploading: boolean;
  isChatLoading: boolean;
  activeSource: ActiveSource | null;
  previewDocId: string | null;
  mobileTab: MobileTab;

  setDocuments: (docs: Document[]) => void;
  addDocument: (doc: Document) => void;
  removeDocument: (id: string) => void;
  addMessage: (msg: Message) => void;
  updateLastMessage: (patch: Partial<Message>) => void;
  setModel: (model: string) => void;
  applyConfig: (config: ClientConfig) => void;
  setUploading: (v: boolean) => void;
  setChatLoading: (v: boolean) => void;
  setActiveSource: (src: ActiveSource | null) => void;
  setPreviewDocId: (id: string | null) => void;
  setMobileTab: (tab: MobileTab) => void;
  clearChat: () => void;
  clearAll: () => void;
}

function getStoredModel(): string {
  if (typeof window === "undefined") return "";
  return window.localStorage.getItem(MODEL_STORAGE_KEY) ?? "";
}

export const useStore = create<AppState>((set) => ({
  documents: [],
  messages: [],
  // Remembered preference only. It is reconciled against the server's list in
  // applyConfig, because only the server knows which models are allowed.
  model: getStoredModel(),
  config: EMPTY_CONFIG,
  isUploading: false,
  isChatLoading: false,
  activeSource: null,
  previewDocId: null,
  mobileTab: "chat",

  setDocuments: (docs) => set({ documents: docs }),
  addDocument: (doc) => set((s) => ({ documents: [...s.documents, doc] })),
  removeDocument: (id) =>
    set((s) => ({ documents: s.documents.filter((d) => d.id !== id) })),

  addMessage: (msg) => set((s) => ({ messages: [...s.messages, msg] })),
  updateLastMessage: (patch) =>
    set((s) => {
      const msgs = [...s.messages];
      if (!msgs.length) return {};
      msgs[msgs.length - 1] = { ...msgs[msgs.length - 1], ...patch };
      return { messages: msgs };
    }),

  setModel: (model) =>
    set((s) => {
      const allowed = s.config.availableModels.map((option) => option.id);
      // Before the config arrives there is nothing to validate against, so the
      // value is accepted and reconciled later by applyConfig.
      const nextModel =
        allowed.length === 0 || allowed.includes(model)
          ? model
          : s.model || s.config.defaultModel;

      if (typeof window !== "undefined" && nextModel) {
        window.localStorage.setItem(MODEL_STORAGE_KEY, nextModel);
      }
      return { model: nextModel };
    }),

  applyConfig: (config) =>
    set((s) => {
      const allowed = config.availableModels.map((option) => option.id);
      const nextModel = allowed.includes(s.model)
        ? s.model
        : config.defaultModel || allowed[0] || "";

      if (typeof window !== "undefined" && nextModel) {
        window.localStorage.setItem(MODEL_STORAGE_KEY, nextModel);
      }
      return { config, model: nextModel };
    }),
  setUploading: (v) => set({ isUploading: v }),
  setChatLoading: (v) => set({ isChatLoading: v }),
  setActiveSource: (src) => set({ activeSource: src }),
  setPreviewDocId: (id) => set({ previewDocId: id }),
  setMobileTab: (tab) => set({ mobileTab: tab }),
  clearChat: () => set({ messages: [] }),
  clearAll: () =>
    set({
      documents: [],
      messages: [],
      activeSource: null,
      previewDocId: null,
      mobileTab: "chat",
    }),
}));
