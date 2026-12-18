"""Per-camera pipeline: track vehicles, read plates in the zone, emit one event each.

The detector and plate reader are passed in, so this logic is tested without ML models.
"""

import re
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Protocol

import numpy as np

from anpr.settings import PipelineSettings
from anpr.types import PlateEvent, PlateRead, Vehicle
from anpr.vote import PlateVoter
from anpr.zone import Zone


class VehicleTracker(Protocol):
    def update(self, frame: np.ndarray) -> list[Vehicle]: ...


class PlateReader(Protocol):
    def read(self, vehicle_crop: np.ndarray) -> PlateRead | None: ...


@dataclass
class TrackState:
    first_seen_s: float
    last_seen_s: float
    labels: Counter = field(default_factory=Counter)
    voter: PlateVoter = field(default_factory=PlateVoter)
    first_read_s: float | None = None
    best_image: np.ndarray | None = None
    best_score: float = 0.0
    done: bool = False  # already reported: no more OCR for this vehicle
    misses: int = 0  # consecutive attempts without a usable reading
    skipped: int = 0


@dataclass
class FrameResult:
    vehicles: list[Vehicle]
    plate_boxes: dict[int, tuple[Vehicle, PlateRead]]
    events: list[PlateEvent]


class CameraPipeline:
    def __init__(
        self,
        camera_id: str,
        zone: Zone,
        tracker: VehicleTracker,
        reader: PlateReader,
        settings: PipelineSettings,
    ):
        self.camera_id = camera_id
        self.zone = zone
        self.tracker = tracker
        self.reader = reader
        self.settings = settings
        self.tracks: dict[int, TrackState] = {}
        self.recent: dict[str, float] = {}  # plate -> last reported time
        self.timings: dict[str, float] = defaultdict(float)
        self.frames = 0
        self.duplicates = 0
        self.reader_calls = 0

    def process(self, frame: np.ndarray, timestamp: float) -> FrameResult:
        s = self.settings
        self.frames += 1
        started = time.perf_counter()
        vehicles = self.tracker.update(frame)
        self.timings["detect+track"] += time.perf_counter() - started

        plates: dict[int, tuple[Vehicle, PlateRead]] = {}
        events: list[PlateEvent] = []
        for vehicle in vehicles:
            state = self.tracks.get(vehicle.track_id)
            if state is None:
                state = self.tracks[vehicle.track_id] = TrackState(timestamp, timestamp)
            state.last_seen_s = timestamp
            state.labels[vehicle.label] += vehicle.confidence
            if state.done or not self.zone.contains(vehicle.box.bottom_center):
                continue
            if self._back_off(state):
                continue

            started = time.perf_counter()
            read = self.reader.read(vehicle.box.crop(frame))
            self.timings["plate+ocr"] += time.perf_counter() - started
            self.reader_calls += 1
            if read is None or not self._accept(read):
                state.misses += 1
                continue
            state.misses = 0
            plates[vehicle.track_id] = (vehicle, read)
            self._record(state, read, timestamp)

        for track_id, state in list(self.tracks.items()):
            lost = timestamp - state.last_seen_s > s.lost_after_s
            first = state.first_read_s
            overdue = first is not None and timestamp - first >= s.emit_after_s
            if (lost or overdue) and (event := self._finish(track_id, state)):
                events.append(event)
            if lost:
                del self.tracks[track_id]

        return FrameResult(vehicles, plates, events)

    def flush(self) -> list[PlateEvent]:
        """Report everything still being tracked (end of a video or shutdown)."""
        events = [e for tid, st in self.tracks.items() if (e := self._finish(tid, st))]
        self.tracks.clear()
        return events

    def current_text(self, track_id: int) -> str | None:
        state = self.tracks.get(track_id)
        result = state.voter.result() if state else None
        return result.text if result else None

    def _back_off(self, state: TrackState) -> bool:
        """After many misses, try this vehicle only every Nth frame."""
        if state.misses < self.settings.backoff_after_misses:
            return False
        state.skipped += 1
        return state.skipped % self.settings.backoff_every != 0

    def _accept(self, read: PlateRead) -> bool:
        s = self.settings
        return (
            read.box.width >= s.min_plate_width
            and read.confidence >= s.min_ocr_conf
            and len(read.text) >= s.min_text_length
            and re.fullmatch(r"[A-Z0-9]+", read.text) is not None
        )

    def _record(self, state: TrackState, read: PlateRead, timestamp: float) -> None:
        state.voter.add(read.text, read.confidence, read.box.width)
        if state.first_read_s is None:
            state.first_read_s = timestamp
        score = read.confidence * read.box.width
        if score > state.best_score:
            state.best_score, state.best_image = score, read.image.copy()

    def _finish(self, track_id: int, state: TrackState) -> PlateEvent | None:
        if state.done or len(state.voter) < self.settings.min_reads:
            return None
        state.done = True
        result = state.voter.result()
        previous = self.recent.get(result.text)
        self.recent[result.text] = state.last_seen_s
        if previous is not None and state.first_seen_s - previous <= self.settings.dedupe_window_s:
            self.duplicates += 1  # usually the tracker gave one vehicle a second id
            return None
        return PlateEvent(
            camera_id=self.camera_id,
            track_id=track_id,
            vehicle_type=state.labels.most_common(1)[0][0],
            plate=result.text,
            confidence=round(result.confidence, 3),
            agreement=round(result.agreement, 3),
            reads=result.reads,
            first_seen_s=round(state.first_seen_s, 2),
            last_seen_s=round(state.last_seen_s, 2),
            plate_image=state.best_image,
        )
