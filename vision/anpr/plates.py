"""Plate detection (open-image-models) and OCR (fast-plate-ocr), both on ONNX Runtime."""

import os

import cv2
import numpy as np

from anpr.settings import PipelineSettings
from anpr.types import Box, PlateRead

PROVIDER_OPTIONS = {
    # With default options CoreML raises on the detector when a crop has no plate
    # (an empty dynamic output). These keep dynamic nodes on CPU; detections matched
    # the CPU provider exactly in the Milestone 1 benchmark.
    "CoreMLExecutionProvider": {"RequireStaticInputShapes": "1", "ModelFormat": "MLProgram"},
}


def resolve_providers(
    requested: list[str] | str, preferred: str, available: list[str] | None = None
) -> list:
    """ "auto" picks `preferred` when this machine has it, with CPU as the fallback."""
    if requested != "auto":
        return list(requested)
    if available is None:
        import onnxruntime

        available = onnxruntime.get_available_providers()
    cpu = "CPUExecutionProvider"
    if preferred == cpu or preferred not in available:
        return [cpu]
    options = PROVIDER_OPTIONS.get(preferred)
    return [(preferred, options) if options else preferred, cpu]


def use_certifi_certificates() -> None:
    """Model downloads use urllib, which has no CA certificates on some Python installs
    (notably python.org builds on macOS). Verification stays on."""
    import certifi

    os.environ.setdefault("SSL_CERT_FILE", certifi.where())


class OnnxPlateReader:
    def __init__(self, settings: PipelineSettings):
        use_certifi_certificates()
        from fast_plate_ocr import LicensePlateRecognizer
        from open_image_models import create_detector

        # Measured on Apple Silicon: CoreML runs the detector about 4x faster, but
        # the small OCR model is about 2x faster on CPU.
        self.detector = create_detector(
            settings.plate_model,
            conf_thresh=settings.plate_conf,
            providers=resolve_providers(settings.plate_providers, "CoreMLExecutionProvider"),
        )
        self.ocr = LicensePlateRecognizer(
            settings.ocr_model,
            providers=resolve_providers(settings.ocr_providers, "CPUExecutionProvider"),
        )

    def read(self, vehicle_crop: np.ndarray) -> PlateRead | None:
        if vehicle_crop.size == 0:
            return None
        detections = self.detector.predict(vehicle_crop)
        if not detections:
            return None

        def score(d) -> float:  # prefer confident, large plates
            b = d.bounding_box
            return d.confidence * (b.x2 - b.x1) * (b.y2 - b.y1)

        b = max(detections, key=score).bounding_box
        box = Box(int(b.x1), int(b.y1), int(b.x2), int(b.y2))
        image = box.crop(vehicle_crop)
        if image.size == 0:
            return None
        # The OCR model expects RGB; OpenCV frames are BGR.
        prediction = self.ocr.run(cv2.cvtColor(image, cv2.COLOR_BGR2RGB), return_confidence=True)[0]
        text = prediction.plate.strip("_")
        if not text:
            return None
        confidence = float(np.mean(prediction.char_probs[: len(text)]))
        return PlateRead(text=text, confidence=confidence, box=box, image=image)
