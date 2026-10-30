# Implementation Tasks

Task IDs: `V-<phase><nn>`. Size: **S** ≤ 0.5 day, **M** 1–2 days, **L** 3–5 days.
Each task should land as its own PR with tests.

## Current status (checked 2026-10-28, commit `da359ed`)

**Already done — image face scan (existing service, reused by this feature):**

| Item | Where | Status |
|---|---|---|
| Face embedding from image (InsightFace `buffalo_l`) | `app/infrastructure/insightface_embedder.py` | ✅ Done |
| Register / update face — `POST /api/v1/embed` | `app/api/v1/endpoints/user.py` | ✅ Done |
| 1:N verify via FAISS — `POST /api/v1/verify` | `app/usecases/user.py` | ✅ Done |
| 1:1 verify against `user_id` (new in `da359ed`) | `FaceService._verify_against_user` | ✅ Done |
| `X-API-Key` auth on all routes (new in `da359ed`) | `app/api/dependencies.py` | ✅ Done |
| `UserNotFound` → 404 (new in `da359ed`) | `app/core/exceptions.py` | ✅ Done |
| Docker image build + push in CI | `.github/workflows/ci.yml` | ✅ Done |
| Unit tests for use cases | `tests/test_usecases/` | ✅ Passing |
| API tests | `tests/test_api/test_user_api.py` | ✅ Passing (fixed in V-007) |

**Video analysis tasks (V-001 – V-507):** V-001 done (trimmed), V-002 removed until V-102, V-006 dropped; rest not started.

## Missing / gaps found

| # | Gap | Impact | Fixed by |
|---|---|---|---|
| 1 | API tests post to `/api/v1/register`; endpoint is now `/embed` | 2 tests fail | ✅ V-007 |
| 2 | CI builds and pushes `:prod` without running tests | Broken code can ship | V-501 (postponed) |
| 3 | `API_KEY` is required with no default; tests only pass because a local `.env` exists | Tests fail in CI / fresh clone | ✅ V-007 |
| 4 | `alembic/versions/` missing; app uses `create_all()` | No schema history for new tables | V-003 |
| 5 | Local venv is Apple system Python 3.9.6 (LibreSSL), Docker uses 3.10 | "works on my machine" bugs | ✅ V-008 |
| 6 | `requirements.txt` fully unpinned (numpy 2.x, insightface, onnxruntime float freely) | Image build can break any day | ✅ V-008 |
| 7 | `InsightFaceEmbedder` loads all 5 `buffalo_l` models; only detection + recognition are used | ~30 % slower `/verify`, more RAM | ✅ V-009 |
| 8 | No README, no docker-compose, Redis not installed locally | Hard to onboard / run worker | CHANGELOG.md ✅; docker-compose dropped (2026-10-30); Redis setup with V-005 |
| 9 | Recognition costs ~75 ms **per face** on this hardware — embedding every face in every sampled frame is too slow | Long videos take too long | V-201 / V-202 (updated) |
| 10 | **No liveness / real-vs-fake check on `/verify` or `/embed`** — a printed photo, phone screen or AI-generated face passes | Anyone with a photo of a user can verify as them | L-001 – L-007 ([07-face-liveness.md](07-face-liveness.md)) |

## Next to implement — Sprint 1 (≈ 1 week on one Mac)

Order matters; each line is one PR.

1. ~~**V-007** Fix API tests + test env defaults — S~~ ✅ Done
2. ~~**V-008** Python 3.11 venv + pinned requirements — S~~ ✅ Done
3. **V-501** Run `pytest` in CI before build — S (postponed: CI stays unchanged for now)
4. ~~**V-009** Load only detection + recognition models — S~~ ✅ Done
5. ~~**V-001** Video config + deps + ffmpeg in Dockerfile — S~~ ✅ Done (image check pending)
6. ~~**V-006** docker-compose~~ — dropped 2026-10-30 (no docker-compose); root CHANGELOG.md kept
7. **V-003** Alembic baseline + video tables — M
8. **V-002** Encrypted local `VideoStorage` — M (removed until V-102 needs it)
9. **V-004** `VideoRepository` — S
10. **V-005** Celery worker skeleton (`--pool=solo` on macOS) — M

Sprint 2 = Phase 1 (V-101 – V-104) → end of M1, **plus L-001 – L-003** (passive liveness for
`/verify`; it protects the feature that is already live, so it should not wait for the video work).
See [06-local-dev-macos.md](06-local-dev-macos.md) for the Mac setup and measured model speed.

## Release and UAT schedule (proposed 2026-10-30)

Every release passes UAT before production. Test cases, entry/exit criteria, defect log and
sign-off: [08-uat.md](08-uat.md). No production deploys on Fridays.

| Release | Scope | UAT starts | UAT window | Sign-off | Production |
|---|---|---|---|---|---|
| **R1** | V-007, V-008, V-009 (faster `/verify`), V-001 (config + ffmpeg), `.dockerignore`. No API change. | Mon 2026-11-02 | Mon 11-02 – Wed 11-04 | Wed 2026-11-04 | **Thu 2026-11-05** |
| **R2** | Sprint 1 rest (V-006, V-003, V-002, V-004, V-005) + Sprint 2 (V-101 – V-104, L-001 – L-003). Video API behind `VIDEO_ANALYSIS_ENABLED=false` in prod; liveness in `report` mode. | Mon 2026-11-23 | Mon 11-23 – Fri 11-27 | Fri 2026-11-27 | **Tue 2026-12-01** |

**Before R1 UAT starts:** UAT server running the image under test with its own DB and
`API_KEY`; fill in the environment and roles tables in [08-uat.md](08-uat.md).

## Milestones

| Milestone | Phases | Outcome |
|---|---|---|
| **M1 – Upload & jobs** | 0, 1 | Videos can be uploaded, stored encrypted, queued, and tracked through status changes (pipeline is a stub). |
| **M2 – Face detection** | 2 | Face tracks, timestamps, face counts, annotated video. |
| **M3 – AI-generated analysis** | 3 | Synthetic score, signals, verdict. |
| **M4 – Reporting & hardening** | 4, 5 | Full report, PDF, retention, monitoring, CI tests. |

## Dependency graph

```
V-001 ─┬─ V-002 ─ V-004 ─┐
       ├─ V-003 ──────────┼─ V-101 ─ V-102 ─ V-103 ─ V-104
       └─ V-005 ─ V-006 ──┘                     │
                                                 ▼
               V-201 ─ V-202 ─ V-203 ─ V-204 ─ V-205 ─ V-206
                                  │
                                  ▼
               V-301 ─ V-302 ─ V-303 ─ V-304 ─ V-305 ─ V-306
                                                 │
                                                 ▼
                                 V-401 ─ V-402 ─ V-403
                                 V-501 … V-507 (in parallel once M2 lands)
```

---

## Phase 0 — Foundations

### V-001 Configuration and dependencies — S
- Add the new settings from [03-data-model.md](03-data-model.md#new-configuration-appcoreconfigpy--envexample) to `Settings` and `.env.example`.
- Add Python deps to `requirements.txt`; add `ffmpeg` to the `Dockerfile` apt line.
- **Done when:** app starts with defaults; `ffprobe -version` works in the image.
- 2026-10-30: done, then trimmed — the video settings, `celery`, `cryptography` and the
  `ffmpeg` apt package were removed again because nothing uses them yet (ffmpeg added ~300 MB
  to the image). **Re-add them with the tasks that use them** (V-102 upload, V-005 worker).

### V-002 `VideoStorage` port + local encrypted adapter — M ↩ Removed (redo with V-102)
- `app/interfaces/video_storage.py`, `app/infrastructure/storage/local_video_storage.py`.
- Streaming write with SHA-256 and size counting; AES-256-GCM per-file data key.
- `local_path()` yields a decrypted temp file, removed on exit.
- **Done when:** unit tests cover round-trip, tamper detection (GCM tag fails), delete prefix,
  and rejection of keys containing `..` or absolute paths.
- Built and tested on 2026-10-30 (chunked AES-256-GCM, per-file data key, atomic writes,
  45 tests; 200 MB write 0.19 s / read 0.11 s), then **removed** the same day because no endpoint
  used it. Rebuild together with V-102 (upload), when it is actually needed.

### V-003 Alembic baseline + video tables — M
- Create `alembic/versions/`, a baseline revision for the existing `users` table, and a
  revision adding `videos`, `video_face_tracks`, `video_face_detections`,
  `video_analysis_results`.
- SQLAlchemy models in `app/domain/models/video.py`; register them in `alembic/env.py`.
- Decide whether `main.py` keeps `create_all()` (dev only) or switches to `alembic upgrade head`.
- **Done when:** `alembic upgrade head` / `downgrade base` run cleanly on an empty MySQL.

### V-004 `VideoRepository` port + SQLAlchemy adapter — S
- CRUD for videos, status/progress updates, bulk insert of tracks and detections, results upsert.
- Fake implementation in `tests/conftest.py`, matching the existing `FakeUserRepository` pattern.

### V-005 Celery worker skeleton — M
- `app/infrastructure/queue/celery_app.py`, `app/worker.py`, `JobQueue` port with a Celery adapter.
- Worker warms up models once per process (`worker_process_init` signal).
- `acks_late`, `task_reject_on_worker_lost`, time limits from config.
- **Done when:** a dummy task enqueued from the API runs in the worker container.

### V-006 docker-compose for local dev — S ❌ Dropped
- Services: `api`, `worker`, `redis`, `mysql`, shared `videos` volume.
- Profile `deps` (only `mysql` + `redis`) for macOS dev, where API and worker run natively.
- Document `docker compose up` in the root README (create one).
- **Dropped 2026-10-30:** no docker-compose in this repo. Root `CHANGELOG.md` (was `README.md`) was created and kept.
  MySQL: existing local / shared dev DB. Redis for the worker: set up with V-005
  (e.g. `brew install redis`).

### V-007 Fix existing face-scan tests — S ✅ Done
- Change `/api/v1/register` → `/api/v1/embed` in `tests/test_api/test_user_api.py`
  (or rename the endpoint back, if `/embed` was not intended).
- In `tests/conftest.py`, `os.environ.setdefault("API_KEY", "test")` before importing `app`,
  so tests don't depend on a local `.env`.
- **Done when:** `pytest` is green on a fresh clone with no `.env`.

### V-008 Python 3.11 + pinned dependencies — S ✅ Done
- Recreate `.venv` with Homebrew `python3.11`; bump `Dockerfile` to `python:3.11-slim`.
- One `requirements.txt` for everything (runtime + tests), each package pinned with `==`.
- To add or upgrade a package: `pip install <pkg>==<version>`, run the tests, then update its
  line in `requirements.txt`.
- **Done when:** local and Docker run the same Python and the same package versions.

### V-009 Load only the models that are used — S ✅ Done
- `FaceAnalysis(name=..., allowed_modules=["detection", "recognition"])` in
  `InsightFaceEmbedder` (and the shared model provider from V-201).
- Make ONNX providers configurable (`ONNX_PROVIDERS`, default `CPUExecutionProvider`).
- **Done when:** `/verify` latency drops (measured 870 → 600 ms on a 6-face 1080p frame)
  and tests still pass.
- Result (2026-10-30, M4 CPU, 1-face fixture `image_T1.jpg`): 97 → 72 ms per call, embeddings
  identical (cosine 1.0).

---

## Phase 1 — Upload and job lifecycle

### V-101 `VideoReader` port + OpenCV/ffprobe adapter — M
- `probe(path) -> VideoMetadata` (duration, fps, size, codec, rotation, tags).
- `frames(path, sample_fps) -> Iterator[Frame]` using PTS-based timestamps; handle rotation.
- **Done when:** tests with small fixture clips (CFR, VFR, rotated phone video, no-video-stream
  audio file, truncated file) pass.

### V-102 Upload use case + `POST /videos` — M
- `usecases/video_upload.py`: stream upload to storage → enforce size limit while streaming →
  ffprobe → enforce duration/type → insert row (`QUEUED`) → enqueue.
- On any validation failure, delete stored bytes.
- New exceptions in `app/core/exceptions.py`: `InvalidVideo`, `VideoTooLarge`,
  `UnsupportedMediaType`, `TooManyJobs`.
- **Done when:** API tests cover 202, 400, 413, 415, 429, and 401 without API key.

### V-103 Status, list, retry, delete endpoints — M
- `GET /videos`, `GET /videos/{id}`, `POST /videos/{id}/retry`, `DELETE /videos/{id}`.
- Delete removes DB rows (cascade) and the storage prefix; revokes queued Celery task.
- `VideoNotFound`, `VideoNotReady`, `VideoJobNotRetryable` exceptions.

### V-104 Processing orchestrator (stub stages) — M
- `usecases/video_processing.py` with explicit stages, progress reporting, idempotent cleanup,
  error → `FAILED` with `error_code`.
- Celery task `process_video(video_id)` calls it.
- **Done when:** an uploaded video moves `QUEUED → PROCESSING → COMPLETED` with stub results,
  and a forced exception ends in `FAILED` with retries honoured.

---

## Phase 2 — Face detection

### V-201 `FaceDetector` port + InsightFace adapter — M
- `detect(frame) -> list[DetectedFace]` with bbox, det_score, landmarks, normalized embedding.
- Share the `FaceAnalysis` instance with `InsightFaceEmbedder` (refactor into a small model
  provider so the model loads once per process).
- Apply `FACE_MIN_DET_SCORE` and `FACE_MIN_SIZE_PX`.
- Split into `detect(frame)` (~135 ms/frame) and `embed(frame, faces)` (~75 ms per face),
  so the tracker can ask for embeddings only when it needs them.

### V-202 Face tracker — L
- `usecases/face_tracking.py`: IoU + embedding cost, Hungarian assignment, gap handling,
  interval splitting, best-thumbnail selection, mean embedding.
- Person clustering: merge tracks whose mean embeddings exceed `MATCH_THRESHOLD`.
- Pure Python/numpy, no model dependency → fully unit-testable with synthetic detections.
- **Embedding budget:** match frame-to-frame with IoU only; compute an embedding when a track
  starts, when IoU matching is ambiguous, and every `TRACK_EMBED_EVERY_MS` (default 1000 ms).
  Keeps cost close to detection-only time on CPU.
- **Done when:** tests cover: single face, two crossing faces, face leaving and returning
  (same cluster, two intervals), occlusion shorter than `TRACK_MAX_GAP_MS`, empty video.

### V-203 Face timeline and counts — S
- Faces-per-sample timeline, `max_faces_in_frame`, `avg_faces_in_frame`, `seconds_with_faces`,
  `unique_faces`, `face_tracks`.
- Persist tracks, detections, and summary via `VideoRepository`.

### V-204 Identity matching against registered users — S
- When `match_users=true`, search each track's mean embedding in `FaceIndexRepository`.
- Worker must load the FAISS index from DB on startup (reuse the logic in `app/main.py`
  lifespan; extract into a shared function).

### V-205 Annotated video renderer — M
- Full-frame pass, interpolated boxes, labels, colour by synthetic score (grey until phase 3).
- Encode H.264 via ffmpeg pipe, keep original audio track.
- `GET /videos/{id}/annotated` streams the decrypted file with `Range` support.

### V-206 `GET /videos/{id}/faces` + thumbnails — S
- Track list, optional `include_detections`, thumbnail JPEG endpoint.

**M2 acceptance test:** a 30 s clip with two known people produces 2 unique faces, correct
appearance intervals (±0.5 s vs. hand-labelled ground truth), and an annotated MP4 that plays
in a browser.

---

## Phase 3 — AI-generated / manipulation analysis

### V-301 Evaluation dataset and harness — M
- Assemble a labelled validation set (real vs. synthetic: face-swap, lip-sync, fully
  generated text-to-video). Check dataset licences (FaceForensics++, DFDC, Celeb-DF have
  research-only terms).
- `scripts/eval_synthetic.py` outputs ROC-AUC, precision/recall at the verdict thresholds,
  per-signal AUC.
- **This task gates weight tuning in V-305 — do it first.**

### V-302 `SyntheticDetector` port + ONNX frame classifier — L
- `app/interfaces/synthetic_detector.py`, `app/infrastructure/onnx_synthetic_detector.py`.
- Face crop alignment from landmarks, batching, model version reported in results.
- Model file is not committed; downloaded at build time or mounted (`SYNTHETIC_MODEL_PATH`).

### V-303 Temporal consistency signals — M
- `identity_consistency` (embedding drift / jumps within a track).
- `landmark_jitter` (high-pass energy of normalized landmarks).
- `temporal_flicker` (background warp error with optical flow on frame pairs).
- For temporal signals, decode every frame inside track windows, not just samples.

### V-304 Visual artifact and metadata signals — M
- `boundary_artifacts`, `frequency_artifacts` (FFT high-frequency peak ratio).
- `metadata`: C2PA manifest detection (`c2patool` or `c2pa-python`), encoder tag heuristics.

### V-305 Score aggregation, verdict, suspicious segments — M
- Weighted aggregation, verdict bands, confidence from signal agreement + face size + frames analysed.
- Sliding-window per-track scores → `suspicious_segments`.
- Tune default weights and thresholds on V-301 data; record the numbers in this doc.

### V-306 Wire into pipeline and annotated video — S
- Run when `run_synthetic_analysis=true`; colour boxes green/amber/red by track score.

**M3 acceptance test:** on the held-out set, ROC-AUC ≥ agreed target (proposed 0.85 for
face-swap); every report contains all signal values and the disclaimer.

---

## Phase 4 — Reporting

### V-401 Report builder + `GET /videos/{id}/report` — M
- Build the JSON in [02-api-spec.md](02-api-spec.md#report-schema), store as `report.json`,
  serve with `report_version`.

### V-402 HTML / PDF report (stretch) — M
- Jinja2 template: summary, timeline chart, track thumbnails, signal table, suspicious
  segments, disclaimer. WeasyPrint → `report.pdf`; `GET /videos/{id}/report.pdf`.

### V-403 Webhook callback (optional) — S
- `callback_url` on upload; HMAC-signed POST on completion/failure with retries.

---

## Phase 5 — Hardening and operations

### V-501 Run tests in CI — S
- The current `.github/workflows/ci.yml` only builds and pushes the image. Add a `test` job
  (`pytest`) that the build job `needs:`, plus a PR trigger.

### V-502 Retention and cleanup — S
- Celery beat task deletes videos past `expires_at` (DB + storage). Configurable per upload later.

### V-503 Quotas and abuse protection — S
- `MAX_PENDING_JOBS` per key, request body size limit at the proxy, upload rate limit.

### V-504 Observability — M
- Structured logs with `video_id`; metrics: queue depth, job duration by stage, failure rate,
  frames/sec; health endpoints for API (`/health`) and worker (Celery inspect ping).

### V-505 Security review — S
- No path traversal, filenames sanitized, ffmpeg/ffprobe run with timeouts and no shell,
  decrypted temp files cleaned up, API never returns embeddings for video tracks, audit log of
  downloads/deletes. Consider separate API keys / scopes for video endpoints.

### V-506 Performance benchmark — S
- Measure processing time for 1 / 5 / 10 min 1080p videos on CPU and GPU (`CTX_ID`), set
  `JOB_TIMEOUT_SEC` defaults and worker sizing from the results.

### V-507 Documentation — S
- Root README: setup, env vars, API examples (`curl`), report field glossary,
  interpretation guidance and limits of the synthetic score.

---

## Phase L — Face liveness for `/verify` and `/embed`

Design: [07-face-liveness.md](07-face-liveness.md). Independent of the video phases except
where noted.

### L-001 `LivenessDetector` port + ONNX anti-spoof adapter — M ✅ Done
- `app/interfaces/liveness_detector.py`, `app/infrastructure/onnx_liveness_detector.py`
  (MiniFASNet or equivalent, multi-scale crops), `FakeLivenessDetector` in `tests/conftest.py`.
- Benchmark on the M4 and record ms/face in [06-local-dev-macos.md](06-local-dev-macos.md).
- **Done when:** adapter returns a live probability for a crop; unit tests use the fake.
- Done 2026-10-30: default backend = InsightFace built-in liveness addon
  (`InsightFaceLivenessDetector`, 1.5 MB, SHA-256 verified download, ~1 ms/face on M4);
  MiniFASNet adapter + export script removed 2026-10-30 (models were never exported, so it
  could not run). It was the Apache-2.0 alternative — rebuild it if a commercial licence is needed.
  ⚠ InsightFace pretrained models (addon **and** `buffalo_l`) are licensed for
  non-commercial research only — open question 7.

### L-002 Image quality gate — S ✅ Done
- `usecases/liveness.py`: exactly one face, minimum face size, blur (Laplacian variance),
  frontal pose from landmarks; returns a `reason` on failure.
- `PoorImageQuality` exception (422).
- **Done when:** unit tests cover each `reason`.
- Done 2026-10-30: `app/usecases/liveness.py` — `no_face`, `multiple_faces`, `face_too_small`,
  `face_out_of_frame`, `too_blurry`, `bad_pose`. `PoorImageQuality` (422) is raised only in
  `enforce` mode, so `report` never changes existing behaviour.

### L-003 Wire liveness into `/verify` and `/embed` — M ✅ Done
- `LIVENESS_MODE` = `off` | `report` | `enforce` (default `report`).
- Add the optional `liveness` object to `VerifyResponse` / `RegisterResponse`; existing fields
  unchanged.
- `enforce`: `/verify` → `match: false`, `reason: "liveness_failed"`; `/embed` → 422
  `LivenessCheckFailed`.
- **Done when:** API tests cover all three modes; existing tests still pass unchanged.
- Done 2026-10-30. Sample images, real models: real 1.0 live; photo attack 0.0006 → `spoof_detected`;
  blurred → `too_blurry`. `/verify` 72 → ~85 ms. Rejected `/verify` returns `score: 0.0`.

### L-004 Evaluation set and threshold tuning — M
- Collect real selfies and attacks (printed photo, phone/monitor replay) from the real client
  devices; ≥ 200 images per class.
- Script reports APCER / BPCER (attack accepted / real person rejected) at candidate thresholds;
  pick `LIVENESS_THRESHOLD`.
- **Gates switching any client to `enforce`.**

### L-005 Deepfake check on verify images — S (needs V-302)
- Run `SyntheticDetector` on the verify crop; add `checks.deepfake` and include it in the score.

### L-006 Active liveness session API — L ✅ Done (real-video tuning pending)
- `POST /liveness/sessions`, `POST /liveness/sessions/{id}`; random challenge (blink, turn
  left/right); blink via eye aspect ratio, yaw from landmarks; passive + temporal checks on the clip.
- Returns a signed, single-use `liveness_token` (60 s).
- Done 2026-10-30, without waiting for V-201/V-303: own clip analyzer
  (`InsightFaceClipAnalyzer`: detection at 320 px + 106-point landmarks, ~12 ms/frame).
  Blink = eye-contour height/width (points 33-42, 87-96) dips and recovers while frontal;
  turn = nose offset vs. start of clip; plus same-face continuity (box IoU) and passive
  anti-spoof on 3 frames. 5 s 1080p clip → 1.7 s on M4. A still photo made into a video fails.
- Changed 2026-10-30: **step by step** — one action revealed and checked per clip
  (`POST /liveness/sessions/{id}`), configurable pool `LIVENESS_CHALLENGE_ACTIONS` with new
  actions `smile` and `look_up`, retries per step, face must stay the same person across steps.
- Token is an opaque random value stored server-side (not HMAC): single use via atomic pop,
  bound to the face embedding from the clip.
- **Still to do:** tune `LIVENESS_TURN_YAW` / blink thresholds and confirm
  `LIVENESS_VIDEO_MIRRORED` on real selfie clips from the client apps (only synthetic and
  photo clips were tested).

### L-007 Replay and injection protection — M 🟡 Mostly done
- `/verify` and `/embed` accept `liveness_token`; `LIVENESS_REQUIRE_TOKEN_VERIFY` / `_EMBED` make it mandatory.
- Token bound to session + face embedding; nonce stored in Redis to block reuse; rate limit
  failed liveness attempts per user.
- Done: `liveness_token` on `/verify` **and `/embed`**, `LIVENESS_REQUIRE_TOKEN_VERIFY` /
  `LIVENESS_REQUIRE_TOKEN_EMBED`, single-use tokens bound to the
  face, sessions in memory or Redis (`LIVENESS_SESSION_STORE`). **Not done:** rate limit of failed
  attempts.

---

## Open questions

1. **Synthetic detector model** — which pretrained model, and is its licence (and its training
   data licence) compatible with commercial use? May require training our own.
2. **Privacy / legal** — consent and retention requirements for storing videos of people and
   face embeddings (GDPR / local law). Affects `VIDEO_RETENTION_DAYS` and whether
   `mean_embedding` is stored at all.
3. **GPU availability** — production CPU-only? That drives sampling defaults and max duration.
4. **Storage backend** — local volume acceptable for production, or S3/MinIO from day one?
5. **Report consumers** — is the JSON enough, or is the PDF a hard requirement for M4?
6. **Liveness level** — is passive (v1) enough for your use case, or do high-risk actions need
   active liveness (v2)? Can the client app record a short selfie clip?
7. **Anti-spoof model licence** — same check as question 1, for the liveness model and its
   training data.

## Estimate summary

| Phase | Tasks | Approx. effort |
|---|---|---|
| 0 Foundations | V-001 – V-006 | 5–7 days |
| 1 Upload & jobs | V-101 – V-104 | 5–7 days |
| 2 Face detection | V-201 – V-206 | 8–11 days |
| 3 Synthetic analysis | V-301 – V-306 | 11–15 days |
| 4 Reporting | V-401 – V-403 | 3–5 days |
| 5 Hardening | V-501 – V-507 | 4–6 days |
| L Liveness — passive (v1) | L-001 – L-005 | 6–8 days |
| L Liveness — active (v2) | L-006 – L-007 | 5–7 days |
| **Total** | | **≈ 47–66 developer-days** |
