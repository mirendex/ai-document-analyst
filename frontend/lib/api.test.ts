import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { streamChat, getSessionId } from "./api";

function sseStream(chunks: string[]): ReadableStream<Uint8Array> {
  const encoder = new TextEncoder();
  let i = 0;
  return new ReadableStream({
    pull(controller) {
      if (i < chunks.length) {
        controller.enqueue(encoder.encode(chunks[i]));
        i += 1;
      } else {
        controller.close();
      }
    },
  });
}

function mockFetchWithStream(body: ReadableStream<Uint8Array>) {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue({
      ok: true,
      body,
      json: async () => ({}),
    }),
  );
}

describe("getSessionId", () => {
  beforeEach(() => {
    sessionStorage.clear();
  });

  it("generates and persists a session id", () => {
    const id = getSessionId();
    expect(id).toBeTruthy();
    expect(getSessionId()).toBe(id);
  });
});

describe("streamChat", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("parses token events split across multiple reads", async () => {
    const tokens: string[] = [];
    mockFetchWithStream(
      sseStream([
        'data: {"type": "token", "content": "Hel"}\n\n',
        'data: {"type": "token", "content": "lo"}\n\ndata: {"type": "done"}\n\n',
      ]),
    );

    await new Promise<void>((resolve, reject) => {
      streamChat(
        "question",
        "model",
        (t) => tokens.push(t),
        () => {},
        () => resolve(),
        (err) => reject(new Error(err)),
      );
    });

    expect(tokens.join("")).toBe("Hello");
  });

  it("reassembles an SSE event that arrives split mid-payload across chunks", async () => {
    const tokens: string[] = [];
    mockFetchWithStream(
      sseStream(['data: {"type": "tok', 'en", "content": "hi"}\n\ndata: {"type": "done"}\n\n']),
    );

    await new Promise<void>((resolve, reject) => {
      streamChat(
        "q",
        "m",
        (t) => tokens.push(t),
        () => {},
        () => resolve(),
        (err) => reject(new Error(err)),
      );
    });

    expect(tokens.join("")).toBe("hi");
  });

  it("delivers sources and calls onDone", async () => {
    let receivedSources: unknown = null;
    mockFetchWithStream(
      sseStream([
        'data: {"type": "sources", "sources": [{"file": "a.pdf", "page": 1, "text": "x"}]}\n\ndata: {"type": "done"}\n\n',
      ]),
    );

    await new Promise<void>((resolve, reject) => {
      streamChat(
        "q",
        "m",
        () => {},
        (sources) => {
          receivedSources = sources;
        },
        () => resolve(),
        (err) => reject(new Error(err)),
      );
    });

    expect(receivedSources).toEqual([{ file: "a.pdf", page: 1, text: "x" }]);
  });

  it("calls onError for a server-sent error event and stops processing", async () => {
    const tokens: string[] = [];
    mockFetchWithStream(
      sseStream([
        'data: {"type": "error", "message": "boom"}\n\ndata: {"type": "token", "content": "should not arrive"}\n\n',
      ]),
    );

    const err = await new Promise<string>((resolve) => {
      streamChat(
        "q",
        "m",
        (t) => tokens.push(t),
        () => {},
        () => {},
        (message) => resolve(message),
      );
    });

    expect(err).toBe("boom");
    expect(tokens).toHaveLength(0);
  });

  it("calls onError for malformed JSON payloads", async () => {
    mockFetchWithStream(sseStream(["data: not-json\n\n"]));

    const err = await new Promise<string>((resolve) => {
      streamChat(
        "q",
        "m",
        () => {},
        () => {},
        () => {},
        (message) => resolve(message),
      );
    });

    expect(err).toBe("Invalid stream payload");
  });

  it("calls onError when the fetch response is not ok", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        body: null,
        json: async () => ({ detail: "Session not found" }),
      }),
    );

    const err = await new Promise<string>((resolve) => {
      streamChat(
        "q",
        "m",
        () => {},
        () => {},
        () => {},
        (message) => resolve(message),
      );
    });

    expect(err).toBe("Session not found");
  });

  it("does not call onError after the returned abort function is invoked", async () => {
    mockFetchWithStream(sseStream(['data: {"type": "done"}\n\n']));
    const onError = vi.fn();
    const abort = streamChat(
      "q",
      "m",
      () => {},
      () => {},
      () => {},
      onError,
    );
    abort();
    await new Promise((r) => setTimeout(r, 0));
    expect(onError).not.toHaveBeenCalled();
  });
});
