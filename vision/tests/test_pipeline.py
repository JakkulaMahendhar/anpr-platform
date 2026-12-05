"""Pipeline behaviour with a scripted tracker and plate reader (no ML models)."""

import numpy as np
import pytest

from anpr.pipeline import CameraPipeline
from anpr.settings import PipelineSettings
from anpr.types import Box, PlateRead, Vehicle
from anpr.zone import Zone

FRAME = np.zeros((100, 200, 3), dtype=np.uint8)
ZONE = Zone([(0, 40), (200, 40), (200, 100), (0, 100)])
IN_ZONE = Box(10, 20, 90, 80)
OUT_OF_ZONE = Box(10, 0, 90, 30)


class Tracker:
    def __init__(self):
        self.vehicles: list[Vehicle] = []

    def update(self, frame):
        return self.vehicles


class Reader:
    def __init__(self, text="KA01AB1234", confidence=0.9, width=80):
        self.text, self.confidence, self.width = text, confidence, width
        self.calls = 0

    def read(self, crop):
        self.calls += 1
        if self.text is None:
            return None
        image = np.zeros((10, self.width, 3), dtype=np.uint8)
        return PlateRead(self.text, self.confidence, Box(0, 0, self.width, 10), image)


def car(track_id=1, box=IN_ZONE, label="car"):
    return Vehicle(track_id, label, 0.9, box)


def build(reader=None, **settings):
    tracker, reader = Tracker(), reader or Reader()
    config = PipelineSettings(**settings)
    return CameraPipeline("cam1", ZONE, tracker, reader, config), tracker, reader


def run(pipeline, tracker, vehicles, start, count, step=0.1):
    tracker.vehicles = vehicles
    return [e for i in range(count) for e in pipeline.process(FRAME, start + i * step).events]


def test_one_event_per_vehicle_after_it_leaves():
    p, tracker, _ = build()
    assert run(p, tracker, [car()], 0.0, 10) == []
    events = run(p, tracker, [], 1.0, 20)
    assert [(e.plate, e.track_id, e.reads, e.vehicle_type) for e in events] == [
        ("KA01AB1234", 1, 10, "car")
    ]
    assert events[0].plate_image is not None
    assert p.flush() == []


def test_plates_are_not_read_outside_the_zone():
    p, tracker, reader = build()
    run(p, tracker, [car(box=OUT_OF_ZONE)], 0.0, 5)
    assert reader.calls == 0
    assert p.flush() == []


def test_too_few_readings_are_not_reported():
    p, tracker, _ = build(min_reads=3)
    run(p, tracker, [car()], 0.0, 2)
    assert p.flush() == []


@pytest.mark.parametrize(
    "reader",
    [Reader(width=30), Reader(confidence=0.2), Reader(text="AB1"), Reader(text="KA-01")],
    ids=["plate too small", "low confidence", "too short", "invalid characters"],
)
def test_poor_readings_are_ignored(reader):
    p, tracker, _ = build(reader)
    run(p, tracker, [car()], 0.0, 5)
    assert p.flush() == []


def test_parked_vehicle_is_reported_once_then_not_read_again():
    p, tracker, reader = build(emit_after_s=1.0)
    events = run(p, tracker, [car()], 0.0, 40)
    assert len(events) == 1
    calls = reader.calls
    run(p, tracker, [car()], 4.0, 10)
    assert reader.calls == calls
    assert p.flush() == []


def test_second_track_id_for_the_same_plate_is_dropped():
    p, tracker, _ = build()
    run(p, tracker, [car(1)], 0.0, 5)
    run(p, tracker, [car(2)], 0.5, 5)  # tracker switched ids
    events = p.flush()
    assert len(events) == 1
    assert p.duplicates == 1


def test_same_plate_much_later_is_a_new_visit():
    p, tracker, _ = build(dedupe_window_s=30)
    run(p, tracker, [car(1)], 0.0, 5)
    first = run(p, tracker, [], 5.0, 1)
    run(p, tracker, [car(2)], 100.0, 5)
    assert len(first) == 1
    assert len(p.flush()) == 1


def test_unreadable_vehicle_is_retried_less_often():
    p, tracker, reader = build(Reader(text=None), backoff_after_misses=10, backoff_every=5)
    run(p, tracker, [car()], 0.0, 60)
    assert reader.calls == 10 + 50 // 5


def test_vehicle_type_is_the_majority_label():
    p, tracker, _ = build()
    run(p, tracker, [car(label="truck")], 0.0, 1)
    run(p, tracker, [car(label="car")], 0.1, 5)
    assert p.flush()[0].vehicle_type == "car"
