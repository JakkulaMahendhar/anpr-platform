"""Run the ANPR pipeline on one camera.

python -m anpr.run --camera cam1                          # live RTSP stream
python -m anpr.run --camera cam1 --source clip.mp4 --video # a file, every frame
"""

import argparse
import logging
import sys
import time
from datetime import datetime
from pathlib import Path

from anpr.config import REPO_ROOT, load_cameras
from anpr.detect import YoloVehicleTracker
from anpr.output import EventWriter, annotate, video_writer
from anpr.pipeline import CameraPipeline
from anpr.plates import OnnxPlateReader
from anpr.settings import load_settings
from anpr.source import open_source
from anpr.zone import Zone


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--camera", default="cam1", help="camera id from config/cameras.yaml")
    parser.add_argument("--source", help="video file or URL (default: the camera's url)")
    parser.add_argument("--out", type=Path, help="output folder (default: data/output/...)")
    parser.add_argument("--video", action="store_true", help="also write annotated.mp4")
    parser.add_argument("--max-seconds", type=float, help="stop after this much video")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")

    cameras = {c.id: c for c in load_cameras().cameras}
    if args.camera not in cameras:
        parser.error(f"unknown camera {args.camera!r}; known: {', '.join(cameras)}")
    camera = cameras[args.camera]
    settings = load_settings()
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out_dir = args.out or REPO_ROOT / "data" / "output" / f"{camera.id}-{stamp}"

    print("loading models...")
    tracker, reader = YoloVehicleTracker(settings), OnnxPlateReader(settings)
    source = open_source(args.source or camera.url)
    writer = EventWriter(out_dir)
    pipeline: CameraPipeline | None = None
    video = None
    started = None

    def report(events):
        for e in events:
            writer.write(e)
            vehicle = f"#{e.track_id:<4} {e.vehicle_type:<10} {e.plate:<11}"
            scores = f"conf {e.confidence:.2f}  agreement {e.agreement:.2f}  reads {e.reads}"
            print(f"  {vehicle} {scores}")

    print(f"reading {args.source or camera.url} (Ctrl+C to stop)")
    try:
        for timestamp, frame in source:
            if pipeline is None:
                height, width = frame.shape[:2]
                zone = Zone(camera.zone_pixels(width, height))
                pipeline = CameraPipeline(camera.id, zone, tracker, reader, settings)
                if args.video:
                    video = video_writer(out_dir / "annotated.mp4", source.fps, (width, height))
                started = time.perf_counter()
            if args.max_seconds and timestamp > args.max_seconds:
                break
            result = pipeline.process(frame, timestamp)
            report(result.events)
            if video:
                video.write(annotate(frame, pipeline, result, writer.events))
    except KeyboardInterrupt:
        print("stopping...")
    finally:
        if pipeline:
            report(pipeline.flush())
        if video:
            video.release()
        writer.close()

    if not pipeline:
        print("no frames received", file=sys.stderr)
        return 1
    elapsed = time.perf_counter() - started
    print(f"\n{pipeline.frames} frames in {elapsed:.1f}s = {pipeline.frames / elapsed:.1f} FPS"
          f" | {len(writer.events)} plates | {pipeline.duplicates} duplicates dropped")  # fmt: skip
    print(f"  plate reader calls: {pipeline.reader_calls / pipeline.frames:.1f} per frame")
    for stage, seconds in pipeline.timings.items():
        print(f"  {stage:<13} {1000 * seconds / pipeline.frames:.1f} ms/frame")
    print(f"results: {out_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
