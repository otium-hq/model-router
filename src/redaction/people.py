"""Finds names and addresses, which have no format, with OpenAI's privacy-filter model."""

from bisect import bisect_left, bisect_right
from collections.abc import Callable, Sequence
from functools import lru_cache
from pathlib import Path
from threading import Lock
from typing import Final, Self

import numpy as np
import onnxruntime as ort
from numpy.typing import NDArray
from pydantic import BaseModel, ConfigDict
from tokenizers import Tokenizer

from src.redaction.evidence import AFTER_CUE, CUE, LEANS, is_believable
from src.redaction.text import Span

# The model's own order: O, then begin, inside, end and single for each
ENTITIES: Final = (
    "account_number",
    "private_address",
    "private_date",
    "private_email",
    "private_person",
    "private_phone",
    "private_url",
    "secret",
)
LABELS: Final = ("O", *(f"{part}-{name}" for name in ENTITIES for part in "BIES"))
# Reason: dates and links are mostly harmless, and the model needs them to do the job
KINDS: Final = {
    "private_person": "person",
    "private_address": "address",
    "private_email": "email",
    "private_phone": "phone",
    "account_number": "account",
    "secret": "secret",  # nosec B105: a label, not a password
}
# Added to each label's score. Dates and links get none
LEAN: Final = np.array(
    [LEANS.get(KINDS.get(label[2:], ""), 0.0) for label in LABELS], dtype=np.float64
)
PIECE: Final = 500
OVERLAP: Final = 128
KEPT_TEXTS: Final = 2048
NEVER: Final = -1e9


class Token(BaseModel):
    """One token and where it is in the text."""

    model_config = ConfigDict(frozen=True)

    id: int
    start: int
    end: int


# One row per token, one column per label
Scores = NDArray[np.float64]
Tokenize = Callable[[str], list[Token]]
RunModel = Callable[[list[int]], Scores]
# How far a stretch of text is above "nothing", for the kind asked about
MarginAt = Callable[[int, int], float]


def _may_follow(before: str, after: str) -> bool:
    """B and I need an I or E of the same entity next, anything else starts fresh."""
    if before[0] in "BI":
        return after[0] in "IE" and after[2:] == before[2:]
    return after[0] in "OBS"


MOVES: Final = np.array(
    [[0.0 if _may_follow(a, b) else NEVER for b in LABELS] for a in LABELS]
)
STARTS: Final = np.array([0.0 if label[0] in "OBS" else NEVER for label in LABELS])
ENDS: Final = np.array([0.0 if label[0] in "OES" else NEVER for label in LABELS])


def _best_labels(scores: Scores) -> list[str]:
    """The likeliest run of labels that makes sense as a whole (Viterbi)."""
    odds = scores - np.logaddexp.reduce(scores, axis=1, keepdims=True) + LEAN
    total = odds[0] + STARTS
    came_from: list[NDArray[np.intp]] = []
    for row in odds[1:]:
        options = total[:, None] + MOVES
        best = options.argmax(axis=0)
        came_from.append(best)
        total = options[best, np.arange(len(LABELS))] + row
    path = [int((total + ENDS).argmax())]
    for best in reversed(came_from):
        path.append(int(best[path[-1]]))
    return [LABELS[label] for label in reversed(path)]


def _margin(scores: Scores, entities: Sequence[str]) -> float:
    """How far the best token for these entities is above "nothing"."""
    columns = [i for i, label in enumerate(LABELS) if label[2:] in entities]
    return float((scores[:, columns].max(axis=1) - scores[:, 0]).max())


def _margin_at(
    tokens: list[Token], scores: Scores, entities: Sequence[str]
) -> MarginAt:
    def margin(start: int, end: int) -> float:
        first = bisect_right(tokens, start, key=lambda token: token.end)
        last = bisect_left(tokens, end, key=lambda token: token.start)
        return _margin(scores[first:last], entities) if first < last else NEVER

    return margin


def _after_cues(text: str, margin_at: MarginAt) -> list[Span]:
    """The word after "my sister", if the model gives it any chance of being a name."""
    return [
        Span(start=cue.start("name"), end=cue.end("name"), kind="person")
        for cue in CUE.finditer(text)
        if margin_at(*cue.span("name")) > -AFTER_CUE
    ]


class PeopleFinder:
    """Runs the model over a text, in pieces if it's long."""

    def __init__(self, tokenize: Tokenize, run_model: RunModel) -> None:
        """Take the model as two functions, so tests don't need its 900 MB."""
        self.tokenize = tokenize
        self._run_model = run_model
        # Reason: every turn sends the whole chat again, only the new part should cost time
        self._find_once = lru_cache(maxsize=KEPT_TEXTS)(self._find)
        self._lock_for = lru_cache(maxsize=KEPT_TEXTS)(lambda _text: Lock())
        self._locks = Lock()

    @classmethod
    def load(cls, folder: Path, threads: int) -> Self:
        """Open the model from a folder with tokenizer.json and onnx/model_q4.onnx."""
        # Reason: onnxruntime ships no types for it
        options = ort.SessionOptions()  # ty: ignore[possibly-missing-attribute]
        options.intra_op_num_threads = threads
        session = ort.InferenceSession(folder / "onnx" / "model_q4.onnx", options)
        tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))

        def tokenize(text: str) -> list[Token]:
            encoded = tokenizer.encode(text, add_special_tokens=False)
            return [
                Token(id=token, start=start, end=end)
                for token, (start, end) in zip(
                    encoded.ids, encoded.offsets, strict=True
                )
            ]

        def run_model(ids: list[int]) -> Scores:
            batch = np.array([ids], dtype=np.int64)
            inputs = {"input_ids": batch, "attention_mask": np.ones_like(batch)}
            return np.asarray(session.run(None, inputs)[0])[0].astype(np.float64)

        return cls(tokenize, run_model)

    def find(self, text: str) -> list[Span]:
        """Find names and addresses. The same text asked for twice at once is worked out once."""
        with self._locks:
            lock = self._lock_for(text)
        with lock:
            return self._find_once(text)

    def _score(self, ids: list[int]) -> Scores:
        """Each piece sees some text on both sides, and only its own middle counts."""
        parts: list[Scores] = []
        for start in range(0, len(ids), PIECE):
            first = max(0, start - OVERLAP)
            scores = self._run_model(ids[first : start + PIECE + OVERLAP])
            parts.append(scores[start - first : start - first + PIECE])
        return np.concatenate(parts)

    def _find(self, text: str) -> list[Span]:
        tokens = self.tokenize(text)
        if not tokens:
            return []
        scores = self._score([token.id for token in tokens])
        spans: list[Span] = []
        first = 0
        for last, label in enumerate(_best_labels(scores)):
            if label[0] in "BS":
                first = last
            if label[0] in "ES" and label[2:] in KINDS:
                start, end = tokens[first].start, tokens[last].end
                start += len(text[start:end]) - len(text[start:end].lstrip())
                kind = KINDS[label[2:]]
                # Reason: the model takes the end of a sentence for part of an address
                if kind != "secret":
                    end = start + len(text[start:end].rstrip(" .,;:!?"))
                margin = _margin(scores[first : last + 1], [label[2:]])
                if is_believable(text, start, end, kind, margin):
                    spans.append(Span(start=start, end=end, kind=kind))
        return spans + _after_cues(text, _margin_at(tokens, scores, ["private_person"]))
