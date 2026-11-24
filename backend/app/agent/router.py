"""Embedding router (ADR-007): decide the route without an LLM call.

The message is embedded with BGE-M3 (already loaded for retrieval) and compared with a few
labelled example utterances per route. The route of the closest examples wins, but only if it
beats "question" by MARGIN (and, for "summarise", the message contains a summary word); when
unsure we fall back to "question", the safe default (it still answers from the documents or
refuses). An explicit "summarise ..." command always routes to
summarise, and "remember that ..." stores a preference.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

import numpy as np

EXAMPLES: dict[str, list[str]] = {
    "small_talk": [
        "hi",
        "hello there",
        "good morning",
        "good evening",
        "hey, how are you?",
        "thanks",
        "thank you so much",
        "great, that helps",
        "ok cool",
        "bye",
        "who are you?",
        "what can you do?",
        "are you a bot?",
        "you are very helpful",
    ],
    "summarise": [
        "summarise the exam circular",
        "give me a summary of the hostel rules",
        "summarize my lesson plan",
        "what are the key points of the fee structure document",
        "tl;dr of the internship policy",
        "brief overview of the leave policy document",
        "can you sum up the research seed grant policy",
        "main points of my FDP report",
    ],
    "question": [
        "what is the minimum attendance for the ESE",
        "how many casual leaves do I get",
        "when is the ISE-2 exam",
        "what is the fee for revaluation",
        "who approves duty leave",
        "what is ATKT",
        "what are the latest UGC regulations",
        "deadline for the seed grant",
        "which students scored below 10 in UT1",
        "how is CGPA converted to percentage",
        "can I carry forward casual leave",
        "what time does the library close",
        "which documents do I have",
        "list my uploaded files",
    ],
}
MARGIN = 0.05
SUMMARISE_CMD = re.compile(
    r"^\s*(please\s+)?(summari[sz]e|give\s+(me\s+)?a\s+summary\s+of|summary\s+of)\b", re.I
)
# Similarity alone may only pick "summarise" when the message also asks for a summary in plain
# words; otherwise a question that merely shares topic words with a summary example (live
# golden g-005: "If a student gets a PPO from their internship company ...") got a whole-document
# summary instead of an answer.
SUMMARY_CUE = re.compile(
    r"\b(summar\w*|sum\s+(it\s+|this\s+|that\s+)?up|overview|tl;?\s?dr|gist|highlights?|"
    r"key\s+(points|takeaways|facts)|main\s+(points|ideas)|brief\s+me|in\s+brief|recap)\b",
    re.I,
)
REMEMBER_CMD = re.compile(
    r"^\s*(please\s+)?(remember\s+(that\s+)?|from\s+now\s+on,?\s+|note\s+that\s+i\s+)(?P<pref>.+)",
    re.I,
)


class EmbeddingRouter:
    def __init__(self, embed_texts: Callable[[list[str]], Any]) -> None:
        self.embed_texts = embed_texts
        self._labels: list[str] = []
        self._matrix: np.ndarray | None = None

    def _ensure(self) -> None:
        if self._matrix is None:
            texts, labels = [], []
            for label, examples in EXAMPLES.items():
                texts += examples
                labels += [label] * len(examples)
            self._matrix = np.asarray(self.embed_texts(texts), dtype=np.float32)
            self._labels = labels

    def scores(self, message: str) -> dict[str, float]:
        self._ensure()
        assert self._matrix is not None
        q = np.asarray(self.embed_texts([message]), dtype=np.float32)[0]
        sims = self._matrix @ q
        out: dict[str, float] = {}
        for label, s in zip(self._labels, sims, strict=True):
            out[label] = max(out.get(label, -1.0), float(s))
        return out

    def route(self, message: str) -> str:
        if REMEMBER_CMD.match(message):
            return "remember"
        if SUMMARISE_CMD.match(message):
            return "summarise"
        s = self.scores(message)
        best = max(s, key=s.get)
        if best != "question" and s[best] - s["question"] < MARGIN:
            return "question"
        if best == "summarise" and not SUMMARY_CUE.search(message):
            return "question"  # topic words alone ("internship ...") are not a summary request
        return best
