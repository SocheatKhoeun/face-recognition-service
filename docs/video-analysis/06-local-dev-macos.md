# Local Development on macOS (Apple Silicon, 16 GB RAM)

Target dev machine: Apple M4 (Pro) with 16 GB RAM. Production stays a Linux x86-64
Docker image, built by CI.

## Measured model speed on this machine (2026-10-28)

1920×1080 frame with 6 faces, `det_size=640`, average of 10 runs, onnxruntime 1.19.2:

| Configuration | ms / frame |
|---|---|
| `buffalo_l`, all 5 modules (current `InsightFaceEmbedder`) | ~870 |
| `buffalo_l`, detection + recognition | ~595 |
| `buffalo_l`, detection only | ~135 |
| `buffalo_s`, detection + recognition | ~76 |
| Any of the above with `CoreMLExecutionProvider` | same as CPU (no speed-up) |

What this means:

- **CoreML gives no gain** for these InsightFace models → use `CPUExecutionProvider`.
  (Docker on macOS cannot use the Apple GPU / Neural Engine anyway.)
- **Recognition costs ~75 ms per face**, so embed per track, not per detection (V-202).
- `buffalo_s` is ~8× faster, but its embeddings are **not compatible** with users already
  registered with `buffalo_l`. Fine for detection; don't use it for identity matching
  unless all users are re-registered.
- Estimated processing time for a 10-min video at 2 fps (1,200 frames, 1–2 faces, with the
  embedding budget): **~3–5 min** for detection + tracking, before synthetic analysis.
  `MAX_VIDEO_DURATION_SEC=600` and `FRAME_SAMPLE_FPS=2` are reasonable defaults here.

## Recommended dev setup

Run the **API + worker natively** in a venv, with MySQL and Redis on the Mac (or a shared dev DB). Native
processes are faster than the Linux VM and easier to debug.

```bash
# 1. Python 3.11 venv (replace the Apple system Python 3.9 venv)
brew install python@3.11 ffmpeg     # ffmpeg/ffprobe already installed
rm -rf .venv && python3.11 -m venv .venv
.venv/bin/pip install -r requirements.txt   # pinned runtime + test deps

# 2. MySQL (existing local / shared dev DB) + Redis
brew install redis && brew services start redis

# 3. API
.venv/bin/uvicorn app.main:app --reload

# 4. Worker (V-005) — solo pool on macOS
OBJC_DISABLE_INITIALIZATION_SAFETY_CHECK=YES \
  .venv/bin/celery -A app.worker worker --pool=solo --loglevel=info
```

### macOS-specific notes

- **Celery pool:** use `--pool=solo` (or `threads`). The default `prefork` forks after
  onnxruntime / OpenCV are loaded, which can crash or deadlock on macOS. Production Linux
  can use `prefork -c 1`.
- **Threads:** set `OMP_NUM_THREADS` / onnxruntime `intra_op_num_threads` to the number of
  performance cores, so the API and the worker don't fight over the CPU.
- **Docker Desktop memory:** give it 4–6 GB if only MySQL + Redis run there; 8 GB if the
  API and worker also run in containers. Leave the rest for macOS and the IDE.
- **Image architecture:** a local `docker build` produces `linux/arm64`; CI produces
  `linux/amd64`. Before a release, check the prod platform once:
  `docker buildx build --platform linux/amd64 -t face-svc:amd64-test .`
- **Model cache:** `~/.insightface/models/buffalo_l` is already downloaded. Mount it into
  containers (`-v ~/.insightface:/root/.insightface`) so it isn't downloaded again on each build.

## Memory budget (16 GB)

| Process | Approx. RAM |
|---|---|
| API (FastAPI + `buffalo_l` det+rec + FAISS) | 0.6–0.9 GB |
| Worker (same models + one decoded 1080p frame batch + synthetic model) | 1.0–1.5 GB |
| MySQL | 0.4–0.6 GB |
| Redis | < 50 MB |
| Docker Desktop VM overhead | ~1 GB |
| **Total** | **≈ 3–4 GB** — fine on 16 GB with IDE + browser |

Rules that keep it there:

- Worker concurrency = 1; never load the whole video into memory — stream frames.
- Annotated-video rendering pipes frames to ffmpeg one by one.
- Keep thumbnails, not full frames, for tracks.
