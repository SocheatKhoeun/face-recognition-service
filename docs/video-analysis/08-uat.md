# User Acceptance Testing (UAT)

UAT is the last check before a release goes to production: the business / client side runs
the test cases below on the UAT environment and signs off. **No production deploy without a
signed UAT.**

Schedule and release scope: [04-tasks.md](04-tasks.md#release-and-uat-schedule-proposed-2026-10-30).

## 1. Environment

| Item | Value |
|---|---|
| UAT server URL | _to fill_ |
| Image under test | `face-recognition-service:dev` — record the digest / commit tested: _to fill_ |
| Database | Separate UAT database (no production data unless approved in writing) |
| API key | UAT-only `X-API-Key`, shared with testers privately |
| Test data | Photos of volunteer testers who gave consent; never real customer photos |
| Tools | Postman / `curl`, phone camera, printer, second phone or monitor (for attack photos) |

## 2. Roles

| Role | Name | Responsibility |
|---|---|---|
| UAT lead | _to fill_ | Runs the session, records results, collects sign-off |
| Testers | _to fill_ | Execute test cases |
| Developer on call | _to fill_ | Fixes defects, redeploys the UAT image |
| Approver (business) | _to fill_ | Signs off for production |

## 3. Entry and exit criteria

**Entry (UAT can start when):**
- All automated tests pass (`pytest`) on the commit under test.
- The image is deployed on the UAT server and `POST /api/v1/verify` answers.
- Test photos and test accounts are ready.

**Exit (ready for production when):**
- Every test case is run and marked Pass / Fail.
- No open **Critical** or **High** defects.
- Medium / Low defects are accepted in writing by the approver (listed in section 7).
- Sign-off table (section 8) is signed.

## 4. Defect severity

| Severity | Meaning | Example |
|---|---|---|
| Critical | Wrong person accepted, data leak, service down | User B verifies as user A; secret visible in image |
| High | Core feature broken, no workaround | `/embed` fails for valid photos |
| Medium | Feature works with a workaround or for most cases | Slow response on large photos |
| Low | Cosmetic / wording | Unclear error message |

## 5. How to run a test case

```bash
# Register / update a face
curl -X POST "$UAT_URL/api/v1/embed" -H "X-API-Key: $KEY" \
     -F user_id=uat_user_a -F file=@user_a_1.jpg

# 1:N verify (who is this?)
curl -X POST "$UAT_URL/api/v1/verify" -H "X-API-Key: $KEY" -F file=@user_a_2.jpg

# 1:1 verify (is this user_a?)
curl -X POST "$UAT_URL/api/v1/verify" -H "X-API-Key: $KEY" \
     -F user_id=uat_user_a -F file=@user_a_2.jpg
```

Record the HTTP status, the response body and the response time for each case.

---

## 6. Test cases

### R1 — Face scan performance + video foundations (UAT Mon 2026-11-02 – Wed 2026-11-04)

No API change in this release: clients must work exactly as before, only faster.

| ID | Scenario | Steps | Expected result | Result | Notes |
|---|---|---|---|---|---|
| UAT-R1-01 | Register new user | `POST /embed` `user_id=uat_user_a` + clear selfie | 200, `message: "User registered"`, `embedding` has 512 numbers | | |
| UAT-R1-02 | Update existing user | `POST /embed` same `user_id` + another selfie | 200, `message: "User face updated"` | | |
| UAT-R1-03 | Register a second user | `POST /embed` `user_id=uat_user_b` | 200, `"User registered"` | | |
| UAT-R1-04 | 1:N verify — known person | `POST /verify` new photo of user A, no `user_id` | 200, `match: true`, `user_id: "uat_user_a"` | | |
| UAT-R1-05 | 1:N verify — unknown person | `POST /verify` photo of someone not registered | 200, `match: false`, `user_id: null` | | |
| UAT-R1-06 | 1:1 verify — same person | `POST /verify` user A photo, `user_id=uat_user_a` | 200, `match: true` | | |
| UAT-R1-07 | 1:1 verify — different person | `POST /verify` user B photo, `user_id=uat_user_a` | 200, `match: false`, `user_id: null` | | **Critical if it matches** |
| UAT-R1-08 | 1:1 verify — unknown user id | `user_id=does_not_exist` | 404, `"User not found"` | | |
| UAT-R1-09 | No face in photo | `POST /verify` and `/embed` with a photo of a wall | 400, `"No face detected"` | | |
| UAT-R1-10 | Not an image | Upload a `.txt` or `.pdf` as `file` | 400, `"No face detected"`; service keeps running | | |
| UAT-R1-11 | Missing API key | Any request without `X-API-Key` | 401 | | |
| UAT-R1-12 | Wrong API key | `X-API-Key: wrong` | 401 | | |
| UAT-R1-13 | Real-world photos | 10 photos per tester: indoor, outdoor, glasses, low light, phone front camera | Same person matches in ≥ 9 of 10; never matches another tester | | |
| UAT-R1-14 | Same results as production | Run UAT-R1-04 – 07 on the same photos against the current production service | Same `match` decision; scores within ± 0.01 | | |
| UAT-R1-15 | Speed | Time 20 `/verify` calls on UAT and on production | UAT average ≤ production average | | |
| UAT-R1-16 | Restart keeps users | Restart the UAT service, repeat UAT-R1-04 | Still matches user A (index reloaded from DB) | | |
| UAT-R1-17 | No secrets in image | `docker run --rm <image> ls -a /app` | No `.env`, no `.venv`, no `.git` | | **Critical if `.env` present** |
| UAT-R1-18 | ffmpeg present | `docker run --rm <image> ffprobe -version` | Prints the ffprobe version | | |

### R2 — Video upload + liveness report mode (UAT Mon 2026-11-23 – Fri 2026-11-27)

Detailed steps will be added when the features are built; the scenarios are fixed now so
development aims at them.

| ID | Scenario | Expected result | Result | Notes |
|---|---|---|---|---|
| UAT-R2-01 | All R1 cases (UAT-R1-01 – 16) | Still pass — no regression | | |
| UAT-R2-02 | `/verify` and `/embed` response | Contain a new `liveness` object; all old fields unchanged; existing client app works without an update | | |
| UAT-R2-03 | Live selfie | `liveness` shows a high live score; `match` unchanged | | |
| UAT-R2-04 | Printed photo attack | Low live score in `liveness`; request **not blocked** (`report` mode) | | |
| UAT-R2-05 | Phone / monitor screen attack | Low live score in `liveness`; request not blocked | | |
| UAT-R2-06 | Bad photo quality (blurry, two faces, face too small) | `liveness` gives a clear `reason` | | |
| UAT-R2-06a | Active scan — real user follows the challenge | `is_live: true`, token returned; `/api/v2/verify` with token (no photo) → `match: true`, `liveness_token_verified: true` | | |
| UAT-R2-06b | Active scan — does the actions in the wrong order / doesn't move | `challenge_not_completed`, no token | | |
| UAT-R2-06c | Active scan — replays a recorded video of the user | Fails (challenge differs each time) | | **Critical if it passes** |
| UAT-R2-06d | Token reused on `/api/v2/verify` or `/api/v2/embed` | 401 (`token_invalid_or_expired`) | | **Critical if accepted** |
| UAT-R2-06h | Register with a token: `/api/v2/embed` `user_id=uat_user_c` + token, no photo | 200, `"User registered"`; a later v2 scan of the same person verifies 1:1 as `uat_user_c` | | |
| UAT-R2-06f | Smile and look up steps | Detected for normal smiles / head tilts; `check` numbers recorded for tuning | | |
| UAT-R2-06g | Different person takes over in a later step | Session ends with `face_changed` | | **Critical if it passes** |
| UAT-R2-06e | Turn left / right on iOS and Android front camera | Directions detected correctly (else set `LIVENESS_VIDEO_MIRRORED`) | | |
| UAT-R2-07 | Upload a short MP4 | 202 with a `video_id`; status goes `QUEUED → PROCESSING → COMPLETED` | | |
| UAT-R2-08 | Upload too large / too long / wrong type | 413 / 400 / 415 with a clear message; nothing stored | | |
| UAT-R2-09 | List, status, retry, delete video | Work as in [02-api-spec.md](02-api-spec.md); deleted video is gone from storage | | |
| UAT-R2-10 | Video files encrypted at rest | Files in the storage folder cannot be played directly | | |
| UAT-R2-11 | Database migration | `alembic upgrade head` on a copy of production DB; `users` table and all users unchanged | | **Critical if users lost** |
| UAT-R2-12 | Video feature hidden in production config | With `VIDEO_ANALYSIS_ENABLED=false`, video endpoints return 404 | | |

## 7. Defect log

| # | Test case | Severity | Description | Status | Fixed in (commit) |
|---|---|---|---|---|---|
| | | | | | |

## 8. Sign-off

| Release | Commit / image tested | Result | Open defects accepted | Approver | Date | Signature |
|---|---|---|---|---|---|---|
| R1 | | Pass / Fail | | | | |
| R2 | | Pass / Fail | | | | |
