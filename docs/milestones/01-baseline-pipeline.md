# Milestone 1: Baseline pipeline

| | |
|---|---|
| **Branch** | `milestone/1-baseline-pipeline` |
| **Status** | In review |
| **Goal** | Video in, one plate reading per vehicle out, using only pretrained models, with measured accuracy and speed |
| **Result** | 3 of 3 readable vehicles reported once each; 2 of 3 plates exactly right (96.7% of characters); about 27 FPS on a live stream on Apple Silicon |

> The evidence is **one 31-second clip with 3 readable plates**. It shows the pipeline
> works. It is not a reliable accuracy figure. A proper evaluation set comes in
> Milestone 3.

---

## 1. Why this milestone

Before training anything, we need to know how far pretrained models get. This gives a
**baseline** that Milestone 2 (training) and Milestone 3 (accuracy layer) must beat, and
it shows which parts actually need work.

---

## 2. What was built

```
 file or RTSP stream
        │  source.py
        ▼
 YOLO11s + ByteTrack ──► vehicles with persistent ids          detect.py
        │
        ▼
 inside the monitoring zone?  (bottom-centre of the vehicle)    zone.py
        │
        ▼
 plate detector (YOLOv9-t) on the vehicle crop ──► OCR (CCT)    plates.py
        │
        ▼
 filters: plate ≥ 50 px wide, OCR confidence ≥ 0.5
        │
        ▼
 per-character vote across all frames of that vehicle           vote.py
        │
        ▼
 one event per vehicle ──► events.csv + plate image + video     pipeline.py, output.py
```

An event is emitted when the vehicle leaves, or after 10 seconds for parked or slow
vehicles. The same plate seen again within 30 seconds is dropped (tracker id switches).

| File (in `vision/anpr/`) | Role |
|---|---|
| `run.py` | Command line entry point |
| `pipeline.py` | Per-camera logic: zone, filtering, voting, when to emit, de-duplication |
| `detect.py` | YOLO11 vehicle detection and ByteTrack |
| `plates.py` | Plate detection and OCR on ONNX Runtime, provider selection |
| `vote.py` | Multi-frame character voting |
| `source.py` | File source (every frame) and live stream source (latest frame, reconnects) |
| `zone.py`, `types.py`, `settings.py` | Zone test, shared data types, validated settings |
| `output.py` | CSV, plate images, annotated video |
| `tools/evaluate.py` | Scores a run against hand-labelled plates |

Tuning lives in `config/pipeline.yaml`.

---

## 3. Libraries and models

| Library / model | Version | Role | Why | Licence |
|---|---|---|---|---|
| Ultralytics, `yolo11s.pt` (COCO) | 8.4.227 | Vehicle detection: car, motorcycle, bus, truck | Accurate and fast without training; ByteTrack built in | **AGPL-3.0** |
| ByteTrack (+ `lap`) | in Ultralytics | Persistent vehicle ids | Standard; keeps low-confidence detections to avoid losing tracks | AGPL-3.0 |
| PyTorch | 2.15.0 | Runs YOLO on the Apple GPU (MPS) | Required by Ultralytics | BSD-style |
| open-image-models, `yolo-v9-t-640-license-plate-end2end` | 0.6.0 | Plate detection | Pretrained, small (7.5 MB), ONNX | MIT |
| fast-plate-ocr, `cct-xs-v2-global-model` | 1.1.0 | Plate text | Built for plates; small and fast | MIT |
| ONNX Runtime | 1.32.0 | Runs detector (CoreML) and OCR (CPU) | Same models move to TensorRT on NVIDIA later | MIT |
| OpenCV | 4.14.0 | Video input, drawing, output | | Apache-2.0 |

AGPL-3.0 is fine for an open-source portfolio project. A closed commercial product
would need an Ultralytics licence or an Apache-licensed detector.

Model files download on first run (`models/` and `~/.cache/`), about 32 MB in total.
They are never committed.

---

## 4. Key design decisions

| Decision | Reason |
|---|---|
| Models are injected into the pipeline | All pipeline logic is unit-tested with fakes; CI needs no multi-GB ML packages |
| ML packages are an optional extra (`.[ml]`) | Keeps CI and tooling fast |
| Vote per character, not per whole string | A correct answer can emerge even if no single frame is fully right |
| Vote weight = OCR confidence × plate size | Large sharp plates count more than tiny blurry ones |
| Zone tests the vehicle's bottom-centre | That is where the vehicle meets the road |
| Live source keeps only the newest frame | A slow model skips frames instead of lagging further behind |
| Retry unreadable vehicles every 5th frame after 15 misses | Parked motorcycles were consuming most of the compute |
| CoreML for the detector, CPU for OCR | Each was measured faster that way (below) |
| Ultralytics analytics and auto-install disabled; settings kept in the project | No usage data sent, no surprise package installs |
| Vision virtualenv picks a Python with `lzma` | PyTorch's vision library needs it; some locally built Pythons lack it. CI uses 3.11, the development Mac 3.14 |
| `opencv-python` and `opencv-python-headless` pinned to one version | Different libraries require each, and both install the same `cv2` module |

---

## 5. How to run and verify

```bash
make install                                            # now also installs the ML extra
make up
cp your-clip.mp4 data/videos/cam1.mp4

make run cam=cam1 src=data/videos/cam1.mp4 args="--video"   # every frame of the file
make run cam=cam1 args="--max-seconds 45"                   # live RTSP stream
make evaluate truth=data/eval/cam1.csv                      # score the newest run
```

Results go to `data/output/<camera>-<time>/`: `events.csv`, `plates/*.jpg` and, with
`--video`, `annotated.mp4`.

The ground truth file is a CSV with a `plate` column, labelled by eye. It lives in
`data/` (git-ignored) because plate numbers are personal data and this repository is
public.

### Accuracy (test clip: Indian plates, daylight, 1280x720)

| Vehicle | Frames read | Result |
|---|---|---|
| A: approaching car | 102 | exact |
| B: approaching car | 174 | exact |
| C: parked car, rear plate | 301 | 1 character wrong (first letter) |
| **Total** | | **2/3 exact, 96.7% of characters** |

No false plates from the parked motorcycles, and the text overlay burned into the clip
was not read (it is outside the zone).

### Why voting matters

Share of single frames read exactly right, compared with the voted result:

| Vehicle | Single frames exact | After voting |
|---|---|---|
| A | 48 of 101 (48%) | exact |
| B | 92 of 175 (53%) | exact |
| C | 99 of 424 (23%) | 1 character wrong |

### OCR model comparison (same plate crops)

| Model | Voted plates exact |
|---|---|
| `cct-s-v2-global-model` (planned) | 1/3 |
| **`cct-xs-v2-global-model` (chosen)** | **2/3** |
| `cct-s-v1-global-model` | 0/3 |

Three plates is thin evidence; revisit with the Milestone 3 evaluation set.

### Speed (Apple Silicon, one camera)

| Measurement | Result |
|---|---|
| First working version | 5.4 FPS |
| After back-off, CoreML detector, smaller OCR model | 26.5 FPS (file, with video writing) |
| Live RTSP stream | 26.8 FPS: 12 ms detect + track, 17 ms plates + OCR per frame |
| Plate reader calls | 2.3 per frame |

The source is 30 FPS, so on the live stream about one frame in ten is skipped. The
target was at least 15 FPS.

| Plate detector provider | Time per crop | Errors | Same result as CPU |
|---|---|---|---|
| CPU | 19.2 ms | 0 | |
| CoreML, default | 5.2 ms | fails on crops with no plate | 223/224 |
| **CoreML, MLProgram + static shapes** | **5.8 ms** | **0** | **224/224** |

---

## 6. Tests

44 vision unit tests; they run without any ML library.

| Test file | What it covers |
|---|---|
| `test_pipeline.py` | One event per vehicle; zone filtering; minimum reads; poor readings ignored; parked vehicle reported once; duplicate suppression; later revisit; back-off; majority vehicle type |
| `test_vote.py` | Per-character voting, dominant length, size weighting |
| `test_basics.py` | Geometry, zone, settings validation, provider choice, sources, CSV writer, scoring |
| `test_config.py`, `test_check_cameras.py` | From Milestone 0 |

---

## 7. Reviewer guide

1. `vision/anpr/pipeline.py`: the core logic
2. `vision/anpr/vote.py`
3. `vision/anpr/plates.py` and `detect.py`: model wrappers
4. `vision/anpr/source.py` and `run.py`
5. `config/pipeline.yaml`
6. Tests, then `Makefile` and `vision/pyproject.toml`

---

## 8. Known limitations

| Limitation | Planned in |
|---|---|
| Letters and digits get confused; no plate format rules yet (e.g. an Indian plate must start with two letters) | Milestone 3 |
| De-duplication needs identical text: on the live stream the parked car was reported twice with readings one character apart | Milestone 3 |
| The pretrained OCR model's region list contains neither India nor the UAE | Milestone 2 |
| **UAE plates are not measured**: no UAE footage yet | Milestone 2 |
| No night, rain or angled-plate testing | Milestones 2 and 3 |
| Parked motorcycles get new track ids as they are occluded | Milestone 3 |
| Plates narrower than 50 px are ignored | Camera placement |
| One camera per process | Milestone 6 |
| Results go to CSV, not the database | Milestone 4 |
| Accuracy target (≥ 90% exact) not yet met or properly measured | Milestones 2 and 3 |

---

## 9. Next: Milestone 2, data and training

Collect Indian and UAE footage, build and label datasets (including UAE plate text),
train a plate detector and a region/emirate classifier, and fine-tune the OCR model,
all tracked in MLflow and compared against this baseline.
