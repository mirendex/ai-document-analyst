"use client";
import { create } from "zustand";
import { DEFAULT_MODEL, MODEL_STORAGE_KEY, normalizeModel } from "@/lib/config";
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
  setUploading: (v: boolean) => void;
  setChatLoading: (v: boolean) => void;
  setActiveSource: (src: ActiveSource | null) => void;
  setPreviewDocId: (id: string | null) => void;
  setMobileTab: (tab: MobileTab) => void;
  clearChat: () => void;
  clearAll: () => void;
}

function getInitialModel(): string {
  if (typeof window === "undefined") {
    return DEFAULT_MODEL;
  }

  return normalizeModel(window.localStorage.getItem(MODEL_STORAGE_KEY) ?? DEFAULT_MODEL);
}

export const useStore = create<AppState>((set) => ({
  documents: [],
  messages: [],
  model: getInitialModel(),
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

  setModel: (model) => {
    const nextModel = normalizeModel(model);
    if (typeof window !== "undefined") {
      window.localStorage.setItem(MODEL_STORAGE_KEY, nextModel);
    }
    set({ model: nextModel });
  },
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
