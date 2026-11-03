# Video Analysis Feature

Extends the face service so it can take an uploaded video, find every face in it,
check whether the video looks AI-generated or manipulated, and return a report.

## What the service should do

| Capability | Summary |
|---|---|
| **Face detection** | Locate faces in each sampled frame, draw bounding boxes, and record the timestamps when each face appears and disappears. |
| **AI-generated video analysis** | Examine frames for signs of synthetic generation or manipulation, using visual artifacts and temporal consistency checks. |
| **Video recording and reporting** | Store the uploaded video securely, process it asynchronously, and return timestamps, face counts, analysis scores, and a report. |

## Documents

| File | Contents |
|---|---|
| [01-architecture.md](01-architecture.md) | Components, processing pipeline, how it fits the existing clean-architecture layout |
| [02-api-spec.md](02-api-spec.md) | REST endpoints, request/response shapes, error codes |
| [03-data-model.md](03-data-model.md) | Database tables, storage layout, configuration |
| [04-tasks.md](04-tasks.md) | Implementation task breakdown with dependencies and acceptance criteria |
| [05-testing-and-operations.md](05-testing-and-operations.md) | Test strategy, security, retention, monitoring, rollout |
| [06-local-dev-macos.md](06-local-dev-macos.md) | Apple Silicon dev setup, measured model speed, memory budget |
| [07-face-liveness.md](07-face-liveness.md) | Real-vs-fake (liveness / anti-spoofing) check for `/verify` and `/embed` |
| [08-uat.md](08-uat.md) | UAT test cases, entry/exit criteria, defect log and sign-off per release |

## Scope

**In scope (v1)**

- Upload of MP4 / MOV / WebM / MKV files up to a configurable size and duration.
- Asynchronous processing through a job queue; clients poll for status.
- Face detection with InsightFace (the model already loaded by the service), face
  tracking across frames, appearance timestamps, and per-track face counts.
- Optional matching of detected faces against registered users (existing FAISS index).
- Synthetic / manipulation score per face track and for the whole video, with the
  individual signals that produced it.
- Annotated video (bounding boxes burned in) and a JSON report; HTML/PDF report as a stretch.

**Out of scope (v1)**

- Live streams / RTSP cameras (batch uploads only).
- Audio deepfake detection.
- Guaranteeing a deepfake verdict. The score is probabilistic evidence, not proof —
  the API and report must say so.

## Key decisions (proposed)

| Topic | Decision | Notes |
|---|---|---|
| Job queue | **Celery + Redis** | Separate worker process so heavy CV work never blocks the API. |
| Video storage | `VideoStorage` port; **local volume** first, **S3/MinIO** adapter later | Files encrypted at rest; DB stores only the key and SHA-256. |
| Video decoding | **OpenCV** for frames, **ffprobe** for metadata/validation | Requires `ffmpeg` in the Docker image. |
| Frame sampling | Configurable, default **2 fps** for detection, **every frame inside a track window** for temporal checks | Balances cost and accuracy. |
| Face tracking | IoU + embedding-similarity tracker (SORT-style) | No extra dependency needed. |
| Synthetic detector | Pluggable `SyntheticDetector` port, ONNX model on face crops + heuristic signals | Model choice and licence are an open question — see [04-tasks.md](04-tasks.md#open-questions). |
