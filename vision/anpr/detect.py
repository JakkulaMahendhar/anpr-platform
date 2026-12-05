"""Vehicle detection and tracking: YOLO11 + ByteTrack (Ultralytics, AGPL-3.0)."""

import os
from pathlib import Path

import numpy as np

from anpr.config import REPO_ROOT
from anpr.settings import PipelineSettings
from anpr.types import Box, Vehicle

# Must be set before ultralytics is imported: keep its settings inside the project
# and never let it pip-install packages at runtime.
os.environ.setdefault("YOLO_CONFIG_DIR", str(REPO_ROOT / ".ultralytics"))
os.environ.setdefault("YOLO_AUTOINSTALL", "false")
Path(os.environ["YOLO_CONFIG_DIR"]).mkdir(parents=True, exist_ok=True)

COCO_VEHICLES = {2: "car", 3: "motorcycle", 5: "bus", 7: "truck"}


def resolve_device(requested: str) -> str:
    if requested != "auto":
        return requested
    import torch

    if torch.cuda.is_available():
        return "cuda"
    return "mps" if torch.backends.mps.is_available() else "cpu"


class YoloVehicleTracker:
    """One instance per camera: it holds that camera's tracking state."""

    def __init__(self, settings: PipelineSettings, models_dir: Path = REPO_ROOT / "models"):
        from ultralytics import YOLO
        from ultralytics import settings as yolo_settings

        yolo_settings.update({"sync": False})  # no usage analytics
        models_dir.mkdir(exist_ok=True)
        self.model = YOLO(models_dir / settings.vehicle_model)  # downloaded on first use
        self.device = resolve_device(settings.device)
        self.conf = settings.vehicle_conf
        self.imgsz = settings.vehicle_imgsz

    def update(self, frame: np.ndarray) -> list[Vehicle]:
        result = self.model.track(
            frame,
            persist=True,
            tracker="bytetrack.yaml",
            classes=list(COCO_VEHICLES),
            conf=self.conf,
            imgsz=self.imgsz,
            device=self.device,
            verbose=False,
        )[0]
        boxes = result.boxes
        if boxes is None or boxes.id is None:
            return []
        return [
            Vehicle(int(tid), COCO_VEHICLES[int(cls)], float(conf), Box(*map(int, xyxy)))
            for tid, cls, conf, xyxy in zip(
                boxes.id.tolist(),
                boxes.cls.tolist(),
                boxes.conf.tolist(),
                boxes.xyxy.tolist(),
                strict=True,
            )
        ]
