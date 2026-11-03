# API Specification

All endpoints live under `/api/v1` and require the existing `X-API-Key` header
(`verify_api_key` in `app/api/dependencies.py`). Tag: `video`.

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/videos` | Upload a video and start analysis |
| `GET` | `/videos` | List videos (paginated) |
| `GET` | `/videos/{video_id}` | Job status and summary |
| `GET` | `/videos/{video_id}/report` | Full JSON report |
| `GET` | `/videos/{video_id}/faces` | Face tracks with appearance timestamps |
| `GET` | `/videos/{video_id}/faces/{track_id}/thumbnail` | Best face crop (JPEG) |
| `GET` | `/videos/{video_id}/annotated` | Annotated MP4 with bounding boxes |
| `GET` | `/videos/{video_id}/report.pdf` | PDF report (stretch goal) |
| `POST` | `/videos/{video_id}/retry` | Re-run a failed job |
| `DELETE` | `/videos/{video_id}` | Delete video, results and files |

---

## `POST /videos`

`multipart/form-data`

| Field | Type | Required | Default | Notes |
|---|---|---|---|---|
| `file` | file | yes | — | `video/mp4`, `video/quicktime`, `video/webm`, `video/x-matroska` |
| `match_users` | bool | no | `false` | Match tracks against registered users |
| `run_synthetic_analysis` | bool | no | `true` | Skip the AI-generated check if `false` |
| `generate_annotated_video` | bool | no | `true` | |
| `sample_fps` | float | no | `FRAME_SAMPLE_FPS` | Clamped to `[0.5, 10]` |
| `client_reference` | string | no | — | Free text ≤ 255 chars, echoed back |

The file is streamed to storage in chunks (never read fully into memory), and validated
with `ffprobe` before the job is queued.

**202 Accepted**

```json
{
  "video_id": "6f1c2a0e-5b7d-4c55-9a8e-2f0b0b7e9d11",
  "status": "QUEUED",
  "status_url": "/api/v1/videos/6f1c2a0e-5b7d-4c55-9a8e-2f0b0b7e9d11"
}
```

## `GET /videos/{video_id}`

**200 OK**

```json
{
  "video_id": "6f1c2a0e-...",
  "status": "PROCESSING",
  "stage": "face_detection",
  "progress": 42,
  "created_at": "2026-10-28T09:12:03Z",
  "started_at": "2026-10-28T09:12:05Z",
  "completed_at": null,
  "error": null,
  "metadata": {
    "filename": "interview.mp4",
    "duration_ms": 93400,
    "fps": 29.97,
    "width": 1920,
    "height": 1080,
    "size_bytes": 48211002,
    "sha256": "b5d4...e1"
  },
  "summary": null
}
```

When `status == "COMPLETED"`, `summary` is filled:

```json
"summary": {
  "unique_faces": 3,
  "face_tracks": 5,
  "max_faces_in_frame": 2,
  "avg_faces_in_frame": 1.3,
  "seconds_with_faces": 81.2,
  "synthetic_score": 0.78,
  "verdict": "likely_synthetic",
  "confidence": "medium"
}
```

`stage` values: `validating`, `decoding`, `face_detection`, `tracking`, `identity_matching`,
`synthetic_analysis`, `rendering`, `reporting`.

## `GET /videos`

Query: `status`, `limit` (default 20, max 100), `cursor`. Returns
`{ "items": [<status object without summary metadata>], "next_cursor": "..." }`.

## `GET /videos/{video_id}/faces`

```json
{
  "video_id": "6f1c2a0e-...",
  "tracks": [
    {
      "track_id": 1,
      "person_cluster": 1,
      "first_seen_ms": 1200,
      "last_seen_ms": 34800,
      "intervals": [
        { "start_ms": 1200, "end_ms": 20400 },
        { "start_ms": 22000, "end_ms": 34800 }
      ],
      "detections": 67,
      "avg_det_score": 0.91,
      "matched_user_id": "emp-0042",
      "match_score": 0.73,
      "synthetic_score": 0.84,
      "thumbnail_url": "/api/v1/videos/6f1c.../faces/1/thumbnail"
    }
  ]
}
```

Add `?include_detections=true` to include per-frame boxes:
`{ "timestamp_ms": 1200, "bbox": [412, 188, 602, 431], "det_score": 0.93 }`.

## Report schema

`GET /videos/{video_id}/report` → `409` if not `COMPLETED`.

```json
{
  "report_version": "1.0",
  "video_id": "6f1c2a0e-...",
  "generated_at": "2026-10-28T09:14:41Z",
  "metadata": { "...": "same as status endpoint" },
  "processing": {
    "sample_fps": 2.0,
    "frames_analyzed": 187,
    "processing_ms": 156000,
    "models": {
      "face_detector": "insightface/buffalo_l",
      "synthetic_detector": "effnet-b4-ffpp@1.2.0"
    }
  },
  "faces": {
    "unique_faces": 3,
    "face_tracks": 5,
    "max_faces_in_frame": 2,
    "timeline": [ { "timestamp_ms": 0, "face_count": 0 }, { "timestamp_ms": 500, "face_count": 1 } ],
    "tracks": [ "...same objects as /faces..." ]
  },
  "synthetic_analysis": {
    "score": 0.78,
    "verdict": "likely_synthetic",
    "confidence": "medium",
    "signals": {
      "frame_classifier":     { "score": 0.86, "confidence": 0.8 },
      "identity_consistency": { "score": 0.71, "confidence": 0.7 },
      "landmark_jitter":      { "score": 0.64, "confidence": 0.6 },
      "boundary_artifacts":   { "score": 0.55, "confidence": 0.5 },
      "frequency_artifacts":  { "score": 0.40, "confidence": 0.5 },
      "temporal_flicker":     { "score": 0.38, "confidence": 0.4 },
      "metadata":             { "score": 0.50, "confidence": 0.1, "notes": ["no C2PA manifest"] }
    },
    "suspicious_segments": [
      { "start_ms": 12000, "end_ms": 19500, "track_id": 1, "score": 0.91, "reasons": ["frame_classifier", "identity_consistency"] }
    ],
    "disclaimer": "Scores are probabilistic indicators produced by automated models and are not proof of manipulation."
  },
  "artifacts": {
    "annotated_video_url": "/api/v1/videos/6f1c.../annotated",
    "pdf_report_url": null
  }
}
```

## Errors

Uses the existing `DomainError` → `{"detail": "..."}` mapping. New error types:

| HTTP | Exception | When |
|---|---|---|
| 400 | `InvalidVideo` | Not a decodable video / no video stream / unsupported codec |
| 404 | `VideoNotFound` | Unknown `video_id` |
| 409 | `VideoNotReady` | Report / annotated video requested before `COMPLETED` |
| 409 | `VideoJobNotRetryable` | Retry on a job that is not `FAILED` |
| 413 | `VideoTooLarge` | Size > `MAX_VIDEO_SIZE_MB` or duration > `MAX_VIDEO_DURATION_SEC` |
| 415 | `UnsupportedMediaType` | Content type / container not allowed |
| 429 | `TooManyJobs` | Queue depth for this API key > `MAX_PENDING_JOBS` |

Failed jobs expose `error: { "code": "DECODE_ERROR", "message": "..." }` in the status
object. Codes: `DECODE_ERROR`, `TIMEOUT`, `MODEL_ERROR`, `STORAGE_ERROR`, `INTERNAL`.

## Optional: webhook

`POST /videos` may accept `callback_url`. On `COMPLETED`/`FAILED` the worker `POST`s the
status object, signed with `X-Signature: sha256=HMAC(WEBHOOK_SECRET, body)`. Retried with
backoff up to 5 times. (Task V-403, optional.)
