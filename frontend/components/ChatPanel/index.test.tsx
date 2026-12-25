import { describe, it, expect, beforeEach, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import { ChatPanel } from "./index";
import { useStore } from "@/store/useStore";
import { Document, Message } from "@/lib/types";

vi.mock("@/lib/api", () => ({
  streamChat: vi.fn(() => () => {}),
}));

const doc = (id: string, filename: string): Document => ({
  id,
  filename,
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

describe("ChatPanel", () => {
  beforeEach(() => {
    resetStore();
  });

  it("shows the empty state prompting to upload documents", () => {
    render(<ChatPanel />);
    expect(screen.getByText(/upload documents to start chatting/i)).toBeInTheDocument();
  });

  it("disables the input while there are no documents", () => {
    render(<ChatPanel />);
    expect(screen.getByPlaceholderText(/upload documents first/i)).toBeDisabled();
  });

  it("disables a citation whose source document was removed from the session", () => {
    const message: Message = {
      id: "m1",
      role: "assistant",
      content: "The answer is 42.",
      sources: [{ file: "removed.pdf", page: 3, text: "some excerpt" }],
    };
    useStore.setState({
      documents: [doc("kept", "kept.pdf")],
      messages: [message],
    });

    render(<ChatPanel />);
    fireEvent.click(screen.getByText(/Sources \(1\)/i));

    const sourceButton = screen.getByRole("button", { name: /removed\.pdf.*\(removed\)/i });
    expect(sourceButton).toBeDisabled();
  });

  it("keeps a citation enabled when its source document is still present", () => {
    const message: Message = {
      id: "m1",
      role: "assistant",
      content: "The answer is 42.",
      sources: [{ file: "kept.pdf", page: 1, text: "some excerpt" }],
    };
    useStore.setState({
      documents: [doc("kept", "kept.pdf")],
      messages: [message],
    });

    render(<ChatPanel />);
    fireEvent.click(screen.getByText(/Sources \(1\)/i));

    const sourceButton = screen.getByRole("button", { name: /kept\.pdf/i });
    expect(sourceButton).toBeEnabled();
  });

  it("opens the right one of two documents with the same name", () => {
    const message: Message = {
      id: "m1",
      role: "assistant",
      content: "The answer is 42.",
      sources: [{ doc_id: "second", file: "report.pdf", page: 2, text: "some excerpt" }],
    };
    useStore.setState({
      documents: [doc("first", "report.pdf"), doc("second", "report.pdf")],
      messages: [message],
    });

    render(<ChatPanel />);
    fireEvent.click(screen.getByText(/Sources \(1\)/i));
    fireEvent.click(screen.getByRole("button", { name: /report\.pdf/i }));

    expect(useStore.getState().activeSource).toMatchObject({ docId: "second", page: 2 });
  });
});
