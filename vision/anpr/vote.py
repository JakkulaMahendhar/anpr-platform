"""Multi-frame voting: combine many noisy readings of one plate into one answer.

The vote is per character. Readings of the most supported length are aligned
position by position, so a single wrong character in one frame is outvoted even
if no frame ever repeats exactly.
"""

from collections import defaultdict
from dataclasses import dataclass


@dataclass(frozen=True)
class VoteResult:
    text: str
    confidence: float
    agreement: float
    reads: int


class PlateVoter:
    FULL_WEIGHT_WIDTH = 120  # plates at least this wide (px) count fully

    def __init__(self) -> None:
        self._reads: list[tuple[str, float, float]] = []  # text, confidence, weight

    def __len__(self) -> int:
        return len(self._reads)

    def add(self, text: str, confidence: float, plate_width: int) -> None:
        # Bigger, more confident readings are more trustworthy.
        size = min(plate_width / self.FULL_WEIGHT_WIDTH, 1.0)
        self._reads.append((text, confidence, max(confidence * size, 1e-6)))

    def result(self) -> VoteResult | None:
        if not self._reads:
            return None
        by_length: dict[int, float] = defaultdict(float)
        for text, _, weight in self._reads:
            by_length[len(text)] += weight
        length = max(by_length, key=by_length.__getitem__)
        pool = [r for r in self._reads if len(r[0]) == length]
        total = sum(w for _, _, w in pool)

        chars, shares = [], []
        for i in range(length):
            scores: dict[str, float] = defaultdict(float)
            for text, _, weight in pool:
                scores[text[i]] += weight
            best = max(scores, key=scores.__getitem__)
            chars.append(best)
            shares.append(scores[best] / total)

        return VoteResult(
            text="".join(chars),
            confidence=sum(c * w for _, c, w in pool) / total,
            agreement=sum(shares) / length,
            reads=len(self._reads),
        )
