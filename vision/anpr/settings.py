"""Pipeline tuning, loaded from config/pipeline.yaml (every value has a default)."""

import os
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field

from anpr.config import REPO_ROOT

DEFAULT_PIPELINE_FILE = REPO_ROOT / "config" / "pipeline.yaml"


class PipelineSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")  # a misspelled key is an error

    # Vehicle detection + tracking
    vehicle_model: str = "yolo11s.pt"
    vehicle_conf: float = Field(0.25, ge=0, le=1)
    vehicle_imgsz: int = 640
    device: str = "auto"  # auto | cpu | mps | cuda

    # Plate detection + OCR
    plate_model: str = "yolo-v9-t-640-license-plate-end2end"
    plate_conf: float = Field(0.4, ge=0, le=1)
    ocr_model: str = "cct-xs-v2-global-model"
    # "auto" or an explicit ONNX Runtime provider list, per stage
    plate_providers: list[str] | str = "auto"
    ocr_providers: list[str] | str = "auto"

    # Vehicles with no readable plate (e.g. parked bikes) are retried less often
    backoff_after_misses: int = Field(15, ge=1)
    backoff_every: int = Field(5, ge=1)  # then only every Nth frame

    # Which readings count
    min_plate_width: int = 50  # pixels; smaller plates are too blurry to trust
    min_ocr_conf: float = Field(0.5, ge=0, le=1)
    min_text_length: int = 4

    # When to emit a result for a vehicle
    min_reads: int = Field(3, ge=1)
    lost_after_s: float = 1.5  # track gone this long: the vehicle has left
    emit_after_s: float = 10.0  # emit anyway (parked or slow vehicles)
    dedupe_window_s: float = 30.0  # same plate again within this time is dropped


def load_settings(path: str | Path | None = None) -> PipelineSettings:
    path = Path(path or os.getenv("ANPR_PIPELINE_FILE") or DEFAULT_PIPELINE_FILE)
    if not path.exists():
        return PipelineSettings()
    return PipelineSettings.model_validate(yaml.safe_load(path.read_text()) or {})
