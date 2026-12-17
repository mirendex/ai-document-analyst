"""The answer eval's scoring, checked offline with a scripted chat service."""

import json

from evals.answer_eval import (
    DEFAULT_CASES,
    NOT_FOUND,
    AnswerResult,
    cited_pages,
    is_refusal,
    run_answer_eval,
    summarize,
)
from src.services.chat_service import SYSTEM_PROMPT, ChatService


def test_refusal_phrase_matches_the_system_prompt():
    assert NOT_FOUND in SYSTEM_PROMPT


def test_is_refusal_tolerates_typographic_apostrophe_and_case():
    assert is_refusal("I couldn't find this information in the provided documents.")
    assert is_refusal("I couldn\u2019t find this information in the provided documents.")
    assert is_refusal("i COULDN'T find this information.")
    assert not is_refusal("A trade study compares options [File: a.pdf, Page: 247]")


def test_cited_pages():
    answer = "- X [File: h.pdf, Page: 247]\n- Y [File: h.pdf, Page:12] and [file: h.pdf, page: 3]"
    assert cited_pages(answer) == [247, 12, 3]
    assert cited_pages("no citations") == []


def test_summary_counts_each_kind_of_mistake():
    results = [
        AnswerResult("q1", [5], "Answer [File: d.pdf, Page: 5]", cited=[5]),
        AnswerResult("q2", [7], "Answer [File: d.pdf, Page: 9]", cited=[9]),
        AnswerResult("q3", [8], "I couldn't find this information in the provided documents."),
        AnswerResult("n1", [], "I couldn't find this information in the provided documents."),
        AnswerResult("n2", [], "Probably Paris."),
        AnswerResult("n3", [], "", error="The model did not answer."),
    ]
    s = summarize(results)
    assert (s.answerable, s.answered, s.cited_right_page) == (3, 2, 1)
    assert (s.unanswerable, s.refused_correctly, s.errors) == (3, 1, 1)
    assert s.refusal_rate == 1 / 3


class _ScriptedChat:
    """Streams a fixed answer per question in the API's event format."""

    def __init__(self, answers: dict[str, str]):
        self.answers = answers

    async def stream_answer(self, _session_id, question, _model):
        text = self.answers[question]
        for part in (text[: len(text) // 2], text[len(text) // 2 :]):
            yield ChatService._event("token", {"content": part})
        yield ChatService._event("sources", {"sources": []})
        yield ChatService._event("done", {})


async def test_run_answer_eval_joins_streamed_tokens():
    chat = _ScriptedChat(
        {
            "What is earned value?": "A progress measure [File: h.pdf, Page: 226]",
            "Who won the 2018 FIFA World Cup?": (
                "I couldn't find this information in the provided documents."
            ),
        }
    )
    cases = [
        {"question": "What is earned value?", "pages": [226]},
        {"question": "Who won the 2018 FIFA World Cup?", "pages": []},
    ]
    results = await run_answer_eval(chat, "s", cases, "test/model")
    assert [r.correct for r in results] == [True, True]
    assert results[0].cited == [226]
    assert results[0].answer.startswith("A progress measure")


def test_default_cases_have_both_kinds():
    cases = json.loads(DEFAULT_CASES.read_text(encoding="utf-8"))
    with_answer = [c for c in cases if c["pages"]]
    without = [c for c in cases if not c["pages"]]
    assert len(with_answer) >= 5 and len(without) >= 5
