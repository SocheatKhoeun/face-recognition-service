# Testing and Operations

## Test strategy

Follow the existing pattern in `tests/`: use cases are tested with fakes from
`tests/conftest.py`; API tests use FastAPI's `TestClient` with dependency overrides.

| Layer | What | How |
|---|---|---|
| Unit — use cases | upload validation, orchestrator stage/progress/error flow, tracker, timeline, aggregation, report builder | Fakes: `FakeVideoRepository`, `FakeVideoStorage` (in-memory), `FakeVideoReader` (yields synthetic frames), `FakeFaceDetector` (scripted detections), `FakeSyntheticDetector`, `FakeJobQueue` (records enqueues / runs inline) |
| Unit — infrastructure | storage encryption round-trip, ffprobe parsing, VFR timestamps | Small fixture clips in `tests/fixtures/videos/` (< 1 MB each, generated with ffmpeg) |
| API | every endpoint, auth, error codes, `Range` downloads | `TestClient` + overrides; Celery in eager mode |
| Integration | full pipeline on real models | Marked `@pytest.mark.slow`, runs nightly / on demand, needs model files |
| Accuracy | face-interval accuracy, synthetic ROC-AUC | `scripts/eval_synthetic.py` on the labelled set (V-301) — not part of the unit suite |

### Fixture clips to generate

```bash
# 3 s colour bars, constant frame rate
ffmpeg -f lavfi -i testsrc=duration=3:size=320x240:rate=25 -pix_fmt yuv420p cfr.mp4
# variable frame rate
ffmpeg -f lavfi -i testsrc=duration=3:size=320x240:rate=30 -vf "setpts='if(lt(N,30),PTS,PTS*2)'" -vsync vfr vfr.mp4
# audio only (must be rejected)
ffmpeg -f lavfi -i sine=duration=2 audio_only.m4a
# truncated file
head -c 20000 cfr.mp4 > truncated.mp4
```

Plus 2–3 short real clips with faces (team members with consent) for integration tests.

## Security checklist

- [ ] All endpoints behind `X-API-Key`; consider scoped keys for upload vs. read vs. delete.
- [ ] Upload size enforced while streaming, not after.
- [ ] Container/codec validated by ffprobe, not by extension or client `Content-Type` alone.
- [ ] ffmpeg/ffprobe invoked via argument lists (no shell), with timeouts.
- [ ] Storage keys server-generated; original filename only stored for display.
- [ ] Files encrypted at rest; encryption key from env/KMS, never in the repo.
- [ ] Decrypted temp files in a private temp dir, removed in `finally`.
- [ ] Track embeddings never returned by the API.
- [ ] Retention job deletes expired videos and all derived artifacts.
- [ ] Download and delete actions audit-logged with key id and `video_id`.

## Monitoring

| Metric | Alert when |
|---|---|
| Queue depth (`celery` queue length) | > N for 10 min |
| Job failure rate | > 5 % over 1 h |
| Job duration p95 / video minute | regression > 50 % |
| Worker heartbeat | missing for 2 min |
| Storage usage | > 80 % of volume |
| `FAILED` jobs by `error_code` | any spike in `MODEL_ERROR` / `STORAGE_ERROR` |

## Rollout plan

1. **M1** behind a feature flag (`VIDEO_ANALYSIS_ENABLED=false` hides the router) on `dev`.
2. **M2** enabled on `dev` for internal testers; collect face-interval accuracy feedback.
3. **M3** synthetic score shown as "beta" with the disclaimer; verdict thresholds may change.
4. **M4** enable on `main` (`:prod` image) after V-501 – V-506 are done.

Every release passes UAT before production — test cases and sign-off in [08-uat.md](08-uat.md),
dates in [04-tasks.md](04-tasks.md#release-and-uat-schedule-proposed-2026-10-30).

## Runbook (short)

| Symptom | Check |
|---|---|
| Jobs stuck in `QUEUED` | Worker running? `celery -A app.worker inspect ping`; Redis reachable? |
| Jobs stuck in `PROCESSING` | Worker crashed mid-job → `acks_late` should requeue; check time limit logs |
| `DECODE_ERROR` | Re-run `ffprobe` on the stored file; unsupported codec → add to docs or transcode first |
| `MODEL_ERROR` | Model file present at `SYNTHETIC_MODEL_PATH`? ONNX runtime version matches? |
| Disk full | Retention job running? Lower `VIDEO_RETENTION_DAYS` or move to S3 |
