"""Plain data types shared by the pipeline stages (no ML imports)."""

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Box:
    x1: int
    y1: int
    x2: int
    y2: int

    @property
    def width(self) -> int:
        return max(0, self.x2 - self.x1)

    @property
    def height(self) -> int:
        return max(0, self.y2 - self.y1)

    @property
    def bottom_center(self) -> tuple[float, float]:
        """Where the vehicle touches the road: used for the monitoring zone."""
        return ((self.x1 + self.x2) / 2, float(self.y2))

    def clip(self, width: int, height: int) -> "Box":
        return Box(
            max(0, min(self.x1, width)),
            max(0, min(self.y1, height)),
            max(0, min(self.x2, width)),
            max(0, min(self.y2, height)),
        )

    def crop(self, image: np.ndarray) -> np.ndarray:
        b = self.clip(image.shape[1], image.shape[0])
        return image[b.y1 : b.y2, b.x1 : b.x2]

    def offset(self, dx: int, dy: int) -> "Box":
        return Box(self.x1 + dx, self.y1 + dy, self.x2 + dx, self.y2 + dy)


@dataclass(frozen=True)
class Vehicle:
    track_id: int
    label: str  # car | motorcycle | bus | truck
    confidence: float
    box: Box


@dataclass(frozen=True)
class PlateRead:
    """One OCR reading of one plate in one frame."""

    text: str
    confidence: float  # mean character probability
    box: Box  # plate position inside the vehicle crop
    image: np.ndarray  # plate crop (BGR)


@dataclass
class PlateEvent:
    """The single result reported for a tracked vehicle."""

    camera_id: str
    track_id: int
    vehicle_type: str
    plate: str
    confidence: float  # mean OCR confidence of the supporting readings
    agreement: float  # share of the vote behind the winning characters
    reads: int
    first_seen_s: float
    last_seen_s: float
    plate_image: np.ndarray | None = None
