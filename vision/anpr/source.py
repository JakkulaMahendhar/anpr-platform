"""Video sources: a file (every frame, repeatable) or a live stream (latest frame)."""

import logging
import os
import threading
import time
from collections.abc import Iterator
from pathlib import Path

# Force RTSP over TCP: no packet loss / smeared frames on lossy networks.
os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "rtsp_transport;tcp")

import cv2
import numpy as np

log = logging.getLogger(__name__)

Frame = tuple[float, np.ndarray]  # (timestamp in seconds from start, image)


class FileSource:
    """Every frame in order, timestamps from the file's frame rate."""

    def __init__(self, path: str | Path):
        self.cap = cv2.VideoCapture(str(path))
        if not self.cap.isOpened():
            raise OSError(f"cannot open video file: {path}")
        self.fps = self.cap.get(cv2.CAP_PROP_FPS) or 25.0

    def __iter__(self) -> Iterator[Frame]:
        index = 0
        try:
            while True:
                ok, frame = self.cap.read()
                if not ok:
                    return
                yield index / self.fps, frame
                index += 1
        finally:
            self.cap.release()


class StreamSource:
    """Live camera. A thread keeps only the newest frame, so a slow model skips frames
    instead of falling further and further behind. Reconnects if the stream drops."""

    def __init__(self, url: str, reconnect_s: float = 2.0, timeout_ms: int = 5000):
        self.url, self.reconnect_s, self.timeout_ms = url, reconnect_s, timeout_ms
        self.fps = 25.0
        self._latest: np.ndarray | None = None
        self._new = threading.Event()
        self._stop = threading.Event()

    def _reader(self) -> None:
        params = [
            cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, self.timeout_ms,
            cv2.CAP_PROP_READ_TIMEOUT_MSEC, self.timeout_ms,
        ]  # fmt: skip
        while not self._stop.is_set():
            cap = cv2.VideoCapture(self.url, cv2.CAP_FFMPEG, params)
            while not self._stop.is_set() and cap.isOpened():
                ok, frame = cap.read()
                if not ok:
                    break
                self._latest = frame
                self._new.set()
            cap.release()
            if not self._stop.is_set():
                log.warning("stream lost, reconnecting in %.0fs", self.reconnect_s)
                self._stop.wait(self.reconnect_s)

    def __iter__(self) -> Iterator[Frame]:
        thread = threading.Thread(target=self._reader, daemon=True)
        thread.start()
        started = time.monotonic()
        try:
            while True:
                if not self._new.wait(timeout=1.0):
                    continue
                self._new.clear()
                yield time.monotonic() - started, self._latest
        finally:
            self._stop.set()
            thread.join(timeout=self.timeout_ms / 1000 + 1)


def open_source(url: str) -> FileSource | StreamSource:
    return StreamSource(url) if "://" in url else FileSource(url)
