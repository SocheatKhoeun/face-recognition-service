# Face Recognition Service

FastAPI service for face registration and verification (InsightFace `buffalo_l` + FAISS),
with video analysis and liveness checks in progress — see [docs/video-analysis](docs/video-analysis/README.md).

## Requirements

- Python 3.11 (same as the `Dockerfile`)
- MySQL 8 (local or a shared dev database)
- Docker (only to build / run the image)
- Optional: `ffmpeg` (`brew install ffmpeg`) — only for the clip-decoding tests

## Quick start (macOS dev)

The API runs natively in a venv (faster than the Docker VM on Apple Silicon).

```bash
# 1. Python env
python3.11 -m venv .venv
.venv/bin/pip install -r requirements.txt

# 2. Config
cp .env.example .env
#   set API_KEY and the DB_* values of your MySQL (the database must exist; tables are created on start)

# 3. API (first start downloads the buffalo_l models to ~/.insightface)
.venv/bin/uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000/docs for the interactive API.

### Run the Docker image

```bash
docker build -t face-recognition-service .
docker run --rm -p 8000:8000 --env-file .env face-recognition-service
```

Inside the container `localhost` is the container itself — use `DB_HOST=host.docker.internal`
to reach a MySQL running on your Mac.

## Configuration

All settings live in `app/core/config.py`; `.env.example` lists every variable with its default.
The ones you must set:

| Variable | Purpose |
|---|---|
| `API_KEY` | Clients send it in the `X-API-Key` header |
| `DB_HOST`, `DB_PORT`, `DB_USER`, `DB_PASSWORD`, `DB_NAME` | MySQL connection |

## API

All routes need `X-API-Key`.

```bash
# Register a face, or replace the face of an existing user_id
curl -X POST http://127.0.0.1:8000/api/v1/embed -H "X-API-Key: $API_KEY" \
     -F user_id=alice -F file=@alice.jpg

# 1:N — who is this?
curl -X POST http://127.0.0.1:8000/api/v1/verify -H "X-API-Key: $API_KEY" -F file=@photo.jpg

# 1:1 — is this alice?
curl -X POST http://127.0.0.1:8000/api/v1/verify -H "X-API-Key: $API_KEY" \
     -F user_id=alice -F file=@photo.jpg
```

| Status | Meaning |
|---|---|
| 200 | `/verify`: `{user_id, score, match}`; `/embed`: `{message, user_id, embedding}` |
| 400 | `No face detected` / `No users found` |
| 401 | Missing or wrong `X-API-Key` |
| 404 | `user_id` given to `/verify` is not registered |
| 422 | Only with `LIVENESS_MODE=enforce`: `/embed` face is not live or photo quality too low — body has `reason` |

**Liveness** (`LIVENESS_MODE`, default `report`): both endpoints add a `liveness` object
(`is_live`, `score`, `reason`, `checks`). In `report` mode it never changes `match`. In `enforce`
mode a non-live face gets `match: false, reason: "liveness_failed"` on `/verify` and 422 on
`/embed`. Don't switch to `enforce` before tuning `LIVENESS_THRESHOLD` (task L-004).

**Active liveness** (face scan with a challenge):

```bash
# 1. start: reveals only the first action, e.g. {"step": 1, "total_steps": 5, "action": "smile"}
curl -X POST http://127.0.0.1:8000/api/v1/liveness/sessions -H "X-API-Key: $API_KEY"
# 2. per step: record a ~2.5 s clip (start facing the camera, then do the action), upload it
curl -X POST http://127.0.0.1:8000/api/v1/liveness/sessions/$SESSION_ID -H "X-API-Key: $API_KEY" \
     -F file=@step.mp4   # → {"passed": true, "next_action": "look_up", ...}; repeat until "completed": true
#    the last step returns {"is_live": true, "liveness_token": "..."}
# 3. v2: register or verify with the token — no photo (single use, 60 s)
curl -X POST http://127.0.0.1:8000/api/v2/embed -H "X-API-Key: $API_KEY" \
     -F user_id=alice -F liveness_token=$TOKEN
curl -X POST http://127.0.0.1:8000/api/v2/verify -H "X-API-Key: $API_KEY" \
     -F user_id=alice -F liveness_token=$TOKEN      # omit user_id for 1:N
```

Actions: `LIVENESS_CHALLENGE_ACTIONS=blink,turn_left,turn_right,smile,look_up` (random order;
`LIVENESS_CHALLENGE_COUNT=0` = all). v1 `/api/v1/embed` and `/api/v1/verify` take a photo and no
token; v2 `/api/v2/embed` and `/api/v2/verify` take the token and no photo.
Test page: `tools/face-scan-tester.html`.

## Tests

```bash
.venv/bin/pytest
```

No `.env` or database needed — tests use fakes.

## CI / images

`.github/workflows/ci.yml` builds and pushes a Docker image on every push:
`main` → `face-recognition-service:prod`, `dev` → `face-recognition-service:dev`.

## Docs

- [Video analysis + liveness design and tasks](docs/video-analysis/README.md)
- [UAT test cases and sign-off](docs/video-analysis/08-uat.md)
- [Mobile integration guide](docs/integration/mobile-integration.md)
- [Service integration guide](docs/integration/service-integration.md)
