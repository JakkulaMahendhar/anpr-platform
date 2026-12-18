"""Monitoring zone: plates are read only for vehicles standing inside the polygon."""

import cv2
import numpy as np


class Zone:
    def __init__(self, points: list[tuple[int, int]]):
        self.points = np.array(points, dtype=np.int32)

    def contains(self, point: tuple[float, float]) -> bool:
        return cv2.pointPolygonTest(self.points, point, False) >= 0
