# Service Integration Guide — Using Face Scan from Other Services

For backend teams adding face registration, face verification and liveness to their own
service (login, KYC, payments, approvals, …).

Mobile teams: see [mobile-integration.md](mobile-integration.md).

---

## 1. Architecture

```
                       ┌──────────────────────────────┐
 Mobile / Web ──────▶  │ Your service (auth, KYC, …)  │ ──X-API-Key──▶  Face service
 (user session)        │ - knows the logged-in user   │                 /api/v1/embed
                       │ - adds the API key           │                 /api/v1/verify
                       │ - decides accept / reject    │                 /api/v1/liveness/…
                       │                              │                 /api/v2/embed, /api/v2/verify
                       └──────────────────────────────┘
```

- The face service is an **internal** service. Expose it only on a private network and use
  TLS between services.
- Only backends hold the `X-API-Key`. Clients never receive it.
- The face service stores **only** `user_id` and a face embedding. It has no names, phones or
  accounts. Your service owns the user and the business decision.

---

## 2. Basics

| Item | Value |
|---|---|
| Base URL | `http(s)://<face-service-host>:8000/api/v1` (photo) and `/api/v2` (liveness token, no photo) |
| Auth | Header `X-API-Key: <secret>` on **every** request (missing or wrong → 401) |
| Request format | `multipart/form-data` (files + form fields) |
| Response format | JSON |
| Errors | `{"detail": "<text>", "reason": "<code, when available>"}` |
| API docs | `GET /docs` (Swagger UI), `/redoc`, `/openapi.json`; hidden when `API_DOCS_ENABLED=false` |

### `user_id` rules

- Use **your stable internal user ID** (not email or phone, which can change).
- **Maximum 50 characters.** The database column is `varchar(50)`, and longer IDs fail.
- `/embed` with an existing `user_id` **replaces** that user's face.

---

## 3. API reference

Two versions with the same paths:

| | Face comes from | Fields |
|---|---|---|
| **v1** `/api/v1/embed`, `/api/v1/verify` | an uploaded photo | `file` (+ `user_id`) — no liveness token |
| **v2** `/api/v2/embed`, `/api/v2/verify` | a passed active liveness scan (§3.3–3.4) | `liveness_token` (+ `user_id`) — no photo |

### 3.1 `POST /api/v1/embed` — register or update a face from a photo

| Field | Type | Required |
|---|---|---|
| `user_id` | form | ✅ |
| `file` | image (JPEG/PNG) | ✅ |

```json
200 {
  "message": "User registered",            // or "User face updated"
  "user_id": "u_123",
  "embedding": [0.012, ...],                // 512 floats — do NOT forward to clients
  "liveness": { ...passive liveness, see 3.5... },
  "liveness_token_verified": null           // always null in v1
}
```

### 3.1b `POST /api/v2/embed` — register or update a face from a liveness scan (no photo)

| Field | Type | Required |
|---|---|---|
| `user_id` | form | ✅ |
| `liveness_token` | form | ✅ |

Saves the face captured during the liveness scan (the best frontal frame of the first step),
so the client doesn't upload a separate photo. Same path and response as v1 `/embed`, but no `file`;
`liveness: null` and `liveness_token_verified: true`. The token is single use; an invalid,
expired or already-used token returns `401` (`reason: token_invalid_or_expired`) and nothing
is saved. Needs `LIVENESS_ACTIVE_ENABLED=true` (otherwise `401`, `reason: active_liveness_disabled`).

### 3.2 `POST /api/v1/verify` — verify a face from a photo

| Field | Type | Required |
|---|---|---|
| `file` | image | ✅ always |
| `user_id` | form | optional. Set = **1:1** ("is this u_123?"); omitted = **1:N** ("who is this?") |

```json
200 {
  "user_id": "u_123",                       // null when no match
  "score": 0.82,                            // cosine similarity; match when > MATCH_THRESHOLD (0.6)
  "match": true,
  "liveness": { ... },                      // passive liveness of this photo
  "reason": null,                           // "liveness_failed" in enforce mode
  "liveness_token_verified": null           // always null in v1
}
```

### 3.2b `POST /api/v2/verify` — verify a face from a liveness scan (no photo)

| Field | Type | Required |
|---|---|---|
| `liveness_token` | form | ✅ |
| `user_id` | form | optional: set for 1:1, omit for 1:N |

Matches the face captured during the liveness scan. Same path and response as v1 `/verify`, but no `file`;
`liveness: null` and `liveness_token_verified: true`. The token is single use and is spent
even when the face doesn't match. Unknown `user_id` (`404`) or no registered users (`400`)
are checked first and do **not** spend the token. Invalid / expired / used token → `401`
(`reason: token_invalid_or_expired`).

### 3.3 `POST /liveness/sessions` — start an active liveness scan

No body. Returns **only the first action**.

```json
201 {"session_id": "a1b2…", "step": 1, "total_steps": 5, "action": "smile",
     "expires_in": 180, "clip_max_sec": 5.0}
```

### 3.4 `POST /liveness/sessions/{session_id}` — check one action

| Field | Type | Required |
|---|---|---|
| `file` | video clip (MP4/MOV/WebM), ≤ `LIVENESS_CLIP_MAX_MB` (10 MB), ≤ 5 s | ✅ |

```json
200 {
  "session_id": "a1b2…", "step": 1, "total_steps": 5, "action": "smile",
  "passed": true, "reason": null, "at_ms": 1120,
  "check": {"measured": 1.24, "needed": 1.1, "passes_when": "above"},
  "score": 0.98, "frames_analyzed": 37,
  "attempts_left": 2, "next_step": 2, "next_action": "look_up",
  "completed": false, "is_live": null,
  "liveness_token": null, "token_expires_in": null
}
```

After the last step: `"completed": true, "is_live": true, "liveness_token": "…", "token_expires_in": 60`.
A failed step returns the same action again while `attempts_left > 0`. After that the session
ends with `completed: true, is_live: false`.

### 3.5 Passive liveness object (in v1 `/embed` and `/verify`)

```json
"liveness": {
  "is_live": true,
  "score": 0.97,                            // 0–1, live when >= LIVENESS_THRESHOLD (0.8)
  "mode": "report",                         // report | enforce
  "reason": null,                           // no_face, multiple_faces, face_too_small, face_out_of_frame,
                                            // too_blurry, bad_pose, spoof_detected, liveness_error
  "checks": {"quality": {"passed": true, "reason": null}, "anti_spoof": {"score": 0.97}}
}
```

`null` when the server runs `LIVENESS_MODE=off`.

### 3.6 Errors

| HTTP | `detail` / `reason` | Meaning |
|---|---|---|
| 400 | `No face detected` | Photo has no face |
| 400 | `No users found` | 1:N verify while nobody is registered |
| 400 | `Clip could not be decoded` | Bad video file (does not use up a scan attempt) |
| 401 | `Invalid or missing API key` | Wrong `X-API-Key` |
| 401 | reason `token_invalid_or_expired` | v2: liveness token unknown, expired (60 s) or already used |
| 401 | reason `active_liveness_disabled` | v2: the server runs `LIVENESS_ACTIVE_ENABLED=false` |
| 404 | `User not found` | 1:1 verify with an unknown `user_id` |
| 404 | `Liveness session not found…` | Session expired (180 s), finished, or unknown |
| 413 | `Clip is too large` | Clip above the size limit |
| 422 | reason e.g. `spoof_detected`, `too_blurry` | Only in `enforce` mode: v1 `/embed` rejected |
| 422 | `detail` is a list | Missing / invalid form field (request validation) |

---

## 4. Integration patterns

### 4.1 Enrolment (e.g. after KYC)

```
client ──scan──▶ your service ──▶ /api/v1/liveness/sessions + steps   → liveness_token
                              ──▶ /api/v2/embed  (user_id=<your id> + liveness_token)
```

- Only a face that passed a live scan gets registered, and the client uploads no photo.
- Duplicate check (face already registered under another account): a token is single use, so
  run a second scan and send it to `/api/v2/verify` without `user_id` first — or use v1
  `/api/v1/verify` with a photo.
- Simple flows without a scan can still use v1 `/api/v1/embed` with a photo.
- Store "face enrolled at <time>" on **your** user record.

### 4.2 Login / step-up verification

```
client ──scan──▶ your service ──▶ active scan → liveness_token
                              ──▶ /api/v2/verify (user_id=<logged-in id> + liveness_token)
your service: accept only if  match == true
```

Always use **1:1** with the ID of the user being authenticated. Don't trust a `user_id` sent
by the client.

### 4.3 Recommended decision policy

| Risk | Require | Accept when |
|---|---|---|
| Low (unlock app, view data) | photo → v1 `/api/v1/verify` | `match` and `liveness.is_live` |
| Medium / High (new device, payment, account recovery) | active scan → v2 `/api/v2/verify` | `match` |

While the server runs `LIVENESS_MODE=report`, **your service** decides whether to act on
`liveness.is_live`. The face service does not block anything in that mode.

---

## 5. Proxying the active scan for clients

Clients can't call the face service (no API key), so your service exposes its own endpoints
and forwards them. **Bind each scan session to the logged-in user.** Face-service sessions
aren't tied to users, so your service must stop user A from finishing user B's session.

### Python (FastAPI + httpx)

```python
import httpx
from fastapi import APIRouter, Depends, HTTPException, UploadFile
from fastapi.responses import JSONResponse

FACE = "http://face-service:8000/api/v1"
FACE_V2 = "http://face-service:8000/api/v2"
HEADERS = {"X-API-Key": settings.FACE_API_KEY}
http = httpx.AsyncClient(timeout=20)
router = APIRouter()
scan_owner: dict[str, str] = {}          # session_id -> user id (use Redis / DB in production)

@router.post("/face/scan")
async def start_scan(user=Depends(current_user)):
    r = await http.post(f"{FACE}/liveness/sessions", headers=HEADERS)
    r.raise_for_status()
    body = r.json()
    scan_owner[body["session_id"]] = user.id
    return body

@router.post("/face/scan/{session_id}")
async def scan_step(session_id: str, file: UploadFile, user=Depends(current_user)):
    if scan_owner.get(session_id) != user.id:
        raise HTTPException(404)
    r = await http.post(f"{FACE}/liveness/sessions/{session_id}", headers=HEADERS,
                        files={"file": (file.filename, await file.read(), file.content_type)})
    return JSONResponse(r.json(), status_code=r.status_code)

@router.post("/face/verify")
async def face_verify(liveness_token: str, user=Depends(current_user)):
    # v2: the face comes from the scan, no photo upload
    r = await http.post(f"{FACE_V2}/verify", headers=HEADERS,
                        data={"user_id": user.id, "liveness_token": liveness_token})
    if r.status_code != 200:
        raise HTTPException(r.status_code, r.json())
    return {"verified": r.json()["match"]}  # don't forward embeddings or scores the client doesn't need
```

### Node.js (fetch, Node 18+)

```js
const FACE_V2 = "http://face-service:8000/api/v2";
const headers = { "X-API-Key": process.env.FACE_API_KEY };

// v2: the face comes from the liveness scan, no photo upload
async function verifyFace(userId, token) {
  const form = new FormData();
  form.append("user_id", userId);
  form.append("liveness_token", token);
  const r = await fetch(`${FACE_V2}/verify`, { method: "POST", headers, body: form });
  const body = await r.json();
  if (!r.ok) throw Object.assign(new Error(body.detail), { status: r.status, reason: body.reason });
  return body.match;
}
```

---

## 6. Operational notes

| Topic | Guidance |
|---|---|
| Timeouts | `/verify`, `/embed`: ~0.1–0.3 s; set 10 s. Scan step: ~0.5–2 s; set 20 s. |
| Retries | Safe to retry `/verify`. **Don't auto-retry a scan step after a timeout**: the step may have been counted. Start a new session if unsure. Never retry with the same `liveness_token` (it's single use). |
| Several face-service instances | Scan sessions are kept in memory by default. With more than one instance, set `LIVENESS_SESSION_STORE=redis` (+ `REDIS_URL`), or route a session's calls to the same instance. |
| Startup | Models load at startup (a few seconds, and the first start downloads them). Wait until the service answers before sending traffic. |
| Embeddings | Treat `/embed`'s `embedding` as biometric data. Don't log it, store it, or return it to clients. |
| Logging | Don't log photos, clips or tokens. Log `user_id`, `match`, `score`, `liveness.reason`. |
| Privacy | Face data is biometric personal data. Get consent and follow your retention rules. |
| Licence | The bundled InsightFace models are for **non-commercial research** use. Confirm licensing before commercial production use. |

### Server settings that affect integrators

| Setting | Default | Effect |
|---|---|---|
| `MATCH_THRESHOLD` | `0.6` | `match` is true when `score` > this |
| `LIVENESS_MODE` | `report` | `report`: liveness only reported. `enforce`: non-live faces rejected (verify → `match: false`, embed → 422) |
| `LIVENESS_ACTIVE_ENABLED` | `true` | `false`: no active scan and no `/api/v2` endpoints |
| `LIVENESS_CHALLENGE_ACTIONS` / `_COUNT` | all 5 / `0` (all) | Actions in a scan |
| `LIVENESS_STEP_MAX_ATTEMPTS` | `2` | Tries per action |
| `LIVENESS_TOKEN_TTL_SEC` | `60` | Token lifetime |

---

## 7. Integration checklist

- [ ] API key stored in your secret manager, never sent to clients
- [ ] Face service reachable only from your backend network, over TLS
- [ ] `user_id` = your internal ID, ≤ 50 characters
- [ ] 1:1 verify uses the authenticated user's ID, not one supplied by the client
- [ ] Scan sessions bound to the logged-in user in your proxy
- [ ] Decision rule implemented (§4.3) and covered by tests
- [ ] Embeddings, photos, clips and tokens are never logged or returned
- [ ] Error handling for 400 / 401 / 404 / 413 / 422
- [ ] Load-balanced setup uses `LIVENESS_SESSION_STORE=redis`
