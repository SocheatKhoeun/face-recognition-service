# Architecture

## High-level flow

```
 Client                API (FastAPI)                Redis            Worker (Celery)                 Storage / DB
   │  POST /videos        │                           │                     │                              │
   │─────────────────────▶│ validate (size, ffprobe)  │                     │                              │
   │                      │ encrypt + store file ─────┼─────────────────────┼─────────────────────────────▶│ videos/{id}/original
   │                      │ insert videos row (QUEUED)┼─────────────────────┼─────────────────────────────▶│ MySQL
   │                      │ enqueue job ─────────────▶│                     │                              │
   │◀──── 202 {video_id} ─│                           │──── process_video ─▶│                              │
   │                      │                           │                     │ 1. decode + sample frames    │
   │  GET /videos/{id}    │                           │                     │ 2. detect faces              │
   │─────────────────────▶│ status + progress         │                     │ 3. track faces → timestamps  │
   │                      │                           │                     │ 4. match users (optional)    │
   │                      │                           │                     │ 5. synthetic analysis        │
   │                      │                           │                     │ 6. annotated video           │
   │                      │                           │                     │ 7. build report ────────────▶│ rows + report.json
   │  GET /videos/{id}/report                         │                     │ status = COMPLETED           │
   │─────────────────────▶│ report JSON               │                     │                              │
```

## Fit with the existing code layout

The service already follows a ports-and-adapters layout. New code follows the same rules:
`usecases` depend only on `interfaces`; `infrastructure` implements them; `api` wires
everything through `app/api/dependencies.py`.

```
app/
├── api/v1/endpoints/
│   └── video.py                       # NEW  upload / status / report / download / delete
├── core/
│   ├── config.py                      # EXTEND video, queue, storage, model settings
│   └── exceptions.py                  # EXTEND VideoNotFound, InvalidVideo, VideoTooLarge, ...
├── domain/
│   ├── models/video.py                # NEW  Video, FaceTrack, FaceDetection, AnalysisResult
│   └── schemas/video.py               # NEW  Pydantic request/response models
├── interfaces/
│   ├── face_detector.py               # NEW  FaceDetector port (bboxes, landmarks, embeddings)
│   ├── synthetic_detector.py          # NEW  SyntheticDetector port
│   ├── video_reader.py                # NEW  VideoReader port (metadata + frame iterator)
│   ├── video_storage.py               # NEW  VideoStorage port
│   ├── job_queue.py                   # NEW  JobQueue port (enqueue)
│   └── repositories/video_repository.py   # NEW
├── infrastructure/
│   ├── insightface_detector.py        # NEW  reuses FaceAnalysis already used by the embedder
│   ├── onnx_synthetic_detector.py     # NEW
│   ├── opencv_video_reader.py         # NEW  OpenCV + ffprobe
│   ├── storage/local_video_storage.py # NEW  (s3_video_storage.py later)
│   ├── queue/celery_app.py            # NEW  Celery app + task registration
│   └── repositories/sqlalchemy_video_repository.py  # NEW
├── usecases/
│   ├── video_upload.py                # NEW  validate, store, enqueue
│   ├── video_processing.py            # NEW  orchestrates the pipeline (called by the worker)
│   ├── face_tracking.py               # NEW  pure-python tracker, easy to unit test
│   ├── synthetic_analysis.py          # NEW  combines signals into scores
│   └── report_builder.py              # NEW
└── worker.py                          # NEW  Celery entrypoint: `celery -A app.worker worker`
```

## Pipeline stages

### 1. Decode and sample

- `VideoReader.probe()` uses `ffprobe` to get duration, fps, resolution, codec, rotation
  and container metadata. Reject anything that is not a real video stream.
- `VideoReader.frames(sample_fps)` yields `(frame_index, timestamp_ms, ndarray)`.
  Timestamps come from the container PTS, not `index / fps`, so variable-frame-rate
  phone recordings stay accurate.

### 2. Face detection

- `FaceDetector.detect(frame)` returns, per face: `bbox (x1,y1,x2,y2)`, `det_score`,
  5-point `landmarks`, and a normalized 512-d `embedding`.
- Implemented with the same InsightFace `FaceAnalysis` used by `InsightFaceEmbedder`;
  share one loaded model instance in the worker.
- Drop detections below `FACE_MIN_DET_SCORE` or smaller than `FACE_MIN_SIZE_PX`.

### 3. Tracking and timestamps

`usecases/face_tracking.py` links detections across frames into **face tracks**:

1. For each new frame, compute a cost between every open track and every detection:
   `cost = 1 - (α·IoU + (1-α)·cosine(embedding))`.
2. Assign with the Hungarian algorithm (`scipy.optimize.linear_sum_assignment`) or a greedy
   fallback; reject pairs above `TRACK_MAX_COST`.
3. Unmatched detections open new tracks; tracks unseen for `TRACK_MAX_GAP_MS` are closed.
4. Each track records `first_seen_ms`, `last_seen_ms`, number of detections, the best
   (highest score) thumbnail, and its mean embedding.

Derived outputs:

- **Appearance intervals** — one per track (split if a track has a gap > `TRACK_MAX_GAP_MS`).
- **Unique faces** — number of tracks after merging tracks whose mean embeddings are above
  `MATCH_THRESHOLD` (same person leaving and re-entering the frame).
- **Faces-per-frame timeline** — count of visible faces at each sampled timestamp; max and
  average go in the summary.

### 4. Identity matching (optional, `match_users=true`)

Search each track's mean embedding in the existing `FaceIndexRepository`. If the score is
above `MATCH_THRESHOLD`, attach `matched_user_id` and `match_score` to the track.

### 5. AI-generated / manipulation analysis

Implemented in `usecases/synthetic_analysis.py`, which combines independent signals.
Each signal returns a value in `[0, 1]` (1 = more likely synthetic) plus a confidence.

| Signal | Level | What it looks for |
|---|---|---|
| `frame_classifier` | per face crop | ONNX deepfake classifier (e.g. EfficientNet / Xception trained on FaceForensics++ / DFDC). Averaged over the track, robust to outliers (trimmed mean). |
| `identity_consistency` | per track | Variance / sudden jumps of the face embedding across consecutive frames of one track. Face swaps often "flicker" in identity. |
| `landmark_jitter` | per track | High-frequency jitter of the 5 landmarks after normalizing for head motion. Real faces move smoothly. |
| `boundary_artifacts` | per face crop | Colour / sharpness discontinuity on the ring around the face boundary (blending seams). |
| `frequency_artifacts` | per frame | FFT spectrum of frames: GAN / diffusion upsampling leaves periodic high-frequency peaks. |
| `temporal_flicker` | whole video | Frame-to-frame optical-flow warp error in background regions; generated video often has texture "boiling". |
| `metadata` | whole video | C2PA / Content Credentials manifest, known generator tags in encoder metadata, missing camera metadata. Informational, low weight. |

Aggregation:

- Track score = weighted mean of track-level signals (weights in config, tuned on a
  validation set).
- Video score = max over tracks blended with video-level signals, so one swapped face
  in a crowd still raises the video score.
- Verdict bands (configurable):
  `score < 0.35 → likely_authentic`, `0.35–0.65 → inconclusive`, `> 0.65 → likely_synthetic`.
- When the video has **no faces**, only frame/video-level signals are used and the
  confidence is lowered.

The report always includes every signal value so a reviewer can see *why* the score is
what it is, plus a disclaimer that the result is probabilistic.

### 6. Annotated video

Re-read the video (all frames), draw tracked boxes with a track label
(`face #3`, or the matched user id) and synthetic score colour (green / amber / red), and
write H.264 MP4 via ffmpeg pipe. Boxes between sampled frames are linearly interpolated.
Stored next to the original as `annotated.mp4`.

### 7. Report

`report_builder.py` produces `report.json` (schema in [02-api-spec.md](02-api-spec.md#report-schema))
and optionally `report.html` (Jinja2 template) → `report.pdf` (WeasyPrint) as a stretch goal.

## Job lifecycle

```
QUEUED ──▶ PROCESSING ──▶ COMPLETED
   │            │
   │            └──▶ FAILED   (error_code + message stored; retry up to MAX_JOB_RETRIES)
   └──▶ CANCELLED (DELETE while queued)
```

- Worker updates `progress` (0–100) and `stage` after each stage so clients can show progress.
- Tasks are idempotent: re-running a job deletes partial results for that video first.
- Celery `acks_late=True` + `task_reject_on_worker_lost=True` so a crashed worker requeues.
- Hard time limit per job: `JOB_TIMEOUT_SEC` (default derived from video duration).

## Deployment shape

```
production host(s)
├── api      (uvicorn app.main:app)          ← existing image
├── worker   (celery -A app.worker worker -c 1)  ← same image, different command
├── redis
├── mysql
└── volume   /data/videos                    (shared by api + worker; replaced by S3 later)
```

Worker concurrency stays at 1 per CPU/GPU because the model is CPU/GPU-heavy; scale by
adding worker containers.
