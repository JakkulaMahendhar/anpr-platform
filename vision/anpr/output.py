"""Milestone 1 outputs: events.csv, plate images and an annotated video.

(Milestone 4 replaces the CSV with the event queue, database and object storage.)
"""

import csv
from pathlib import Path

import cv2
import numpy as np

from anpr.pipeline import CameraPipeline, FrameResult
from anpr.types import PlateEvent

CSV_FIELDS = [
    "camera_id", "track_id", "vehicle_type", "plate", "confidence",
    "agreement", "reads", "first_seen_s", "last_seen_s", "plate_image",
]  # fmt: skip

YELLOW, RED, GREEN = (10, 214, 255), (90, 61, 255), (157, 229, 46)  # BGR
WHITE, BLACK = (255, 255, 255), (0, 0, 0)


class EventWriter:
    def __init__(self, out_dir: Path):
        self.out_dir = out_dir
        (out_dir / "plates").mkdir(parents=True, exist_ok=True)
        self._file = (out_dir / "events.csv").open("w", newline="")
        self._csv = csv.DictWriter(self._file, fieldnames=CSV_FIELDS)
        self._csv.writeheader()
        self.events: list[PlateEvent] = []

    def write(self, event: PlateEvent) -> None:
        image_name = ""
        if event.plate_image is not None:
            image_name = f"plates/{event.camera_id}_{event.track_id}_{event.plate}.jpg"
            cv2.imwrite(str(self.out_dir / image_name), event.plate_image)
        row = {k: getattr(event, k) for k in CSV_FIELDS if k != "plate_image"}
        self._csv.writerow(row | {"plate_image": image_name})
        self._file.flush()
        self.events.append(event)

    def close(self) -> None:
        self._file.close()


def _label(img: np.ndarray, text: str, x: int, y: int, bg: tuple, fg: tuple = BLACK) -> None:
    (w, h), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.6, 2)
    y = max(y, h + 10)
    cv2.rectangle(img, (x, y - h - 10), (x + w + 10, y), bg, -1)
    cv2.putText(img, text, (x + 5, y - 5), cv2.FONT_HERSHEY_SIMPLEX, 0.6, fg, 2, cv2.LINE_AA)


def annotate(
    frame: np.ndarray, pipeline: CameraPipeline, result: FrameResult, recent: list[PlateEvent]
) -> np.ndarray:
    img = frame.copy()
    cv2.polylines(img, [pipeline.zone.points], True, YELLOW, 2)
    for v in result.vehicles:
        in_zone = pipeline.zone.contains(v.box.bottom_center)
        colour = RED if in_zone else (160, 160, 160)
        cv2.rectangle(img, (v.box.x1, v.box.y1), (v.box.x2, v.box.y2), colour, 2)
        text = pipeline.current_text(v.track_id)
        _label(img, f"#{v.track_id} {v.label}" + (f"  {text}" if text else ""),
               v.box.x1, v.box.y1, colour, WHITE)  # fmt: skip
    for vehicle, read in result.plate_boxes.values():
        p = read.box.offset(max(vehicle.box.x1, 0), max(vehicle.box.y1, 0))
        cv2.rectangle(img, (p.x1, p.y1), (p.x2, p.y2), GREEN, 2)

    # Our results panel, top right (kept clear of most camera overlays).
    x = img.shape[1] - 330
    _label(img, "ANPR PLATFORM - PLATES READ", x, 70, YELLOW)
    for i, e in enumerate(recent[-5:][::-1]):
        _label(img, f"{e.plate}  {e.confidence:.2f}  #{e.track_id}", x, 100 + i * 30, BLACK, GREEN)
    return img


def video_writer(path: Path, fps: float, size: tuple[int, int]) -> cv2.VideoWriter:
    for codec in ("avc1", "mp4v"):  # H.264 where available, else MPEG-4
        writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*codec), fps, size)
        if writer.isOpened():
            return writer
    raise OSError(f"cannot create video file: {path}")
