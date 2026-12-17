"""BM25 keyword search over the chunks of one session.

Embeddings of a long chunk average over everything in it. A glossary page that
defines ten terms ends up close to none of them, so a short exact definition can
lose to a page that only mentions the word. Keyword search finds it by the rare
words of the question. VectorStore fuses both rankings.
"""

import math
import re
from collections import Counter

_TOKEN_RE = re.compile(r"\w+", re.UNICODE)

STOPWORDS = frozenset(
    [
        "a", "an", "and", "any", "are", "as", "at", "be", "been", "being", "but", "by", "can",
        "could", "did", "do", "does", "doing", "for", "from", "had", "has", "have", "how", "i",
        "if", "in", "into", "is", "it", "its", "may", "might", "must", "no", "not", "of", "on",
        "or", "our", "shall", "should", "so", "some", "such", "than", "that", "the", "their",
        "them", "then", "there", "these", "they", "this", "those", "to", "us", "was", "we",
        "were", "what", "when", "where", "which", "while", "who", "whom", "whose", "why",
        "will", "with", "would", "you", "your"
    ]
)


def _normalize(token: str) -> str:
    """A light stemmer: enough for plurals, which is most of what questions need."""
    if len(token) > 4 and token.endswith("ies"):
        return token[:-3] + "y"
    if len(token) > 3 and token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def tokenize(text: str) -> list[str]:
    return [
        _normalize(token)
        for token in _TOKEN_RE.findall(text.lower())
        if len(token) > 1 and token not in STOPWORDS
    ]


class Bm25Index:
    def __init__(self, documents: list[str], k1: float = 1.5, b: float = 0.75):
        self.k1 = k1
        self.b = b
        self._tfs = [Counter(tokenize(doc)) for doc in documents]
        self._lengths = [sum(tf.values()) for tf in self._tfs]
        self._avg_length = (sum(self._lengths) / len(self._lengths)) if self._lengths else 1.0
        self._n = len(documents)

        df: Counter[str] = Counter()
        for tf in self._tfs:
            df.update(tf.keys())
        self._idf = {term: self._idf_for(count) for term, count in df.items()}

    def __len__(self) -> int:
        return self._n

    def _idf_for(self, doc_freq: int) -> float:
        return math.log(1 + (self._n - doc_freq + 0.5) / (doc_freq + 0.5))

    def idf(self, term: str) -> float:
        # A word that never occurs gets the highest weight: a question about
        # "Australia" is not answered by a handbook that never names it.
        return self._idf.get(term, self._idf_for(0))

    def search(self, query: str, top_k: int) -> list[tuple[int, float, float]]:
        """Return (document index, BM25 score, coverage), best first.

        Coverage is the share of the question's word weight (by IDF) that the
        document contains, from 0 to 1. It says whether a keyword hit is about
        the question or only shares a common word with it.
        """
        terms = set(tokenize(query))
        if not terms or not self._n:
            return []
        total_weight = sum(self.idf(term) for term in terms)

        results = []
        for index, tf in enumerate(self._tfs):
            matched = [term for term in terms if term in tf]
            if not matched:
                continue
            norm = self.k1 * (1 - self.b + self.b * self._lengths[index] / self._avg_length)
            score = sum(
                self._idf[term] * tf[term] * (self.k1 + 1) / (tf[term] + norm) for term in matched
            )
            coverage = sum(self._idf[term] for term in matched) / total_weight
            results.append((index, score, coverage))

        results.sort(key=lambda item: item[1], reverse=True)
        return results[:top_k]
