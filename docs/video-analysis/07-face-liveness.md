# Face Liveness (Real vs. Fake) for `/verify` and `/embed`

## Problem

`POST /api/v1/verify` and `POST /api/v1/embed` accept any image with a face. Nothing checks
that the face belongs to a **live person in front of the camera**. Today these all pass:

| Attack | Example |
|---|---|
| Print attack | Printed photo of the user held up to the camera |
| Replay attack | Photo or video of the user shown on a phone / tablet / monitor |
| Mask attack | Paper cut-out or 3D mask |
| Deepfake / AI image | Face-swapped or fully generated face image |
| Injection | Client bypasses the camera and uploads a stored file directly to the API |

The video-analysis plan (Phase 3) detects AI-generated **videos** after upload. It does not
protect the live verify flow. This document adds that protection.

## Approach

Two levels, delivered in order:

| Level | What the client sends | Detects | Cost |
|---|---|---|---|
| **v1 Passive liveness** | Same single image as today | Print, replay, most masks, obvious deepfakes | One small extra model call per request |
| **v2 Active liveness** | A 2–3 s selfie clip answering a random challenge (blink, turn left/right) | v1 plus pre-recorded replay and injection of stored files | One extra round trip; reuses the video face-tracking code |

### v1 — Passive liveness (single image)

Pipeline inside `FaceService.verify()` / `register()`, before matching:

1. **Quality gate**: exactly one face; face ≥ `LIVENESS_MIN_FACE_PX`; not blurred
   (Laplacian variance ≥ `LIVENESS_MIN_SHARPNESS`); roughly frontal pose. Fails with a clear
   reason so the app can ask the user to retake the photo.
2. **Anti-spoof model** on the face crop aligned on the 5 landmarks: the InsightFace liveness
   addon (`liveness.onnx`, ~1.5 MB, auto-downloaded; non-commercial licence). Output: `live` probability.
3. **Deepfake check** on the crop, using the `SyntheticDetector` from video task V-302 once it
   exists.
4. Combine into `liveness.score` (0–1) and `is_live = score ≥ LIVENESS_THRESHOLD`.

`LIVENESS_MODE` controls the rollout without breaking existing clients:

| Mode | Behaviour |
|---|---|
| `off` | No check (today's behaviour) |
| `report` | Check runs and the result is returned in the response; `match` is not affected. **Default for the first release.** |
| `enforce` | A non-live face fails: `/verify` returns `match: false` with `reason: "liveness_failed"`, `/embed` returns 422 |

### v2 — Active liveness (challenge + short clip)

```
POST /api/v1/liveness/sessions              → { session_id, challenge: ["blink","turn_left"], nonce, expires_in: 60 }
POST /api/v1/liveness/sessions/{id}         (multipart: clip.mp4, ≤ 5 s)
                                            → { is_live, score, checks, liveness_token }
POST /api/v1/verify  (file + liveness_token) → verify only succeeds if the token is valid
```

- Challenge is random and single-use, so a pre-recorded video won't follow it.
- Checks: blink via eye aspect ratio from landmarks, head yaw direction from landmarks, passive
  anti-spoof on several frames, and the temporal signals from video task V-303 (identity
  consistency, landmark jitter).
- The best frame from the clip is used as the verify image, or the client also sends a still
  image, which must match the clip's face.
- `liveness_token` is an opaque random value stored server-side, valid for 60 s, single-use
  (atomic pop), and bound to the face embedding from the clip. A token used with another face is
  rejected *and* spent.
- **Implemented (2026-10-30)** — see the API section below and `app/usecases/active_liveness.py`.
- Runs synchronously: a 3 s clip at 5 fps is ~15 frames → well under 2 s on the M4.

## API changes

### `POST /verify` and `POST /embed` response (v1)

```json
{
  "user_id": "alice",
  "score": 0.82,
  "match": true,
  "liveness": {
    "is_live": true,
    "score": 0.94,
    "mode": "report",
    "checks": {
      "quality": { "passed": true },
      "anti_spoof": { "score": 0.96 },
      "deepfake": { "score": 0.08 }
    },
    "reason": null
  }
}
```

`liveness` is `null` when `LIVENESS_MODE=off`. Existing fields stay unchanged, so current
clients keep working.

`reason` values: `no_face`, `multiple_faces`, `face_too_small`, `face_out_of_frame`, `too_blurry`,
`bad_pose`, `spoof_detected`, `liveness_error`, `deepfake_detected` (L-005).

`PoorImageQuality` / `LivenessCheckFailed` (422) are raised only in `enforce` mode; the body is
`{"detail": "...", "reason": "too_blurry"}`.

### v2 endpoints (step by step)

The server reveals **one action at a time**; the client records a short clip (start facing the
camera, then do the action) per step. Actions come from `LIVENESS_CHALLENGE_ACTIONS`
(`blink`, `turn_left`, `turn_right`, `smile`, `look_up`), in random order.

```
POST /api/v1/liveness/sessions
→ 201 {"session_id": "…", "step": 1, "total_steps": 5, "action": "smile",
       "expires_in": 180, "clip_max_sec": 5.0}

POST /api/v1/liveness/sessions/{session_id}          (multipart: file = clip, mp4/mov/webm)
→ 200 {"step": 1, "action": "smile", "passed": true, "at_ms": 1120,
       "check": {"measured": 1.24, "needed": 1.1, "passes_when": "above"},
       "score": 0.98, "attempts_left": 2, "next_step": 2, "next_action": "look_up",
       "completed": false, …}
   … one call per step …
→ 200 {"step": 5, …, "completed": true, "is_live": true,
       "liveness_token": "…", "token_expires_in": 60}

POST /api/v2/verify   (liveness_token + user_id, no photo)
→ 200 {…, "liveness_token_verified": true}
POST /api/v2/embed    (liveness_token + user_id, no photo)
→ 200 {"message": "User registered", …, "liveness_token_verified": true}
```

- v2 uses the face embedding captured during the scan (best frontal frame of the first step),
  stored with the token. The v1 `/embed` and `/verify` take a photo only and no token.

- Failed step → same action again while `attempts_left` > 0 (`LIVENESS_STEP_MAX_ATTEMPTS`), then the
  session ends (`completed: true, is_live: false`). A different face in a later step ends it at once.
- `check` shows what was measured vs. needed — use it to tune `LIVENESS_TURN_YAW`,
  `LIVENESS_LOOK_UP`, `LIVENESS_SMILE`.
- How each action is measured: blink = eye-contour height/width (landmarks 33-42, 87-96) dips below
  0.6× and recovers within 0.7 s; turn = nose shift vs. eye midpoint; look up = nose moves toward the
  eye line (relative to the mouth line); smile = mouth width (landmarks 52-71) vs. start of the clip.
  All relative to the first frames of the clip, so each clip must start neutral.

`reason` on failure: `clip_too_short`, `no_face`, `multiple_faces`, `face_not_continuous`,
`face_changed`, `action_not_detected`, `spoof_detected`, `liveness_error`.
Errors: 404 session unknown/expired/finished, 400 clip not decodable (does not cost an attempt),
413 clip too large, 401 token invalid / expired / reused (`token_invalid_or_expired`).

### New errors

| HTTP | Exception | When |
|---|---|---|
| 422 | `LivenessCheckFailed` | `enforce` mode, `/embed` with a non-live face |
| 422 | `PoorImageQuality` | `enforce` mode, `/embed`: quality gate failed — includes `reason` |
| 401 | `InvalidLivenessToken` | v2: token missing (when required), expired, reused or for another face |

## Code layout

```
app/interfaces/liveness_detector.py          # LivenessDetector port: score(image, face) -> LivenessResult
app/infrastructure/insightface_liveness_detector.py # InsightFace liveness addon adapter
app/usecases/liveness.py                     # quality gate + score combination (pure, unit-tested)
app/usecases/user.py                         # FaceService calls liveness before matching
app/domain/schemas/user.py                   # LivenessResult added to Verify/RegisterResponse
app/api/v1/endpoints/liveness.py             # v2 session endpoints
tests/conftest.py                            # FakeLivenessDetector
```

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `LIVENESS_MODE` | `report` | `off` \| `report` \| `enforce` |
| `LIVENESS_THRESHOLD` | `0.8` | Tuned on L-004 data |
| `LIVENESS_MIN_FACE_PX` | `112` | |
| `LIVENESS_MIN_SHARPNESS` | `60` | Laplacian variance of the face resized to 112 px |
| `LIVENESS_MAX_YAW` | `0.4` | Nose offset from eye midpoint, in eye distances |
| `LIVENESS_ACTIVE_ENABLED` | `true` | v2 endpoints on/off |
| `LIVENESS_SESSION_STORE` | `memory` | `memory` (one API process) \| `redis` (several processes; `REDIS_URL`) |
| `LIVENESS_CHALLENGE_ACTIONS` | `blink,turn_left,turn_right` | Action pool: any of `blink`, `turn_left`, `turn_right`, `smile`, `look_up` |
| `LIVENESS_CHALLENGE_COUNT` | `0` | Actions per session, random; `0` = all of the pool |
| `LIVENESS_STEP_MAX_ATTEMPTS` | `2` | Tries per action before the session fails |
| `LIVENESS_SESSION_TTL_SEC` / `LIVENESS_TOKEN_TTL_SEC` | `180` / `60` | |
| `LIVENESS_CLIP_MAX_MB` / `LIVENESS_CLIP_MAX_SEC` / `LIVENESS_CLIP_FPS` | `10` / `5` / `15` | Per step clip |
| `LIVENESS_TURN_YAW` | `0.2` | Head turn needed (nose shift in eye distances; ≈ 25°) |
| `LIVENESS_LOOK_UP` | `0.1` | Nose moves this much toward the eye line |
| `LIVENESS_SMILE` | `1.1` | Mouth this many times its starting width |
| `LIVENESS_VIDEO_MIRRORED` | `false` | Set if the app uploads the selfie video mirrored |

## Limits

- Passive liveness reduces risk but can be fooled by high-quality masks or screens; use v2 for
  high-risk actions (payments, account recovery).
- Accuracy depends on camera and lighting. Threshold must be tuned on images from **your**
  client devices (L-004), not just public datasets.
- Most public anti-spoofing datasets (CelebA-Spoof, OULU-NPU, CASIA-SURF) are for research only.
  Check model and data licences before commercial use.
