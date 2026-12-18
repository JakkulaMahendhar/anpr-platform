import csv

import numpy as np
import pytest
from pydantic import ValidationError

from anpr.output import EventWriter
from anpr.plates import resolve_providers
from anpr.settings import DEFAULT_PIPELINE_FILE, PipelineSettings, load_settings
from anpr.source import FileSource, StreamSource, open_source
from anpr.tools.evaluate import edit_distance, latest_events, score
from anpr.types import Box, PlateEvent
from anpr.zone import Zone


def test_box_geometry_and_clipping():
    box = Box(-5, 10, 50, 40)
    assert box.bottom_center == (22.5, 40.0)
    assert box.clip(30, 30) == Box(0, 10, 30, 30)
    assert box.crop(np.zeros((30, 30, 3))).shape == (20, 30, 3)
    assert Box(1, 2, 3, 4).offset(10, 20) == Box(11, 22, 13, 24)


def test_zone_contains():
    zone = Zone([(0, 0), (10, 0), (10, 10), (0, 10)])
    assert zone.contains((5, 5))
    assert zone.contains((10, 5))  # on the edge
    assert not zone.contains((11, 5))


def test_repo_pipeline_file_is_valid():
    assert load_settings(DEFAULT_PIPELINE_FILE).min_reads >= 1


def test_missing_pipeline_file_gives_defaults(tmp_path):
    assert load_settings(tmp_path / "none.yaml") == PipelineSettings()


def test_misspelled_setting_is_rejected(tmp_path):
    path = tmp_path / "p.yaml"
    path.write_text("min_read: 3\n")
    with pytest.raises(ValidationError):
        load_settings(path)


def test_providers():
    cpu = "CPUExecutionProvider"
    coreml = "CoreMLExecutionProvider"
    assert resolve_providers("auto", coreml, [cpu]) == [cpu]
    assert resolve_providers("auto", cpu, [coreml, cpu]) == [cpu]
    chosen = resolve_providers("auto", coreml, [coreml, cpu])
    assert chosen[0][0] == coreml and chosen[1] == cpu
    assert resolve_providers([cpu], coreml, [coreml]) == [cpu]


def test_source_type_follows_url():
    assert isinstance(open_source("rtsp://localhost:8554/cam1"), StreamSource)
    with pytest.raises(OSError):
        open_source("/no/such/file.mp4")


def test_file_source_yields_every_frame_with_timestamps(tmp_path):
    import cv2

    path = tmp_path / "clip.mp4"
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 10, (64, 48))
    for _ in range(5):
        writer.write(np.zeros((48, 64, 3), np.uint8))
    writer.release()
    assert [round(t, 1) for t, _ in FileSource(path)] == [0.0, 0.1, 0.2, 0.3, 0.4]


def test_event_writer(tmp_path):
    writer = EventWriter(tmp_path)
    image = np.zeros((10, 40, 3), np.uint8)
    writer.write(PlateEvent("cam1", 7, "car", "KA01AB1234", 0.9, 1.0, 5, 0.0, 1.0, image))
    writer.close()
    row = next(csv.DictReader((tmp_path / "events.csv").open()))
    assert row["plate"] == "KA01AB1234" and row["track_id"] == "7"
    assert (tmp_path / row["plate_image"]).is_file()


def test_score():
    assert edit_distance("KA01", "KA01") == 0
    assert edit_distance("KAO1", "KA01") == 1
    result = score(["KA01AB1234", "7A02CD5678", "ZZ99"], ["ka 01 ab 1234", "KA02CD5678"])
    assert (result.exact, result.expected, result.reported, result.extra) == (1, 2, 3, 2)
    assert result.char_accuracy == pytest.approx(0.95)


def test_score_with_no_predictions():
    assert score([], ["KA01"]).char_accuracy == 0.0


def test_latest_events(tmp_path):
    with pytest.raises(FileNotFoundError):
        latest_events(tmp_path)
    (tmp_path / "run1").mkdir()
    (tmp_path / "run1" / "events.csv").write_text("plate\n")
    assert latest_events(tmp_path).parent.name == "run1"
