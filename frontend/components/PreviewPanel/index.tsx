"use client";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ChevronLeft, ChevronRight, FileSearch, FileX, Search, ZoomIn, ZoomOut } from "lucide-react";
import { Document, Page, pdfjs } from "react-pdf";
import "react-pdf/dist/Page/TextLayer.css";
import "react-pdf/dist/Page/AnnotationLayer.css";
import { useStore } from "@/store/useStore";
import { Button } from "@/components/ui/Button";
import { cn } from "@/lib/cn";
import { getDocumentFileUrl, getDocumentPreviewContent, getSessionId } from "@/lib/api";
import { DocumentPreviewBlock, DocumentPreviewPage } from "@/lib/types";

pdfjs.GlobalWorkerOptions.workerSrc = `https://unpkg.com/pdfjs-dist@${pdfjs.version}/build/pdf.worker.min.mjs`;

interface PreviewPanelProps {
  className?: string;
}

function escapeHtml(value: string) {
  return value
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;");
}

function escapeRegExp(value: string) {
  return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function normalizeForMatch(value: string) {
  return value
    .toLowerCase()
    .replace(/\s+/g, " ")
    .replace(/[^\p{L}\p{N} ]+/gu, "")
    .trim();
}

function buildHighlightPatterns(text: string) {
  const normalized = text.replace(/\s+/g, " ").trim();
  if (!normalized) return [];

  const fragments = new Set<string>();
  const words = normalized.split(" ").filter((word) => word.length > 2);

  if (normalized.length >= 18) {
    fragments.add(normalized.slice(0, 80));
    fragments.add(normalized.slice(Math.max(0, Math.floor(normalized.length / 2) - 40), Math.floor(normalized.length / 2) + 40));
    fragments.add(normalized.slice(Math.max(0, normalized.length - 80)));
  }

  for (let index = 0; index < words.length; index += 2) {
    const fragment = words.slice(index, index + 5).join(" ");
    if (fragment.length >= 16) {
      fragments.add(fragment);
    }
    if (fragments.size >= 8) break;
  }

  return Array.from(fragments)
    .filter((fragment) => fragment.trim().length >= 8)
    .map((fragment) => new RegExp(escapeRegExp(fragment.trim()), "ig"));
}

function buildSearchPattern(query: string) {
  const normalized = query.trim();
  if (!normalized) return null;
  return new RegExp(escapeRegExp(normalized), "ig");
}

function collectRanges(text: string, patterns: RegExp[], kind: "source" | "search") {
  const ranges: Array<{ start: number; end: number; kind: "source" | "search" }> = [];

  for (const pattern of patterns) {
    const regex = new RegExp(pattern.source, pattern.flags);
    let match = regex.exec(text);
    while (match) {
      ranges.push({ start: match.index, end: match.index + match[0].length, kind });
      if (match.index === regex.lastIndex) {
        regex.lastIndex += 1;
      }
      match = regex.exec(text);
    }
  }

  return ranges;
}

function renderHighlightedText(
  text: string,
  sourcePatterns: RegExp[],
  searchPattern?: RegExp | null,
  forceSource?: boolean,
) {
  const ranges = [
    ...collectRanges(text, sourcePatterns, "source"),
    ...(searchPattern ? collectRanges(text, [searchPattern], "search") : []),
  ];

  if (!ranges.length && !forceSource) {
    return escapeHtml(text).replace(/\n/g, "<br />");
  }

  const boundaries = new Set<number>([0, text.length]);
  for (const range of ranges) {
    boundaries.add(range.start);
    boundaries.add(range.end);
  }

  const ordered = Array.from(boundaries).sort((a, b) => a - b);
  let html = "";

  for (let index = 0; index < ordered.length - 1; index += 1) {
    const start = ordered[index];
    const end = ordered[index + 1];
    if (end <= start) continue;

    const segment = text.slice(start, end);
    const hasSource = forceSource || ranges.some((range) => range.kind === "source" && range.start < end && range.end > start);
    const hasSearch = ranges.some((range) => range.kind === "search" && range.start < end && range.end > start);

    let escaped = escapeHtml(segment).replace(/\n/g, "<br />");
    if (!escaped) continue;

    if (hasSource || hasSearch) {
      const attrs = [
        hasSource ? 'data-source-highlight="true"' : "",
        hasSearch ? 'data-search-match="true"' : "",
      ].filter(Boolean).join(" ");

      let style = "border-radius:2px;padding:0 1px;";
      if (hasSource && hasSearch) {
        style += "background:rgba(249,115,22,0.35);box-shadow:0 0 0 1px rgba(249,115,22,0.2) inset;";
      } else if (hasSource) {
        style += "background:rgba(250,204,21,0.45);";
      } else {
        style += "background:rgba(59,130,246,0.18);";
      }

      escaped = `<mark ${attrs} style="${style}">${escaped}</mark>`;
    }

    html += escaped;
  }

  return html;
}

function getDocxBlockClass(block: DocumentPreviewBlock) {
  if (block.kind !== "heading") {
    return "text-sm leading-7 text-zinc-800";
  }

  const level = Math.min(Math.max(block.level ?? 1, 1), 6);
  if (level === 1) return "text-2xl font-semibold leading-tight text-zinc-950";
  if (level === 2) return "text-xl font-semibold leading-tight text-zinc-900";
  if (level === 3) return "text-lg font-semibold leading-snug text-zinc-900";
  return "text-base font-semibold leading-snug text-zinc-900";
}

function scheduleAnimationFrame(callback: () => void) {
  const frame = window.requestAnimationFrame(callback);
  return () => window.cancelAnimationFrame(frame);
}

export function PreviewPanel({ className }: PreviewPanelProps) {
  const { previewDocId, documents, activeSource, setActiveSource } = useStore();
  const [numPages, setNumPages] = useState(0);
  const [currentPage, setCurrentPage] = useState(1);
  const [scale, setScale] = useState(1.0);
  const [pageTextItems, setPageTextItems] = useState<Record<number, string[]>>({});
  const [previewPages, setPreviewPages] = useState<DocumentPreviewPage[]>([]);
  const [previewError, setPreviewError] = useState<string | null>(null);
  const [isPreviewLoading, setPreviewLoading] = useState(false);
  const [searchQuery, setSearchQuery] = useState("");
  const [activeSearchIndex, setActiveSearchIndex] = useState(0);
  const [searchMatchCount, setSearchMatchCount] = useState(0);
  const pageRefs = useRef<Record<number, HTMLDivElement | null>>({});
  const previewContentRef = useRef<HTMLDivElement | null>(null);
  const [containerWidth, setContainerWidth] = useState(0);

  // Pages are sized to the pane rather than rendered at their native size, so
  // 100% means "fits the width" and the zoom buttons scale from there.
  useEffect(() => {
    const container = previewContentRef.current;
    if (!container) return;

    const observer = new ResizeObserver(([entry]) => {
      setContainerWidth(entry.contentRect.width);
    });
    observer.observe(container);
    setContainerWidth(container.clientWidth);

    return () => observer.disconnect();
  }, [previewDocId]);

  const pageWidth = containerWidth > 0 ? Math.max(240, (containerWidth - 24) * scale) : undefined;

  const [pageAspect, setPageAspect] = useState<number | null>(null);
  const [renderRange, setRenderRange] = useState({ start: 1, end: 4 });
  const visiblePagesRef = useRef<Set<number>>(new Set());
  const scrolledSourceRef = useRef<typeof activeSource>(null);

  const placeholderHeight =
    pageWidth && pageAspect ? Math.round(pageWidth * pageAspect) : 900;


  useEffect(() => {
    const container = previewContentRef.current;
    if (!container || !numPages) return;

    const intersecting = visiblePagesRef.current;

    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          const pageNumber = Number((entry.target as HTMLElement).dataset.pageNumber);
          if (!Number.isFinite(pageNumber) || pageNumber < 1) continue;

          if (entry.isIntersecting) {
            intersecting.add(pageNumber);
          } else {
            intersecting.delete(pageNumber);
          }
        }

        if (!intersecting.size) return;

        const pages = Array.from(intersecting);
        setRenderRange((previous) => {
          const start = Math.max(1, Math.min(...pages) - 2);
          const end = Math.min(numPages, Math.max(...pages) + 2);
          return previous.start === start && previous.end === end
            ? previous
            : { start, end };
        });
      },
      { root: container, rootMargin: "800px 0px" },
    );

    Object.values(pageRefs.current).forEach((node) => node && observer.observe(node));

    return () => {
      observer.disconnect();
      intersecting.clear();
    };
  }, [numPages, previewDocId]);

  const doc = documents.find((d) => d.id === previewDocId);
  const fileRequest = useMemo(
    () => {
      if (!previewDocId) return null;
      return {
        url: getDocumentFileUrl(previewDocId),
        httpHeaders: { "X-Session-ID": getSessionId() },
      };
    },
    [previewDocId],
  );
  const effectivePage =
    activeSource && activeSource.docId === previewDocId ? activeSource.page : currentPage;
  const isPdf = doc?.filename.toLowerCase().endsWith(".pdf") ?? false;
  const isDocx = doc?.filename.toLowerCase().endsWith(".docx") ?? false;
  const shouldHighlightActiveSource = activeSource?.docId === previewDocId;
  const sourcePatterns = useMemo(
    () => buildHighlightPatterns(shouldHighlightActiveSource ? activeSource?.text ?? "" : ""),
    [activeSource?.text, shouldHighlightActiveSource],
  );
  const searchPattern = useMemo(() => buildSearchPattern(searchQuery), [searchQuery]);
  const highlightPatterns = useMemo(
    () => sourcePatterns,
    [sourcePatterns],
  );
  const currentSearchDisplay = searchMatchCount
    ? ((activeSearchIndex % searchMatchCount) + searchMatchCount) % searchMatchCount + 1
    : 0;
  const highlightedItemIndexes = useMemo(() => {
    if (!activeSource || activeSource.docId !== previewDocId) {
      return new Set<number>();
    }

    const pageItems = pageTextItems[activeSource.page] ?? [];
    const normalizedSource = normalizeForMatch(activeSource.text);
    if (!pageItems.length || !normalizedSource) {
      return new Set<number>();
    }

    const sourceTerms = new Set(
      normalizedSource.split(" ").filter((term) => term.length >= 3),
    );
    const matches = new Set<number>();

    pageItems.forEach((item, index) => {
      const normalizedItem = normalizeForMatch(item);
      if (!normalizedItem) return;

      const itemTerms = normalizedItem.split(" ").filter((term) => term.length >= 3);
      const overlapCount = itemTerms.filter((term) => sourceTerms.has(term)).length;

      if (
        normalizedItem.length >= 4
          ? normalizedSource.includes(normalizedItem)
          : sourceTerms.has(normalizedItem)
        || overlapCount >= Math.min(3, itemTerms.length)
      ) {
        matches.add(index);
      }
    });

    return matches;
  }, [activeSource, pageTextItems, previewDocId]);

  const scrollToPage = useCallback((pageNumber: number, behavior: ScrollBehavior = "smooth") => {
    pageRefs.current[pageNumber]?.scrollIntoView({ behavior, block: "start" });
  }, []);

  useEffect(() => {
    if (activeSource && activeSource.docId === previewDocId) {
      scrollToPage(activeSource.page);
    }
  }, [activeSource, previewDocId, scrollToPage]);

  useEffect(() => {
    if (!previewDocId || !doc || isPdf) {
      return scheduleAnimationFrame(() => {
        setPreviewPages([]);
        setPreviewError(null);
        setPreviewLoading(false);
      });
    }

    let active = true;
    const cancelFrame = scheduleAnimationFrame(() => {
      setPreviewLoading(true);
      setPreviewError(null);
    });

    void getDocumentPreviewContent(previewDocId)
      .then((response) => {
        if (!active) return;
        setPreviewPages(response.pages);
        setNumPages(response.pages.length || 1);
        setCurrentPage(1);
      })
      .catch((error: unknown) => {
        if (!active) return;
        setPreviewPages([]);
        setPreviewError(error instanceof Error ? error.message : "Failed to load preview");
      })
      .finally(() => {
        if (active) setPreviewLoading(false);
      });

    return () => {
      active = false;
      cancelFrame();
    };
  }, [doc, isPdf, previewDocId]);

  useEffect(() => {
    return scheduleAnimationFrame(() => {
      setPageTextItems({});
    });
  }, [previewDocId]);

  useEffect(() => {
    return scheduleAnimationFrame(() => {
      setActiveSearchIndex(0);
    });
  }, [searchQuery, previewDocId]);

  useEffect(() => {
    if (!activeSource || activeSource.docId !== previewDocId) return;
    if (!highlightedItemIndexes.size) return;

    // Once per citation. The highlight set is recomputed every time another
    // page finishes building its text layer, and without this guard the reader
    // is dragged back to the citation each time they scroll somewhere new.
    if (scrolledSourceRef.current === activeSource) return;

    let cancelled = false;
    let attempts = 0;
    let timer = 0;

    const stop = () => {
      cancelled = true;
      scrolledSourceRef.current = activeSource;
    };

    const tryScroll = () => {
      if (cancelled) return;

      const pageNode = pageRefs.current[activeSource.page];
      const firstMatch = pageNode?.querySelector(
        "[data-source-highlight='true']",
      ) as HTMLElement | null;

      if (firstMatch) {
        firstMatch.scrollIntoView({ behavior: "smooth", block: "center", inline: "nearest" });
        stop();
        return;
      }

      if (attempts < 40) {
        attempts += 1;
        timer = window.setTimeout(tryScroll, 50);
      } else {
        stop();
      }
    };

    const frame = window.requestAnimationFrame(tryScroll);

    // Wheel, touch and keys are user-initiated; our own smooth scrolling does
    // not raise them, so this yields the moment the reader takes over.
    const container = previewContentRef.current;
    container?.addEventListener("wheel", stop, { passive: true });
    container?.addEventListener("touchmove", stop, { passive: true });
    container?.addEventListener("keydown", stop);

    return () => {
      cancelled = true;
      window.cancelAnimationFrame(frame);
      window.clearTimeout(timer);
      container?.removeEventListener("wheel", stop);
      container?.removeEventListener("touchmove", stop);
      container?.removeEventListener("keydown", stop);
    };
  }, [activeSource, highlightedItemIndexes, previewDocId]);

  useEffect(() => {
    if (isPdf || !shouldHighlightActiveSource || !highlightPatterns.length) return;

    const frame = window.requestAnimationFrame(() => {
      const pageNode = pageRefs.current[effectivePage];
      const firstMatch = pageNode?.querySelector("[data-source-highlight='true']") as HTMLElement | null;
      firstMatch?.scrollIntoView({ behavior: "smooth", block: "center", inline: "nearest" });
    });

    return () => window.cancelAnimationFrame(frame);
  }, [effectivePage, highlightPatterns, isPdf, shouldHighlightActiveSource, previewPages]);

  useEffect(() => {
    const container = previewContentRef.current;
    if (!container) {
      return scheduleAnimationFrame(() => {
        setSearchMatchCount(0);
      });
    }

    const updateMatches = () => {
      const matches = Array.from(container.querySelectorAll("[data-search-match='true']")) as HTMLElement[];
      setSearchMatchCount(matches.length);

      matches.forEach((node) => node.removeAttribute("data-active-search-match"));
      if (!matches.length) return;

      const nextIndex = ((activeSearchIndex % matches.length) + matches.length) % matches.length;
      const activeMatch = matches[nextIndex];
      activeMatch.setAttribute("data-active-search-match", "true");
      activeMatch.scrollIntoView({ behavior: "smooth", block: "center", inline: "nearest" });
    };

    return scheduleAnimationFrame(() => {
      updateMatches();
    });
  }, [activeSearchIndex, numPages, previewPages, scale, searchPattern, sourcePatterns, highlightedItemIndexes]);

  const customTextRenderer = useCallback(
    (pageNumber: number, { str, itemIndex }: { str: string; itemIndex: number }) => {
      const isSourceMatch = !!(
        activeSource &&
        activeSource.docId === previewDocId &&
        activeSource.page === pageNumber &&
        highlightedItemIndexes.has(itemIndex)
      );

      return renderHighlightedText(
        str,
        highlightPatterns,
        searchPattern,
        isSourceMatch,
      );
    },
    [activeSource, highlightPatterns, highlightedItemIndexes, previewDocId, searchPattern],
  );

  const handlePageChange = (nextPage: number) => {
    const clampedPage = Math.min(Math.max(nextPage, 1), numPages || 1);
    setActiveSource(null);
    setCurrentPage(clampedPage);
    scrollToPage(clampedPage);
  };

  const renderTextPreview = (text: string, forceSource = false) =>
    renderHighlightedText(text, highlightPatterns, searchPattern, forceSource);

  if (!previewDocId || !doc) {
    return (
      <aside className={cn("flex h-full min-h-0 w-full flex-col items-center justify-center bg-zinc-50 md:border-l md:border-zinc-200", className)}>
        <FileX className="mb-3 h-10 w-10 text-zinc-300" />
        <p className="text-sm text-zinc-400">Select a document to preview</p>
        <Button variant="outline" className="mt-4 md:hidden" onClick={() => useStore.getState().setMobileTab("files")}>
          Open files
        </Button>
      </aside>
    );
  }

  return (
    <aside className={cn("flex h-full min-h-0 w-full flex-col bg-zinc-50 md:border-l md:border-zinc-200", className)}>
      <div className="flex items-center gap-2 border-b border-zinc-200 bg-white px-3 py-2">
        <span className="flex-1 truncate text-xs font-medium text-zinc-700">{doc.filename}</span>
        <Button variant="ghost" size="icon" onClick={() => setScale((s) => Math.max(0.5, s - 0.1))}>
          <ZoomOut className="h-4 w-4" />
        </Button>
        <span className="text-xs text-zinc-500">{Math.round(scale * 100)}%</span>
        <Button variant="ghost" size="icon" onClick={() => setScale((s) => Math.min(2.5, s + 0.1))}>
          <ZoomIn className="h-4 w-4" />
        </Button>
        <Button variant="ghost" size="icon" onClick={() => handlePageChange(effectivePage - 1)} disabled={effectivePage <= 1}>
          <ChevronLeft className="h-4 w-4" />
        </Button>
        <span className="text-xs text-zinc-500">{effectivePage}/{numPages || 1}</span>
        <Button variant="ghost" size="icon" onClick={() => handlePageChange(effectivePage + 1)} disabled={effectivePage >= numPages}>
          <ChevronRight className="h-4 w-4" />
        </Button>
      </div>

      <div className="flex items-center gap-2 border-b border-zinc-200 bg-white px-3 py-2">
        <div className="flex min-w-0 flex-1 items-center gap-2 rounded-lg border border-zinc-200 bg-zinc-50 px-2.5 py-2">
          <Search className="h-4 w-4 shrink-0 text-zinc-400" />
          <input
            value={searchQuery}
            onChange={(event) => setSearchQuery(event.target.value)}
            placeholder="Search in preview"
            className="w-full min-w-0 bg-transparent text-xs text-zinc-800 outline-none placeholder:text-zinc-400"
          />
        </div>
        <span className="min-w-12 text-right text-[11px] text-zinc-500">
          {searchMatchCount ? `${currentSearchDisplay}/${searchMatchCount}` : "0/0"}
        </span>
        <Button variant="ghost" size="icon" onClick={() => setActiveSearchIndex((value) => value - 1)} disabled={searchMatchCount === 0}>
          <ChevronLeft className="h-4 w-4" />
        </Button>
        <Button variant="ghost" size="icon" onClick={() => setActiveSearchIndex((value) => value + 1)} disabled={searchMatchCount === 0}>
          <ChevronRight className="h-4 w-4" />
        </Button>
      </div>

      <div ref={previewContentRef} className="min-h-0 flex-1 overflow-auto p-2 pb-[calc(env(safe-area-inset-bottom)+0.5rem)] md:pb-2">
        {isPdf ? (
          <Document
            file={fileRequest}
            onLoadSuccess={({ numPages: totalPages }) => {
              setNumPages(totalPages);
              window.requestAnimationFrame(() => {
                scrollToPage(Math.min(effectivePage, totalPages), "auto");
              });
            }}
            loading={<p className="p-4 text-xs text-zinc-400">Loading PDF...</p>}
            error={<p className="p-4 text-xs text-red-400">Failed to load PDF</p>}
            className="flex flex-col gap-4"
          >
            {Array.from({ length: numPages }, (_, index) => {
              const pageNumber = index + 1;
              const shouldRender =
                (pageNumber >= renderRange.start && pageNumber <= renderRange.end) ||
                Math.abs(pageNumber - effectivePage) <= 1;

              return (
                <div
                  key={pageNumber}
                  data-page-number={pageNumber}
                  ref={(node) => {
                    pageRefs.current[pageNumber] = node;
                  }}
                  className={cn(
                    "rounded-lg border border-transparent p-1 transition-colors",
                    effectivePage === pageNumber && "border-yellow-300 bg-yellow-50/40",
                  )}
                  style={shouldRender ? undefined : { height: placeholderHeight }}
                >
                  {shouldRender ? (
                    <Page
                      pageNumber={pageNumber}
                      width={pageWidth}
                      customTextRenderer={(props) => customTextRenderer(pageNumber, props as { str: string; itemIndex: number })}
                      onLoadSuccess={(page) => {
                        if (pageAspect === null && page.originalWidth) {
                          setPageAspect(page.originalHeight / page.originalWidth);
                        }
                      }}
                      onGetTextSuccess={(textContent) => {
                        const items = (textContent?.items ?? []) as Array<{ str?: string }>;
                        setPageTextItems((previous) => ({
                          ...previous,
                          [pageNumber]: items.map((item) => item.str ?? ""),
                        }));
                      }}
                      className="mx-auto shadow-md"
                    />
                  ) : (
                    <div
                      className="mx-auto flex h-full items-center justify-center rounded bg-white text-xs text-zinc-300 shadow-sm"
                      style={{ width: pageWidth }}
                    >
                      {pageNumber}
                    </div>
                  )}
                </div>
              );
            })}
          </Document>
        ) : isPreviewLoading ? (
          <p className="p-4 text-xs text-zinc-400">Loading preview...</p>
        ) : previewError ? (
          <p className="p-4 text-xs text-red-400">{previewError}</p>
        ) : previewPages.length > 0 ? (
          <div className="flex flex-col gap-4">
            {previewPages.map((page) => (
              <div
                key={page.page_number}
                ref={(node) => {
                  pageRefs.current[page.page_number] = node;
                }}
                className={cn(
                  "rounded-lg border border-zinc-200 bg-white p-4 shadow-sm",
                  effectivePage === page.page_number && "border-yellow-300 bg-yellow-50/40",
                )}
              >
                <div className="mb-4 flex items-center gap-2 text-xs font-medium text-zinc-500">
                  <FileSearch className="h-3.5 w-3.5" />
                  <span>{isDocx ? `Document section ${page.page_number}` : "Text content"}</span>
                </div>

                <div className="space-y-4">
                  {(page.blocks.length ? page.blocks : [{ kind: "paragraph", text: page.text }]).map((block, index) => {
                    return (
                      <div
                        key={`${page.page_number}-${index}`}
                        className={cn("whitespace-pre-wrap", getDocxBlockClass(block))}
                        dangerouslySetInnerHTML={{ __html: renderTextPreview(block.text) }}
                      />
                    );
                  })}
                </div>
              </div>
            ))}
          </div>
        ) : (
          <div className="rounded-lg bg-white p-4 shadow">
            <p className="text-xs text-zinc-500">
              Preview content is not available for this file.
            </p>
          </div>
        )}
      </div>
    </aside>
  );
}
