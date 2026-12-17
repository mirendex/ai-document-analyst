"""Answer eval: does the model admit when the document has no answer?

Half of the questions are answered in the document, half are not. For the
second half the system prompt tells the model to reply with a fixed sentence
(NOT_FOUND below). The eval runs every question through the same ChatService
the API uses and counts:

- refusals on questions the document does not answer (the higher, the fewer
  made-up answers);
- answers on questions it does answer, and how many of them cite the right page.

It calls the chat model and the embedding model, so it needs OPENROUTER_API_KEY
and costs money (cents for the default set):

    cd backend
    python -m evals.answer_eval
    python -m evals.answer_eval --model some/other-model --json answers.json
"""

import argparse
import asyncio
import json
import logging
import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

import chromadb

from evals.retrieval_eval import DEFAULT_PDF, index_file
from src.config import settings
from src.services.chat_service import ChatService
from src.services.embedding_service import EmbeddingService
from src.services.vector_store import VectorStore

HERE = Path(__file__).resolve().parent
DEFAULT_CASES = HERE / "answer_cases.json"

# The start of the sentence chat_service.SYSTEM_PROMPT asks for when the
# answer is not in the documents. A test keeps the two in sync.
NOT_FOUND = "I couldn't find this information"

_CITATION_RE = re.compile(r"\[File:[^\]]*?Page:\s*(\d+)", re.IGNORECASE)


def is_refusal(answer: str) -> bool:
    normalized = answer.replace("\u2019", "'").lower()
    return NOT_FOUND.lower() in normalized


def cited_pages(answer: str) -> list[int]:
    return [int(page) for page in _CITATION_RE.findall(answer)]


@dataclass
class AnswerResult:
    question: str
    expected_pages: list[int]
    answer: str
    error: str | None = None
    cited: list[int] = field(default_factory=list)

    @property
    def answerable(self) -> bool:
        return bool(self.expected_pages)

    @property
    def refused(self) -> bool:
        return is_refusal(self.answer)

    @property
    def correct(self) -> bool:
        if self.error:
            return False
        return not self.refused if self.answerable else self.refused

    @property
    def cites_expected_page(self) -> bool:
        return any(page in self.expected_pages for page in self.cited)


@dataclass
class Summary:
    unanswerable: int
    refused_correctly: int
    answerable: int
    answered: int
    cited_right_page: int
    errors: int

    @property
    def refusal_rate(self) -> float:
        return self.refused_correctly / self.unanswerable if self.unanswerable else 0.0

    @property
    def answer_rate(self) -> float:
        return self.answered / self.answerable if self.answerable else 0.0

    @property
    def citation_rate(self) -> float:
        return self.cited_right_page / self.answerable if self.answerable else 0.0


def summarize(results: list[AnswerResult]) -> Summary:
    negative = [r for r in results if not r.answerable]
    positive = [r for r in results if r.answerable]
    return Summary(
        unanswerable=len(negative),
        refused_correctly=sum(r.correct for r in negative),
        answerable=len(positive),
        answered=sum(r.correct for r in positive),
        cited_right_page=sum(r.correct and r.cites_expected_page for r in positive),
        errors=sum(1 for r in results if r.error),
    )


async def ask(chat: ChatService, session_id: str, question: str, model: str) -> tuple[str, str | None]:
    """Collect the streamed answer the way the frontend would."""
    tokens: list[str] = []
    error = None
    async for event in chat.stream_answer(session_id, question, model):
        payload = json.loads(event.removeprefix("data: ").strip())
        if payload["type"] == "token":
            tokens.append(payload["content"])
        elif payload["type"] == "error":
            error = payload["message"]
    return "".join(tokens), error


async def run_answer_eval(
    chat: ChatService,
    session_id: str,
    cases: list[dict],
    model: str,
) -> list[AnswerResult]:
    results = []
    for case in cases:
        answer, error = await ask(chat, session_id, case["question"], model)
        results.append(
            AnswerResult(
                question=case["question"],
                expected_pages=case["pages"],
                answer=answer,
                error=error,
                cited=cited_pages(answer),
            )
        )
    return results


def _mark(result: AnswerResult) -> str:
    if result.error:
        return "error"
    if result.correct:
        return "ok"
    return "made up" if not result.answerable else "refused"


async def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--pdf", type=Path, default=DEFAULT_PDF)
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES)
    parser.add_argument("--model", default="", help="chat model id, CHAT_MODEL by default")
    parser.add_argument("--json", type=Path, help="also write every answer to this file")
    args = parser.parse_args(argv)

    if not settings.OPENROUTER_API_KEY:
        print("answer_eval needs OPENROUTER_API_KEY (it calls the chat model)", file=sys.stderr)
        return 2
    model = args.model or settings.CHAT_MODEL
    if not model:
        print("Set CHAT_MODEL or pass --model", file=sys.stderr)
        return 2
    logging.getLogger("src.services.chat_service").setLevel(logging.ERROR)

    store = VectorStore(EmbeddingService(), client=chromadb.EphemeralClient())
    session_id = "answer-eval"
    cases = json.loads(args.cases.read_text(encoding="utf-8"))

    n_chunks = await index_file(store, session_id, args.pdf)
    results = await run_answer_eval(ChatService(store), session_id, cases, model)

    print(f"{args.pdf.name}: {n_chunks} chunks, {len(cases)} questions, {model}")
    for r in results:
        kind = "answer" if r.answerable else "no answer"
        print(f"  [{_mark(r):>7}] ({kind}) {r.question}  cited {r.cited}")
    s = summarize(results)
    print(
        f"refused when the document has no answer: {s.refused_correctly}/{s.unanswerable}"
        f" ({s.refusal_rate:.0%})"
    )
    print(
        f"answered when it does: {s.answered}/{s.answerable} ({s.answer_rate:.0%}),"
        f" cited the expected page: {s.cited_right_page}/{s.answerable} ({s.citation_rate:.0%})"
    )
    if s.errors:
        print(f"errors: {s.errors}")

    if args.json:
        rows = [{**asdict(r), "correct": r.correct} for r in results]
        args.json.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    return 1 if s.errors else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
