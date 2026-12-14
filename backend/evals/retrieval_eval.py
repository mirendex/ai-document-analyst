"""Retrieval eval: recall@k and MRR of the search pipeline on a real document.

Each case is a question and the pages that answer it. The script indexes the
document with the same DocumentProcessor and VectorStore the API uses, asks
every question and checks where the first relevant page lands.

    cd backend
    python -m evals.retrieval_eval                 # local hash embeddings, free
    python -m evals.retrieval_eval --remote        # EMBEDDING_MODEL via OpenRouter (paid)

The default sample is the NASA Systems Engineering Handbook shipped with the
frontend (frontend/public/samples/sample.pdf, 356 pages).
"""

import argparse
import asyncio
import json
import logging
import sys
from dataclasses import dataclass
from pathlib import Path

import chromadb

from src.config import settings
from src.services.document_processor import DocumentProcessor
from src.services.embedding_service import EmbeddingService
from src.services.vector_store import VectorStore

HERE = Path(__file__).resolve().parent
DEFAULT_PDF = HERE.parents[1] / "frontend" / "public" / "samples" / "sample.pdf"
DEFAULT_CASES = HERE / "retrieval_cases.json"


@dataclass
class CaseResult:
    question: str
    relevant: list[int]
    retrieved: list[int]

    @property
    def rank(self) -> int | None:
        """1-based rank of the first relevant page, or None if it was not retrieved."""
        for i, page in enumerate(self.retrieved, 1):
            if page in self.relevant:
                return i
        return None


def recall_at_k(results: list[CaseResult], k: int) -> float:
    if not results:
        return 0.0
    hits = sum(1 for r in results if r.rank is not None and r.rank <= k)
    return hits / len(results)


def mean_reciprocal_rank(results: list[CaseResult]) -> float:
    if not results:
        return 0.0
    return sum(1 / r.rank for r in results if r.rank) / len(results)


async def run_eval(
    store: VectorStore,
    session_id: str,
    cases: list[dict],
    k: int,
) -> list[CaseResult]:
    results = []
    for case in cases:
        chunks = await store.query(session_id, case["question"], n_results=k)
        pages = [c["metadata"]["page_number"] for c in chunks]
        results.append(CaseResult(case["question"], case["pages"], pages))
    return results


async def index_file(store: VectorStore, session_id: str, path: Path) -> int:
    processor = DocumentProcessor()
    pages = processor.parse(str(path), path.name)
    chunks = processor.chunk(pages)
    await store.add_chunks(session_id, "eval-doc", chunks)
    return len(chunks)


async def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--pdf", type=Path, default=DEFAULT_PDF)
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES)
    parser.add_argument("-k", type=int, default=5)
    parser.add_argument("--remote", action="store_true", help="use the configured embedding API (paid)")
    parser.add_argument("--min-recall", type=float, default=0.0, help="exit 1 below this recall@k")
    args = parser.parse_args(argv)

    if not args.remote:
        settings.OPENROUTER_API_KEY = ""
        # The service warns about the missing key on every batch; that is the point here.
        logging.getLogger("src.services.embedding_service").setLevel(logging.ERROR)
    elif not settings.OPENROUTER_API_KEY:
        print("--remote needs OPENROUTER_API_KEY", file=sys.stderr)
        return 2

    embedding = EmbeddingService()
    store = VectorStore(embedding, client=chromadb.EphemeralClient())
    session_id = "retrieval-eval"
    cases = json.loads(args.cases.read_text(encoding="utf-8"))

    n_chunks = await index_file(store, session_id, args.pdf)
    results = await run_eval(store, session_id, cases, args.k)

    mode = f"remote ({settings.EMBEDDING_MODEL})" if args.remote else "local hash embeddings"
    print(f"{args.pdf.name}: {n_chunks} chunks, {len(cases)} questions, {mode}")
    for r in results:
        mark = f"rank {r.rank}" if r.rank else "miss"
        print(f"  [{mark:>6}] {r.question}  expected {r.relevant}, got {r.retrieved}")
    recall = recall_at_k(results, args.k)
    print(f"recall@{args.k} = {recall:.2f}   MRR = {mean_reciprocal_rank(results):.2f}")
    return 1 if recall < args.min_recall else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
